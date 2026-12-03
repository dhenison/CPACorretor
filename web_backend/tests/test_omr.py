"""Testes do leitor óptico com cartões sintéticos gerados pelo próprio PDF."""
from __future__ import annotations

import random

import cv2
import numpy as np
import pytest

from app.omr import layout as L
from app.omr.reader import OmrError, read_card
from app.reports.answer_sheets import CardData
from tests.synthetic import fill_bubbles, photograph, render_card


def _card(n: int) -> CardData:
    return CardData(exam_id=7, exam_title="Avaliação 4º Bimestre", class_name="9º Ano",
                    question_count=n, student_id=42, student_name="Maria Eduarda da Silva Souza",
                    student_code="CPA-0042")


def _truth(n: int, seed: int) -> dict[int, list[int]]:
    rng = random.Random(seed)
    return {q: [rng.randrange(5)] for q in range(1, n + 1)}


@pytest.mark.parametrize("n,angle,seed", [
    (10, 0.0, 1), (20, 3.0, 2), (30, -4.0, 3), (45, 2.0, 4), (60, -2.5, 5), (30, 180.0, 6), (30, 90.0, 8),
])
def test_reads_photographed_cards(n, angle, seed):
    card = _card(n)
    truth = _truth(n, seed)
    img = fill_bubbles(render_card(card), card, truth, rng=random.Random(seed))
    if angle == 90.0:
        # Foto tirada com o celular "deitado": a imagem chega girada 90°.
        photo = cv2.rotate(photograph(img, seed=seed, angle=1.0), cv2.ROTATE_90_CLOCKWISE)
    else:
        photo = photograph(img, seed=seed, angle=angle)
    res = read_card(photo, question_count=n)
    assert res.qr_payload == {"exam_id": 7, "student_id": 42}
    got = {q: res.answers[q] for q in range(1, n + 1)}
    expected = {q: L.OPTIONS[v[0]] for q, v in truth.items()}
    assert got == expected


def test_blank_multiple_and_lookup():
    n = 20
    card = _card(n)
    marks = {1: [0], 2: [1, 3], 4: [4], 5: [2]}
    img = fill_bubbles(render_card(card), card, marks)
    photo = photograph(img, seed=11, angle=1.5)
    res = read_card(photo, question_count_lookup=lambda exam_id: n if exam_id == 7 else None)
    assert res.answers[1] == "A"
    assert res.answers[2] == "*"
    assert res.answers[3] is None
    assert res.answers[4] == "E"
    assert res.answers[5] == "C"
    assert all(res.answers[q] is None for q in range(6, n + 1))


def test_black_pen_low_light():
    n = 30
    card = _card(n)
    truth = _truth(n, 21)
    img = fill_bubbles(render_card(card), card, truth, ink=(35, 35, 35))
    photo = photograph(img, seed=21, angle=-1.0, noise=10.0)
    photo = np.clip(photo.astype(np.float32) * 0.55, 0, 255).astype(np.uint8)
    res = read_card(photo, question_count=n)
    assert [res.answers[q] for q in range(1, n + 1)] == [L.OPTIONS[truth[q][0]] for q in range(1, n + 1)]


def test_without_markers_raises():
    blank = np.full((1600, 1200, 3), 255, dtype=np.uint8)
    cv2.putText(blank, "sem marcadores", (100, 800), cv2.FONT_HERSHEY_SIMPLEX, 2, (0, 0, 0), 4)
    with pytest.raises(OmrError):
        read_card(blank, question_count=10)


def test_grid_distribution_matches_model():
    g = L.grid_for(30)
    assert (g.blocks, g.rows_per_block) == (3, 10)
    assert g.question_position(11) == (1, 0)
    assert g.question_position(30) == (2, 9)
    g60 = L.grid_for(60)
    assert (g60.blocks, g60.rows_per_block) == (3, 20)
    assert g60.grid_bottom <= L.OPTICAL_LINE_Y_MM - 4
    with pytest.raises(ValueError):
        L.grid_for(61)
