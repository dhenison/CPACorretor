"""Rotas de sistema: saúde, login por PIN, informações de rede e sincronização do app."""
from __future__ import annotations

import secrets
import socket
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from ..config import APP_NAME, APP_VERSION, CLOUD, SCHOOL_CITY, SCHOOL_NAME, get_access_pin
from ..database import get_db, now_iso, one, rows
from ..schemas import PinIn
from ..security import require_pin

router = APIRouter(prefix="/api", tags=["Sistema"])


def local_ips() -> list[str]:
    """IPs IPv4 da máquina na rede local (Wi-Fi/cabo)."""
    ips: list[str] = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ips.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in ips and not ip.startswith("127."):
                ips.append(ip)
    except OSError:
        pass
    return ips or ["127.0.0.1"]


@router.get("/health")
def health():
    return {"status": "ok", "app": APP_NAME, "version": APP_VERSION, "school": SCHOOL_NAME,
            "city": SCHOOL_CITY, "time": now_iso(), "mode": "cloud" if CLOUD else "local"}


@router.post("/auth/login")
def login(body: PinIn):
    if CLOUD:
        raise HTTPException(404, "Na versão online, entre com e-mail e senha.")
    if not secrets.compare_digest(body.pin.strip(), get_access_pin()):
        raise HTTPException(401, "PIN incorreto.")
    return {"ok": True}


def _public_url(request: Request) -> str:
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    host = request.headers.get("x-forwarded-host", request.headers.get("host", request.url.netloc))
    return f"{proto}://{host}"


@router.get("/server-info", dependencies=[Depends(require_pin)])
def server_info(request: Request):
    import os

    from ..config import DB_PATH
    if CLOUD:
        return {"mode": "cloud", "url": _public_url(request), "ips": [], "port": None}
    return {"mode": "local", "ips": local_ips(), "port": int(os.environ.get("CPA_PORT", "8000")), "db_path": str(DB_PATH)}


@router.get("/server-info/qr.svg", dependencies=[Depends(require_pin)])
def server_qr(request: Request, ip: str | None = None):
    """QR Code com o endereço do painel na rede local (sem o PIN, por segurança)."""
    import ipaddress
    import os

    from reportlab.graphics import renderSVG
    from reportlab.graphics.barcode.qr import QrCodeWidget
    from reportlab.graphics.shapes import Drawing

    if CLOUD:
        url = _public_url(request)
    else:
        ips = local_ips()
        target = ip if ip in ips else ips[0]
        ipaddress.ip_address(target)
        url = f"http://{target}:{int(os.environ.get('CPA_PORT', '8000'))}"
    widget = QrCodeWidget(url, barLevel="M", barBorder=2)
    x1, y1, x2, y2 = widget.getBounds()
    size = 240
    d = Drawing(size, size, transform=[size / (x2 - x1), 0, 0, size / (y2 - y1), 0, 0])
    d.add(widget)
    return Response(renderSVG.drawToString(d), media_type="image/svg+xml",
                    headers={"Cache-Control": "no-store"})


@router.get("/stats", dependencies=[Depends(require_pin)])
def stats(conn: sqlite3.Connection = Depends(get_db)):
    def count(sql: str) -> int:
        return one(conn.execute(sql))["n"]
    return {
        "classes": count("SELECT COUNT(*) AS n FROM classes"),
        "students": count("SELECT COUNT(*) AS n FROM students"),
        "exams": count("SELECT COUNT(*) AS n FROM exams"),
        "graded": count("SELECT COUNT(*) AS n FROM graded_exams"),
    }


@router.get("/sync/package", dependencies=[Depends(require_pin)])
def sync_package(conn: sqlite3.Connection = Depends(get_db)):
    """Pacote completo para o app Android (online ou salvo como .JSON offline)."""
    classes = rows(conn.execute("SELECT id, segment, name, created_at FROM classes ORDER BY segment, name"))
    students = rows(conn.execute(
        "SELECT id, student_code, full_name, class_id, created_at FROM students ORDER BY full_name"))
    exams = rows(conn.execute(
        "SELECT e.id, e.title, e.class_id, c.name AS class_name, e.question_count, e.total_points, "
        "e.teacher_name, e.subject, e.exam_date, e.created_at, e.updated_at FROM exams e JOIN classes c ON c.id = e.class_id ORDER BY e.id DESC"))
    questions = rows(conn.execute(
        "SELECT exam_id, question_number, correct_option, points FROM exam_questions "
        "ORDER BY exam_id, question_number"))
    by_exam: dict[int, list] = {}
    for q in questions:
        by_exam.setdefault(q.pop("exam_id"), []).append(q)
    for e in exams:
        e["questions"] = by_exam.get(e["id"], [])
    graded = rows(conn.execute(
        "SELECT exam_id, student_id, correct_count, wrong_count, blank_count, final_score, graded_at "
        "FROM graded_exams"))
    return {"format": "cpa-gabarito/1", "generated_at": now_iso(), "school": SCHOOL_NAME,
            "classes": classes, "students": students, "exams": exams, "graded": graded}
