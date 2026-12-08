"""Menus Cadastro Facial e Registros (somente o administrador).

As fotos ficam no próprio banco (SQLite no computador, Postgres no Supabase), com histórico:
uma foto nova não apaga a anterior, só deixa de ser a "atual". Nenhuma rota apaga fotos.
"""
from __future__ import annotations

import base64
import re
import sqlite3
import unicodedata
from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response

from ..config import CLOUD
from ..database import SEGMENT_ORDER, get_db, now_iso, one, rows
from ..reports.alunos_xlsx import build_alunos_xlsx
from ..security import clean_text, require_pin

router = APIRouter(prefix="/api/faces", tags=["Cadastro Facial"], dependencies=[Depends(require_pin)])

MAX_PHOTO = 4 * 1024 * 1024      # 4 MB (limite da Vercel é 4,5 MB por requisição)
MAX_THUMB = 300 * 1024
_JPEG = b"\xff\xd8\xff"


def require_admin(conn=Depends(get_db)):
    """Nuvem: só o administrador. Computador local: quem tem o PIN já é o administrador."""
    if CLOUD:
        row = conn.execute("SELECT is_admin() AS ok").fetchone()
        if not row or not row["ok"]:
            raise HTTPException(403, "Somente o administrador acessa o Cadastro Facial e os Registros.")
    return conn


# Partículas que não contam como nome (ex.: "João dos Santos" -> "joaosantos").
_PARTICLES = {"de", "da", "do", "das", "dos", "e", "di", "du", "del", "van", "von"}


def _slug_word(word: str) -> str:
    plain = unicodedata.normalize("NFKD", word).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", plain)


def name_slug(full_name: str) -> str:
    """Primeiro + segundo nome, minúsculo, sem acento e sem espaço (de/da/dos... são pulados).

    "Dhenison Carlos Souza Lima" -> "dhenisoncarlos"; "João dos Santos" -> "joaosantos"; "Bruno" -> "bruno".
    """
    words = [w for w in (_slug_word(x) for x in (full_name or "").split()) if w]
    if not words:
        return "aluno"
    second = next((w for w in words[1:] if w not in _PARTICLES), "")
    return words[0] + second


def parse_birth(value: str) -> date:
    value = (value or "").strip()
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", value) or None
    try:
        if m:
            d = date(int(m[1]), int(m[2]), int(m[3]))
        else:
            m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", value)
            if not m:
                raise ValueError
            d = date(int(m[3]), int(m[2]), int(m[1]))
    except ValueError:
        raise HTTPException(422, "Informe a data de nascimento no formato dd/mm/aaaa.") from None
    if not (1900 <= d.year <= date.today().year) or d > date.today():
        raise HTTPException(422, "Data de nascimento inválida.")
    return d


def face_code_for(conn, student_id: int, full_name: str, birth: date) -> str:
    """Código do aluno: primeiro + segundo nome + ddmmaaaa (ex.: dhenisoncarlos10041988).

    Repetido em outro aluno ganha _2, _3...
    """
    base = f"{name_slug(full_name)}{birth:%d%m%Y}"
    taken = {r["face_code"] for r in rows(conn.execute(
        "SELECT face_code FROM students WHERE face_code LIKE ? AND id <> ?", (base + "%", student_id)))}
    if base not in taken:
        return base
    n = 2
    while f"{base}_{n}" in taken:
        n += 1
    return f"{base}_{n}"


def _data_url(blob, mime: str = "image/jpeg") -> str | None:
    if not blob:
        return None
    return f"data:{mime};base64," + base64.b64encode(bytes(blob)).decode()


STUDENTS_SQL = """
SELECT s.id, s.full_name, s.student_code, s.class_id, s.birth_date, s.face_code,
       c.name AS class_name, c.segment AS class_segment,
       p.id AS photo_id, p.file_name, p.taken_at, p.width, p.height, p.size_bytes, p.thumb
FROM students s
JOIN classes c ON c.id = s.class_id
LEFT JOIN student_photos p ON p.student_id = s.id AND p.is_current = 1
"""


def _student_out(r: dict) -> dict:
    thumb = r.pop("thumb", None)
    r["thumb"] = _data_url(thumb)
    r["has_photo"] = r["photo_id"] is not None
    return r


@router.get("/classes")
def classes_summary(conn=Depends(require_admin)):
    return rows(conn.execute("""
        SELECT c.id, c.segment, c.name,
               (SELECT COUNT(*) FROM students s WHERE s.class_id = c.id) AS student_count,
               (SELECT COUNT(*) FROM students s JOIN student_photos p
                  ON p.student_id = s.id AND p.is_current = 1 WHERE s.class_id = c.id) AS photo_count
        FROM classes c
        ORDER BY """ + SEGMENT_ORDER + ", c.name"))


