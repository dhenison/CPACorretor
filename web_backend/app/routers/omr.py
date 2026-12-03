"""Menu 4 — Correção de Prova (leitura óptica pelo navegador e API do app)."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from ..database import get_db, one
from ..omr.reader import OmrError, decode_image_bytes, read_card
from ..schemas import GradeBatchIn, GradeIn
from ..security import require_pin
from ..services.grading import fmt, grade, load_exam, save_grade

router = APIRouter(prefix="/api/omr", tags=["Correção"], dependencies=[Depends(require_pin)])

MAX_UPLOAD = 15 * 1024 * 1024


@router.post("/read")
async def read_sheet(image: UploadFile = File(...), exam_id: int | None = Form(default=None),
                     student_id: int | None = Form(default=None),
                     conn: sqlite3.Connection = Depends(get_db)):
    """Lê a foto do cartão e devolve a prévia da nota (nada é salvo aqui)."""
    data = await image.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "Imagem muito grande (máximo 15 MB).")
    if not data:
        raise HTTPException(422, "Nenhuma imagem recebida.")

    def lookup(eid: int) -> int | None:
        row = one(conn.execute("SELECT question_count FROM exams WHERE id = ?", (eid,)))
        return row["question_count"] if row else None

    forced_count = lookup(exam_id) if exam_id else None
    if exam_id and forced_count is None:
        raise HTTPException(404, "Avaliação não encontrada.")
    try:
        img = decode_image_bytes(data)
        card = await run_in_threadpool(read_card, img, forced_count, lookup)
    except OmrError as exc:
        raise HTTPException(422, str(exc)) from None

    qr = card.qr_payload or {}
    final_exam_id = qr.get("exam_id") or exam_id
    if exam_id and qr.get("exam_id") and qr["exam_id"] != exam_id:
        other = one(conn.execute("SELECT title FROM exams WHERE id = ?", (qr["exam_id"],)))
        label = other["title"] if other else f"#{qr['exam_id']}"
        raise HTTPException(409, f"Este cartão pertence a outra avaliação ({label}).")
    if not final_exam_id:
        raise HTTPException(422, "QR Code não lido. Selecione a avaliação e tente novamente.")

    exam, questions = load_exam(conn, final_exam_id)

    final_student_id = qr.get("student_id") or student_id
    student = None
    if final_student_id:
        student = one(conn.execute("SELECT id, full_name, student_code, class_id FROM students WHERE id = ?",
                                   (final_student_id,)))
        if student and student["class_id"] != exam["class_id"]:
            student = None
    already = None
    if student:
        already = one(conn.execute(
            "SELECT final_score, graded_at FROM graded_exams WHERE exam_id = ? AND student_id = ?",
            (exam["id"], student["id"])))

    res = grade(questions, {str(k): v for k, v in card.answers.items()})
    return {
        "exam": {"id": exam["id"], "title": exam["title"], "class_name": exam["class_name"],
                 "class_id": exam["class_id"], "question_count": exam["question_count"],
                 "total_points": exam["total_points"]},
        "student": student,
        "qr_read": bool(card.qr_payload),
        "answers": {str(k): v for k, v in res.answers.items()},
        "details": res.details,
        "correct_count": res.correct,
        "wrong_count": res.wrong,
        "blank_count": res.blank,
        "score": fmt(res.score),
        "warnings": card.warnings,
        "already_graded": already,
    }


@router.post("/grades")
def save(body: GradeIn, conn: sqlite3.Connection = Depends(get_db)):
    """Salvar Nota: recalcula no servidor e grava em Provas Corrigidas."""
    return save_grade(conn, body.exam_id, body.student_id, body.answers, body.source, body.graded_at)


@router.post("/grades/batch")
def save_batch(body: GradeBatchIn, conn: sqlite3.Connection = Depends(get_db)):
    """Envio em lote (app que corrigiu offline e sincronizou depois)."""
    saved, errors = 0, []
    for g in body.grades:
        try:
            save_grade(conn, g.exam_id, g.student_id, g.answers, g.source or "app", g.graded_at)
            saved += 1
        except HTTPException as exc:
            errors.append({"exam_id": g.exam_id, "student_id": g.student_id, "error": exc.detail})
    return {"saved": saved, "errors": errors}
