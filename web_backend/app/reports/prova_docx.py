"""Exporta a prova do editor (menu Provas) para .docx.

O cabeçalho vem do próprio modelo da escola (app/assets/modelo_prova.docx): só os campos
professor, turma/modalidade, data, componente e valor são preenchidos. O corpo da prova
(HTML do editor, já limitado a poucas tags) vira parágrafos, listas, tabelas e imagens do Word.
"""
from __future__ import annotations

import base64
import copy
import io
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt
from docx.text.paragraph import Paragraph
from lxml import html as lxml_html

TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "modelo_prova.docx"

BODY_FONT = "Times New Roman"
BODY_SIZE = 12
FONT_SIZES = {"1": 8, "2": 10, "3": 12, "4": 14, "5": 18, "6": 24, "7": 32}
PAGE_TEXT_WIDTH_MM = 210 - 2 * 12.7
COLUMN_GAP_MM = 12.7
ALIGN = {
    "align-left": WD_ALIGN_PARAGRAPH.LEFT, "align-center": WD_ALIGN_PARAGRAPH.CENTER,
    "align-right": WD_ALIGN_PARAGRAPH.RIGHT, "align-justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
}
IMG_WIDTH = {f"img-w{w}": w / 100 for w in (10, 20, 25, 30, 40, 50, 60, 70, 75, 80, 90, 100)}
BLOCK_TAGS = {"p", "div", "h1", "h2", "h3", "li", "blockquote"}


@dataclass
class ProvaHeader:
    teacher_name: str = ""
    class_label: str = ""
    subject: str = ""
    test_date: str | None = None      # ISO (AAAA-MM-DD)
    total_value: str = ""


# ---------------------------------------------------------------- cabeçalho
def _set_cell_text(cell, text: str) -> None:
    """Troca o texto da 1ª linha da célula mantendo a formatação do modelo."""
    par = cell.paragraphs[0]
    runs = par.runs
    if not runs:
        par.add_run(text)
        return
    runs[0].text = text
    for extra in runs[1:]:
        extra.text = ""


def _unique_cells(row):
    seen, cells = set(), []
    for cell in row.cells:
        if id(cell._tc) not in seen:
            seen.add(id(cell._tc))
            cells.append(cell)
    return cells


def _fill_header(doc, header: ProvaHeader) -> None:
    table = doc.tables[0]
    rows = [_unique_cells(r) for r in table.rows]
    year = date.today().year
    date_text = "Data: ___ / ___ / ______."
    if header.test_date:
        try:
            d = date.fromisoformat(header.test_date)
            year = d.year
            date_text = f"Data: {d.day:02d} / {d.month:02d} / {d.year}."
        except ValueError:
            pass
    value = header.total_value.strip()
    _set_cell_text(rows[1][1], f"Valor: {value} pontos." if value else "Valor: ______ pontos.")
    _set_cell_text(rows[3][0], header.class_label.strip() or "Série / Turma / Modalidade")
    _set_cell_text(rows[3][1], date_text)
    _set_cell_text(rows[4][0], f"Professor: {header.teacher_name.strip()}".rstrip())
    subject = header.subject.strip().upper()
    _set_cell_text(rows[6][0], f"AVALIAÇÃO DE {subject}".rstrip())
    _set_cell_text(rows[6][1], f"Tucumã – PA {year}")


def _clear_body(doc) -> None:
    """Remove o conteúdo de exemplo (01-, 02-, 03-) que fica depois da quebra de seção."""
    body = doc.element.body
    children = list(body.iterchildren())
    first_break = next(i for i, el in enumerate(children)
                       if el.tag == qn("w:p") and el.find(".//" + qn("w:sectPr")) is not None)
    for el in children[first_break + 1:]:
        if el.tag != qn("w:sectPr"):
            body.remove(el)


def _set_columns(doc, columns: int) -> None:
    sect = doc.element.body.find(qn("w:sectPr"))
    cols = sect.find(qn("w:cols"))
    if cols is None:
        cols = OxmlElement("w:cols")
        sect.append(cols)
    cols.set(qn("w:num"), str(columns))
    cols.set(qn("w:space"), str(int(COLUMN_GAP_MM / 25.4 * 1440)))


# ---------------------------------------------------------------- corpo
@dataclass
class Fmt:
    bold: bool = False
    italic: bool = False
    underline: bool = False
    sub: bool = False
    sup: bool = False
    size: int | None = None


def _classes(el) -> set[str]:
    return set((el.get("class") or "").split())


def _apply_fmt(run, fmt: Fmt) -> None:
    run.font.name = BODY_FONT
    rpr = run._element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.insert(0, fonts)
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        fonts.set(qn(attr), BODY_FONT)
    run.font.size = Pt(fmt.size or BODY_SIZE)
    run.bold = fmt.bold or None
    run.italic = fmt.italic or None
    run.underline = fmt.underline or None
    if fmt.sub:
        run.font.subscript = True
    if fmt.sup:
        run.font.superscript = True


