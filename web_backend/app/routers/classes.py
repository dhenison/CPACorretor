"""Menu 1 — Turmas."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from ..database import IntegrityError, ensure_admin, get_db, now_iso, one, rows
from ..schemas import ClassIn
from ..security import clean_text, require_pin

router = APIRouter(prefix="/api/classes", tags=["Turmas"], dependencies=[Depends(require_pin)])

DEFAULT_CLASSES = {
    "Ensino Fundamental II": ["6º Ano A", "6º Ano B", "7º Ano A", "7º Ano B", "8º Ano A", "8º Ano B", "9º Ano"],
    "Ensino Médio": ["1º Ano", "2º Ano", "3º Ano"],
}
SEGMENT_ORDER = "CASE c.segment WHEN 'Ensino Fundamental II' THEN 0 ELSE 1 END"

LIST_SQL = f"""
SELECT c.id, c.segment, c.name, c.created_at,
       (SELECT COUNT(*) FROM students s WHERE s.class_id = c.id) AS student_count,
       (SELECT COUNT(*) FROM exams e WHERE e.class_id = c.id) AS exam_count
FROM classes c
"""


def _get(conn: sqlite3.Connection, class_id: int) -> dict:
    item = one(conn.execute(LIST_SQL + " WHERE c.id = ?", (class_id,)))
    if not item:
        raise HTTPException(404, "Turma não encontrada.")
    return item


@router.get("")
def list_classes(conn: sqlite3.Connection = Depends(get_db)):
    return rows(conn.execute(LIST_SQL + f" ORDER BY {SEGMENT_ORDER}, c.name"))


@router.post("/seed-default")
def seed_default(conn: sqlite3.Connection = Depends(get_db)):
    ensure_admin(conn)
    created = 0
    for segment, names in DEFAULT_CLASSES.items():
        for name in names:
            cur = conn.execute(
                "INSERT OR IGNORE INTO classes (segment, name, created_at) VALUES (?, ?, ?)",
                (segment, name, now_iso()))
            created += cur.rowcount
    return {"created": created, "classes": rows(conn.execute(LIST_SQL + f" ORDER BY {SEGMENT_ORDER}, c.name"))}


@router.post("", status_code=201)
def create_class(body: ClassIn, conn: sqlite3.Connection = Depends(get_db)):
    ensure_admin(conn)
    name = clean_text(body.name, 60)
    if not name:
        raise HTTPException(422, "Informe o nome da turma.")
    try:
        cur = conn.execute("INSERT INTO classes (segment, name, created_at) VALUES (?, ?, ?)",
                           (body.segment, name, now_iso()))
    except IntegrityError:
        raise HTTPException(409, "Já existe uma turma com esse nome neste segmento.") from None
    return _get(conn, cur.lastrowid)


@router.put("/{class_id}")
def update_class(class_id: int, body: ClassIn, conn: sqlite3.Connection = Depends(get_db)):
    ensure_admin(conn)
    _get(conn, class_id)
    name = clean_text(body.name, 60)
    if not name:
        raise HTTPException(422, "Informe o nome da turma.")
    try:
        conn.execute("UPDATE classes SET segment = ?, name = ? WHERE id = ?", (body.segment, name, class_id))
    except IntegrityError:
        raise HTTPException(409, "Já existe uma turma com esse nome neste segmento.") from None
    return _get(conn, class_id)


@router.delete("/{class_id}")
def delete_class(class_id: int, conn: sqlite3.Connection = Depends(get_db)):
    ensure_admin(conn)
    item = _get(conn, class_id)
    if item["student_count"] or item["exam_count"]:
        raise HTTPException(409, "A turma possui alunos ou avaliações. Transfira ou exclua-os antes.")
    conn.execute("DELETE FROM classes WHERE id = ?", (class_id,))
    return {"deleted": class_id}
