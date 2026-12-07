"""Limpa o HTML do editor de provas: só tags e classes conhecidas, imagens só em data:image."""
from __future__ import annotations

import html
import re

from lxml import etree
from lxml import html as lxml_html

ALLOWED_TAGS = {
    "p", "div", "br", "b", "strong", "i", "em", "u", "sub", "sup", "font", "span",
    "ul", "ol", "li", "h1", "h2", "h3", "blockquote", "img",
    "table", "thead", "tbody", "tr", "td", "th",
}
DROP_WITH_CONTENT = {"script", "style", "head", "title", "meta", "link", "iframe", "object", "embed",
                     "svg", "math", "template", "noscript", "button", "input", "select", "textarea", "form"}
ALLOWED_CLASSES = {
    "align-left", "align-center", "align-right", "align-justify",
    "img-w10", "img-w20", "img-w25", "img-w30", "img-w40", "img-w50", "img-w60", "img-w70", "img-w75", "img-w80", "img-w90", "img-w100",
    "q", "q-num", "alt", "answer-line", "page-break", "doc-table",
}
_DATA_IMG = re.compile(r"^data:image/(png|jpe?g|gif|webp|bmp);base64,[A-Za-z0-9+/=\s]+$")
MAX_HTML_BYTES = 15 * 1024 * 1024


def clean_html(raw: str) -> str:
    if not raw or not raw.strip():
        return ""
    if len(raw.encode("utf-8")) > MAX_HTML_BYTES:
        raise ValueError("A prova ficou grande demais (imagens muito pesadas). Reduza ou remova algumas imagens.")
    root = lxml_html.fragment_fromstring(raw, create_parent="div")
    for el in list(root.iter()):
        if el is root:
            continue
        if not isinstance(el.tag, str):  # comentários / instruções
            el.drop_tree() if el.getparent() is not None else None
            continue
        tag = el.tag.lower()
        if tag in DROP_WITH_CONTENT:
            el.drop_tree()
            continue
        if tag not in ALLOWED_TAGS:
            el.drop_tag()
            continue
        attrs = dict(el.attrib)
        el.attrib.clear()
        classes = [c for c in (attrs.get("class") or "").split() if c in ALLOWED_CLASSES]
        if classes:
            el.set("class", " ".join(classes))
        if tag == "img":
            src = attrs.get("src", "")
            if not _DATA_IMG.match(src):
                el.drop_tree()
                continue
            el.set("src", src)
            el.set("alt", (attrs.get("alt") or "")[:120])
        elif tag == "font" and attrs.get("size", "") in {"1", "2", "3", "4", "5", "6", "7"}:
            el.set("size", attrs["size"])
        elif tag in ("td", "th"):
            for key in ("colspan", "rowspan"):
                if attrs.get(key, "").isdigit():
                    el.set(key, attrs[key])
    parts = [html.escape(root.text, quote=False)] if root.text else []
    parts += [etree.tostring(child, encoding="unicode", method="html") for child in root]
    return "".join(parts)
