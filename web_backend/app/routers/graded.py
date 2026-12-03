"""Menu 5 — Provas Corrigidas (lista, planilha .XLSX e relatório .PDF)."""
from __future__ import annotations

import json
import sqlite3

from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from ..database import get_db, now_iso, one, rows
from ..reports.report_pdf import build_report_pdf
from ..reports.report_xlsx import build_report_xlsx
from ..schemas import GradeIn, SubjectiveIn
from ..security import require_pin
from ..services.files import file_response, safe_filename
from ..services.grading import fmt, load_exam, save_grade, to_decimal

router = APIRouter(prefix="/api/graded", tags=["Provas Corrigidas"], dependencies=[Depends(require_pin)])


@router.get("/exams")
def graded_exams(conn: sqlite3.Connection = Depends(get_db)):
    return rows(conn.execute("""
        SELECT e.id, e.title, e.question_count, e.total_points, e.subjective_count, e.subjective_points,
               e.created_at, c.id AS class_id, c.name AS class_name, c.segment AS class_segment,
               (SELECT COUNT(*) FROM graded_exams g WHERE g.exam_id = e.id) AS graded_count,
               (SELECT COUNT(*) FROM students s WHERE s.class_id = e.class_id) AS student_count,
               COALESCE((SELECT MAX(g.graded_at) FROM graded_exams g WHERE g.exam_id = e.id),
                        (SELECT MAX(x.updated_at) FROM subjective_scores x WHERE x.exam_id = e.id)) AS last_graded_at
        FROM exams e JOIN classes c ON c.id = e.class_id
        WHERE EXISTS (SELECT 1 FROM graded_exams g WHERE g.exam_id = e.id)
           OR EXISTS (SELECT 1 FROM subjective_scores x WHERE x.exam_id = e.id)
        ORDER BY last_graded_at DESC"""))


def exam_value(exam: dict) -> tuple[Decimal, Decimal, Decimal]:
    """(valor objetivo, valor máximo subjetivo, valor total da avaliação)."""
    obj = Decimal(exam["total_points"])
    subj = Decimal(exam.get("subjective_points") or "0") * int(exam.get("subjective_count") or 0)
    return obj, subj, obj + subj


def exam_results(conn: sqlite3.Connection, exam_id: int) -> tuple[dict, list[dict]]:
    exam, questions = load_exam(conn, exam_id)
    exam["questions"] = questions
    obj_max, subj_max, total = exam_value(exam)
    exam["objective_points"] = fmt(obj_max)
    exam["subjective_max"] = fmt(subj_max)
    exam["exam_total"] = fmt(total)
    has_subjective = int(exam.get("subjective_count") or 0) > 0
    students = rows(conn.execute("""
        SELECT s.id AS student_id, s.full_name, s.student_code,
               g.id AS graded_id, g.correct_count, g.wrong_count, g.blank_count,
               g.final_score, g.graded_at, g.source, g.detected_answers_json,
               x.score AS subjective_score
        FROM students s
        LEFT JOIN graded_exams g ON g.student_id = s.id AND g.exam_id = ?
        LEFT JOIN subjective_scores x ON x.student_id = s.id AND x.exam_id = ?
        WHERE s.class_id = ?
        ORDER BY s.full_name COLLATE NOCASE""", (exam_id, exam_id, exam["class_id"])))
    for s in students:
        raw = s.pop("detected_answers_json")
        s["answers"] = json.loads(raw) if raw else None
        # final_score passa a ser a nota final (objetiva + subjetiva); objective_score guarda a do cartão.
        s["objective_score"] = s["final_score"]
        if not has_subjective:
            s["subjective_score"] = None
        if s["graded_id"]:
            subj = Decimal(s["subjective_score"]) if s["subjective_score"] is not None else Decimal("0")
            s["final_score"] = fmt(Decimal(s["objective_score"]) + subj)
    return exam, students


