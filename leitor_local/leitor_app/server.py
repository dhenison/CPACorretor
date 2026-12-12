"""Leitor Local CPA: servidor FastAPI só neste computador (127.0.0.1)."""
from __future__ import annotations

import json
import shutil
import tempfile
from io import BytesIO
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import correcao, store, web_client
from .paths import LOTES_DIR, STATIC_DIR, ensure_dirs
from .web_client import SOURCE, WebError

VALID = set("ABCDE*")


class ConnectIn(BaseModel):
    base_url: str = Field(max_length=300)
    email: str | None = Field(default=None, max_length=120)
    password: str | None = Field(default=None, max_length=200)
    pin: str | None = Field(default=None, max_length=20)


class SheetUpdate(BaseModel):
    answers: dict[str, str | None] | None = None
    exam_id: int | None = None
    student_id: int | None = None
    confirmed: bool | None = None


class RereadIn(BaseModel):
    exam_id: int | None = None


def create_app() -> FastAPI:
    ensure_dirs()
    store.init_db()
    app = FastAPI(title="CPA Leitor Local", docs_url=None, redoc_url=None)

    @app.exception_handler(WebError)
    async def _web_error(request, exc: WebError):
        return JSONResponse({"detail": str(exc)}, status_code=exc.status if exc.status >= 400 else 502)

    # ------------------------------------------------------------ conexão / dados
    @app.get("/api/status")
    def status():
        with store.db() as conn:
            exams = conn.execute("SELECT COUNT(*) FROM exams").fetchone()[0]
            students = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
            classes = conn.execute("SELECT COUNT(*) FROM classes").fetchone()[0]
        return {**web_client.public_config(), "last_sync": store.get_meta("last_sync"),
                "counts": {"exams": exams, "students": students, "classes": classes}}

    @app.post("/api/connect")
    def connect(body: ConnectIn):
        cfg = web_client.connect(body.base_url, body.email, body.password, body.pin)
        synced = store.replace_catalog(web_client.fetch_package())
        return {**cfg, "sync": synced}

    @app.post("/api/disconnect")
    def disconnect():
        web_client.disconnect()
        return {"ok": True}

    @app.post("/api/sync")
    def sync():
        return store.replace_catalog(web_client.fetch_package())

    @app.get("/api/exams")
    def exams():
        with store.db() as conn:
            return store.rows(conn.execute(
                "SELECT e.id, e.title, e.class_id, e.class_name, e.question_count, e.total_points, "
                "e.subject, e.teacher_name, e.exam_date, "
                "(SELECT COUNT(*) FROM students s WHERE s.class_id = e.class_id) AS student_count, "
                "(SELECT COUNT(*) FROM web_graded g WHERE g.exam_id = e.id) AS graded_count "
                "FROM exams e ORDER BY e.id DESC"))

    # ------------------------------------------------------------ lotes
    @app.post("/api/lotes", status_code=201)
    async def new_lote(files: list[UploadFile] = File(...), exam_id: int | None = Form(default=None)):
        if not files:
            raise HTTPException(422, "Escolha pelo menos um arquivo (PDF, JPG ou PNG).")
        saved: list[tuple[str, Path]] = []
        tmp_dir = Path(tempfile.mkdtemp(prefix="cpa_leitor_"))
        for i, f in enumerate(files):
            name = correcao._safe_name(f.filename or f"arquivo_{i + 1}")
            target = tmp_dir / f"{i:03d}_{name}"
            size = 0
            with target.open("wb") as out:
                while chunk := await f.read(1024 * 1024):
                    size += len(chunk)
                    if size > correcao.MAX_FILE_BYTES:
                        shutil.rmtree(tmp_dir, ignore_errors=True)
                        raise HTTPException(413, f"{name}: arquivo maior que 300 MB.")
                    out.write(chunk)
            saved.append((name, target))
        lote_id = correcao.create_lote(saved, exam_id or None)
        return {"id": lote_id}

    @app.get("/api/lotes")
    def lotes():
        with store.db() as conn:
            items = store.rows(conn.execute("SELECT * FROM lotes ORDER BY id DESC LIMIT 100"))
            for it in items:
                it["counts"] = correcao.score_total(correcao.lote_views(conn, it["id"]))
        return items

    @app.get("/api/lotes/{lote_id}")
    def lote(lote_id: int):
        with store.db() as conn:
            item = store.one(conn.execute("SELECT * FROM lotes WHERE id = ?", (lote_id,)))
            if not item:
                raise HTTPException(404, "Lote não encontrado.")
            views = correcao.lote_views(conn, lote_id)
        return {"lote": item, "sheets": views, "counts": correcao.score_total(views)}

    @app.delete("/api/lotes/{lote_id}")
    def delete_lote(lote_id: int):
        with store.db() as conn:
            item = store.one(conn.execute("SELECT status FROM lotes WHERE id = ?", (lote_id,)))
            if not item:
                raise HTTPException(404, "Lote não encontrado.")
            if item["status"] == "processando":
                raise HTTPException(409, "Aguarde a leitura terminar.")
            conn.execute("DELETE FROM sheets WHERE lote_id = ?", (lote_id,))
            conn.execute("DELETE FROM lotes WHERE id = ?", (lote_id,))
        shutil.rmtree(LOTES_DIR / f"lote_{lote_id:05d}", ignore_errors=True)
        return {"deleted": lote_id}

    @app.post("/api/lotes/{lote_id}/confirm-ok")
    def confirm_ok(lote_id: int):
        with store.db() as conn:
            views = correcao.lote_views(conn, lote_id)
            ids = [v["id"] for v in views if v["status"] == "ok" and not v["confirmed"]]
            conn.executemany("UPDATE sheets SET confirmed = 1, updated_at = ? WHERE id = ?",
                             [(store.now_iso(), i) for i in ids])
        return {"confirmed": len(ids)}

    @app.post("/api/lotes/{lote_id}/send")
    def send(lote_id: int):
        """Envia ao sistema web as folhas conferidas, sem erro e ainda não enviadas."""
        with store.db() as conn:
            views = correcao.lote_views(conn, lote_id)
            raw = {s["id"]: s for s in store.rows(conn.execute(
                "SELECT id, answers_json, updated_at FROM sheets WHERE lote_id = ?", (lote_id,)))}
        todo = [v for v in views if v["confirmed"] and v["status"] != "erro" and not v["sent_at"]]
        blocked = [v for v in views if v["confirmed"] and v["status"] == "erro" and not v["sent_at"]]
        if not todo:
            raise HTTPException(409, "Nenhuma folha conferida pendente de envio. Confira as folhas "
                                     "(botão Conferida) antes de enviar.")
        grades = [{"exam_id": v["exam"]["id"], "student_id": v["student"]["id"],
                   "answers": json.loads(raw[v["id"]]["answers_json"]), "source": SOURCE,
                   "graded_at": store.now_iso()} for v in todo]
        resp = web_client.send_grades(grades)
        failed = {(e.get("exam_id"), e.get("student_id")): str(e.get("error")) for e in resp.get("errors", [])}
        stamp = store.now_iso()
        sent = 0
        with store.db() as conn:
            for v in todo:
                err = failed.get((v["exam"]["id"], v["student"]["id"]))
                if err:
                    conn.execute("UPDATE sheets SET send_error = ? WHERE id = ?", (err[:300], v["id"]))
                else:
                    sent += 1
                    score = v["result"]["score"] if v["result"] else None
                    conn.execute("UPDATE sheets SET sent_at = ?, sent_score = ?, send_error = NULL WHERE id = ?",
                                 (stamp, score, v["id"]))
                    conn.execute("INSERT OR REPLACE INTO web_graded (exam_id, student_id, final_score, graded_at) "
                                 "VALUES (?, ?, ?, ?)", (v["exam"]["id"], v["student"]["id"], score, stamp))
        return {"sent": sent, "failed": len(failed), "skipped_with_error": len(blocked),
                "errors": [{"sheet": v["seq"], "student": v["student"]["full_name"],
                            "error": failed[(v["exam"]["id"], v["student"]["id"])]}
                           for v in todo if (v["exam"]["id"], v["student"]["id"]) in failed]}

    @app.get("/api/lotes/{lote_id}/notas.xlsx")
    def export_xlsx(lote_id: int):
        from openpyxl import Workbook
        from openpyxl.styles import Font

        with store.db() as conn:
            views = correcao.lote_views(conn, lote_id)
        wb = Workbook()
        ws = wb.active
        ws.title = "Notas"
        ws.append(["Folha", "Arquivo", "Pág.", "Avaliação", "Turma", "Aluno", "Matrícula", "Acertos",
                   "Erros", "Em branco", "Nota", "Valor", "Situação", "Conferida", "Enviada"])
        for c in ws[1]:
            c.font = Font(bold=True)
        label = {"ok": "OK", "atencao": "Conferir", "erro": "Erro", "lendo": "Lendo"}
        for v in views:
            r = v["result"] or {}
            ws.append([v["seq"], v["source_name"], v["page_no"], (v["exam"] or {}).get("title"),
                       (v["exam"] or {}).get("class_name"), (v["student"] or {}).get("full_name"),
                       (v["student"] or {}).get("student_code"), r.get("correct"), r.get("wrong"),
                       r.get("blank"), float(r["score"]) if r.get("score") else None,
                       float(r["total"]) if r.get("total") else None, label[v["status"]],
                       "Sim" if v["confirmed"] else "Não", v["sent_at"] or ""])
        for col, width in zip("ABCDEFGHIJKLMNO", (7, 24, 6, 28, 12, 36, 12, 9, 7, 10, 8, 8, 10, 10, 22)):
            ws.column_dimensions[col].width = width
        buf = BytesIO()
        wb.save(buf)
        return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument."
                        "spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="notas_lote_{lote_id}.xlsx"'})

    # ------------------------------------------------------------ folhas
    def _sheet(conn, sheet_id: int) -> dict:
        s = store.one(conn.execute("SELECT * FROM sheets WHERE id = ?", (sheet_id,)))
        if not s:
            raise HTTPException(404, "Folha não encontrada.")
        return s

    def _full_view(sheet_id: int) -> dict:
        with store.db() as conn:
            s = _sheet(conn, sheet_id)
            views = correcao.lote_views(conn, s["lote_id"])
            dup_attn = next((v["attention"] for v in views if v["id"] == sheet_id), [])
            view = correcao.sheet_view(conn, s, full=True)
            view["attention"] = dup_attn
            if dup_attn and view["status"] == "ok":
                view["status"] = "atencao"
            order = [v["id"] for v in views]
            i = order.index(sheet_id)
            view["prev_id"] = order[i - 1] if i > 0 else None
            view["next_id"] = order[i + 1] if i + 1 < len(order) else None
            view["lote_id"] = s["lote_id"]
        return view

    @app.get("/api/sheets/{sheet_id}")
    def sheet(sheet_id: int):
        return _full_view(sheet_id)

    @app.get("/api/sheets/{sheet_id}/image")
    def sheet_image(sheet_id: int):
        with store.db() as conn:
            s = _sheet(conn, sheet_id)
        path = Path(s["image_path"])
        if not path.exists():
            raise HTTPException(404, "Imagem não encontrada.")
        return FileResponse(path, media_type="image/jpeg")

    @app.put("/api/sheets/{sheet_id}")
    def update_sheet(sheet_id: int, body: SheetUpdate):
        fields: dict = {}
        with store.db() as conn:
            s = _sheet(conn, sheet_id)
            changed_content = False
            if body.answers is not None:
                answers = json.loads(s["answers_json"] or "{}")
                edited = set(json.loads(s["edited_json"] or "[]"))
                for k, v in body.answers.items():
                    if k not in answers:
                        raise HTTPException(422, f"Questão {k} não existe nesta folha.")
                    val = (v or "").strip().upper() or None
                    if val is not None and val not in VALID:
                        raise HTTPException(422, f"Resposta inválida na questão {k}.")
                    answers[k] = val
                    edited.add(k)
                fields.update(answers_json=json.dumps(answers), edited_json=json.dumps(sorted(edited)))
                changed_content = True
            if "exam_id" in body.model_fields_set and body.exam_id != s["exam_id"]:
                exam, _ = store.exam_with_questions(conn, body.exam_id)
                if body.exam_id and not exam:
                    raise HTTPException(404, "Avaliação não encontrada na cópia local.")
                fields.update(exam_id=body.exam_id, student_id=None)
                changed_content = True
            if "student_id" in body.model_fields_set:
                if body.student_id:
                    st = store.one(conn.execute("SELECT class_id FROM students WHERE id = ?", (body.student_id,)))
                    if not st:
                        raise HTTPException(404, "Aluno não encontrado na cópia local.")
                fields["student_id"] = body.student_id
                changed_content = True
            if changed_content:
                # Alterou depois de conferir/enviar: precisa conferir e enviar de novo.
                fields.update(confirmed=0, sent_at=None, sent_score=None)
            if body.confirmed is not None:
                fields["confirmed"] = int(body.confirmed)
            if fields:
                fields["updated_at"] = store.now_iso()
                cols = ", ".join(f"{k} = ?" for k in fields)
                conn.execute(f"UPDATE sheets SET {cols} WHERE id = ?", (*fields.values(), sheet_id))
        view = _full_view(sheet_id)
        if body.confirmed and view["status"] == "erro":
            with store.db() as conn:
                conn.execute("UPDATE sheets SET confirmed = 0 WHERE id = ?", (sheet_id,))
            raise HTTPException(409, "Resolva os erros da folha antes de marcá-la como conferida: "
                                + " ".join(view["problems"]))
        return view

    @app.post("/api/sheets/{sheet_id}/reread")
    def reread(sheet_id: int, body: RereadIn):
        with store.db() as conn:
            s = _sheet(conn, sheet_id)
        correcao.read_into_sheet(sheet_id, body.exam_id or s["exam_id"])
        return _full_view(sheet_id)

    # ------------------------------------------------------------ painel
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-store"})

    return app
