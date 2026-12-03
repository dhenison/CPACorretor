"""Menu 3 — Cadastrar Gabarito & Imprimir Cartões-Resposta."""
from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException

from ..database import get_db, now_iso, one, rows
from ..reports.answer_sheets import CardData, build_answer_sheets_pdf
from ..schemas import ExamIn
from ..security import clean_text, require_pin
from ..services.files import file_response, safe_filename
from ..services.grading import fmt, load_exam, regrade_exam, to_decimal

router = APIRouter(prefix="/api/exams", tags=["Avaliações"], dependencies=[Depends(require_pin)])

LIST_SQL = """
SELECT e.id, e.title, e.teacher_name, e.subject, e.exam_date, e.class_id, e.question_count, e.total_points, e.subjective_count, e.subjective_points,
       e.created_at, e.updated_at,
       c.name AS class_name, c.segment AS class_segment,
       (SELECT COUNT(*) FROM graded_exams g WHERE g.exam_id = e.id) AS graded_count,
       (SELECT COUNT(*) FROM students s WHERE s.class_id = e.class_id) AS student_count
FROM exams e JOIN classes c ON c.id = e.class_id
"""


def exam_full(conn: sqlite3.Connection, exam_id: int) -> dict:
    item = one(conn.execute(LIST_SQL + " WHERE e.id = ?", (exam_id,)))
    if not item:
        raise HTTPException(404, "Avaliação não encontrada.")
    item["questions"] = rows(conn.execute(
        "SELECT question_number, correct_option, points FROM exam_questions "
        "WHERE exam_id = ? ORDER BY question_number", (exam_id,)))
    return item


def _validated_questions(body: ExamIn) -> tuple[list[tuple[int, str, str]], Decimal]:
    by_number = {q.question_number: q for q in body.questions}
    expected = set(range(1, body.question_count + 1))
    if set(by_number) != expected or len(body.questions) != body.question_count:
        missing = sorted(expected - set(by_number))
        msg = f"Marque a alternativa correta de todas as questões (faltam: {', '.join(map(str, missing))})." \
            if missing else "Lista de questões inconsistente com a quantidade informada."
        raise HTTPException(422, msg)
    out, total = [], Decimal("0")
    for n in sorted(by_number):
        pts = to_decimal(by_number[n].points, f"Nota da questão {n}")
        total += pts
        out.append((n, by_number[n].correct_option, fmt(pts)))
    if total <= 0:
        raise HTTPException(422, "A soma das notas das questões deve ser maior que zero.")
    return out, total


def _exam_fields(body: ExamIn) -> tuple[str, str, str, str]:
    """Valida e limpa nome, professor, componente curricular e data da avaliação."""
    title = clean_text(body.title, 100)
    if len(title) < 2:
        raise HTTPException(422, "Informe o nome da avaliação.")
    teacher = clean_text(body.teacher_name, 80)
    if len(teacher) < 2:
        raise HTTPException(422, "Informe o nome do professor.")
    subject = clean_text(body.subject, 60)
    if len(subject) < 2:
        raise HTTPException(422, "Informe o componente curricular.")
    try:
        exam_date = date.fromisoformat(body.exam_date).isoformat()
    except ValueError:
        raise HTTPException(422, "Data da avaliação inválida.") from None
    return title, teacher, subject, exam_date


def _subjective(body: ExamIn) -> tuple[int, str]:
    count = body.subjective_count
    pts = to_decimal(body.subjective_points or "0", "Valor da questão subjetiva") if count else Decimal("0")
    if count and pts <= 0:
        raise HTTPException(422, "Informe o valor de cada questão subjetiva.")
    return count, fmt(pts)


def _require_class(conn: sqlite3.Connection, class_id: int) -> None:
    if not one(conn.execute("SELECT id FROM classes WHERE id = ?", (class_id,))):
        raise HTTPException(404, "Turma não encontrada.")


@router.get("")
def list_exams(class_id: int | None = None, conn: sqlite3.Connection = Depends(get_db)):
    sql = LIST_SQL
    args: list = []
    if class_id:
        sql += " WHERE e.class_id = ?"
        args.append(class_id)
    return rows(conn.execute(sql + " ORDER BY e.created_at DESC, e.id DESC", args))


@router.get("/{exam_id}")
def get_exam(exam_id: int, conn: sqlite3.Connection = Depends(get_db)):
    return exam_full(conn, exam_id)


