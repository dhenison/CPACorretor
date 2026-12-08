"""Planilha .XLSX dos alunos (Nome Completo, Foto e Código do aluno), com a foto dentro da célula."""
from __future__ import annotations

import io
from datetime import datetime

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..config import SCHOOL_CITY, SCHOOL_NAME

GREEN = "123826"
SOFT = "E8EEEB"
PHOTO_PX = 72          # lado da miniatura na planilha (px)
ROW_PT = 58            # altura da linha com foto (pt)


def _thumb_png(data: bytes) -> io.BytesIO | None:
    """Reduz a foto para caber na célula (a planilha fica leve mesmo com a turma inteira)."""
    try:
        from PIL import Image, ImageOps
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
        side = min(img.size)
        left, top = (img.width - side) // 2, max(0, int((img.height - side) * 0.3))
        img = img.crop((left, top, left + side, top + side)).resize((PHOTO_PX * 2, PHOTO_PX * 2))
        out = io.BytesIO()
        img.save(out, "JPEG", quality=80)
        out.seek(0)
        return out
    except Exception:  # noqa: BLE001 - foto ilegível não pode derrubar a planilha
        return None


def build_alunos_xlsx(students: list[dict], title: str) -> bytes:
    """students: full_name, code, birth_date (AAAA-MM-DD), class_name, class_segment, file_name, image (bytes|None)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Alunos"
    thin = Side(style="thin", color="C9D3CE")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left = Alignment(vertical="center", wrap_text=True)

    headers = ["Nº", "Nome Completo", "Foto", "Código do aluno", "Data de nascimento", "Turma", "Arquivo da foto"]
    widths = [6, 40, 13, 30, 16, 32, 32]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    ws.merge_cells("A1:G1")
    ws["A1"] = f"{SCHOOL_NAME.upper()} — {SCHOOL_CITY}"
    ws["A1"].font = Font(bold=True, size=14, color=GREEN)
    ws.merge_cells("A2:G2")
    with_photo = sum(1 for s in students if s.get("file_name"))
    ws["A2"] = (f"{title}   ·   {len(students)} aluno(s), {with_photo} com foto   ·   "
                f"Gerada em {datetime.now():%d/%m/%Y %H:%M}")
    ws["A2"].font = Font(size=10, color="52665C")

    header_row = 4
    for col, text in enumerate(headers, start=1):
        cell = ws.cell(row=header_row, column=col, value=text)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=GREEN)
        cell.alignment = center
        cell.border = border
    ws.row_dimensions[header_row].height = 22

    for idx, s in enumerate(students, start=1):
        r = header_row + idx
        birth = s.get("birth_date") or ""
        if len(birth) == 10 and birth[4] == "-":
            birth = f"{birth[8:10]}/{birth[5:7]}/{birth[0:4]}"
        turma = s.get("class_name") or ""
        if s.get("class_segment"):
            turma = f"{turma} ({s['class_segment']})"
        values = [idx, s["full_name"], None,
                  s.get("code") or "Falta a data de nascimento",
                  birth or "—", turma, s.get("file_name") or "Sem foto"]
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=r, column=col, value=value)
            cell.border = border
            cell.alignment = left if col in (2, 4, 6, 7) else center
            if idx % 2 == 0:
                cell.fill = PatternFill("solid", fgColor=SOFT)
        if not s.get("code"):
            ws.cell(row=r, column=4).font = Font(italic=True, color="B4531A")
        ws.row_dimensions[r].height = ROW_PT
        pic = _thumb_png(s["image"]) if s.get("image") else None
        if pic:
            img = XLImage(pic)
            img.width = img.height = PHOTO_PX
            ws.add_image(img, f"C{r}")
        else:
            cell = ws.cell(row=r, column=3, value="Sem foto")
            cell.font = Font(italic=True, color="8A9A92", size=9)

    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)
    ws.print_title_rows = f"{header_row}:{header_row}"
    ws.auto_filter.ref = f"A{header_row}:G{header_row + max(len(students), 1)}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
