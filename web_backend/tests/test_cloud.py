"""Modo nuvem (Supabase) com um Postgres de teste: login de professores e segurança (RLS).

Rode com:  CPA_DATABASE_URL=postgresql://postgres@localhost:5432/cpa_test python -m pytest tests -q
O Supabase Auth é simulado (contas em memória); o banco usa as migrações reais de supabase/migrations.
"""
from __future__ import annotations

import os
import uuid
from pathlib import Path

import psycopg
import pytest

os.environ.setdefault("SUPABASE_URL", "http://supabase.test")
os.environ.setdefault("SUPABASE_ANON_KEY", "anon-test")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "service-test")
os.environ["CPA_SIGNUP_CODE"] = "CODIGO-DE-TESTE"

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import auth  # noqa: E402
from app.config import DATABASE_URL  # noqa: E402
from app.main import create_app  # noqa: E402
from app.reports.answer_sheets import CardData  # noqa: E402
from tests.synthetic import fill_bubbles, photograph, render_card  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = sorted((ROOT / "supabase" / "migrations").glob("*.sql"))
BASE = Path(__file__).with_name("supabase_fake_base.sql")
ADMIN_EMAIL = "admin.teste@cpa.invalid"

# ---------------- Supabase Auth simulado ----------------
USERS: dict[str, dict] = {}     # email -> {id, password}
TOKENS: dict[str, dict] = {}    # token -> user


def _fake_create_user(email, password, full_name):
    if email in USERS:
        raise HTTPException(409, "Este e-mail já tem conta.")
    uid = str(uuid.uuid4())
    USERS[email] = {"id": uid, "password": password}
    with psycopg.connect(DATABASE_URL, autocommit=True) as c:
        c.execute("insert into auth.users (id, email) values (%s, %s)", (uid, email))


def _fake_login(email, password):
    u = USERS.get(email)
    if not u or u["password"] != password:
        raise auth.AuthError("E-mail ou senha incorretos.")
    token = f"tok-{uuid.uuid4()}"
    TOKENS[token] = {"id": u["id"], "email": email}
    return {"access_token": token, "refresh_token": f"ref-{token}", "expires_in": 3600,
            "user": {"id": u["id"], "email": email}}


def _fake_fetch_user(token):
    if token not in TOKENS:
        raise auth.AuthError("Sessão expirada.")
    return TOKENS[token]


@pytest.fixture(scope="module")
def client():
    with psycopg.connect(DATABASE_URL, autocommit=True) as c:
        c.execute("drop schema if exists cpa cascade")
        c.execute("drop schema if exists auth cascade")
        c.execute(BASE.read_text(encoding="utf-8"))
        for m in MIGRATIONS:
            c.execute(m.read_text(encoding="utf-8"))
        c.execute("insert into cpa.admin_emails values (%s) on conflict do nothing", (ADMIN_EMAIL,))
    mp = pytest.MonkeyPatch()
    mp.setattr(auth, "create_user", _fake_create_user)
    mp.setattr(auth, "password_login", _fake_login)
    mp.setattr(auth, "fetch_user", _fake_fetch_user)
    yield TestClient(create_app())
    mp.undo()


def _register(client, name, email, code="CODIGO-DE-TESTE"):
    return client.post("/api/auth/register", json={"full_name": name, "email": email,
                                                   "password": "senha-forte-123", "school_code": code})


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def test_health_and_login_rules(client):
    assert client.get("/api/health").json()["mode"] == "cloud"
    assert client.get("/api/classes").status_code == 401
    assert client.post("/api/auth/login", json={"pin": "123456"}).status_code == 404
    assert _register(client, "Sem Código", "x@cpa.invalid", code="ERRADO").status_code == 403


