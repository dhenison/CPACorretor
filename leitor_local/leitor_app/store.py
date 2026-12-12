"""Banco local do Leitor (SQLite): cópia dos cadastros do sistema web e as folhas lidas."""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

from .paths import DB_PATH, ensure_dirs

SCHEMA = """
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

-- Cópia do sistema web (substituída a cada sincronização)
CREATE TABLE IF NOT EXISTS classes (
    id INTEGER PRIMARY KEY, segment TEXT, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY, class_id INTEGER NOT NULL, full_name TEXT NOT NULL, student_code TEXT);
CREATE TABLE IF NOT EXISTS exams (
    id INTEGER PRIMARY KEY, title TEXT NOT NULL, class_id INTEGER NOT NULL, class_name TEXT,
    question_count INTEGER NOT NULL, total_points TEXT NOT NULL, teacher_name TEXT, subject TEXT,
    exam_date TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS exam_questions (
    exam_id INTEGER NOT NULL, question_number INTEGER NOT NULL, correct_option TEXT NOT NULL,
    points TEXT NOT NULL, PRIMARY KEY (exam_id, question_number));
CREATE TABLE IF NOT EXISTS web_graded (
    exam_id INTEGER NOT NULL, student_id INTEGER NOT NULL, final_score TEXT, graded_at TEXT,
    PRIMARY KEY (exam_id, student_id));

-- Correções feitas neste computador
CREATE TABLE IF NOT EXISTS lotes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    default_exam_id INTEGER,
    status TEXT NOT NULL DEFAULT 'processando',   -- processando | pronto | erro
    progress_done INTEGER NOT NULL DEFAULT 0,
    progress_total INTEGER NOT NULL DEFAULT 0,
    message TEXT,
    created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sheets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lote_id INTEGER NOT NULL REFERENCES lotes(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    source_name TEXT NOT NULL,
    page_no INTEGER NOT NULL,
    image_path TEXT NOT NULL,
    read_ok INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    exam_id INTEGER,
    student_id INTEGER,
    qr_json TEXT,
    detected_json TEXT,          -- leitura automática
    answers_json TEXT,           -- respostas finais (após a conferência)
    edited_json TEXT,            -- questões alteradas manualmente
    doubtful_json TEXT,
    darkness_json TEXT,
    bubbles_json TEXT,
    bubble_radius REAL,
    warnings_json TEXT,
    confirmed INTEGER NOT NULL DEFAULT 0,
    sent_at TEXT,
    sent_score TEXT,
    send_error TEXT,
    updated_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS sheets_lote ON sheets(lote_id, seq);
"""

_lock = threading.RLock()


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    ensure_dirs()
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    with db() as conn:
        conn.executescript(SCHEMA)


@contextmanager
def db():
    with _lock:
        conn = connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def rows(cur) -> list[dict]:
    return [dict(r) for r in cur.fetchall()]


def one(cur) -> dict | None:
    r = cur.fetchone()
    return dict(r) if r else None


def get_meta(key: str, default=None):
    with db() as conn:
        r = one(conn.execute("SELECT value FROM meta WHERE key = ?", (key,)))
    return json.loads(r["value"]) if r else default


def set_meta(key: str, value) -> None:
    with db() as conn:
        conn.execute("INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET "
                     "value = excluded.value", (key, json.dumps(value, ensure_ascii=False)))


def replace_catalog(package: dict) -> dict:
    """Substitui a cópia local pelos dados do sistema web (/api/sync/package)."""
    classes = package.get("classes") or []
    students = package.get("students") or []
    exams = package.get("exams") or []
    graded = package.get("graded") or []
    with db() as conn:
        for t in ("classes", "students", "exams", "exam_questions", "web_graded"):
            conn.execute(f"DELETE FROM {t}")
        conn.executemany("INSERT INTO classes (id, segment, name) VALUES (?, ?, ?)",
                         [(c["id"], c.get("segment"), c["name"]) for c in classes])
        conn.executemany("INSERT INTO students (id, class_id, full_name, student_code) VALUES (?, ?, ?, ?)",
                         [(s["id"], s["class_id"], s["full_name"], s.get("student_code")) for s in students])
        conn.executemany(
            "INSERT INTO exams (id, title, class_id, class_name, question_count, total_points, teacher_name, "
            "subject, exam_date, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(e["id"], e["title"], e["class_id"], e.get("class_name"), e["question_count"],
              str(e["total_points"]), e.get("teacher_name"), e.get("subject"), e.get("exam_date"),
              e.get("updated_at")) for e in exams])
        conn.executemany(
            "INSERT INTO exam_questions (exam_id, question_number, correct_option, points) VALUES (?, ?, ?, ?)",
            [(e["id"], q["question_number"], q["correct_option"], str(q["points"]))
             for e in exams for q in (e.get("questions") or [])])
        conn.executemany(
            "INSERT OR REPLACE INTO web_graded (exam_id, student_id, final_score, graded_at) VALUES (?, ?, ?, ?)",
            [(g["exam_id"], g["student_id"], str(g.get("final_score")), g.get("graded_at")) for g in graded])
    stamp = now_iso()
    set_meta("last_sync", stamp)
    return {"classes": len(classes), "students": len(students), "exams": len(exams),
            "graded": len(graded), "synced_at": stamp}


def exam_with_questions(conn, exam_id: int | None) -> tuple[dict | None, list[dict]]:
    if not exam_id:
        return None, []
    exam = one(conn.execute("SELECT * FROM exams WHERE id = ?", (exam_id,)))
    if not exam:
        return None, []
    qs = rows(conn.execute("SELECT question_number, correct_option, points FROM exam_questions "
                           "WHERE exam_id = ? ORDER BY question_number", (exam_id,)))
    return exam, qs
