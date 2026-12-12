"""Lotes de correção: arquivos -> páginas -> leitura óptica -> nota (com o gabarito baixado)."""
from __future__ import annotations

import json
import re
import threading
import traceback
from pathlib import Path

import numpy as np

from . import store
from .omr_local import OmrError, read_sheet
from .paths import LOTES_DIR, ensure_backend_path

ensure_backend_path()
from app.services.grading import fmt, grade  # noqa: E402

PDF_DPI = 220
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
MAX_FILE_BYTES = 300 * 1024 * 1024


# ---------------------------------------------------------------------------
# Arquivos -> imagens
# ---------------------------------------------------------------------------
def _safe_name(name: str) -> str:
    base = Path(name or "arquivo").name
    return re.sub(r"[^\w.\- ]+", "_", base)[:80] or "arquivo"


def explode_file(path: Path, original_name: str, out_dir: Path, start_seq: int) -> list[dict]:
    """Converte um PDF (todas as páginas) ou imagem em JPEGs numerados. Retorna as páginas."""
    import cv2

    pages: list[dict] = []
    ext = Path(original_name).suffix.lower()
    if ext == ".pdf":
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(str(path))
        try:
            for i in range(len(pdf)):
                page = pdf[i]
                pil = page.render(scale=PDF_DPI / 72.0).to_pil().convert("RGB")
                page.close()
                seq = start_seq + len(pages)
                target = out_dir / f"folha_{seq:04d}.jpg"
                pil.save(target, "JPEG", quality=92)
                pages.append({"seq": seq, "source_name": original_name, "page_no": i + 1, "path": target})
        finally:
            pdf.close()
    elif ext in IMAGE_EXT:
        data = np.fromfile(str(path), dtype=np.uint8)
        img = cv2.imdecode(data, cv2.IMREAD_COLOR)
        if img is None:
            raise OmrError(f"Não consegui abrir a imagem {original_name}.")
        seq = start_seq
        target = out_dir / f"folha_{seq:04d}.jpg"
        cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tofile(str(target))
        pages.append({"seq": seq, "source_name": original_name, "page_no": 1, "path": target})
    else:
        raise OmrError(f"Formato não aceito: {original_name}. Envie PDF, JPG ou PNG.")
    return pages


def load_image(path: str):
    import cv2

    img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise OmrError("Imagem da folha não encontrada.")
    return img


# ---------------------------------------------------------------------------
# Leitura de uma folha
# ---------------------------------------------------------------------------
def _question_count(conn, exam_id: int | None) -> int | None:
    if not exam_id:
        return None
    r = store.one(conn.execute("SELECT question_count FROM exams WHERE id = ?", (exam_id,)))
    return int(r["question_count"]) if r else None


def read_into_sheet(sheet_id: int, exam_hint: int | None = None) -> None:
    """(Re)lê a imagem da folha e grava o resultado. Erros ficam registrados na folha."""
    with store.db() as conn:
        sheet = store.one(conn.execute("SELECT * FROM sheets WHERE id = ?", (sheet_id,)))
        if not sheet:
            return
        hint_count = _question_count(conn, exam_hint)

        def lookup(eid: int) -> int | None:
            with store.db() as c2:
                return _question_count(c2, eid) or hint_count

    fields: dict = {"read_ok": 0, "error": None}
    try:
        img = load_image(sheet["image_path"])
        try:
            res = read_sheet(img, None, lookup)
        except OmrError as exc:
            if hint_count and "identificar a prova" in str(exc):
                res = read_sheet(img, hint_count)
            elif "identificar a prova" in str(exc):
                raise OmrError("QR Code não lido e nenhuma avaliação escolhida: escolha a avaliação "
                               "desta folha e clique em Ler novamente.") from None
            else:
                raise
        qr = res.qr or {}
        exam_id = qr.get("exam_id") or exam_hint
        student_id = qr.get("student_id") or (sheet["student_id"] if sheet["exam_id"] == exam_id else None)
        answers = {str(k): v for k, v in res.answers.items()}
        fields.update(
            read_ok=1, exam_id=exam_id, student_id=student_id,
            qr_json=json.dumps(res.qr) if res.qr else None,
            detected_json=json.dumps(answers), answers_json=json.dumps(answers), edited_json="[]",
            doubtful_json=json.dumps(res.doubtful), darkness_json=json.dumps(res.darkness),
            bubbles_json=json.dumps({str(k): v for k, v in res.bubbles_px.items()}),
            bubble_radius=res.bubble_radius_px, warnings_json=json.dumps(res.warnings, ensure_ascii=False),
            confirmed=0, sent_at=None, sent_score=None, send_error=None)
    except OmrError as exc:
        fields["error"] = str(exc)
        if exam_hint:
            fields["exam_id"] = exam_hint
    except Exception as exc:  # pragma: no cover - registra e segue o lote
        traceback.print_exc()
        fields["error"] = f"Falha inesperada na leitura: {type(exc).__name__}: {exc}"[:300]
    fields["updated_at"] = store.now_iso()
    cols = ", ".join(f"{k} = ?" for k in fields)
    with store.db() as conn:
        conn.execute(f"UPDATE sheets SET {cols} WHERE id = ?", (*fields.values(), sheet_id))


