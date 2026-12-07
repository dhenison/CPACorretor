"""Menu Provas — monta a prova no sistema (cabeçalho fixo do CPA) e exporta em .docx."""
from __future__ import annotations

import json
import sqlite3
from datetime import date

from fastapi import APIRouter, Depends, HTTPException

from ..database import get_db, now_iso, one, rows
from ..reports.prova_docx import ProvaHeader, build_prova_docx
from ..schemas import ProvaIn, ProvaSpacing
from ..security import clean_text, require_pin
from ..services.files import file_response, safe_filename
from ..services.html_clean import clean_html

router = APIRouter(prefix="/api/provas", tags=["Provas"], dependencies=[Depends(require_pin)])

LIST_COLUMNS = "id, title, teacher_name, class_label, subject, test_date, total_value, columns, created_at, updated_at"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _fields(body: ProvaIn) -> dict:
    if body.test_date:
        try:
            date.fromisoformat(body.test_date)
        except ValueError:
            raise HTTPException(422, "Data da prova inválida.") from None
    try:
        content = clean_html(body.content_html)
    except ValueError as exc:
        raise HTTPException(413, str(exc)) from None
    data = {
        "teacher_name": clean_text(body.teacher_name, 80),
        "class_label": clean_text(body.class_label, 80),
        "subject": clean_text(body.subject, 60),
        "test_date": body.test_date or None,
        "total_value": clean_text(body.total_value, 12),
        "columns": body.columns,
        "content_html": content,
        "spacing": body.spacing.model_dump_json(),
    }
    parts = [p for p in (data["subject"], data["class_label"]) if p]
    data["title"] = " · ".join(parts) or "Prova sem título"
    return data


def _spacing(raw: str | None) -> dict:
    """Espaçamento salvo (JSON); provas antigas ou valores inválidos voltam ao padrão do modelo."""
    try:
        return ProvaSpacing(**json.loads(raw)).model_dump() if raw else ProvaSpacing().model_dump()
    except (ValueError, TypeError):
        return ProvaSpacing().model_dump()


def _get(conn, prova_id: int) -> dict:
    item = one(conn.execute(f"SELECT {LIST_COLUMNS}, content_html, spacing FROM provas WHERE id = ?", (prova_id,)))
    if not item:
        raise HTTPException(404, "Prova não encontrada.")
    item["spacing"] = _spacing(item.get("spacing"))
    return item


@router.get("")
def list_provas(conn: sqlite3.Connection = Depends(get_db)):
    return rows(conn.execute(f"SELECT {LIST_COLUMNS} FROM provas ORDER BY updated_at DESC, id DESC"))


@router.get("/{prova_id}")
def get_prova(prova_id: int, conn: sqlite3.Connection = Depends(get_db)):
    return _get(conn, prova_id)


@router.post("", status_code=201)
def create_prova(body: ProvaIn, conn: sqlite3.Connection = Depends(get_db)):
    data = _fields(body)
    ts = now_iso()
    cur = conn.execute(
        "INSERT INTO provas (title, teacher_name, class_label, subject, test_date, total_value, columns, "
        "content_html, spacing, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (data["title"], data["teacher_name"], data["class_label"], data["subject"], data["test_date"],
         data["total_value"], data["columns"], data["content_html"], data["spacing"], ts, ts))
    return _get(conn, cur.lastrowid)


@router.put("/{prova_id}")
def update_prova(prova_id: int, body: ProvaIn, conn: sqlite3.Connection = Depends(get_db)):
    _get(conn, prova_id)
    data = _fields(body)
    conn.execute(
        "UPDATE provas SET title = ?, teacher_name = ?, class_label = ?, subject = ?, test_date = ?, "
        "total_value = ?, columns = ?, content_html = ?, spacing = ?, updated_at = ? WHERE id = ?",
        (data["title"], data["teacher_name"], data["class_label"], data["subject"], data["test_date"],
         data["total_value"], data["columns"], data["content_html"], data["spacing"], now_iso(), prova_id))
    return _get(conn, prova_id)


@router.post("/{prova_id}/duplicar", status_code=201)
def duplicate_prova(prova_id: int, conn: sqlite3.Connection = Depends(get_db)):
    src = _get(conn, prova_id)
    ts = now_iso()
    cur = conn.execute(
        "INSERT INTO provas (title, teacher_name, class_label, subject, test_date, total_value, columns, "
        "content_html, spacing, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (f"{src['title']} (cópia)"[:160], src["teacher_name"], src["class_label"], src["subject"], src["test_date"],
         src["total_value"], src["columns"], src["content_html"], json.dumps(src["spacing"]), ts, ts))
    return _get(conn, cur.lastrowid)


@router.delete("/{prova_id}")
def delete_prova(prova_id: int, conn: sqlite3.Connection = Depends(get_db)):
    _get(conn, prova_id)
    conn.execute("DELETE FROM provas WHERE id = ?", (prova_id,))
    return {"ok": True}


@router.post("/exportar/docx")
def export_docx(body: ProvaIn):
    """Gera o .docx do que está na tela (não precisa salvar antes)."""
    data = _fields(body)
    header = ProvaHeader(teacher_name=data["teacher_name"], class_label=data["class_label"],
                         subject=data["subject"], test_date=data["test_date"], total_value=data["total_value"])
    payload = build_prova_docx(header, data["content_html"], data["columns"], body.spacing.model_dump())
    name = safe_filename(f"Prova_{data['subject'] or 'CPA'}_{data['class_label']}".strip("_"))
    return file_response(payload, DOCX_MIME, f"{name}.docx")