@router.post("", status_code=201)
def create_exam(body: ExamIn, conn: sqlite3.Connection = Depends(get_db)):
    _require_class(conn, body.class_id)
    title, teacher, subject, exam_date = _exam_fields(body)
    questions, total = _validated_questions(body)
    subj_count, subj_points = _subjective(body)
    stamp = now_iso()
    cur = conn.execute(
        "INSERT INTO exams (title, teacher_name, subject, exam_date, class_id, question_count, total_points, "
        "subjective_count, subjective_points, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (title, teacher, subject, exam_date, body.class_id, body.question_count, fmt(total),
         subj_count, subj_points, stamp, stamp))
    conn.executemany(
        "INSERT INTO exam_questions (exam_id, question_number, correct_option, points) VALUES (?, ?, ?, ?)",
        [(cur.lastrowid, n, opt, pts) for n, opt, pts in questions])
    return exam_full(conn, cur.lastrowid)


@router.put("/{exam_id}")
def update_exam(exam_id: int, body: ExamIn, conn: sqlite3.Connection = Depends(get_db)):
    current = exam_full(conn, exam_id)
    _require_class(conn, body.class_id)
    if current["graded_count"] and (body.question_count != current["question_count"]
                                    or body.class_id != current["class_id"]):
        raise HTTPException(409, "Esta avaliação já tem notas salvas: não é possível mudar a turma "
                                 "nem a quantidade de questões (os cartões já foram impressos).")
    title, teacher, subject, exam_date = _exam_fields(body)
    questions, total = _validated_questions(body)
    subj_count, subj_points = _subjective(body)
    max_subj = Decimal(subj_points) * subj_count
    over = one(conn.execute("SELECT COUNT(*) AS n FROM subjective_scores WHERE exam_id = ? "
                            "AND CAST(score AS REAL) > ?", (exam_id, float(max_subj))))
    if over and over["n"]:
        raise HTTPException(409, f"Há {over['n']} aluno(s) com nota subjetiva acima do novo valor máximo "
                                 f"({fmt(max_subj).replace('.', ',')}). Ajuste essas notas antes.")
    conn.execute("UPDATE exams SET title = ?, teacher_name = ?, subject = ?, exam_date = ?, class_id = ?, "
                 "question_count = ?, total_points = ?, subjective_count = ?, subjective_points = ?, "
                 "updated_at = ? WHERE id = ?",
                 (title, teacher, subject, exam_date, body.class_id, body.question_count, fmt(total),
                  subj_count, subj_points, now_iso(), exam_id))
    conn.execute("DELETE FROM exam_questions WHERE exam_id = ?", (exam_id,))
    conn.executemany(
        "INSERT INTO exam_questions (exam_id, question_number, correct_option, points) VALUES (?, ?, ?, ?)",
        [(exam_id, n, opt, pts) for n, opt, pts in questions])
    regraded = regrade_exam(conn, exam_id)
    result = exam_full(conn, exam_id)
    result["regraded"] = regraded
    return result


@router.delete("/{exam_id}")
def delete_exam(exam_id: int, conn: sqlite3.Connection = Depends(get_db)):
    exam_full(conn, exam_id)
    conn.execute("DELETE FROM exams WHERE id = ?", (exam_id,))
    return {"deleted": exam_id}


@router.get("/{exam_id}/answer-sheets.pdf")
def answer_sheets(exam_id: int, student_id: int | None = None, conn: sqlite3.Connection = Depends(get_db)):
    exam, _ = load_exam(conn, exam_id)
    sql = "SELECT id, full_name, student_code FROM students WHERE class_id = ?"
    args: list = [exam["class_id"]]
    if student_id:
        sql += " AND id = ?"
        args.append(student_id)
    students = rows(conn.execute(sql + " ORDER BY full_name COLLATE NOCASE", args))
    if not students:
        raise HTTPException(409, "A turma desta avaliação não tem alunos cadastrados.")
    cards = [CardData(exam_id=exam["id"], exam_title=exam["title"], class_name=exam["class_name"],
                      question_count=exam["question_count"], student_id=s["id"],
                      teacher_name=exam.get("teacher_name") or "", subject=exam.get("subject") or "",
                      exam_date=exam.get("exam_date") or "", total_points=exam["total_points"],
                      student_name=s["full_name"], student_code=s["student_code"]) for s in students]
    pdf = build_answer_sheets_pdf(cards, f"Cartões-Resposta — {exam['title']}")
    name = safe_filename(f"Cartoes_{exam['title']}_{exam['class_name']}") + ".pdf"
    return file_response(pdf, "application/pdf", name)