def _image_stream(src: str):
    match = re.match(r"data:image/([a-zA-Z0-9.+-]+);base64,(.+)$", src or "", re.S)
    if not match:
        return None
    raw = base64.b64decode(match.group(2))
    kind = match.group(1).lower()
    if kind not in ("png", "jpeg", "jpg", "gif", "bmp"):
        from PIL import Image
        img = Image.open(io.BytesIO(raw))
        out = io.BytesIO()
        img.save(out, format="PNG")
        raw = out.getvalue()
    return io.BytesIO(raw)


class _Writer:
    def __init__(self, doc, column_width_mm: float):
        self.doc = doc
        self.col_mm = column_width_mm

    # -- parágrafos
    def new_par(self, container, el=None, prefix: str | None = None, indent_mm: float = 0):
        par = container.add_paragraph()
        pf = par.paragraph_format
        pf.space_after = Pt(2)
        pf.space_before = Pt(0)
        classes = _classes(el) if el is not None else set()
        for cls, align in ALIGN.items():
            if cls in classes:
                par.alignment = align
        if "q" in classes:
            pf.space_before = Pt(8)
        if "alt" in classes:
            indent_mm = max(indent_mm, 5)
        if "answer-line" in classes:
            self._answer_line(par)
        if indent_mm:
            pf.left_indent = Mm(indent_mm)
        if prefix:
            _apply_fmt(par.add_run(prefix), Fmt())
        return par

    @staticmethod
    def _answer_line(par) -> None:
        """Linha de resposta: borda inferior (e 'between', para várias linhas seguidas)."""
        pf = par.paragraph_format
        pf.space_before = Pt(0)
        pf.space_after = Pt(0)
        pf.line_spacing = Pt(18)
        ppr = par._p.get_or_add_pPr()
        borders = OxmlElement("w:pBdr")
        for side in ("bottom", "between"):
            b = OxmlElement(f"w:{side}")
            b.set(qn("w:val"), "single")
            b.set(qn("w:sz"), "4")
            b.set(qn("w:space"), "0")
            b.set(qn("w:color"), "808080")
            borders.append(b)
        ppr.append(borders)

    # -- inline
    def inline(self, par, el, fmt: Fmt) -> None:
        if el.text:
            _apply_fmt(par.add_run(el.text), fmt)
        for child in el:
            tag = child.tag if isinstance(child.tag, str) else ""
            sub = copy.copy(fmt)
            if tag in ("b", "strong"):
                sub.bold = True
            elif tag in ("i", "em"):
                sub.italic = True
            elif tag == "u":
                sub.underline = True
            elif tag == "sub":
                sub.sub = True
            elif tag == "sup":
                sub.sup = True
            elif tag == "font" and child.get("size") in FONT_SIZES:
                sub.size = FONT_SIZES[child.get("size")]
            if tag == "br":
                par.add_run().add_break()
            elif tag == "img":
                self.image(par, child)
            elif tag in BLOCK_TAGS or tag in ("ul", "ol", "table"):
                # bloco dentro de inline (HTML colado): trata o texto como inline
                self.inline(par, child, sub)
            else:
                self.inline(par, child, sub)
            if child.tail:
                _apply_fmt(par.add_run(child.tail), fmt)

    def image(self, par, el) -> None:
        stream = _image_stream(el.get("src", ""))
        if stream is None:
            return
        frac = next((v for k, v in IMG_WIDTH.items() if k in _classes(el)), 0.5)
        try:
            par.add_run().add_picture(stream, width=Mm(self.col_mm * frac))
        except Exception:  # imagem inválida: ignora em vez de derrubar a exportação
            return

    # -- blocos
    def blocks(self, container, root, indent_mm: float = 0) -> None:
        pending = None  # parágrafo aberto para texto solto
        if root.text and root.text.strip():
            pending = self.new_par(container, indent_mm=indent_mm)
            _apply_fmt(pending.add_run(root.text), Fmt())
        for el in root:
            tag = el.tag if isinstance(el.tag, str) else ""
            classes = _classes(el)
            if tag in ("ul", "ol"):
                pending = None
                self.list(container, el, ordered=(tag == "ol"), indent_mm=indent_mm)
            elif tag == "table":
                pending = None
                self.table(container, el)
            elif "page-break" in classes:
                pending = None
                container.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
            elif tag in BLOCK_TAGS:
                pending = None
                if any(isinstance(c.tag, str) and (c.tag in BLOCK_TAGS or c.tag in ("ul", "ol", "table"))
                       for c in el):
                    self.blocks(container, el, indent_mm)  # div que agrupa outros blocos
                else:
                    par = self.new_par(container, el, indent_mm=indent_mm)
                    self.inline(par, el, Fmt())
            else:
                if pending is None:
                    pending = self.new_par(container, indent_mm=indent_mm)
                wrapper = lxml_html.fragment_fromstring("<span></span>")
                wrapper.append(copy.deepcopy(el))
                wrapper[0].tail = None
                self.inline(pending, wrapper, Fmt())
            if el.tail and el.tail.strip():
                if pending is None:
                    pending = self.new_par(container, indent_mm=indent_mm)
                _apply_fmt(pending.add_run(el.tail), Fmt())

    def list(self, container, el, ordered: bool, indent_mm: float) -> None:
        n = 0
        for li in el:
            if not isinstance(li.tag, str) or li.tag != "li":
                continue
            n += 1
            prefix = f"{n}. " if ordered else "• "
            par = self.new_par(container, li, prefix=prefix, indent_mm=indent_mm + 6)
            par.paragraph_format.first_line_indent = Mm(-4)
            nested = [c for c in li if isinstance(c.tag, str) and c.tag in ("ul", "ol")]
            for c in nested:
                li.remove(c)
            self.inline(par, li, Fmt())
            for c in nested:
                self.list(container, c, ordered=(c.tag == "ol"), indent_mm=indent_mm + 6)

    def table(self, container, el) -> None:
        trs = [tr for tr in el.iter("tr")]
        if not trs:
            return
        ncols = max(len([c for c in tr if isinstance(c.tag, str) and c.tag in ("td", "th")]) for tr in trs)
        if ncols == 0:
            return
        table = container.add_table(rows=len(trs), cols=ncols)
        table.autofit = False
        _table_borders(table)
        cell_width = Mm(self.col_mm / ncols)
        for column in table.columns:
            column.width = cell_width
            for cell in column.cells:
                cell.width = cell_width
        for r, tr in enumerate(trs):
            cells = [c for c in tr if isinstance(c.tag, str) and c.tag in ("td", "th")]
            for c, td in enumerate(cells):
                cell = table.cell(r, c)
                cell._tc.remove(cell.paragraphs[0]._p)
                inner = _Writer(self.doc, self.col_mm / ncols)
                inner.blocks(cell, td)
                if not cell.paragraphs:
                    cell.add_paragraph()
                if td.tag == "th":
                    for run in (run for p in cell.paragraphs for run in p.runs):
                        run.bold = True
        container.add_paragraph()