@router.get("/students")
def list_students(class_id: int, conn=Depends(require_admin)):
    data = rows(conn.execute(STUDENTS_SQL + " WHERE s.class_id = ? ORDER BY s.full_name COLLATE NOCASE",
                             (class_id,)))
    return [_student_out(r) for r in data]


def _student(conn, student_id: int) -> dict:
    item = one(conn.execute(STUDENTS_SQL + " WHERE s.id = ?", (student_id,)))
    if not item:
        raise HTTPException(404, "Aluno não encontrado.")
    return item


@router.put("/students/{student_id}/birth")
def set_birth(student_id: int, payload: dict, conn=Depends(require_admin)):
    st = _student(conn, student_id)
    birth = parse_birth(str(payload.get("birth_date", "")))
    code = face_code_for(conn, student_id, st["full_name"], birth)
    conn.execute("UPDATE students SET birth_date = ?, face_code = ? WHERE id = ?",
                 (birth.isoformat(), code, student_id))
    return _student_out(_student(conn, student_id))


@router.post("/students/{student_id}/photo", status_code=201)
async def save_photo(student_id: int,
                     birth_date: str = Form(...),
                     width: int = Form(0), height: int = Form(0),
                     taken_by: str = Form(""),
                     photo: UploadFile = File(...),
                     thumb: UploadFile | None = File(None),
                     conn=Depends(require_admin)):
    st = _student(conn, student_id)
    birth = parse_birth(birth_date)
    data = await photo.read(MAX_PHOTO + 1)
    if len(data) > MAX_PHOTO:
        raise HTTPException(413, "A foto passou de 4 MB. Tire novamente.")
    if not data.startswith(_JPEG):
        raise HTTPException(422, "A foto precisa estar em JPEG.")
    small = None
    if thumb is not None:
        small = await thumb.read(MAX_THUMB + 1)
        if len(small) > MAX_THUMB or not small.startswith(_JPEG):
            small = None
    code = face_code_for(conn, student_id, st["full_name"], birth)
    conn.execute("UPDATE students SET birth_date = ?, face_code = ? WHERE id = ?",
                 (birth.isoformat(), code, student_id))
    # A foto anterior continua guardada no histórico (nunca é apagada).
    conn.execute("UPDATE student_photos SET is_current = 0 WHERE student_id = ? AND is_current = 1", (student_id,))
    conn.execute(
        "INSERT INTO student_photos (student_id, student_name, class_name, birth_date, file_name, mime, width, "
        "height, size_bytes, photo, thumb, is_current, taken_by, taken_at) "
        "VALUES (?, ?, ?, ?, ?, 'image/jpeg', ?, ?, ?, ?, ?, 1, ?, ?)",
        (student_id, st["full_name"], st["class_name"], birth.isoformat(), f"{code}.jpg",
         max(0, min(width, 20000)), max(0, min(height, 20000)), len(data), data, small,
         clean_text(taken_by, 60), now_iso()))
    return _student_out(_student(conn, student_id))


REG_SQL = """
SELECT p.id, p.student_id, p.student_name, p.class_name AS class_name_at, p.birth_date, p.file_name,
       p.width, p.height, p.size_bytes, p.is_current, p.taken_by, p.taken_at, p.thumb,
       s.class_id, c.name AS class_name, c.segment AS class_segment
FROM student_photos p
LEFT JOIN students s ON s.id = p.student_id
LEFT JOIN classes c ON c.id = s.class_id
"""


@router.get("/registros")
def registros(class_id: int | None = None, orphans: bool = False, history: bool = True,
              conn=Depends(require_admin)):
    """Fotos de uma turma (com miniatura). orphans=true: fotos de alunos que foram excluídos."""
    sql, args = REG_SQL + " WHERE 1 = 1", []
    if orphans:
        sql += " AND p.student_id IS NULL"
    elif class_id:
        sql += " AND s.class_id = ?"
        args.append(class_id)
    else:
        raise HTTPException(422, "Escolha a turma.")
    if not history:
        sql += " AND p.is_current = 1"
    sql += " ORDER BY p.student_name COLLATE NOCASE, p.is_current DESC, p.id DESC"
    out = []
    for r in rows(conn.execute(sql, args)):
        r["thumb"] = _data_url(r.pop("thumb"))
        r["is_current"] = bool(r["is_current"])
        out.append(r)
    return out


@router.get("/registros/resumo")
def registros_resumo(conn=Depends(require_admin)):
    r = one(conn.execute("""
        SELECT COUNT(*) AS total,
               SUM(CASE WHEN is_current = 1 THEN 1 ELSE 0 END) AS atuais,
               SUM(CASE WHEN student_id IS NULL THEN 1 ELSE 0 END) AS sem_aluno,
               COALESCE(SUM(size_bytes), 0) AS bytes
        FROM student_photos""")) or {}
    return {k: int(r.get(k) or 0) for k in ("total", "atuais", "sem_aluno", "bytes")}


