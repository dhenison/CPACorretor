"""Relatório oficial de notas em PDF (reportlab/platypus)."""
from __future__ import annotations

import io
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..config import LOGO_PATH, SCHOOL_CITY, SCHOOL_NAME
from .common import br_datetime, br_number, summary

GREEN = colors.HexColor("#123826")
ORANGE = colors.HexColor("#E87A1E")
SOFT = colors.HexColor("#E8EEEB")
MUTED = colors.HexColor("#52665C")


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(MUTED)
    canvas.drawString(18 * mm, 10 * mm, f"{SCHOOL_NAME} — {SCHOOL_CITY} · CPA Gabarito & Correção OMR")
    canvas.drawRightString(192 * mm, 10 * mm, f"Página {doc.page}")
    canvas.setStrokeColor(ORANGE)
    canvas.setLineWidth(1.2)
    canvas.line(18 * mm, 13 * mm, 192 * mm, 13 * mm)
    canvas.restoreState()


def br_day(iso: str | None) -> str:
    try:
        y, m, d = str(iso).split("-")
        return f"{d}/{m}/{y}"
    except ValueError:
        return "—"


def build_report_pdf(exam: dict, students: list[dict]) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=14 * mm, bottomMargin=20 * mm,
                            title=f"Relatório de Notas — {exam['title']}", author=SCHOOL_NAME)
    ss = getSampleStyleSheet()
    h_school = ParagraphStyle("school", parent=ss["Title"], fontSize=15, textColor=GREEN,
                              alignment=0, spaceAfter=1, leading=18)
    h_sub = ParagraphStyle("sub", parent=ss["Normal"], fontSize=9, textColor=MUTED, leading=12)
    h_title = ParagraphStyle("title", parent=ss["Heading2"], fontSize=13, textColor=colors.black,
                             spaceBefore=2, spaceAfter=2)
    cell = ParagraphStyle("cell", parent=ss["Normal"], fontSize=9, leading=11)
    center = ParagraphStyle("center", parent=cell, alignment=TA_CENTER)

    logo = Image(str(LOGO_PATH), width=20 * mm, height=22 * mm) if LOGO_PATH.exists() else Spacer(20 * mm, 22 * mm)
    head = Table([[logo, [
        Paragraph(escape(SCHOOL_NAME.upper()), h_school),
        Paragraph(escape(f"{SCHOOL_CITY} · Relatório Oficial de Notas"), h_sub),
        Paragraph(escape(exam["title"]), h_title),
    ]]], colWidths=[24 * mm, 150 * mm])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                              ("LEFTPADDING", (0, 0), (-1, -1), 0)]))

    stats = summary(students)
    has_subj = int(exam.get("subjective_count") or 0) > 0
    info = Table([
        ["Turma", f"{exam['class_name']} — {exam['class_segment']}", "Questões",
         f"{exam['question_count']} objetivas" + (f" + {exam['subjective_count']} subjetivas" if has_subj else "")],
        ["Valor da prova", f"{br_number(exam.get('exam_total') or exam['total_points'])} pts"
         + (f" (objetiva {br_number(exam['total_points'])} + subjetiva {br_number(exam['subjective_max'])})"
            if has_subj else ""), "Média da turma", br_number(stats["average"])],
        ["Corrigidas", f"{stats['graded']} de {stats['total']} alunos", "Emissão",
         datetime.now().strftime("%d/%m/%Y %H:%M")],
        ["Professor(a)", exam.get("teacher_name") or "—", "Componente", exam.get("subject") or "—"],
        ["Data da avaliação", br_day(exam.get("exam_date")), "", ""],
    ], colWidths=[30 * mm, 70 * mm, 32 * mm, 42 * mm])
    info.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), "Helvetica", 9),
        ("FONT", (0, 0), (0, -1), "Helvetica-Bold", 9),
        ("FONT", (2, 0), (2, -1), "Helvetica-Bold", 9),
        ("BACKGROUND", (0, 0), (-1, -1), SOFT),
        ("TEXTCOLOR", (0, 0), (0, -1), GREEN),
        ("TEXTCOLOR", (2, 0), (2, -1), GREEN),
        ("BOX", (0, 0), (-1, -1), 0.6, GREEN),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))

    head_row = ["Nº", "Matrícula", "Aluno", "Acertos", "Erros"]
    head_row += ["Objetiva", "Subjetiva", "Nota final"] if has_subj else ["Nota"]
    data = [head_row]
    for i, s in enumerate(students, start=1):
        graded = bool(s.get("graded_id"))
        final = Paragraph(f"<b>{br_number(s['final_score'])}</b>" if graded
                          else "<font color='#E87A1E'><i>Pendente</i></font>", center)
        row = [str(i), s["student_code"], Paragraph(escape(s["full_name"]), cell),
               str(s["correct_count"]) if graded else "—",
               str(s["wrong_count"]) if graded else "—"]
        if has_subj:
            subj = s.get("subjective_score")
            row += [br_number(s["objective_score"]) if graded else "—",
                    br_number(subj) if subj is not None else "—", final]
        else:
            row.append(final)
        data.append(row)
    widths = [10, 24, 88, 17, 15, 20] if not has_subj else [9, 21, 66, 15, 13, 17, 17, 20]
    table = Table(data, colWidths=[w * mm for w in widths], repeatRows=1)
    style = [
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9),
        ("FONT", (0, 1), (-1, -1), "Helvetica", 9),
        ("BACKGROUND", (0, 0), (-1, 0), GREEN),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("ALIGN", (2, 1), (2, -1), "LEFT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#C9D3CE")),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    for r in range(2, len(data), 2):
        style.append(("BACKGROUND", (0, r), (-1, r), SOFT))
    table.setStyle(TableStyle(style))

    sign = Table([["", ""], ["Professor(a) responsável", "Coordenação Pedagógica"]],
                 colWidths=[80 * mm, 80 * mm], rowHeights=[16 * mm, 6 * mm])
    sign.setStyle(TableStyle([
        ("LINEABOVE", (0, 1), (0, 1), 0.8, colors.black),
        ("LINEABOVE", (1, 1), (1, 1), 0.8, colors.black),
        ("FONT", (0, 1), (-1, 1), "Helvetica", 9),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))

    story = [head, Spacer(1, 4 * mm), info, Spacer(1, 6 * mm), table, Spacer(1, 16 * mm), sign]
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue()