@router.get("/exams/{exam_id}")
def exam_detail(exam_id: int, conn: sqlite3.Connection = Depends(get_db)):
    exam, students = exam_results(conn, exam_id)
    return {"exam": exam, "students": students}


@router.put("/exams/{exam_id}/subjective/{student_id}")
def set_subjective(exam_id: int, student_id: int, body: SubjectiveIn, conn: sqlite3.Connection = Depends(get_db)):
    """Lança (ou apaga, com score vazio) a nota subjetiva de um aluno."""
    exam, _ = load_exam(conn, exam_id)
    if not int(exam.get("subjective_count") or 0):
        raise HTTPException(409, "Esta avaliação não tem questões subjetivas.")
    if not one(conn.execute("SELECT id FROM students WHERE id = ? AND class_id = ?", (student_id, exam["class_id"]))):
        raise HTTPException(404, "Aluno não encontrado nesta turma.")
    if body.score is None or str(body.score).strip() == "":
        conn.execute("DELETE FROM subjective_scores WHERE exam_id = ? AND student_id = ?", (exam_id, student_id))
        return {"exam_id": exam_id, "student_id": student_id, "subjective_score": None}
    score = to_decimal(body.score, "Nota subjetiva")
    _, subj_max, _ = exam_value(exam)
    if score > subj_max:
        raise HTTPException(422, f"A nota subjetiva não pode passar de {fmt(subj_max).replace('.', ',')}.")
    conn.execute("INSERT INTO subjective_scores (exam_id, student_id, score, updated_at) VALUES (?, ?, ?, ?) "
                 "ON CONFLICT(exam_id, student_id) DO UPDATE SET score = excluded.score, "
                 "updated_at = excluded.updated_at", (exam_id, student_id, fmt(score), now_iso()))
    return {"exam_id": exam_id, "student_id": student_id, "subjective_score": fmt(score)}


@router.delete("/{graded_id}")
def delete_graded(graded_id: int, conn: sqlite3.Connection = Depends(get_db)):
    cur = conn.execute("DELETE FROM graded_exams WHERE id = ?", (graded_id,))
    if not cur.rowcount:
        raise HTTPException(404, "Correção não encontrada.")
    return {"deleted": graded_id}


@router.get("/exams/{exam_id}/report.xlsx")
def report_xlsx(exam_id: int, conn: sqlite3.Connection = Depends(get_db)):
    exam, students = exam_results(conn, exam_id)
    data = build_report_xlsx(exam, students)
    name = safe_filename(f"Notas_{exam['title']}_{exam['class_name']}") + ".xlsx"
    return file_response(data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", name)


@router.get("/exams/{exam_id}/report.pdf")
def report_pdf(exam_id: int, conn: sqlite3.Connection = Depends(get_db)):
    exam, students = exam_results(conn, exam_id)
    data = build_report_pdf(exam, students)
    name = safe_filename(f"Relatorio_{exam['title']}_{exam['class_name']}") + ".pdf"
    return file_response(data, "application/pdf", name)


@router.post("/import-json")
async def import_json(file: UploadFile = File(...), conn: sqlite3.Connection = Depends(get_db)):
    """Importa o arquivo .JSON de notas exportado pelo app no modo offline."""
    raw = await file.read(10 * 1024 * 1024 + 1)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise HTTPException(422, "Arquivo .JSON inválido.") from None
    items = data.get("grades") if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise HTTPException(422, "O arquivo não contém a lista 'grades'.")
    saved, errors = 0, []
    for item in items[:5000]:
        try:
            g = GradeIn.model_validate({**item, "source": "app-json"})
            save_grade(conn, g.exam_id, g.student_id, g.answers, g.source, g.graded_at)
            saved += 1
        except HTTPException as exc:
            errors.append({"item": item, "error": exc.detail})
        except (ValueError, TypeError) as exc:
            errors.append({"item": item, "error": str(exc)[:200]})
    return {"saved": saved, "errors": errors}
