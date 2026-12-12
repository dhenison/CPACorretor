"""Leitura dos cartões-resposta no Leitor Local.

Reaproveita o leitor óptico do sistema web (``web_backend/app/omr``): marcadores,
homografia, QR Code e geometria do cartão são exatamente os mesmos. Este módulo
acrescenta duas melhorias medidas com cartões reais (fotos de celular / scanner):

1. **Alinhamento fino por linha**: folhas fotografadas ficam levemente curvas, e a
   bolha real pode estar até ~1 mm fora da posição calculada pelos 4 cantos. Para
   cada questão, a linha inteira (A–E) é deslocada em passos de 0,5 mm (até 1 mm)
   e fica a posição em que a tinta aparece melhor. Sem isso, marcações nas
   últimas linhas eram lidas como "em branco".
2. **Limiar adaptativo**: o limite de "marcada" acompanha o nível das bolhas vazias
   daquela folha (caneta azul clara, lápis, papel acinzentado) e cada questão
   recebe um aviso de "conferir" quando a decisão ficou perto do limite.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from itertools import combinations

import numpy as np

from .paths import ensure_backend_path

ensure_backend_path()

from app.omr import layout as L  # noqa: E402
from app.omr import reader as R  # noqa: E402
from app.omr.reader import OmrError  # noqa: E402,F401

ROW_SHIFT_MM = 1.0
ROW_SHIFT_STEP_MM = 0.5
MIN_THRESHOLD = 0.15
BG_MARGIN = 0.09
MULTI_RATIO = 0.70
DOUBT_MARGIN = 0.07


@dataclass
class LocalRead:
    qr: dict | None                     # {"exam_id", "student_id"} ou None
    question_count: int
    answers: dict[int, str | None]      # "A".."E", "*" (múltipla) ou None (branco)
    darkness: list[list[float]]
    doubtful: list[int]                 # questões para conferir
    threshold: float
    fiducials_px: list[tuple[float, float]]
    bubbles_px: dict[int, list[tuple[float, float]]]   # centro de cada bolha (px da imagem original)
    bubble_radius_px: float
    warnings: list[str] = field(default_factory=list)


def _offsets() -> list[tuple[float, float]]:
    steps = np.arange(-ROW_SHIFT_MM, ROW_SHIFT_MM + 1e-9, ROW_SHIFT_STEP_MM)
    return [(float(dx), float(dy)) for dx in steps for dy in steps]


_OFFSETS = _offsets()


def aligned_darkness(gray: np.ndarray, h: np.ndarray, grid: L.GridGeometry
                     ) -> tuple[np.ndarray, np.ndarray]:
    """Tinta (0..1) de cada bolha e o deslocamento (mm) escolhido para cada linha."""
    n = grid.question_count
    nopt = len(L.OPTIONS)
    out = np.zeros((n, nopt))
    shifts = np.zeros((n, 2))
    block_w = (nopt - 1) * L.BUBBLE_PITCH_X_MM + 2 * L.BUBBLE_RADIUS_MM
    k = len(R._INNER_DX)
    offs = np.array(_OFFSETS)                      # (m, 2)
    m = len(offs)
    for q in range(1, n + 1):
        x_first, cy = grid.bubble_center(q, 0)
        px = np.arange(x_first - L.BUBBLE_RADIUS_MM, x_first - L.BUBBLE_RADIUS_MM + block_w + 1e-9, 0.5)
        py_off = grid.row_pitch / 2.0
        u, v = R.project(h, np.concatenate([px, px]),
                         np.concatenate([np.full_like(px, cy - py_off), np.full_like(px, cy + py_off)]))
        paper = max(1.0, float(np.percentile(R.sample_bilinear(gray, u, v), 75)))

        centers = np.array([grid.bubble_center(q, o) for o in range(nopt)])      # (5, 2)
        # pontos: offsets (m) x alternativas (5) x miolo (k)
        xs = (offs[:, 0][:, None, None] + centers[:, 0][None, :, None] + R._INNER_DX[None, None, :])
        ys = (offs[:, 1][:, None, None] + centers[:, 1][None, :, None] + R._INNER_DY[None, None, :])
        u, v = R.project(h, xs.ravel(), ys.ravel())
        vals = R.sample_bilinear(gray, u, v).reshape(m, nopt, k).mean(axis=2)
        dark = np.clip(1.0 - vals / paper, 0.0, 1.0)                              # (m, 5)
        best = int(np.argmax(dark.max(axis=1)))
        out[q - 1] = dark[best]
        shifts[q - 1] = offs[best]
    return out, shifts


def decide_adaptive(dark: np.ndarray) -> tuple[list[str | None], list[int], float]:
    """Respostas, questões duvidosas e limiar usado."""
    bg = float(np.median(dark))
    thr = max(MIN_THRESHOLD, bg + BG_MARGIN)
    answers: list[str | None] = []
    doubtful: list[int] = []
    for i, row in enumerate(dark):
        order = np.argsort(-row)
        d1, d2 = float(row[order[0]]), float(row[order[1]])
        if d1 < thr:
            answers.append(None)
            if d1 >= thr - DOUBT_MARGIN / 2:
                doubtful.append(i + 1)
        elif d2 >= thr and d2 >= MULTI_RATIO * d1:
            answers.append("*")
            doubtful.append(i + 1)
        else:
            answers.append(L.OPTIONS[int(order[0])])
            if d1 < thr + DOUBT_MARGIN or d2 >= thr * 0.9:
                doubtful.append(i + 1)
    return answers, doubtful, thr


def _ink_variants(gray: np.ndarray):
    """Tinta pelo limiar de Bradley e, como 2ª tentativa, com "abertura" morfológica.

    A abertura apaga traços finos (textos, logos, borda da folha) que às vezes encostam
    num marcador e o "grudam" em outra mancha, sem afetar os quadrados sólidos.
    """
    import cv2

    gh, gw = gray.shape
    ink = R.bradley_threshold(gray, R.bradley_window(gw, gh), R.BRADLEY_T)
    yield ink
    k = max(3, int(round(0.022 * min(gw, gh))) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    yield cv2.morphologyEx(ink.astype(np.uint8), cv2.MORPH_OPEN, kernel).astype(bool)


def _qr_matches(hmat: np.ndarray, qr_center: tuple[float, float], short_side_px: float) -> bool:
    """O QR Code encontrado na foto está onde os 4 marcadores dizem que ele deveria estar?"""
    qx, qy, qw, qh = L.QR_BOX_MM
    u, v = R.project(hmat, np.array([qx + qw / 2.0]), np.array([qy + qh / 2.0]))
    return float(np.hypot(u[0] - qr_center[0], v[0] - qr_center[1])) < 0.08 * short_side_px


def _box_mean(ii: np.ndarray, x0: int, y0: int, x1: int, y1: int) -> float:
    h, w = ii.shape[0] - 1, ii.shape[1] - 1
    x0, x1 = max(0, min(w, x0)), max(0, min(w, x1))
    y0, y1 = max(0, min(h, y0)), max(0, min(h, y1))
    if x1 <= x0 or y1 <= y0:
        return 255.0
    return float(ii[y1, x1] - ii[y0, x1] - ii[y1, x0] + ii[y0, x0]) / ((x1 - x0) * (y1 - y0))


def _refine_marker(gray: np.ndarray, guess: tuple[float, float], side: float,
                   toward: tuple[float, float]) -> tuple[float, float]:
    """Acha o quadrado preto perto de ``guess``: miolo escuro e papel claro nos lados
    voltados para dentro do cartão (o lado de fora pode estar encostado na mesa/sombra)."""
    import cv2

    ii = cv2.integral(np.clip(gray, 0, 255).astype(np.float64))
    half, strip = side / 2.0, max(2.0, side / 3.0)
    sx, sy = (1 if toward[0] > 0 else -1), (1 if toward[1] > 0 else -1)
    best, best_pt = -1e9, guess
    rng = int(round(0.7 * side))
    step = max(1, int(side / 12))
    for dy in range(-rng, rng + 1, step):
        for dx in range(-rng, rng + 1, step):
            x, y = guess[0] + dx, guess[1] + dy
            inside = _box_mean(ii, int(x - half), int(y - half), int(x + half), int(y + half))
            if sx > 0:
                vs = _box_mean(ii, int(x + half), int(y - half), int(x + half + strip), int(y + half))
            else:
                vs = _box_mean(ii, int(x - half - strip), int(y - half), int(x - half), int(y + half))
            if sy > 0:
                hs = _box_mean(ii, int(x - half), int(y + half), int(x + half), int(y + half + strip))
            else:
                hs = _box_mean(ii, int(x - half), int(y - half - strip), int(x + half), int(y - half))
            score = min(vs, hs) - inside
            if score > best:
                best, best_pt = score, (x, y)
    return best_pt


def _three_marker_quads(cands: list):
    """Quadriláteros completados a partir de 3 marcadores (o 4º canto é estimado)."""
    from itertools import permutations

    cands = sorted(cands, key=lambda b: -b.size)[:10]
    out = []
    for combo in combinations(cands, 3):
        sizes = [c.size for c in combo]
        if max(sizes) > 1.4 * min(sizes):
            continue
        for a, b, c in permutations(combo, 3):
            if id(a) > id(c):
                continue
            ux, uy, vx, vy = a.cx - b.cx, a.cy - b.cy, c.cx - b.cx, c.cy - b.cy
            lu, lv = math.hypot(ux, uy), math.hypot(vx, vy)
            if lu < 1 or lv < 1 or abs(ux * vx + uy * vy) / (lu * lv) > 0.2:
                continue
            short, long_ = min(lu, lv), max(lu, lv)
            if abs(short / long_ - R._EXP_ASPECT) > 0.12:
                continue
            ratio = (sum(sizes) / 3.0) / short
            if ratio < 0.7 * R._EXP_SIZE_RATIO or ratio > 1.5 * R._EXP_SIZE_RATIO:
                continue
            d = R._Blob(a.cx + c.cx - b.cx, a.cy + c.cy - b.cy, sum(sizes) / 3.0)
            out.append((lu * lv, [a, b, c], d))
    out.sort(key=lambda t: -t[0])
    return out[:6]


def locate_card(image_bgr: np.ndarray):
    """Marcadores, homografia (mm -> px de trabalho) e QR Code, com conferência cruzada.

    Retorna (gray, scale, hmat, fiducials_px_originais, qr_payload).
    Sem esta conferência, quando um marcador não é achado o leitor original pode escolher
    4 bolhas pintadas como "marcadores" e ler a folha inteira errada (nota quase zero).
    """
    import cv2

    qr_payload, qr_center = R.decode_qr(image_bgr)
    h0, w0 = image_bgr.shape[:2]
    scale = min(1.0, R.WORK_MAX_SIDE / float(max(h0, w0)))
    work = image_bgr if scale >= 1.0 else cv2.resize(
        image_bgr, (int(round(w0 * scale)), int(round(h0 * scale))), interpolation=cv2.INTER_AREA)
    gray = R.to_gray(work)
    qr_work = (qr_center[0] * scale, qr_center[1] * scale) if qr_center is not None else None
    src = [L.FIDUCIAL_CENTERS_MM[c] for c in ("tl", "tr", "br", "bl")]

    def h_for(order):
        return R.homography(src, [(f.cx, f.cy) for f in order])

    found_any = False
    for ink in _ink_variants(gray):
        fids = R.find_fiducials(R._fiducial_candidates(ink))
        if fids is None:
            continue
        found_any = True
        ordered = R.assign_corners(fids, qr_work)
        hmat = h_for(ordered)
        short = min(R._dist(fids[0], fids[1]), R._dist(fids[1], fids[2]))
        if qr_work is not None:
            if not _qr_matches(hmat, qr_work, short):
                continue                      # marcadores falsos (ex.: bolhas pintadas)
        elif qr_payload is None:
            start = fids.index(ordered[0])
            for k in range(4):
                order = [fids[(start + k + j) % 4] for j in range(4)]
                cand_h = h_for(order)
                payload = R.decode_qr_rectified(gray, cand_h)
                if payload:
                    qr_payload, ordered, hmat = payload, order, cand_h
                    break
        return gray, scale, hmat, [(f.cx / scale, f.cy / scale) for f in ordered], qr_payload
    # 2ª chance: 3 marcadores bons + o 4º estimado (ex.: canto encostado na sombra da mesa).
    # Só vale com o QR Code lido, que confirma a posição de tudo.
    if qr_work is not None:
        gh, gw = gray.shape
        for ink in _ink_variants(gray):
            for _, three, guess in _three_marker_quads(R._fiducial_candidates(ink)):
                if not (0 <= guess.cx < gw and 0 <= guess.cy < gh):
                    continue
                mx = sum(p.cx for p in three + [guess]) / 4.0
                my = sum(p.cy for p in three + [guess]) / 4.0
                gx, gy = _refine_marker(gray, (guess.cx, guess.cy), guess.size,
                                        (mx - guess.cx, my - guess.cy))
                quad = R._order_clockwise(three + [R._Blob(gx, gy, guess.size)])
                ordered = R.assign_corners(quad, qr_work)
                hmat = h_for(ordered)
                short = min(R._dist(quad[0], quad[1]), R._dist(quad[1], quad[2]))
                if _qr_matches(hmat, qr_work, short):
                    return gray, scale, hmat, [(f.cx / scale, f.cy / scale) for f in ordered], qr_payload
    if found_any:
        raise OmrError("Os marcadores dos cantos não conferem com a posição do QR Code. "
                       "Escaneie a folha de novo, inteira e sem dobras.")
    raise OmrError("Não encontrei os 4 marcadores dos cantos. Enquadre a folha inteira, "
                   "com boa luz e sem cortar os quadrados pretos.")


def read_sheet(image_bgr: np.ndarray, question_count: int | None = None,
               question_count_lookup=None) -> LocalRead:
    """Lê um cartão. Lança ``OmrError`` com mensagem amigável em caso de falha."""
    if image_bgr is None or image_bgr.size == 0:
        raise OmrError("Imagem inválida ou vazia.")
    gray, scale, hmat, fiducials_px, qr_payload = locate_card(image_bgr)
    if question_count is None and qr_payload and question_count_lookup:
        question_count = question_count_lookup(qr_payload["exam_id"])
    if not question_count:
        raise OmrError("Não foi possível identificar a prova. Selecione a avaliação manualmente.")
    qcount = int(question_count)
    src = [L.FIDUCIAL_CENTERS_MM[c] for c in ("tl", "tr", "br", "bl")]

    grid = L.grid_for(qcount)
    dark, shifts = aligned_darkness(gray, hmat, grid)
    answers, doubtful, thr = decide_adaptive(dark)

    # Centro de cada bolha (já com o ajuste da linha) em px da imagem original, para a conferência.
    h_full = R.homography(src, fiducials_px)
    bubbles: dict[int, list[tuple[float, float]]] = {}
    for q in range(1, qcount + 1):
        xs = np.array([grid.bubble_center(q, o)[0] for o in range(len(L.OPTIONS))]) + shifts[q - 1, 0]
        ys = np.array([grid.bubble_center(q, o)[1] for o in range(len(L.OPTIONS))]) + shifts[q - 1, 1]
        u, v = R.project(h_full, xs, ys)
        bubbles[q] = [(float(a), float(b)) for a, b in zip(u, v)]
    # raio aproximado em px (distância entre A e B / pitch * raio)
    a, b = bubbles[1][0], bubbles[1][1]
    radius_px = float(np.hypot(b[0] - a[0], b[1] - a[1]) / L.BUBBLE_PITCH_X_MM * L.BUBBLE_RADIUS_MM)

    warnings = [] if qr_payload else ["QR Code não lido: confirme o aluno manualmente."]
    multi = [i + 1 for i, x in enumerate(answers) if x == "*"]
    if multi:
        warnings.append("Marcação múltipla nas questões: " + ", ".join(map(str, multi)))
    return LocalRead(
        qr=qr_payload,
        question_count=qcount,
        answers={i + 1: answers[i] for i in range(qcount)},
        darkness=[[round(float(x), 3) for x in row] for row in dark],
        doubtful=doubtful,
        threshold=round(thr, 3),
        fiducials_px=fiducials_px,
        bubbles_px=bubbles,
        bubble_radius_px=radius_px,
        warnings=warnings,
    )