def test_full_cloud_flow(client):
    r = _register(client, "Admin Teste", ADMIN_EMAIL)
    assert r.status_code == 201, r.text
    admin = _h(r.json()["access_token"])
    assert r.json()["teacher"]["role"] == "admin"
    assert _register(client, "Admin Teste", ADMIN_EMAIL).status_code == 409

    r = _register(client, "Prof. Maria", "maria@cpa.invalid")
    maria = _h(r.json()["access_token"])
    assert r.json()["teacher"]["role"] == "professor"
    joao = _h(_register(client, "Prof. João", "joao@cpa.invalid").json()["access_token"])

    signin = client.post("/api/auth/signin", json={"email": "MARIA@cpa.invalid", "password": "senha-forte-123"})
    assert signin.json()["teacher"]["full_name"] == "Prof. Maria" and not signin.json()["needs_profile"]
    assert client.post("/api/auth/signin", json={"email": "maria@cpa.invalid", "password": "x"}).status_code == 401
    assert client.get("/api/auth/me", headers=maria).json()["role"] == "professor"

    # Turmas e alunos: só o admin cadastra
    assert client.post("/api/classes/seed-default", headers=admin).json()["created"] == 10
    assert client.post("/api/classes/seed-default", headers=admin).json()["created"] == 0
    assert client.post("/api/classes", headers=maria,
                       json={"segment": "Ensino Médio", "name": "Invasora"}).status_code == 403
    classes = client.get("/api/classes", headers=maria).json()
    assert len(classes) == 10 and classes[0]["segment"] == "Ensino Fundamental II"
    nono = next(c for c in classes if c["name"] == "9º Ano")
    body = client.post("/api/students/bulk", headers=admin, json={
        "class_id": nono["id"], "names": "Ana Clara Souza\n77; Bruno Lima\n77; Repetido Código\nCarla Dias"}).json()
    assert [s["full_name"] for s in body["created"]] == ["Ana Clara Souza", "Bruno Lima", "Carla Dias"]
    assert body["skipped"] == ["Repetido Código"]          # erro de matrícula não derruba o resto
    assert client.post("/api/students", headers=maria,
                       json={"class_id": nono["id"], "full_name": "Intruso"}).status_code == 403
    students = client.get(f"/api/students?class_id={nono['id']}&q=ana", headers=maria).json()
    assert [s["full_name"] for s in students] == ["Ana Clara Souza"]
    bruno = next(s for s in body["created"] if s["full_name"] == "Bruno Lima")

    # Avaliação da professora Maria (com subjetivas)
    key = "CADBE" * 2
    q = [{"question_number": i + 1, "correct_option": key[i], "points": "1"} for i in range(10)]
    exam = client.post("/api/exams", headers=maria, json={
        "class_id": nono["id"], "title": "Prova de Ciências", "teacher_name": "Prof. Maria",
        "subject": "Ciências", "exam_date": "2026-12-10", "question_count": 10, "questions": q,
        "subjective_count": 1, "subjective_points": "2"}).json()
    assert exam["total_points"] == "10.00" and exam["subjective_count"] == 1
    pdf = client.get(f"/api/exams/{exam['id']}/answer-sheets.pdf", headers=maria)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"

    # Correção pela foto (QR com ids numéricos) e Salvar Nota
    card = CardData(exam_id=exam["id"], exam_title=exam["title"], class_name="9º Ano", question_count=10,
                    student_id=bruno["id"], student_name="Bruno Lima", student_code="77")
    marks = {i + 1: ["ABCDE".index(key[i])] for i in range(10)}
    marks[3] = [0]          # questão 3: correta D, marcou A
    photo = photograph(fill_bubbles(render_card(card), card, marks), seed=3)
    import cv2
    ok, jpg = cv2.imencode(".jpg", photo)
    read = client.post("/api/omr/read", headers=maria, files={"image": ("c.jpg", jpg.tobytes(), "image/jpeg")})
    assert read.status_code == 200, read.text
    assert read.json()["student"]["id"] == bruno["id"] and read.json()["score"] == "9.00"
    saved = client.post("/api/omr/grades", headers=maria, json={
        "exam_id": exam["id"], "student_id": bruno["id"], "answers": read.json()["answers"]})
    assert saved.status_code == 200 and saved.json()["final_score"] == "9.00"
    url = f"/api/graded/exams/{exam['id']}/subjective/{bruno['id']}"
    assert client.put(url, headers=maria, json={"score": "1,5"}).json()["subjective_score"] == "1.50"
    detail = client.get(f"/api/graded/exams/{exam['id']}", headers=maria).json()
    me = next(s for s in detail["students"] if s["student_id"] == bruno["id"])
    assert me["final_score"] == "10.50" and detail["exam"]["exam_total"] == "12.00"
    for kind in ("xlsx", "pdf"):
        assert client.get(f"/api/graded/exams/{exam['id']}/report.{kind}", headers=maria).status_code == 200
    assert client.get("/api/stats", headers=maria).json()["graded"] == 1
    # Provas do editor: cada professor só vê as suas
    prova = client.post("/api/provas", headers=maria, json={"subject": "Física", "class_label": "9º Ano",
                                                            "content_html": "<p>Questão</p>"})
    assert prova.status_code == 201
    assert len(client.get("/api/provas", headers=maria).json()) == 1
    assert client.get("/api/provas", headers=joao).json() == []
    assert client.get(f"/api/provas/{prova.json()['id']}", headers=joao).status_code == 404
    assert client.delete(f"/api/provas/{prova.json()['id']}", headers=joao).status_code == 404
    pkg = client.get("/api/sync/package", headers=maria).json()
    assert [e["id"] for e in pkg["exams"]] == [exam["id"]] and len(pkg["exams"][0]["questions"]) == 10

    # Outro professor não vê nem altera a prova da Maria
    assert client.get("/api/exams", headers=joao).json() == []
    assert client.get(f"/api/exams/{exam['id']}", headers=joao).status_code == 404
    assert client.post("/api/omr/grades", headers=joao, json={
        "exam_id": exam["id"], "student_id": bruno["id"], "answers": {}}).status_code == 404
    assert client.get("/api/graded/exams", headers=joao).json() == []
    assert client.get("/api/stats", headers=joao).json()["exams"] == 0

    # Admin acompanha tudo
    assert [e["id"] for e in client.get("/api/exams", headers=admin).json()] == [exam["id"]]

    # Gabarito alterado -> recalcula nota
    q[2] = {"question_number": 3, "correct_option": "A", "points": "1"}
    upd = client.put(f"/api/exams/{exam['id']}", headers=maria, json={
        "class_id": nono["id"], "title": "Prova de Ciências", "teacher_name": "Prof. Maria",
        "subject": "Ciências", "exam_date": "2026-12-10", "question_count": 10, "questions": q,
        "subjective_count": 1, "subjective_points": "2"})
    assert upd.status_code == 200 and upd.json()["regraded"] == 1
    detail = client.get(f"/api/graded/exams/{exam['id']}", headers=maria).json()
    assert next(s for s in detail["students"] if s["student_id"] == bruno["id"])["objective_score"] == "10.00"

    # Exclusão de turma com alunos é bloqueada; aluno sem notas pode ser excluído pelo admin
    assert client.delete(f"/api/classes/{nono['id']}", headers=admin).status_code == 409
    carla = next(s for s in body["created"] if s["full_name"] == "Carla Dias")
    assert client.delete(f"/api/students/{carla['id']}", headers=maria).status_code == 403
    assert client.delete(f"/api/students/{carla['id']}", headers=admin).status_code == 200


