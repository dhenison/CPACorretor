"""Utilitários de download de arquivos."""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import quote

from fastapi.responses import Response


def safe_filename(text: str) -> str:
    base = re.sub(r"[^A-Za-z0-9À-ÿ._ -]", "", text).strip().replace(" ", "_")
    return base[:60] or "arquivo"


def ascii_filename(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode() or "arquivo"


def file_response(data: bytes, media_type: str, filename: str) -> Response:
    disp = f"attachment; filename=\"{ascii_filename(filename)}\"; filename*=UTF-8''{quote(filename)}"
    return Response(content=data, media_type=media_type, headers={"Content-Disposition": disp})
