"""Gera fotos sintéticas de Cartões-Resposta preenchidos (para os testes).

Renderiza o PDF real do gerador, pinta as bolhas escolhidas com "caneta" e
aplica perspectiva, rotação, sombra, desfoque e ruído, simulando a câmera.
"""
from __future__ import annotations

import random

import cv2
import numpy as np

from app.omr import layout as L
from app.reports.answer_sheets import CardData, build_answer_sheets_pdf


def render_card(card: CardData, dpi: int = 150) -> np.ndarray:
    import pymupdf

    pdf = build_answer_sheets_pdf([card], "teste")
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    pix = doc[0].get_pixmap(dpi=dpi)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    img = img[..., :3][..., ::-1].copy()   # RGB -> BGR
    return img


def fill_bubbles(img: np.ndarray, card: CardData, marks: dict[int, list[int]], dpi: int = 150,
                 ink=(140, 50, 25), rng: random.Random | None = None) -> np.ndarray:
    """Pinta as bolhas (questão -> índices de alternativa) com tinta azul."""
    rng = rng or random.Random(1)
    out = img.copy()
    k = dpi / 25.4
    grid = L.grid_for(card.question_count)
    for q, opts in marks.items():
        for o in opts:
            cx, cy = grid.bubble_center(q, o)
            r = L.BUBBLE_RADIUS_MM * k * rng.uniform(0.80, 1.0)
            jitter = L.BUBBLE_RADIUS_MM * k * 0.12
            center = (int(cx * k + rng.uniform(-jitter, jitter)), int(cy * k + rng.uniform(-jitter, jitter)))
            cv2.circle(out, center, int(r), ink, -1, lineType=cv2.LINE_AA)
    return out


def photograph(img: np.ndarray, seed: int = 0, angle: float = 0.0, persp: float = 0.04,
               shadow: bool = True, noise: float = 6.0, blur: int = 3, out_w: int = 1400) -> np.ndarray:
    rng = np.random.default_rng(seed)
    h, w = img.shape[:2]
    pad = int(0.12 * w)
    canvas = np.full((h + 2 * pad, w + 2 * pad, 3), (70, 110, 150), dtype=np.uint8)  # "mesa"
    canvas[pad:pad + h, pad:pad + w] = img
    H, W = canvas.shape[:2]
    src = np.float32([[pad, pad], [pad + w, pad], [pad + w, pad + h], [pad, pad + h]])
    d = persp * w
    dst = src + rng.uniform(-d, d, size=src.shape).astype(np.float32)
    m = cv2.getPerspectiveTransform(src, dst)
    rot = cv2.getRotationMatrix2D((W / 2, H / 2), angle, 1.0)
    rot3 = np.vstack([rot, [0, 0, 1]])
    warped = cv2.warpPerspective(canvas, rot3 @ m, (W, H), borderValue=(70, 110, 150))
    if shadow:
        gx = np.linspace(0.65, 1.05, W)[None, :, None]
        gy = np.linspace(1.0, 0.85, H)[:, None, None]
        warped = np.clip(warped.astype(np.float32) * gx * gy, 0, 255).astype(np.uint8)
    if blur:
        warped = cv2.GaussianBlur(warped, (blur | 1, blur | 1), 0)
    if noise:
        warped = np.clip(warped + rng.normal(0, noise, warped.shape), 0, 255).astype(np.uint8)
    scale = out_w / W
    warped = cv2.resize(warped, (out_w, int(H * scale)), interpolation=cv2.INTER_AREA)
    ok, enc = cv2.imencode(".jpg", warped, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return cv2.imdecode(enc, cv2.IMREAD_COLOR)
