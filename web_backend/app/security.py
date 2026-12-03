"""Proteção do servidor na rede local: PIN de acesso e limpeza de textos."""
from __future__ import annotations

import re
import secrets
import unicodedata

from fastapi import Depends, Header, HTTPException, status

from .auth import auth_claims
from .config import CLOUD, get_access_pin

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_TAGS = re.compile(r"<[^>]*>")
_SPACES = re.compile(r"\s+")


def clean_text(value: str | None, max_len: int = 120) -> str:
    """Remove tags HTML, caracteres de controle e sinais < > (defesa contra XSS)."""
    if value is None:
        return ""
    text = unicodedata.normalize("NFC", str(value))
    text = _TAGS.sub("", text)
    text = _CONTROL.sub(" ", text)
    text = text.replace("<", "").replace(">", "").replace("`", "'")
    text = _SPACES.sub(" ", text).strip()
    return text[:max_len]


def require_pin(x_cpa_pin: str | None = Header(default=None),
                claims: dict | None = Depends(auth_claims)) -> None:
    """Dependência FastAPI: PIN (modo local) ou login do professor (modo nuvem, via ``auth_claims``)."""
    if CLOUD:
        return
    expected = get_access_pin()
    if not x_cpa_pin or not secrets.compare_digest(x_cpa_pin.strip(), expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="PIN de acesso inválido. Confira o PIN exibido no terminal do servidor.")
