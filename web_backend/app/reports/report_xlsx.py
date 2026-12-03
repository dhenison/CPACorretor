"""Planilha .XLSX de notas (openpyxl) com cabeçalho CPA."""
from __future__ import annotations

import io
from datetime import datetime
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..config import LOGO_PATH, SCHOOL_CITY, SCHOOL_NAME
from .common import br_datetime, summary

GREEN = "123826"
ORANGE = "E87A1E"
SOFT = "E8EEEB"


def build_report_xlsx(exam: dict, students: list[dict]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Notas"
    thin = Side(style="thin", color="C9D3CE")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    has_subj = int(exam.get("subjective_count") or 0) > 0
    widths = [6, 14, 42, 10, 10, 12, 12, 18] if not has_subj else [6, 14, 40, 9, 8, 10, 11, 11, 12, 18]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    if LOGO_PATH.exists():
        logo = XLImage(str(LOGO_PATH))
        logo.width, logo.height = 58, 64
        ws.add_image(logo, "A1")
    ws.row_dimensions[1].height = 24
    ws.row_dimensions[2].height = 18
    ws.row_dimensions[3].height = 18

    ws.merge_cells("B1:H1")
    ws["B1"] = SCHOOL_NAME.upper() + f" — {SCHOOL_CITY}"
    ws["B1"].font = Font(bold=True, size=14, color=GREEN)
    ws.merge_cells("B2:H2")
    extra = [exam.get("subject"), exam.get("teacher_name") and f"Prof. {exam['teacher_name']}"]
    if exam.get("exam_date"):
        y, m, d = exam["exam_date"].split("-")
        extra.append(f"{d}/{m}/{y}")
    ws["B2"] = " · ".join([f"Avaliação: {exam['title']}", *[x for x in extra if x]])
    ws["B2"].font = Font(bold=True, size=12)
    ws.merge_cells("B3:H3")
    ws["B3"] = (f"Turma: {exam['class_name']} ({exam['class_segment']})   ·   "
                f"Questões: {exam['question_count']}"
                + (f" objetivas + {exam['subjective_count']} subjetivas" if has_subj else "")
                + f"   ·   Valor: {Decimal(exam.get('exam_total') or exam['total_points']):.2f} pts")
    ws["B3"].font = Font(size=10, color="52665C")

    header_row = 5
    headers = ["Nº", "Matrícula", "Aluno", "Acertos", "Erros", "Em branco", "Nota", "Corrigida em"]
    if has_subj:
        headers = ["Nº", "Matrícula", "Aluno", "Acertos", "Erros", "Em branco", "Objetiva", "Subjetiva",
                   "Nota final", "Corrigida em"]
    nota_col = headers.index("Nota final" if has_subj else "Nota") + 1
    for col, text in enumerate(headers, start=1):
        cell = ws.cell(row=header_row, column=col, value=text)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=GREEN)
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border

    for idx, s in enumerate(students, start=1):
        r = header_row + idx
        graded = bool(s.get("graded_id"))
        values = [
            idx, s["student_code"], s["full_name"],
            s["correct_count"] if graded else None,
            s["wrong_count"] if graded else None,
            s["blank_count"] if graded else None,
            float(Decimal(s["final_score"])) if graded else "Pendente",
            br_datetime(s["graded_at"]) if graded else "",
        ]
        if has_subj:
            subj = s.get("subjective_score")
            values[6:7] = [
                float(Decimal(s["objective_score"])) if graded else None,
                float(Decimal(subj)) if subj is not None else None,
                float(Decimal(s["final_score"])) if graded else "Pendente",
            ]
        for col, v in enumerate(values, start=1):
            cell = ws.cell(row=r, column=col, value=v)
            cell.border = border
            cell.alignment = Alignment(horizontal="left" if col == 3 else "center")
            if idx % 2 == 0:
                cell.fill = PatternFill("solid", fgColor=SOFT)
        if has_subj:
            for col in (7, 8):
                ws.cell(row=r, column=col).number_format = "0.00"
        nota = ws.cell(row=r, column=nota_col)
        if graded:
            nota.number_format = "0.00"
            nota.font = Font(bold=True, color=GREEN)
        else:
            nota.font = Font(italic=True, color=ORANGE)

    stats = summary(students)
    r = header_row + len(students) + 2
    ws.cell(row=r, column=3, value="Média da turma").font = Font(bold=True)
    if stats["average"] is not None:
        c = ws.cell(row=r, column=nota_col, value=float(stats["average"]))
        c.number_format = "0.00"
        c.font = Font(bold=True, color=GREEN)
    ws.cell(row=r + 1, column=3, value=f"Corrigidas: {stats['graded']} de {stats['total']} alunos")
    ws.cell(row=r + 2, column=3,
            value=f"Emitido em {datetime.now().strftime('%d/%m/%Y %H:%M')} — CPA Gabarito").font = Font(
        size=9, color="52665C")

    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)
    ws.print_title_rows = f"{header_row}:{header_row}"
    ws.page_setup.orientation = "portrait"
    ws.page_setup.fitToWidth = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToHeight = 0

    # Aba com as respostas detalhadas
    det = wb.create_sheet("Respostas")
    det.cell(row=1, column=1, value="Aluno").font = Font(bold=True, color="FFFFFF")
    det.cell(row=1, column=1).fill = PatternFill("solid", fgColor=GREEN)
    det.column_dimensions["A"].width = 40
    key = {q["question_number"]: q["correct_option"] for q in exam["questions"]}
    for q in range(1, exam["question_count"] + 1):
        c = det.cell(row=1, column=q + 1, value=f"Q{q} ({key.get(q, '')})")
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=GREEN)
        c.alignment = Alignment(horizontal="center")
        det.column_dimensions[get_column_letter(q + 1)].width = 8
    for i, s in enumerate(students, start=2):
        det.cell(row=i, column=1, value=s["full_name"])
        answers = s.get("answers") or {}
        for q in range(1, exam["question_count"] + 1):
            a = answers.get(str(q))
            txt = "—" if a is None else ("Múlt." if a == "*" else a)
            cell = det.cell(row=i, column=q + 1, value=txt if s.get("graded_id") else "")
            cell.alignment = Alignment(horizontal="center")
            if s.get("graded_id"):
                cell.font = Font(bold=True, color=GREEN if a == key.get(q) else "B3261E")
    det.freeze_panes = "B2"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
