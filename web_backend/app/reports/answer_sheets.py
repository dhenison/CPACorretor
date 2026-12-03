"""Gerador dos Cartões-Resposta A4 (1 por aluno) com reportlab.

Todas as posições vêm de ``app.omr.layout`` para manter o cartão impresso
idêntico ao que os leitores ópticos (Python e Kotlin) esperam.
"""
from __future__ import annotations

import io
import json
from dataclasses import dataclass

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import HexColor, black, white
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from ..config import LOGO_PATH, PARTNER_LOGO_DIR, PARTNER_LOGO_FILES
from ..omr import layout as L

SCHOOL_NAME = "COLÉGIO PROF. AFONSO"
SCHOOL_CITY = "Tucumã – PA"
GREEN = HexColor("#123826")
ORANGE = HexColor("#E87A1E")
LETTER_GRAY = HexColor("#8A8A8A")
BOX_GRAY = HexColor("#EDEFEE")


@dataclass(frozen=True)
class CardData:
    exam_id: int
    exam_title: str
    class_name: str
    question_count: int
    student_id: int
    student_name: str
    student_code: str
    teacher_name: str = ""
    subject: str = ""
    exam_date: str = ""          # ISO (AAAA-MM-DD); vazio = linha para preencher à mão
    total_points: str = ""       # valor da avaliação, mostrado no quadro da nota


def qr_payload(exam_id: int, student_id: int) -> str:
    return json.dumps({"exam_id": exam_id, "student_id": student_id}, separators=(",", ":"))


def _y(y_mm: float) -> float:
    """Converte y do cartão (de cima para baixo, mm) para o reportlab (pt)."""
    return (L.PAGE_H_MM - y_mm) * mm


def _fit_text(c: Canvas, text: str, font: str, size: float, max_w_pt: float) -> float:
    while size > 6 and c.stringWidth(text, font, size) > max_w_pt:
        size -= 0.5
    return size


def _draw_fiducials(c: Canvas) -> None:
    half = L.FIDUCIAL_SIZE_MM / 2.0
    c.setFillColor(black)
    for cx, cy in L.FIDUCIAL_CENTERS_MM.values():
        c.rect((cx - half) * mm, _y(cy + half), L.FIDUCIAL_SIZE_MM * mm, L.FIDUCIAL_SIZE_MM * mm,
               stroke=0, fill=1)


def _draw_header(c: Canvas, card: CardData, logo: ImageReader | None) -> None:
    lx, ly, lw, lh = L.LOGO_BOX_MM
    if logo is not None:
        c.drawImage(logo, lx * mm, _y(ly + lh), lw * mm, lh * mm,
                    preserveAspectRatio=True, anchor="c", mask="auto")
    else:
        c.setFillColor(GREEN)
        c.roundRect(lx * mm, _y(ly + lh), lw * mm, lh * mm, 3 * mm, stroke=0, fill=1)
        c.setFillColor(ORANGE)
        c.setFont("Helvetica-Bold", 14)
        c.drawCentredString((lx + lw / 2) * mm, _y(ly + lh / 2 + 2), "CPA")

    text_x = 50 * mm
    max_w = (L.QR_BOX_MM[0] - 52) * mm
    c.setFillColor(GREEN)
    c.setFont("Helvetica-Bold", 12)
    c.drawString(text_x, _y(26), SCHOOL_NAME)
    c.setFillColor(HexColor("#52665C"))
    c.setFont("Helvetica", 8.5)
    c.drawString(text_x, _y(31), SCHOOL_CITY + "  ·  Cartão-Resposta")

    title = card.exam_title.upper()
    size = _fit_text(c, title, "Helvetica-Bold", 15, max_w)
    c.setFillColor(black)
    c.setFont("Helvetica-Bold", size)
    c.drawString(text_x, _y(40), title)

    qx, qy, qw, qh = L.QR_BOX_MM
    widget = QrCodeWidget(qr_payload(card.exam_id, card.student_id), barLevel="M", barBorder=2)
    x1, y1, x2, y2 = widget.getBounds()
    d = Drawing(qw * mm, qh * mm, transform=[qw * mm / (x2 - x1), 0, 0, qh * mm / (y2 - y1), 0, 0])
    d.add(widget)
    renderPDF.draw(d, c, qx * mm, _y(qy + qh))

    _draw_identification(c, card)
    _draw_grade_box(c, card)


