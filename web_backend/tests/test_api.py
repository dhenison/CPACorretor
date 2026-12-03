"""Fluxo completo da API: turmas -> alunos -> gabarito -> cartões -> correção -> relatórios."""
from __future__ import annotations

import io
import json
import os
import random
import tempfile

import cv2
import pytest

_tmp = tempfile.mkdtemp()
os.environ["CPA_DB_PATH"] = os.path.join(_tmp, "test.db")
os.environ["CPA_PIN"] = "123456"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402
from app.reports.answer_sheets import CardData  # noqa: E402
from tests.synthetic import fill_bubbles, photograph, render_card  # noqa: E402

META = {"teacher_name": "Carlos Almeida", "subject": "Matemática", "exam_date": "2026-12-10"}

H = {"X-CPA-Pin": "123456"}


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app())


def test_requires_pin(client):
    assert client.get("/api/classes").status_code == 401
    assert client.post("/api/auth/login", json={"pin": "000000"}).status_code == 401
    assert client.post("/api/auth/login", json={"pin": "123456"}).json() == {"ok": True}


def test_full_flow(client):
    r = client.post("/api/classes/seed-default", headers=H)
    assert r.json()["created"] == 10
    assert client.post("/api/classes/seed-default", headers=H).json()["created"] == 0
    classes = client.get("/api/classes", headers=H).json()
    nono = next(c for c in classes if c["name"] == "9º Ano")
    assert classes[0]["segment"] == "Ensino Fundamental II"

    r = client.post("/api/students/bulk", headers=H, json={
        "class_id": nono["id"],
        "names": "Ana Clara <script>alert(1)</script> Souza\nBruno Henrique Lima\n\nBruno Henrique Lima\n"
                 "77; Carlos Eduardo Rocha"})
    body = r.json()
    assert [s["full_name"] for s in body["created"]] == [
        "Ana Clara alert(1) Souza", "Bruno Henrique Lima", "Carlos Eduardo Rocha"]
    assert body["created"][2]["student_code"] == "77"
    assert body["created"][0]["student_code"].startswith("CPA-")
    assert body["skipped"] == ["Bruno Henrique Lima"]

    key = "CADBE" * 4
    questions = [{"question_number": i + 1, "correct_option": key[i], "points": "0,5"} for i in range(20)]
    r = client.post("/api/exams", headers=H, json={
        "class_id": nono["id"], "title": "Avaliação 4º Bimestre", **META, "question_count": 20, "questions": questions})
    assert r.status_code == 201, r.text
    exam = r.json()
    assert exam["total_points"] == "10.00"

    r = client.post("/api/exams", headers=H, json={
        "class_id": nono["id"], "title": "Incompleta", **META, "question_count": 3, "questions": questions[:2]})
    assert r.status_code == 422

    pdf = client.get(f"/api/exams/{exam['id']}/answer-sheets.pdf", headers=H)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"

    # Foto sintética do cartão do aluno Bruno com 16 acertos, 2 erros, 1 em branco, 1 múltipla.
    bruno = body["created"][1]
    marks = {i + 1: ["ABCDE".index(key[i])] for i in range(20)}
    marks[3] = [0]           # erro (correta D)
    marks[7] = [1]           # erro (correta A)
    del marks[10]            # em branco
    marks[12] = [0, 1]       # múltipla
    card = CardData(exam["id"], exam["title"], "9º Ano", 20, bruno["id"], bruno["full_name"], bruno["student_code"])
    photo = photograph(fill_bubbles(render_card(card), card, marks, rng=random.Random(3)), seed=3, angle=2)
    ok, jpg = cv2.imencode(".jpg", photo)
    r = client.post("/api/omr/read", headers=H, files={"image": ("foto.jpg", io.BytesIO(jpg.tobytes()), "image/jpeg")})
    assert r.status_code == 200, r.text
    read = r.json()
    assert read["student"]["id"] == bruno["id"]
    assert (read["correct_count"], read["wrong_count"], read["blank_count"]) == (16, 3, 1)
    assert read["score"] == "8.00"
    assert read["answers"]["12"] == "*"

    r = client.post("/api/omr/grades", headers=H, json={
        "exam_id": exam["id"], "student_id": bruno["id"], "answers": read["answers"], "source": "web"})
    assert r.status_code == 200
    assert r.json()["final_score"] == "8.00"
    assert r.json()["wrong_count"] == 4

    # Envio em lote (app) e importação .JSON (offline)
    ana = body["created"][0]
    carlos = body["created"][2]
    batch = {"grades": [{"exam_id": exam["id"], "student_id": ana["id"],
                         "answers": {str(i + 1): key[i] for i in range(20)}, "source": "app"}]}
    assert client.post("/api/omr/grades/batch", headers=H, json=batch).json()["saved"] == 1
    offline = json.dumps({"grades": [{"exam_id": exam["id"], "student_id": carlos["id"],
                                      "answers": {"1": "C", "2": "A"}}]}).encode()
    r = client.post("/api/graded/import-json", headers=H,
                    files={"file": ("notas.json", io.BytesIO(offline), "application/json")})
    assert r.json()["saved"] == 1

    detail = client.get(f"/api/graded/exams/{exam['id']}", headers=H).json()
    scores = {s["full_name"]: s["final_score"] for s in detail["students"]}
    assert scores == {"Ana Clara alert(1) Souza": "10.00", "Bruno Henrique Lima": "8.00",
                      "Carlos Eduardo Rocha": "1.00"}
    assert client.get("/api/graded/exams", headers=H).json()[0]["graded_count"] == 3

    xlsx = client.get(f"/api/graded/exams/{exam['id']}/report.xlsx", headers=H)
    assert xlsx.status_code == 200 and xlsx.content[:2] == b"PK"
    rep = client.get(f"/api/graded/exams/{exam['id']}/report.pdf", headers=H)
    assert rep.status_code == 200 and rep.content[:4] == b"%PDF"

    # Alterar gabarito recalcula as notas salvas
    questions[0]["correct_option"] = "A"
    r = client.put(f"/api/exams/{exam['id']}", headers=H, json={
        "class_id": nono["id"], "title": "Avaliação 4º Bimestre", **META, "question_count": 20, "questions": questions})
    assert r.json()["regraded"] == 3
    detail = client.get(f"/api/graded/exams/{exam['id']}", headers=H).json()
    assert {s["full_name"]: s["final_score"] for s in detail["students"]}["Ana Clara alert(1) Souza"] == "9.50"

    pkg = client.get("/api/sync/package", headers=H).json()
    assert pkg["format"] == "cpa-gabarito/1"
    assert pkg["exams"][0]["questions"][0]["correct_option"] == "A"

    assert client.delete(f"/api/classes/{nono['id']}", headers=H).status_code == 409