def _jpeg(w=300, h=400, color=(40, 120, 200)):
    import cv2
    import numpy as np
    img = np.full((h, w, 3), color, np.uint8)
    return cv2.imencode(".jpg", img)[1].tobytes()


def _signin(client, email):
    r = client.post("/api/auth/signin", json={"email": email, "password": "senha-forte-123"})
    return _h(r.json()["access_token"])


def test_cadastro_facial_admin_only(client):
    admin = _signin(client, ADMIN_EMAIL)
    maria = _signin(client, "maria@cpa.invalid")
    turma = next(c for c in client.get("/api/faces/classes", headers=admin).json() if c["name"] == "9º Ano")
    # Professor comum não vê nada do Cadastro Facial
    assert client.get("/api/faces/classes", headers=maria).status_code == 403
    assert client.get(f"/api/faces/students?class_id={turma['id']}", headers=maria).status_code == 403

    alunos = client.get(f"/api/faces/students?class_id={turma['id']}", headers=admin).json()
    ana = next(s for s in alunos if s["full_name"] == "Ana Clara Souza")
    assert ana["has_photo"] is False and ana["thumb"] is None
    files = {"photo": ("f.jpg", _jpeg(), "image/jpeg"), "thumb": ("t.jpg", _jpeg(80, 80), "image/jpeg")}
    r = client.post(f"/api/faces/students/{ana['id']}/photo", headers=admin,
                    data={"birth_date": "2012-04-10", "width": "300", "height": "400"}, files=files)
    assert r.status_code == 201, r.text
    assert r.json()["file_name"] == "anasouza10042012.jpg" and r.json()["thumb"].startswith("data:image/jpeg;base64,")
    assert client.post(f"/api/faces/students/{ana['id']}/photo", headers=maria,
                       data={"birth_date": "2012-04-10"}, files=files).status_code == 403
    # Nova foto não apaga a anterior
    r = client.post(f"/api/faces/students/{ana['id']}/photo", headers=admin,
                    data={"birth_date": "2012-04-10"}, files={"photo": ("f.jpg", _jpeg(color=(0, 0, 0)), "image/jpeg")})
    assert r.status_code == 201
    regs = client.get(f"/api/faces/registros?class_id={turma['id']}", headers=admin).json()
    assert [p["is_current"] for p in regs] == [True, False]
    assert client.get(f"/api/faces/registros/resumo", headers=admin).json()["total"] == 2
    man = client.get("/api/faces/manifest", headers=admin).json()
    assert len(man) == 1 and man[0]["file_name"] == "anasouza10042012.jpg"
    assert man[0]["code"] == "anasouza10042012"
    xlsx = client.get(f"/api/faces/planilha?class_id={turma['id']}", headers=admin)
    assert xlsx.status_code == 200 and xlsx.content[:2] == b"PK"
    assert client.get(f"/api/faces/planilha?class_id={turma['id']}", headers=maria).status_code == 403
    img = client.get(f"/api/faces/photos/{man[0]['id']}", headers=admin)
    assert img.status_code == 200 and img.content[:3] == b"\xff\xd8\xff"
    assert client.get(f"/api/faces/photos/{man[0]['id']}", headers=maria).status_code in (403, 404)
    # Mesmo nome e data em outro aluno -> _2; arquivo que não é JPEG é recusado
    other = next(s for s in alunos if s["full_name"] == "Bruno Lima")
    client.put(f"/api/students/{other['id']}", headers=admin,
               json={"class_id": turma["id"], "full_name": "Ana Beatriz Souza"})
    r = client.post(f"/api/faces/students/{other['id']}/photo", headers=admin,
                    data={"birth_date": "10/04/2012"}, files={"photo": ("f.jpg", _jpeg(), "image/jpeg")})
    assert r.json()["file_name"] == "anasouza10042012_2.jpg"
    assert client.post(f"/api/faces/students/{other['id']}/photo", headers=admin, data={"birth_date": "2012-04-10"},
                       files={"photo": ("f.png", b"\x89PNG....", "image/png")}).status_code == 422
    assert client.post(f"/api/faces/students/{other['id']}/photo", headers=admin, data={"birth_date": "31/02/2012"},
                       files={"photo": ("f.jpg", _jpeg(), "image/jpeg")}).status_code == 422


