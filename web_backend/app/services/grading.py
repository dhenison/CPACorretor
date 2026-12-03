"""Cálculo exato da nota (Decimal) e persistência das provas corrigidas."""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from fastapi import HTTPException

from ..database import now_iso, one, rows

VALID = set("ABCDE")
TWO_PLACES = Decimal("0.01")


def to_decimal(value, field: str = "valor") -> Decimal:
    try:
        d = Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, AttributeError):
        raise HTTPException(422, f"{field} inválido: {value!r}") from None
    if not d.is_finite() or d < 0:
        raise HTTPException(422, f"{field} deve ser um número positivo.")
    return d.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def fmt(d: Decimal) -> str:
    return str(d.quantize(TWO_PLACES, rounding=ROUND_HALF_UP))


def normalize_answer(value) -> str | None:
    """'A'..'E' -> letra; '*' -> marcação múltipla; vazio/None -> em branco."""
    if value is None:
        return None
    v = str(value).strip().upper()
    if v in VALID or v == "*":
        return v
    return None


@dataclass
class GradeResult:
    answers: dict[int, str | None]
    correct: int
    wrong: int
    blank: int
    score: Decimal
    total: Decimal
    details: list[dict]


def load_exam(conn: sqlite3.Connection, exam_id: int) -> tuple[dict, list[dict]]:
    exam = one(conn.execute(
        "SELECT e.*, c.name AS class_name, c.segment AS class_segment FROM exams e "
        "JOIN classes c ON c.id = e.class_id WHERE e.id = ?", (exam_id,)))
    if not exam:
        raise HTTPException(404, "Avaliação não encontrada.")
    questions = rows(conn.execute(
        "SELECT question_number, correct_option, points FROM exam_questions "
        "WHERE exam_id = ? ORDER BY question_number", (exam_id,)))
    return exam, questions


def grade(questions: list[dict], raw_answers: dict) -> GradeResult:
    answers: dict[int, str | None] = {}
    for k, v in (raw_answers or {}).items():
        try:
            answers[int(k)] = normalize_answer(v)
        except (TypeError, ValueError):
            continue
    correct = wrong = blank = 0
    score = Decimal("0")
    total = Decimal("0")
    details = []
    for q in questions:
        n = int(q["question_number"])
        pts = Decimal(q["points"])
        total += pts
        given = answers.get(n)
        ok = given is not None and given == q["correct_option"]
        if ok:
            correct += 1
            score += pts
        elif given is None:
            blank += 1
        else:
            wrong += 1
        details.append({"question": n, "detected": given, "correct": q["correct_option"],
                        "points": fmt(pts), "ok": ok})
    clean = {int(q["question_number"]): answers.get(int(q["question_number"])) for q in questions}
    return GradeResult(clean, correct, wrong, blank, score, total, details)


def save_grade(conn: sqlite3.Connection, exam_id: int, student_id: int, raw_answers: dict,
               source: str = "web", graded_at: str | None = None) -> dict:
    exam, questions = load_exam(conn, exam_id)
    student = one(conn.execute("SELECT * FROM students WHERE id = ?", (student_id,)))
    if not student:
        raise HTTPException(404, "Aluno não encontrado.")
    if student["class_id"] != exam["class_id"]:
        raise HTTPException(409, "Este aluno não pertence à turma desta avaliação.")
    res = grade(questions, raw_answers)
    payload = json.dumps({str(k): v for k, v in res.answers.items()}, ensure_ascii=False)
    stamp = graded_at or now_iso()
    # Erros = tudo que não foi acerto (inclui em branco/múltipla), como no boletim.
    wrong_total = res.wrong + res.blank
    conn.execute(
        """INSERT INTO graded_exams (exam_id, student_id, detected_answers_json, correct_count,
               wrong_count, blank_count, final_score, source, graded_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(exam_id, student_id) DO UPDATE SET
               detected_answers_json = excluded.detected_answers_json,
               correct_count = excluded.correct_count,
               wrong_count = excluded.wrong_count,
               blank_count = excluded.blank_count,
               final_score = excluded.final_score,
               source = excluded.source,
               graded_at = excluded.graded_at""",
        (exam_id, student_id, payload, res.correct, wrong_total, res.blank, fmt(res.score),
         source[:20], stamp))
    saved = one(conn.execute("SELECT * FROM graded_exams WHERE exam_id = ? AND student_id = ?",
                             (exam_id, student_id)))
    saved["student_name"] = student["full_name"]
    saved["total_points"] = exam["total_points"]
    return saved


def regrade_exam(conn: sqlite3.Connection, exam_id: int) -> int:
    """Recalcula as notas já salvas após alteração do gabarito."""
    _, questions = load_exam(conn, exam_id)
    graded = rows(conn.execute("SELECT id, detected_answers_json FROM graded_exams WHERE exam_id = ?",
                               (exam_id,)))
    for g in graded:
        res = grade(questions, json.loads(g["detected_answers_json"]))
        conn.execute(
            "UPDATE graded_exams SET correct_count = ?, wrong_count = ?, blank_count = ?, "
            "final_score = ? WHERE id = ?",
            (res.correct, res.wrong + res.blank, res.blank, fmt(res.score), g["id"]))
    return len(graded)