# ---------------------------------------------------------------------------
# Lote (em segundo plano)
# ---------------------------------------------------------------------------
def create_lote(files: list[tuple[str, Path]], exam_hint: int | None) -> int:
    names = ", ".join(n for n, _ in files)[:120]
    with store.db() as conn:
        cur = conn.execute("INSERT INTO lotes (name, default_exam_id, status, created_at) VALUES (?, ?, ?, ?)",
                           (names or "Lote", exam_hint, "processando", store.now_iso()))
        lote_id = cur.lastrowid
    threading.Thread(target=_run_lote, args=(lote_id, files, exam_hint), daemon=True).start()
    return lote_id


def _set_lote(lote_id: int, **fields) -> None:
    cols = ", ".join(f"{k} = ?" for k in fields)
    with store.db() as conn:
        conn.execute(f"UPDATE lotes SET {cols} WHERE id = ?", (*fields.values(), lote_id))


def _run_lote(lote_id: int, files: list[tuple[str, Path]], exam_hint: int | None) -> None:
    out_dir = LOTES_DIR / f"lote_{lote_id:05d}"
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        _set_lote(lote_id, message="Separando as páginas dos arquivos…")
        pages: list[dict] = []
        problems: list[str] = []
        for name, tmp in files:
            try:
                pages += explode_file(tmp, name, out_dir, len(pages) + 1)
            except Exception as exc:  # arquivo corrompido não derruba o lote
                problems.append(f"{name}: {exc}")
            finally:
                tmp.unlink(missing_ok=True)
        with store.db() as conn:
            for p in pages:
                conn.execute(
                    "INSERT INTO sheets (lote_id, seq, source_name, page_no, image_path, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (lote_id, p["seq"], p["source_name"], p["page_no"], str(p["path"]), store.now_iso()))
            ids = [r["id"] for r in conn.execute("SELECT id FROM sheets WHERE lote_id = ? ORDER BY seq",
                                                 (lote_id,))]
        _set_lote(lote_id, progress_total=len(ids), message="Lendo as folhas…")
        for n, sid in enumerate(ids, 1):
            read_into_sheet(sid, exam_hint)
            _set_lote(lote_id, progress_done=n)
        msg = "; ".join(problems) if problems else None
        _set_lote(lote_id, status="pronto" if ids else "erro",
                  message=msg or (None if ids else "Nenhuma página encontrada nos arquivos."))
    except Exception as exc:  # pragma: no cover
        traceback.print_exc()
        _set_lote(lote_id, status="erro", message=f"Falha ao processar o lote: {exc}"[:300])


# ---------------------------------------------------------------------------
# Visão da folha para a conferência
# ---------------------------------------------------------------------------
def _loads(raw, default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except ValueError:
        return default


def sheet_view(conn, sheet: dict, duplicates: set[tuple[int, int]] | None = None, full: bool = False) -> dict:
    exam, questions = store.exam_with_questions(conn, sheet.get("exam_id"))
    student = None
    if sheet.get("student_id"):
        student = store.one(conn.execute("SELECT id, full_name, student_code, class_id FROM students "
                                         "WHERE id = ?", (sheet["student_id"],)))
    answers = _loads(sheet.get("answers_json"), {})
    doubtful = _loads(sheet.get("doubtful_json"), [])
    edited = set(_loads(sheet.get("edited_json"), []))
    warnings = list(_loads(sheet.get("warnings_json"), []))
    problems: list[str] = []
    attention: list[str] = []

    result = None
    if not sheet.get("read_ok") and not sheet.get("error"):
        return {"id": sheet["id"], "seq": sheet["seq"], "source_name": sheet["source_name"],
                "page_no": sheet["page_no"], "status": "lendo", "problems": [], "attention": [],
                "exam": None, "exam_id": sheet.get("exam_id"), "student": None, "qr": None, "result": None,
                "confirmed": False, "sent_at": None, "sent_score": None, "send_error": None,
                "web_grade": None, "edited": [], **({"answers": {}, "doubtful": [], "details": [],
                "correct_options": {}, "darkness": [], "bubbles": {}, "bubble_radius": None,
                "students": [], "detected": {}} if full else {})}
    if not sheet.get("read_ok"):
        problems.append(sheet.get("error") or "Folha ainda não lida.")
    if not sheet.get("exam_id"):
        problems.append("Avaliação não identificada.")
    elif not exam:
        problems.append(f"Avaliação nº {sheet['exam_id']} não está na cópia local: clique em "
                        "\"Atualizar dados do sistema web\" (ou ela é de outro professor).")
    if exam and sheet.get("read_ok"):
        if len(answers) != int(exam["question_count"]):
            problems.append("O número de questões mudou no gabarito: clique em Ler novamente.")
        else:
            res = grade(questions, answers)
            result = {"correct": res.correct, "wrong": res.wrong, "blank": res.blank,
                      "score": fmt(res.score), "total": fmt(res.total), "details": res.details}
    if exam and not student:
        problems.append("Aluno não identificado: escolha o aluno.")
    elif exam and student and student["class_id"] != exam["class_id"]:
        problems.append("O aluno não é da turma desta avaliação.")

    pending_doubt = [q for q in doubtful if str(q) not in edited]
    if pending_doubt:
        attention.append("Conferir questões: " + ", ".join(map(str, pending_doubt)))
    for w in warnings:
        if not w.startswith("QR Code não lido") or not student:
            attention.append(w)
    if duplicates and exam and student and (exam["id"], student["id"]) in duplicates:
        attention.append("Este aluno aparece mais de uma vez no lote.")
    web = None
    if exam and student:
        web = store.one(conn.execute("SELECT final_score, graded_at FROM web_graded WHERE exam_id = ? "
                                     "AND student_id = ?", (exam["id"], student["id"])))

    status = "erro" if problems else ("atencao" if attention else "ok")
    view = {
        "id": sheet["id"], "seq": sheet["seq"], "source_name": sheet["source_name"],
        "page_no": sheet["page_no"], "status": status, "problems": problems, "attention": attention,
        "exam": ({"id": exam["id"], "title": exam["title"], "class_id": exam["class_id"],
                  "class_name": exam["class_name"], "question_count": exam["question_count"],
                  "total_points": exam["total_points"], "subject": exam.get("subject")} if exam else None),
        "exam_id": sheet.get("exam_id"),
        "student": student, "qr": _loads(sheet.get("qr_json"), None),
        "result": ({k: v for k, v in result.items() if k != "details"} if result else None),
        "confirmed": bool(sheet.get("confirmed")), "sent_at": sheet.get("sent_at"),
        "sent_score": sheet.get("sent_score"), "send_error": sheet.get("send_error"),
        "web_grade": web, "edited": sorted(int(x) for x in edited),
    }
    if full:
        view.update(
            answers=answers, detected=_loads(sheet.get("detected_json"), {}), doubtful=doubtful,
            details=result["details"] if result else [],
            correct_options={str(q["question_number"]): q["correct_option"] for q in questions},
            darkness=_loads(sheet.get("darkness_json"), []),
            bubbles=_loads(sheet.get("bubbles_json"), {}), bubble_radius=sheet.get("bubble_radius"),
            students=(store.rows(conn.execute("SELECT id, full_name, student_code FROM students WHERE "
                                              "class_id = ? ORDER BY full_name", (exam["class_id"],)))
                      if exam else []),
        )
    return view


def lote_views(conn, lote_id: int) -> list[dict]:
    sheets = store.rows(conn.execute("SELECT * FROM sheets WHERE lote_id = ? ORDER BY seq", (lote_id,)))
    seen: dict[tuple[int, int], int] = {}
    for s in sheets:
        if s.get("exam_id") and s.get("student_id"):
            key = (s["exam_id"], s["student_id"])
            seen[key] = seen.get(key, 0) + 1
    dup = {k for k, n in seen.items() if n > 1}
    return [sheet_view(conn, s, dup) for s in sheets]


def score_total(views: list[dict]) -> dict:
    counts = {"total": len(views), "ok": 0, "atencao": 0, "erro": 0, "lendo": 0, "confirmed": 0, "sent": 0}
    for v in views:
        counts[v["status"]] += 1
        counts["confirmed"] += int(v["confirmed"])
        counts["sent"] += int(bool(v["sent_at"]))
    return counts

