"""Menu 2 — Alunos."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from ..database import SEGMENT_ORDER, IntegrityError, ensure_admin, get_db, now_iso, one, rows
from ..schemas import StudentBulkIn, StudentIn
from ..security import clean_text, require_pin

router = APIRouter(prefix="/api/students", tags=["Alunos"], dependencies=[Depends(require_pin)])

SELECT = """
SELECT s.id, s.student_code, s.full_name, s.class_id, s.created_at,
       c.name AS class_name, c.segment AS class_segment
FROM students s JOIN classes c ON c.id = s.class_id
"""


def _require_class(conn: sqlite3.Connection, class_id: int) -> None:
    if not one(conn.execute("SELECT id FROM classes WHERE id = ?", (class_id,))):
        raise HTTPException(404, "Turma não encontrada.")


def _get(conn: sqlite3.Connection, student_id: int) -> dict:
    item = one(conn.execute(SELECT + " WHERE s.id = ?", (student_id,)))
    if not item:
        raise HTTPException(404, "Aluno não encontrado.")
    return item


def _insert(conn: sqlite3.Connection, full_name: str, class_id: int, code: str | None) -> int:
    temp_code = code or f"tmp-{now_iso()}-{full_name}"
    try:
        cur = conn.execute(
            "INSERT INTO students (student_code, full_name, class_id, created_at) VALUES (?, ?, ?, ?)",
            (temp_code, full_name, class_id, now_iso()))
    except IntegrityError:
        raise HTTPException(409, f"Já existe um aluno com a matrícula {code}.") from None
    if not code:
        conn.execute("UPDATE students SET student_code = ? WHERE id = ?",
                     (f"CPA-{cur.lastrowid:04d}", cur.lastrowid))
    return cur.lastrowid


@router.get("")
def list_students(class_id: int | None = None, q: str | None = None,
                  conn: sqlite3.Connection = Depends(get_db)):
    sql = SELECT + " WHERE 1 = 1"
    args: list = []
    if class_id:
        sql += " AND s.class_id = ?"
        args.append(class_id)
    if q:
        sql += " AND (s.full_name LIKE ? OR s.student_code LIKE ?)"
        like = f"%{clean_text(q, 60)}%"
        args += [like, like]
    sql += f" ORDER BY {SEGMENT_ORDER}, c.name, s.full_name COLLATE NOCASE"
    return rows(conn.execute(sql, args))


@router.post("", status_code=201)
def create_student(body: StudentIn, conn: sqlite3.Connection = Depends(get_db)):
    ensure_admin(conn)
    _require_class(conn, body.class_id)
    name = clean_text(body.full_name, 120)
    if len(name) < 2:
        raise HTTPException(422, "Informe o nome completo do aluno.")
    code = clean_text(body.student_code, 30) or None
    return _get(conn, _insert(conn, name, body.class_id, code))


@router.post("/bulk", status_code=201)
def bulk_create(body: StudentBulkIn, conn: sqlite3.Connection = Depends(get_db)):
    """Um aluno por linha. Aceita também 'matrícula; nome' por linha."""
    ensure_admin(conn)
    _require_class(conn, body.class_id)
    created, skipped = [], []
    existing = {r["full_name"].casefold() for r in rows(conn.execute(
        "SELECT full_name FROM students WHERE class_id = ?", (body.class_id,)))}
    for raw in body.names.splitlines():
        line = raw.strip()
        if not line:
            continue
        code = None
        if ";" in line or "\t" in line:
            first, _, rest = line.replace("\t", ";").partition(";")
            if rest.strip():
                code, line = clean_text(first, 30) or None, rest
        name = clean_text(line, 120)
        if len(name) < 2 or name.casefold() in existing:
            skipped.append(name or raw.strip())
            continue
        try:
            sid = _insert(conn, name, body.class_id, code)
        except HTTPException:
            skipped.append(name)
            continue
        existing.add(name.casefold())
        created.append(_get(conn, sid))
    return {"created": created, "skipped": skipped}


@router.put("/{student_id}")
def update_student(student_id: int, body: StudentIn, conn: sqlite3.Connection = Depends(get_db)):
    ensure_admin(conn)
    current = _get(conn, student_id)
    _require_class(conn, body.class_id)
    name = clean_text(body.full_name, 120)
    if len(name) < 2:
        raise HTTPException(422, "Informe o nome completo do aluno.")
    code = clean_text(body.student_code, 30) or current["student_code"]
    if body.class_id != current["class_id"]:
        # Transferência: notas da turma antiga deixam de valer para a nova turma.
        conn.execute("DELETE FROM graded_exams WHERE student_id = ? AND exam_id IN "
                     "(SELECT id FROM exams WHERE class_id = ?)", (student_id, current["class_id"]))
    try:
        conn.execute("UPDATE students SET full_name = ?, class_id = ?, student_code = ? WHERE id = ?",
                     (name, body.class_id, code, student_id))
    except IntegrityError:
        raise HTTPException(409, f"Já existe um aluno com a matrícula {code}.") from None
    return _get(conn, student_id)


@router.delete("/{student_id}")
def delete_student(student_id: int, conn: sqlite3.Connection = Depends(get_db)):
    ensure_admin(conn)
    _get(conn, student_id)
    conn.execute("DELETE FROM students WHERE id = ?", (student_id,))
    return {"deleted": student_id}