def _br_date(iso: str) -> str:
    try:
        y, m, d = iso.split("-")
        return f"{int(d):02d}/{int(m):02d}/{int(y):04d}"
    except ValueError:
        return ""


def _br_points(value: str) -> str:
    try:
        return f"{float(value):.2f}".replace(".", ",")
    except (TypeError, ValueError):
        return ""


def _label_value(c: Canvas, x_mm: float, y_mm: float, label: str, value: str, end_mm: float) -> None:
    """Rótulo em negrito + valor (ou linha em branco) até ``end_mm``."""
    c.setFillColor(black)
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(x_mm * mm, _y(y_mm), label)
    vx = x_mm + c.stringWidth(label, "Helvetica-Bold", 9.5) / mm + 1.5
    c.setLineWidth(0.4)
    c.setStrokeColor(HexColor("#9AA59F"))
    c.line(vx * mm, _y(y_mm + 1.1), end_mm * mm, _y(y_mm + 1.1))
    c.setStrokeColor(black)
    if value:
        size = _fit_text(c, value, "Helvetica", 10, (end_mm - vx - 1) * mm)
        c.setFont("Helvetica", size)
        c.drawString((vx + 0.5) * mm, _y(y_mm), value)


def _draw_identification(c: Canvas, card: CardData) -> None:
    right = L.GRADE_BOX_MM[0] - 4
    r1, r2, r3 = L.ID_ROWS_Y_MM
    _label_value(c, 20, r1, "Aluno(a):", card.student_name, right)
    _label_value(c, 20, r2, "Turma:", card.class_name, 70)
    _label_value(c, 73, r2, "Nº:", card.student_code, 95)
    _label_value(c, 98, r2, "Data:", _br_date(card.exam_date), right)
    if not card.exam_date:
        c.setFillColor(HexColor("#9AA59F"))
        c.setFont("Helvetica", 9)
        c.drawString(115 * mm, _y(r2), "/        /")
    _label_value(c, 20, r3, "Professor(a):", card.teacher_name, 82)
    _label_value(c, 85, r3, "Componente Curricular:", card.subject, right)