def test_exam_requires_teacher_subject_date(client):
    nono = next(c for c in client.get("/api/classes", headers=H).json() if c["name"] == "9º Ano")
    q = [{"question_number": 1, "correct_option": "A", "points": "1"}]
    base = {"class_id": nono["id"], "title": "Teste", "question_count": 1, "questions": q}
    assert client.post("/api/exams", headers=H, json=base).status_code == 422
    bad_date = {**base, **META, "exam_date": "2026-13-40"}
    assert client.post("/api/exams", headers=H, json=bad_date).status_code == 422
    r = client.post("/api/exams", headers=H, json={**base, **META})
    assert r.status_code == 201, r.text
    e = r.json()
    assert (e["teacher_name"], e["subject"], e["exam_date"]) == ("Carlos Almeida", "Matemática", "2026-12-10")


def test_subjective_scores_add_to_final(client):
    nono = next(c for c in client.get("/api/classes", headers=H).json() if c["name"] == "9º Ano")
    q = [{"question_number": i, "correct_option": "A", "points": "1"} for i in (1, 2)]
    body = {"class_id": nono["id"], "title": "Mista", **META, "question_count": 2, "questions": q,
            "subjective_count": 2, "subjective_points": "2,5"}
    r = client.post("/api/exams", headers=H, json=body)
    assert r.status_code == 201, r.text
    exam = r.json()
    assert exam["subjective_count"] == 2 and exam["subjective_points"] == "2.50"
    student = client.get(f"/api/students?class_id={nono['id']}", headers=H).json()[0]
    sid = student["id"]
    # objetiva: 1 acerto de 2
    r = client.post("/api/omr/grades", headers=H, json={"exam_id": exam["id"], "student_id": sid,
                                                         "answers": {"1": "A", "2": "B"}})
    assert r.status_code in (200, 201), r.text
    url = f"/api/graded/exams/{exam['id']}/subjective/{sid}"
    assert client.put(url, headers=H, json={"score": "5,5"}).status_code == 422      # acima de 5,00
    assert client.put(url, headers=H, json={"score": "3,75"}).json()["subjective_score"] == "3.75"
    detail = client.get(f"/api/graded/exams/{exam['id']}", headers=H).json()
    assert detail["exam"]["exam_total"] == "7.00"
    me = next(s for s in detail["students"] if s["student_id"] == sid)
    assert (me["objective_score"], me["subjective_score"], me["final_score"]) == ("1.00", "3.75", "4.75")
    for kind in ("xlsx", "pdf"):
        assert client.get(f"/api/graded/exams/{exam['id']}/report.{kind}", headers=H).status_code == 200
    assert client.put(url, headers=H, json={"score": None}).json()["subjective_score"] is None
    # o cartão-resposta continua só com as 2 objetivas
    assert client.get(f"/api/exams/{exam['id']}/answer-sheets.pdf", headers=H).status_code == 200
