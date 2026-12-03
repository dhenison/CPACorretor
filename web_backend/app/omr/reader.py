"""Leitor óptico (OMR) do Cartão-Resposta CPA.

Algoritmo (idêntico ao ``CpaCardReader.kt`` do app Android):

1. Escala de cinza e redução para no máximo ``WORK_MAX_SIDE`` px.
2. Limiar adaptativo de Bradley (o mesmo do ``OmrEngine.kt`` original) com
   janela proporcional à imagem, para que os marcadores sólidos não fiquem ocos.
3. Componentes conexos -> candidatos a marcador: quase quadrados, com o miolo
   sólido.
4. Escolha dos 4 marcadores: combinação de candidatos com tamanhos parecidos,
   proporção de lados igual à do cartão (180 x 267 mm) e maior área.
5. Orientação: o QR Code fica junto do canto superior direito. Sem QR, assume-se
   a folha em pé.
6. Homografia (cartão em mm -> foto em px) e amostragem de cada bolha: a tinta é
   medida como ``1 - média_do_miolo / nível_do_papel``, com o papel estimado nas
   faixas em branco entre as linhas (resistente a sombras).
7. Decisão por questão: em branco, uma alternativa ou marcação múltipla.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from itertools import combinations

import numpy as np

from . import layout as L

WORK_MAX_SIDE = 1800
BRADLEY_T = 0.15
MARK_MIN_DARKNESS = 0.30
MARK_MEDIAN_MARGIN = 0.18
MULTI_RATIO = 0.70
MAX_FIDUCIAL_CANDIDATES = 24


class OmrError(Exception):
    """Falha de leitura com mensagem pronta para o usuário."""


@dataclass
class QuestionRead:
    question: int
    answer: str | None          # "A".."E", None (em branco) ou "*" (múltipla)
    darkness: list[float]


@dataclass
class CardRead:
    answers: dict[int, str | None]
    questions: list[QuestionRead]
    qr_payload: dict | None
    fiducials_px: list[tuple[float, float]]
    threshold: float
    warnings: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Pré-processamento
# ---------------------------------------------------------------------------

def to_gray(img: np.ndarray) -> np.ndarray:
    if img.ndim == 2:
        return img.astype(np.float32)
    b, g, r = img[..., 0], img[..., 1], img[..., 2]   # OpenCV entrega BGR
    return (0.299 * r + 0.587 * g + 0.114 * b).astype(np.float32)


def bradley_threshold(gray: np.ndarray, s: int, t: float) -> np.ndarray:
    """Limiar adaptativo de Bradley via imagem integral (True = tinta)."""
    h, w = gray.shape
    ii = np.zeros((h + 1, w + 1), dtype=np.float64)
    ii[1:, 1:] = gray.astype(np.float64).cumsum(0).cumsum(1)
    half = s // 2
    ys = np.arange(h)
    xs = np.arange(w)
    y0 = np.clip(ys - half, 0, h)[:, None]
    y1 = np.clip(ys + half + 1, 0, h)[:, None]
    x0 = np.clip(xs - half, 0, w)[None, :]
    x1 = np.clip(xs + half + 1, 0, w)[None, :]
    area = (y1 - y0) * (x1 - x0)
    total = ii[y1, x1] - ii[y0, x1] - ii[y1, x0] + ii[y0, x0]
    return gray < (total / area) * (1.0 - t)


def bradley_window(w: int, h: int) -> int:
    return max(45, (min(w, h) // 8) | 1)


# ---------------------------------------------------------------------------
# Marcadores fiduciais
# ---------------------------------------------------------------------------

@dataclass
class _Blob:
    cx: float
    cy: float
    size: float


def _fiducial_candidates(ink: np.ndarray) -> list[_Blob]:
    import cv2

    h, w = ink.shape
    n, labels, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), connectivity=8)
    min_dim = 0.012 * min(w, h)
    max_dim = 0.15 * min(w, h)
    out: list[tuple[float, _Blob]] = []
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        dim = max(bw, bh)
        if dim < min_dim or dim > max_dim:
            continue
        if dim / max(1, min(bw, bh)) > 1.45:
            continue
        fill = area / float(bw * bh)
        if fill < 0.45:
            continue
        # Miolo sólido: 50% central do retângulo quase todo preto.
        qx0, qx1 = x + bw // 4, x + bw - bw // 4
        qy0, qy1 = y + bh // 4, y + bh - bh // 4
        core = labels[qy0:qy1, qx0:qx1]
        if core.size == 0 or float((core == i).mean()) < 0.90:
            continue
        side = math.sqrt(area)
        out.append((fill, _Blob(x + bw / 2.0, y + bh / 2.0, side)))
    out.sort(key=lambda t: -t[0])
    return [b for _, b in out[:MAX_FIDUCIAL_CANDIDATES]]


def _order_clockwise(pts: list[_Blob]) -> list[_Blob]:
    cx = sum(p.cx for p in pts) / 4.0
    cy = sum(p.cy for p in pts) / 4.0
    return sorted(pts, key=lambda p: math.atan2(p.cy - cy, p.cx - cx))


def _dist(a: _Blob, b: _Blob) -> float:
    return math.hypot(a.cx - b.cx, a.cy - b.cy)


def _quad_area(p: list[_Blob]) -> float:
    s = 0.0
    for i in range(4):
        j = (i + 1) % 4
        s += p[i].cx * p[j].cy - p[j].cx * p[i].cy
    return abs(s) / 2.0


_EXP_TOP = L.FIDUCIAL_CENTERS_MM["tr"][0] - L.FIDUCIAL_CENTERS_MM["tl"][0]
_EXP_SIDE = L.FIDUCIAL_CENTERS_MM["bl"][1] - L.FIDUCIAL_CENTERS_MM["tl"][1]
_EXP_ASPECT = _EXP_TOP / _EXP_SIDE
_EXP_SIZE_RATIO = L.FIDUCIAL_SIZE_MM / _EXP_TOP


def find_fiducials(cands: list[_Blob]) -> list[_Blob] | None:
    """Escolhe os 4 marcadores (ordem horária, ainda sem definir o 1º canto)."""
    best: list[_Blob] | None = None
    best_area = 0.0
    for combo in combinations(cands, 4):
        sizes = [c.size for c in combo]
        if max(sizes) > 1.6 * min(sizes):
            continue
        q = _order_clockwise(list(combo))
        d = [_dist(q[i], q[(i + 1) % 4]) for i in range(4)]
        # Lados opostos parecidos (perspectiva moderada).
        if max(d[0], d[2]) > 1.5 * min(d[0], d[2]) or max(d[1], d[3]) > 1.5 * min(d[1], d[3]):
            continue
        a = (d[0] + d[2]) / 2.0
        b = (d[1] + d[3]) / 2.0
        short, long_ = min(a, b), max(a, b)
        aspect = short / long_
        if abs(aspect - _EXP_ASPECT) > 0.18:
            continue
        ratio = (sum(sizes) / 4.0) / short
        if ratio < 0.55 * _EXP_SIZE_RATIO or ratio > 1.8 * _EXP_SIZE_RATIO:
            continue
        area = _quad_area(q)
        if area > best_area:
            best_area = area
            best = q
    return best


def assign_corners(q: list[_Blob], qr_center: tuple[float, float] | None) -> list[_Blob]:
    """Rotaciona a ordem horária para começar no canto superior esquerdo."""
    d = [_dist(q[i], q[(i + 1) % 4]) for i in range(4)]
    if qr_center is not None:
        tr = min(range(4), key=lambda i: math.hypot(q[i].cx - qr_center[0], q[i].cy - qr_center[1]))
        start = (tr - 1) % 4
    else:
        # Lado superior é curto; entre os dois lados curtos fica o mais alto.
        short_starts = [i for i in range(4) if d[i] <= d[(i + 1) % 4]]
        if not short_starts:
            short_starts = [0, 2]
        start = min(short_starts, key=lambda i: (q[i].cy + q[(i + 1) % 4].cy))
    return [q[(start + k) % 4] for k in range(4)]


# ---------------------------------------------------------------------------
# Homografia
# ---------------------------------------------------------------------------

def homography(src: list[tuple[float, float]], dst: list[tuple[float, float]]) -> np.ndarray:
    """Resolve H (3x3, h33=1) tal que dst ~ H * src (4 correspondências)."""
    a = np.zeros((8, 8), dtype=np.float64)
    bvec = np.zeros(8, dtype=np.float64)
    for i, ((x, y), (u, v)) in enumerate(zip(src, dst)):
        a[2 * i] = [x, y, 1, 0, 0, 0, -u * x, -u * y]
        a[2 * i + 1] = [0, 0, 0, x, y, 1, -v * x, -v * y]
        bvec[2 * i] = u
        bvec[2 * i + 1] = v
    hv = np.linalg.solve(a, bvec)
    return np.append(hv, 1.0).reshape(3, 3)


def project(h: np.ndarray, xs: np.ndarray, ys: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    den = h[2, 0] * xs + h[2, 1] * ys + h[2, 2]
    u = (h[0, 0] * xs + h[0, 1] * ys + h[0, 2]) / den
    v = (h[1, 0] * xs + h[1, 1] * ys + h[1, 2]) / den
    return u, v


def sample_bilinear(gray: np.ndarray, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    h, w = gray.shape
    u = np.clip(u, 0, w - 1.001)
    v = np.clip(v, 0, h - 1.001)
    x0 = np.floor(u).astype(np.int64)
    y0 = np.floor(v).astype(np.int64)
    fx = u - x0
    fy = v - y0
    g00 = gray[y0, x0]
    g10 = gray[y0, x0 + 1]
    g01 = gray[y0 + 1, x0]
    g11 = gray[y0 + 1, x0 + 1]
    return (g00 * (1 - fx) * (1 - fy) + g10 * fx * (1 - fy)
            + g01 * (1 - fx) * fy + g11 * fx * fy)


def _inner_offsets() -> tuple[np.ndarray, np.ndarray]:
    """Pontos (mm) no miolo da bolha: grade de 0,4 mm dentro de 0,6 r."""
    lim = 0.6 * L.BUBBLE_RADIUS_MM
    steps = np.arange(-lim, lim + 1e-9, 0.4)
    gx, gy = np.meshgrid(steps, steps)
    mask = gx ** 2 + gy ** 2 <= lim ** 2
    return gx[mask], gy[mask]


_INNER_DX, _INNER_DY = _inner_offsets()


# ---------------------------------------------------------------------------
# Leitura completa
# ---------------------------------------------------------------------------

def _qr_attempts(img: np.ndarray):
    import cv2

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    detectors = [cv2.QRCodeDetector()]
    if hasattr(cv2, "QRCodeDetectorAruco"):
        detectors.append(cv2.QRCodeDetectorAruco())
    yield detectors, gray, 1.0
    if max(gray.shape) < 2400:
        yield detectors, cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC), 2.0


def decode_qr(img: np.ndarray) -> tuple[dict | None, tuple[float, float] | None]:
    """Procura e decodifica o QR Code. Retorna (payload, centro em px)."""
    import cv2

    seen_center: tuple[float, float] | None = None
    for detectors, candidate, factor in _qr_attempts(img):
        for det in detectors:
            try:
                text, pts, _ = det.detectAndDecode(candidate)
            except cv2.error:
                continue
            if pts is None or len(pts) == 0:
                continue
            p = np.asarray(pts).reshape(-1, 2) / factor
            center = (float(p[:, 0].mean()), float(p[:, 1].mean()))
            payload = parse_qr_payload(text) if text else None
            if payload:
                return payload, center
            seen_center = seen_center or center
    return None, seen_center


def decode_qr_rectified(gray: np.ndarray, h: np.ndarray) -> dict | None:
    """Recorta a área do QR já sem perspectiva (via homografia) e decodifica."""
    import cv2

    qx, qy, qw, qh = L.QR_BOX_MM
    margin = 3.0
    size = 360
    src = np.float32([[0, 0], [size, 0], [size, size], [0, size]])
    xs = np.array([qx - margin, qx + qw + margin, qx + qw + margin, qx - margin])
    ys = np.array([qy - margin, qy - margin, qy + qh + margin, qy + qh + margin])
    u, v = project(h, xs, ys)
    dst = np.float32(np.stack([u, v], axis=1))
    m = cv2.getPerspectiveTransform(dst, src)
    crop = cv2.warpPerspective(np.clip(gray, 0, 255).astype(np.uint8), m, (size, size),
                               flags=cv2.INTER_CUBIC, borderValue=255)
    payload, _ = decode_qr(crop)
    return payload


def parse_qr_payload(text: str) -> dict | None:
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    try:
        return {"exam_id": int(data["exam_id"]), "student_id": int(data["student_id"])}
    except (KeyError, ValueError, TypeError):
        return None


def read_darkness(gray: np.ndarray, h: np.ndarray, grid: L.GridGeometry) -> np.ndarray:
    """Matriz [questão, alternativa] com o grau de tinta (0..1) de cada bolha."""
    n = grid.question_count
    nopt = len(L.OPTIONS)
    out = np.zeros((n, nopt), dtype=np.float64)
    block_w = (nopt - 1) * L.BUBBLE_PITCH_X_MM + 2 * L.BUBBLE_RADIUS_MM
    for q in range(1, n + 1):
        x_first, cy = grid.bubble_center(q, 0)
        # Nível do papel: faixas em branco acima e abaixo da linha.
        px = np.arange(x_first - L.BUBBLE_RADIUS_MM, x_first - L.BUBBLE_RADIUS_MM + block_w + 1e-9, 0.5)
        py_off = grid.row_pitch / 2.0
        pxs = np.concatenate([px, px])
        pys = np.concatenate([np.full_like(px, cy - py_off), np.full_like(px, cy + py_off)])
        u, v = project(h, pxs, pys)
        paper = float(np.percentile(sample_bilinear(gray, u, v), 75))
        paper = max(paper, 1.0)
        for o in range(nopt):
            bx, by = grid.bubble_center(q, o)
            u, v = project(h, bx + _INNER_DX, by + _INNER_DY)
            inner = float(sample_bilinear(gray, u, v).mean())
            out[q - 1, o] = min(1.0, max(0.0, 1.0 - inner / paper))
    return out


def decide(dark: np.ndarray) -> tuple[list[str | None], float]:
    """Converte a matriz de tinta em respostas. Retorna (respostas, limiar)."""
    med = float(np.median(dark))
    thr = max(MARK_MIN_DARKNESS, med + MARK_MEDIAN_MARGIN)
    answers: list[str | None] = []
    for row in dark:
        order = np.argsort(-row)
        d1, d2 = float(row[order[0]]), float(row[order[1]])
        if d1 < thr:
            answers.append(None)
        elif d2 >= thr and d2 >= MULTI_RATIO * d1:
            answers.append("*")
        else:
            answers.append(L.OPTIONS[int(order[0])])
    return answers, thr


def read_card(image_bgr: np.ndarray, question_count: int | None = None,
              question_count_lookup=None) -> CardRead:
    """Lê um cartão a partir da imagem BGR (OpenCV).

    ``question_count`` pode ser omitido quando ``question_count_lookup`` (função
    exam_id -> nº de questões) consegue resolvê-lo pelo QR Code.
    """
    import cv2

    if image_bgr is None or image_bgr.size == 0:
        raise OmrError("Imagem inválida ou vazia.")

    qr_payload, qr_center = decode_qr(image_bgr)

    h0, w0 = image_bgr.shape[:2]
    scale = min(1.0, WORK_MAX_SIDE / float(max(h0, w0)))
    work = image_bgr
    if scale < 1.0:
        work = cv2.resize(image_bgr, (int(round(w0 * scale)), int(round(h0 * scale))),
                          interpolation=cv2.INTER_AREA)
    if qr_center is not None:
        qr_center = (qr_center[0] * scale, qr_center[1] * scale)

    gray = to_gray(work)
    gh, gw = gray.shape
    ink = bradley_threshold(gray, bradley_window(gw, gh), BRADLEY_T)
    fids = find_fiducials(_fiducial_candidates(ink))
    if fids is None:
        raise OmrError(
            "Não encontrei os 4 marcadores dos cantos. Enquadre a folha inteira, "
            "com boa luz e sem cortar os quadrados pretos."
        )
    src = [L.FIDUCIAL_CENTERS_MM[k] for k in ("tl", "tr", "br", "bl")]
    ordered = assign_corners(fids, qr_center)

    def h_for(order: list[_Blob]) -> np.ndarray:
        return homography(src, [(f.cx, f.cy) for f in order])

    hmat = h_for(ordered)
    if qr_payload is None:
        # QR não lido na foto inteira: tenta o recorte retificado em cada orientação.
        start = fids.index(ordered[0])
        for k in range(4):
            order = [fids[(start + k + j) % 4] for j in range(4)]
            cand_h = h_for(order)
            payload = decode_qr_rectified(gray, cand_h)
            if payload:
                qr_payload, ordered, hmat = payload, order, cand_h
                break
    fids = ordered

    if question_count is None and qr_payload and question_count_lookup:
        question_count = question_count_lookup(qr_payload["exam_id"])
    if not question_count:
        raise OmrError("Não foi possível identificar a prova. Selecione a avaliação manualmente.")

    grid = L.grid_for(int(question_count))
    dark = read_darkness(gray, hmat, grid)
    answers, thr = decide(dark)

    warnings: list[str] = []
    if qr_payload is None:
        warnings.append("QR Code não lido: confirme o aluno manualmente.")
    multi = [i + 1 for i, a in enumerate(answers) if a == "*"]
    if multi:
        warnings.append("Marcação múltipla nas questões: " + ", ".join(map(str, multi)))

    questions = [
        QuestionRead(i + 1, answers[i], [round(float(x), 3) for x in dark[i]])
        for i in range(grid.question_count)
    ]
    return CardRead(
        answers={i + 1: answers[i] for i in range(grid.question_count)},
        questions=questions,
        qr_payload=qr_payload,
        fiducials_px=[(f.cx / scale, f.cy / scale) for f in fids],
        threshold=round(thr, 3),
        warnings=warnings,
    )


def decode_image_bytes(data: bytes) -> np.ndarray:
    import cv2

    arr = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise OmrError("Formato de imagem não reconhecido. Envie JPG ou PNG.")
    return img
