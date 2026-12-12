"""Testes do Leitor Local: leitura (cartões sintéticos) e fluxo completo com o sistema web simulado."""
from __future__ import annotations

import random
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "web_backend"))

from app.omr import layout as L  # noqa: E402
from app.reports.answer_sheets import CardData  # noqa: E402
from tests.synthetic import fill_bubbles, photograph, render_card  # noqa: E402

from leitor_app.omr_local import OmrError, read_sheet  # noqa: E402

DPI = 150


def _card(n: int) -> CardData:
    return CardData(exam_id=7, exam_title="Avaliação 4º Bimestre", class_name="2º Ano",
                    question_count=n, student_id=42, student_name="Aluna Teste",
                    student_code="CPA-0042")


def _truth(n: int, seed: int) -> dict[int, list[int]]:
    rng = random.Random(seed)
    return {q: [rng.randrange(5)] for q in range(1, n + 1)}


def _expected(truth):
    return {q: L.OPTIONS[v[0]] for q, v in truth.items()}


@pytest.mark.parametrize("n,angle,seed", [(15, 0.0, 1), (30, -3.0, 2), (45, 2.0, 3), (60, 180.0, 4)])
def test_reads_photographed_cards(n, angle, seed):
    card = _card(n)
    truth = _truth(n, seed)
    img = fill_bubbles(render_card(card, DPI), card, truth, rng=random.Random(seed))
    res = read_sheet(photograph(img, seed=seed, angle=angle), n)
    assert res.qr == {"exam_id": 7, "student_id": 42}
    assert res.answers == _expected(truth)


def test_light_marks_are_read():
    """Caneta clara / lápis: o limiar acompanha o nível das bolhas vazias da folha."""
    n = 15
    card = _card(n)
    truth = _truth(n, 9)
    img = fill_bubbles(render_card(card, DPI), card, truth, ink=(150, 150, 165))
    res = read_sheet(photograph(img, seed=9, angle=1.0), n)
    assert res.answers == _expected(truth)


def test_marker_touching_dark_band_does_not_zero_the_grade():
    """Canto inferior direito encostado na sombra/mesa: antes o leitor podia usar bolhas
    pintadas como "marcadores" e dar nota quase zero. Agora acha o canto certo ou recusa."""
    n = 15
    card = _card(n)
    truth = _truth(n, 5)
    img = fill_bubbles(render_card(card, DPI), card, truth)
    px = DPI / 25.4
    bx, by = L.FIDUCIAL_CENTERS_MM["br"]
    half = L.FIDUCIAL_SIZE_MM / 2
    # faixa escura (mesa) colada no marcador, por baixo e à direita
    cv2.rectangle(img, (int((bx - half - 25) * px), int((by + half - 0.5) * px)),
                  (img.shape[1], img.shape[0]), (25, 25, 25), -1)
    cv2.rectangle(img, (int((bx + half - 0.5) * px), int((by - half - 30) * px)),
                  (img.shape[1], img.shape[0]), (25, 25, 25), -1)
    res = read_sheet(photograph(img, seed=5, angle=1.0), n)
    assert res.answers == _expected(truth)


def test_without_markers_raises():
    blank = np.full((1600, 1200, 3), 255, dtype=np.uint8)
    with pytest.raises(OmrError):
        read_sheet(blank, 10)


# --------------------------------------------------------------------------- fluxo completo
@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CPA_LEITOR_DATA", str(tmp_path / "dados"))
    for mod in [m for m in list(sys.modules) if m.startswith("leitor_app")]:
        del sys.modules[mod]
    from fastapi.testclient import TestClient

    from leitor_app import server, web_client

    package = {
        "classes": [{"id": 5, "segment": "Ensino Médio", "name": "2º Ano"}],
        "students": [{"id": 42, "class_id": 5, "full_name": "Aluna Teste", "student_code": "CPA-0042"},
                     {"id": 43, "class_id": 5, "full_name": "Aluno Dois", "student_code": "CPA-0043"}],
        "exams": [{"id": 7, "title": "Avaliação 4º Bimestre", "class_id": 5, "class_name": "2º Ano",
                   "question_count": 15, "total_points": "7.50",
                   "questions": [{"question_number": q, "correct_option": "ABCDE"[q % 5], "points": "0.50"}
                                 for q in range(1, 16)]}],
        "graded": [],
    }
    sent: list = []
    monkeypatch.setattr(web_client, "fetch_package", lambda: package)
    monkeypatch.setattr(web_client, "send_grades", lambda grades: (sent.extend(grades), {"saved": len(grades), "errors": []})[1])
    with TestClient(server.create_app()) as c:
        c.sent = sent
        yield c


def test_full_flow_read_review_send(client, tmp_path):
    assert client.post("/api/sync").json()["exams"] == 1
    card = _card(15)
    truth = {q: ["ABCDE".index("ABCDE"[q % 5])] for q in range(1, 16)}   # tudo certo
    truth[3] = [0]                                                       # 1 erro (gabarito: D)
    img = fill_bubbles(render_card(card, DPI), card, truth)
    photo = tmp_path / "folha.jpg"
    cv2.imwrite(str(photo), photograph(img, seed=3, angle=2.0))
    lote = client.post("/api/lotes", files=[("files", ("folha.jpg", photo.read_bytes(), "image/jpeg"))]).json()
    for _ in range(100):
        data = client.get(f"/api/lotes/{lote['id']}").json()
        if data["lote"]["status"] != "processando":
            break
        time.sleep(0.2)
    sheet = data["sheets"][0]
    assert sheet["student"]["id"] == 42 and sheet["exam"]["id"] == 7
    assert sheet["result"]["correct"] == 14 and sheet["result"]["score"] == "7.00"

    # Envio só depois de conferir
    assert client.post(f"/api/lotes/{lote['id']}/send").status_code == 409
    # Conferência: o professor corrige a questão 3 e marca como conferida
    upd = client.put(f"/api/sheets/{sheet['id']}", json={"answers": {"3": "D"}, "confirmed": True}).json()
    assert upd["result"]["score"] == "7.50" and upd["confirmed"]
    r = client.post(f"/api/lotes/{lote['id']}/send").json()
    assert r["sent"] == 1
    assert client.sent[0]["exam_id"] == 7 and client.sent[0]["student_id"] == 42
    assert client.sent[0]["answers"]["3"] == "D" and client.sent[0]["source"] == "leitor-local"
    # Alterar depois de enviar exige nova conferência e novo envio
    upd = client.put(f"/api/sheets/{sheet['id']}", json={"answers": {"3": "A"}}).json()
    assert not upd["confirmed"] and not upd["sent_at"]