def test_admin_corrige_avaliacao_de_outro_professor(client):
    """O admin corrige a prova da Maria; a Maria vê e pode refazer a correção; o João continua sem acesso."""
    admin = _signin(client, ADMIN_EMAIL)
    maria = _signin(client, "maria@cpa.invalid")
    joao = _signin(client, "joao@cpa.invalid")
    exam = next(e for e in client.get("/api/exams", headers=maria).json() if e["title"] == "Prova de Ciências")
    aluno = next(s for s in client.get(f"/api/students?class_id={exam['class_id']}", headers=maria).json()
                 if s["full_name"] == "Ana Clara Souza")
    answers = {str(i): "A" for i in range(1, 11)}
    r = client.post("/api/omr/grades", headers=admin, json={"exam_id": exam["id"], "student_id": aluno["id"],
                                                            "answers": answers})
    assert r.status_code == 200, r.text
    r = client.put(f"/api/graded/exams/{exam['id']}/subjective/{aluno['id']}", headers=admin, json={"score": "1"})
    assert r.status_code == 200, r.text
    detail = client.get(f"/api/graded/exams/{exam['id']}", headers=maria).json()
    assert next(s for s in detail["students"] if s["student_id"] == aluno["id"])["final_score"] is not None
    r = client.post("/api/omr/grades", headers=maria, json={"exam_id": exam["id"], "student_id": aluno["id"],
                                                            "answers": answers})
    assert r.status_code == 200, r.text
    assert client.post("/api/omr/grades", headers=joao, json={"exam_id": exam["id"], "student_id": aluno["id"],
                                                              "answers": answers}).status_code in (403, 404)