def refresh_codes(conn, class_id: int | None = None) -> None:
    """Atualiza o código dos alunos que ainda estão no formato antigo (ex.: só o primeiro nome)."""
    sql = "SELECT id, full_name, birth_date, face_code FROM students WHERE birth_date IS NOT NULL AND birth_date <> ''"
    args: list = []
    if class_id:
        sql += " AND class_id = ?"
        args.append(class_id)
    for st in rows(conn.execute(sql + " ORDER BY id", args)):
        try:
            birth = date.fromisoformat(st["birth_date"])
        except ValueError:
            continue
        base = f"{name_slug(st['full_name'])}{birth:%d%m%Y}"
        current = st["face_code"] or ""
        if current == base or re.fullmatch(re.escape(base) + r"_\d+", current):
            continue
        code = face_code_for(conn, st["id"], st["full_name"], birth)
        conn.execute("UPDATE students SET face_code = ? WHERE id = ?", (code, st["id"]))


@router.get("/manifest")
def manifest(class_id: int | None = None, conn=Depends(require_admin)):
    """Lista (sem imagens) das fotos atuais para montar o .zip: uma turma ou todas.

    code: código do aluno (primeiro + segundo nome + ddmmaaaa); a foto vai no .zip como <code>.jpg.
    """
    refresh_codes(conn, class_id)
    sql = ("SELECT p.id, p.file_name, p.student_name, p.birth_date, p.taken_at, p.size_bytes, "
           "s.student_code, s.face_code AS code, s.full_name, c.id AS class_id, "
           "c.name AS class_name, c.segment AS class_segment "
           "FROM student_photos p JOIN students s ON s.id = p.student_id JOIN classes c ON c.id = s.class_id "
           "WHERE p.is_current = 1")
    args: list = []
    if class_id:
        sql += " AND s.class_id = ?"
        args.append(class_id)
    sql += f" ORDER BY {SEGMENT_ORDER}, c.name, p.student_name COLLATE NOCASE"
    return rows(conn.execute(sql, args))


MAX_XLSX_CLOUD = 4_200_000     # a Vercel recusa respostas acima de 4,5 MB


@router.get("/planilha")
def planilha(class_id: int | None = None, conn=Depends(require_admin)):
    """Planilha .xlsx: Nome Completo, Foto (dentro da célula) e Código do aluno. Uma turma ou todas."""
    refresh_codes(conn, class_id)
    sql = ("SELECT s.full_name, s.face_code AS code, s.birth_date, c.name AS class_name, "
           "c.segment AS class_segment, COALESCE(p.thumb, p.photo) AS image "
           "FROM students s JOIN classes c ON c.id = s.class_id "
           "LEFT JOIN student_photos p ON p.student_id = s.id AND p.is_current = 1")
    args: list = []
    title = "Todas as turmas"
    if class_id:
        turma = one(conn.execute("SELECT name, segment FROM classes WHERE id = ?", (class_id,)))
        if not turma:
            raise HTTPException(404, "Turma não encontrada.")
        title = f"Turma {turma['name']} ({turma['segment']})"
        sql += " WHERE s.class_id = ?"
        args.append(class_id)
    sql += f" ORDER BY {SEGMENT_ORDER}, c.name, s.full_name COLLATE NOCASE"
    data = rows(conn.execute(sql, args))
    if not data:
        raise HTTPException(404, "Nenhum aluno cadastrado nesta turma.")
    for r in data:
        r["image"] = bytes(r["image"]) if r["image"] else None
        r["file_name"] = f"{r['code']}.jpg" if r["image"] and r["code"] else ""
    content = build_alunos_xlsx(data, title)
    if CLOUD and len(content) > MAX_XLSX_CLOUD:
        raise HTTPException(413, "A planilha de todas as turmas ficou grande demais para baixar de uma vez. "
                                 "Escolha uma turma ou use o botão do .zip (ele traz uma planilha por turma).")
    slug = re.sub(r"[^A-Za-z0-9]+", "_", unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode())
    name = f"alunos_{slug.strip('_').lower()}_{date.today():%Y-%m-%d}.xlsx"
    return Response(content=content,
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/photos/{photo_id}")
def get_photo(photo_id: int, conn=Depends(require_admin)):
    r = one(conn.execute("SELECT file_name, mime, photo FROM student_photos WHERE id = ?", (photo_id,)))
    if not r:
        raise HTTPException(404, "Foto não encontrada.")
    return Response(content=bytes(r["photo"]), media_type=r["mime"] or "image/jpeg",
                    headers={"Content-Disposition": f'attachment; filename="{r["file_name"]}"',
                             "Cache-Control": "private, max-age=3600"})