def _draw_grade_box(c: Canvas, card: CardData) -> None:
    """Quadro para o professor escrever a nota à mão (fora da área de leitura óptica)."""
    bx, by, bw, bh = L.GRADE_BOX_MM
    c.setStrokeColor(GREEN)
    c.setLineWidth(1.0)
    c.roundRect(bx * mm, _y(by + bh), bw * mm, bh * mm, 2 * mm, stroke=1, fill=0)
    c.setFillColor(GREEN)
    c.roundRect(bx * mm, _y(by + 5), bw * mm, 5 * mm, 2 * mm, stroke=0, fill=1)
    c.rect(bx * mm, _y(by + 5), bw * mm, 2.5 * mm, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont("Helvetica-Bold", 8.5)
    c.drawCentredString((bx + bw / 2) * mm, _y(by + 3.6), "NOTA")
    pts = _br_points(card.total_points)
    if pts:
        c.setFillColor(HexColor("#52665C"))
        c.setFont("Helvetica", 7)
        c.drawRightString((bx + bw - 1.8) * mm, _y(by + bh - 1.6), f"Valor: {pts}")
    c.setStrokeColor(black)


def _draw_instructions(c: Canvas) -> None:
    bx, by, bw, bh = L.INSTRUCTIONS_BOX_MM
    c.setFillColor(BOX_GRAY)
    c.roundRect(bx * mm, _y(by + bh), bw * mm, bh * mm, 2 * mm, stroke=0, fill=1)
    c.setFillColor(black)
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString((bx + 3) * mm, _y(by + 5.0), "Instruções:")
    c.setFont("Helvetica", 8.5)
    c.drawString((bx + 20) * mm, _y(by + 5.0),
                 "Use caneta preta ou azul. Preencha completamente o círculo da sua resposta.")
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString((bx + 3) * mm, _y(by + 11), "Exemplo:")
    c.circle((bx + 20) * mm, _y(by + 10.2), 1.8 * mm, stroke=0, fill=1)
    c.drawString((bx + 32) * mm, _y(by + 11), "Não marque:")
    c.setFont("Helvetica", 8.5)
    c.drawString((bx + 52) * mm, _y(by + 11), "com X, risco, meio círculo ou duas opções na mesma questão.")


def _draw_grid(c: Canvas, grid: L.GridGeometry) -> None:
    r = L.BUBBLE_RADIUS_MM * mm
    for q in range(1, grid.question_count + 1):
        nx, ny = grid.number_anchor(q)
        c.setFillColor(black)
        c.setFont("Helvetica-Bold", 10.5)
        c.drawRightString(nx * mm, _y(ny) - 3.6, f"{q:02d}")
        for o, letter in enumerate(L.OPTIONS):
            cx, cy = grid.bubble_center(q, o)
            c.setStrokeColor(black)
            c.setLineWidth(0.9)
            c.setFillColor(white)
            c.circle(cx * mm, _y(cy), r, stroke=1, fill=1)
            c.setFillColor(LETTER_GRAY)
            c.setFont("Helvetica-Bold", 6.5)
            c.drawCentredString(cx * mm, _y(cy) - 2.3, letter)

    c.setStrokeColor(black)
    c.setLineWidth(0.8)
    for sx in grid.separators_x():
        c.line(sx * mm, _y(L.GRID_TOP_MM - 2), sx * mm, _y(grid.grid_bottom + 2))


def _draw_partner_logos(c: Canvas, logos: list[ImageReader]) -> None:
    """Logos das parcerias da escola, centralizadas entre os marcadores inferiores."""
    if not logos:
        return
    height = L.PARTNER_LOGO_HEIGHT_MM
    left, right = L.PARTNER_LOGO_X_RANGE_MM
    widths = []
    for img in logos:
        iw, ih = img.getSize()
        widths.append(height * iw / ih)
    gap_min = 4.0
    total = sum(widths)
    scale = min(1.0, (right - left - gap_min * (len(logos) - 1)) / total)
    widths = [w * scale for w in widths]
    h = height * scale
    gap = (right - left - sum(widths)) / (len(logos) + 1) if len(logos) > 1 else 0
    gap = max(gap_min, min(gap, 10.0))
    used = sum(widths) + gap * (len(logos) - 1)
    x = left + (right - left - used) / 2
    top = L.PARTNER_LOGO_TOP_MM + (height - h) / 2
    for img, w in zip(logos, widths):
        c.drawImage(img, x * mm, _y(top + h), width=w * mm, height=h * mm, mask="auto")
        x += w + gap


def _draw_footer(c: Canvas, card: CardData, partner_logos: list[ImageReader]) -> None:
    c.setStrokeColor(black)
    c.setLineWidth(0.7)
    c.setDash(2, 2)
    c.line(22 * mm, _y(L.OPTICAL_LINE_Y_MM), 188 * mm, _y(L.OPTICAL_LINE_Y_MM))
    c.setDash()
    _draw_partner_logos(c, partner_logos)
    c.setFillColor(HexColor("#52665C"))
    c.setFont("Helvetica", 6)
    c.drawCentredString(105 * mm, _y(290.6),
                        f"CPA Gabarito · Avaliação #{card.exam_id} · Aluno #{card.student_id} · "
                        f"{card.question_count} questões")


def draw_card(c: Canvas, card: CardData, logo: ImageReader | None,
              partner_logos: list[ImageReader] | None = None) -> None:
    grid = L.grid_for(card.question_count)
    _draw_fiducials(c)
    _draw_header(c, card, logo)
    _draw_instructions(c)
    _draw_grid(c, grid)
    _draw_footer(c, card, partner_logos or [])


def load_logo() -> ImageReader | None:
    try:
        return ImageReader(str(LOGO_PATH)) if LOGO_PATH.exists() else None
    except OSError:
        return None


def load_partner_logos() -> list[ImageReader]:
    """Carrega as logos de static/img/parceiros na ordem definida em PARTNER_LOGO_FILES."""
    logos: list[ImageReader] = []
    for name in PARTNER_LOGO_FILES:
        path = PARTNER_LOGO_DIR / name
        if not path.exists():
            continue
        try:
            logos.append(ImageReader(str(path)))
        except OSError:
            continue
    return logos


def build_answer_sheets_pdf(cards: list[CardData], title: str) -> bytes:
    buf = io.BytesIO()
    c = Canvas(buf, pagesize=(L.PAGE_W_MM * mm, L.PAGE_H_MM * mm))
    c.setTitle(title)
    c.setAuthor("Colégio Prof. Afonso — CPA Gabarito")
    logo = load_logo()
    partner_logos = load_partner_logos()
    for card in cards:
        draw_card(c, card, logo, partner_logos)
        c.showPage()
    c.save()
    return buf.getvalue()