def _table_borders(table) -> None:
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        b = OxmlElement(f"w:{side}")
        b.set(qn("w:val"), "single")
        b.set(qn("w:sz"), "4")
        b.set(qn("w:space"), "0")
        b.set(qn("w:color"), "auto")
        borders.append(b)
    tbl_pr.append(borders)


def _twips(mm: float) -> str:
    return str(int(round(mm / 25.4 * 1440)))


def _set_margins(sect, top_mm: float, bottom_mm: float) -> None:
    mar = sect.find(qn("w:pgMar"))
    if mar is None:
        mar = OxmlElement("w:pgMar")
        sect.append(mar)
    mar.set(qn("w:top"), _twips(top_mm))
    mar.set(qn("w:bottom"), _twips(bottom_mm))


def _apply_spacing(doc, spacing: dict) -> None:
    """Página 1 = seção do cabeçalho; demais páginas = seção do corpo (contínua)."""
    body = doc.element.body
    first = next(el for el in body.iterchildren()
                 if el.tag == qn("w:p") and el.find(".//" + qn("w:sectPr")) is not None)
    head_sect = first.find(".//" + qn("w:sectPr"))
    _set_margins(head_sect, spacing["p1_top"], spacing["p1_bottom"])
    _set_margins(body.find(qn("w:sectPr")), spacing["pn_top"], spacing["pn_bottom"])
    # espaço entre o cabeçalho e o conteúdo
    pf = Paragraph(first, doc._body).paragraph_format
    pf.space_after = Mm(spacing["p1_gap"])
    pf.space_before = Pt(0)


DEFAULT_SPACING = {"p1_top": 12.7, "p1_gap": 5.0, "p1_bottom": 12.7, "pn_top": 12.7, "pn_bottom": 12.7}


def build_prova_docx(header: ProvaHeader, content_html: str, columns: int = 1,
                     spacing: dict | None = None) -> bytes:
    doc = Document(str(TEMPLATE))
    _fill_header(doc, header)
    _clear_body(doc)
    _apply_spacing(doc, {**DEFAULT_SPACING, **(spacing or {})})
    columns = 2 if columns == 2 else 1
    _set_columns(doc, columns)
    col_mm = PAGE_TEXT_WIDTH_MM if columns == 1 else (PAGE_TEXT_WIDTH_MM - COLUMN_GAP_MM) / 2
    root = lxml_html.fragment_fromstring(content_html or "<p></p>", create_parent="div")
    _Writer(doc, col_mm).blocks(doc, root)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
