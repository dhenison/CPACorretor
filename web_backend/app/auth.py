"""Login dos professores no modo nuvem (Supabase Auth).

No modo local (SQLite, sem internet) nada disto é usado: o acesso continua pelo PIN.
"""
from __future__ import annotations

import time
from threading import Lock

from fastapi import Header, HTTPException

from .config import CLOUD, SUPABASE_ANON_KEY, SUPABASE_SERVICE_ROLE_KEY, SUPABASE_URL

_CACHE: dict[str, tuple[float, dict]] = {}
_LOCK = Lock()
_TTL = 120.0


class AuthError(HTTPException):
    def __init__(self, detail: str, status: int = 401):
        super().__init__(status_code=status, detail=detail)


def _http():
    import httpx
    return httpx.Client(base_url=SUPABASE_URL, timeout=15.0)


def _check_config(service: bool = False) -> None:
    if not SUPABASE_URL or not SUPABASE_ANON_KEY or (service and not SUPABASE_SERVICE_ROLE_KEY):
        raise HTTPException(500, "Servidor sem configuração do Supabase (variáveis SUPABASE_*).")


def _error_text(resp) -> str:
    try:
        data = resp.json()
    except ValueError:
        return resp.text[:200]
    return str(data.get("msg") or data.get("error_description") or data.get("message")
               or data.get("error") or data)[:200]


def fetch_user(token: str) -> dict:
    """Valida o token no Supabase Auth e devolve {id, email}."""
    _check_config()
    with _http() as client:
        resp = client.get("/auth/v1/user", headers={"apikey": SUPABASE_ANON_KEY,
                                                    "Authorization": f"Bearer {token}"})
    if resp.status_code != 200:
        raise AuthError("Sessão expirada. Entre novamente.")
    data = resp.json()
    return {"id": data["id"], "email": (data.get("email") or "").lower()}


def verify_token(token: str) -> dict:
    now = time.monotonic()
    with _LOCK:
        hit = _CACHE.get(token)
        if hit and hit[0] > now:
            return hit[1]
    user = fetch_user(token)
    with _LOCK:
        if len(_CACHE) > 2000:
            _CACHE.clear()
        _CACHE[token] = (now + _TTL, user)
    return user


def auth_claims(authorization: str | None = Header(default=None)) -> dict | None:
    """Dependência: no modo nuvem exige ``Authorization: Bearer <token>`` e devolve as claims."""
    if not CLOUD:
        return None
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AuthError("Entre com seu e-mail e senha.")
    user = verify_token(authorization.split(" ", 1)[1].strip())
    return {"sub": user["id"], "email": user["email"], "role": "authenticated"}


# ---------------- Chamadas ao Supabase Auth ----------------
def password_login(email: str, password: str) -> dict:
    _check_config()
    with _http() as client:
        resp = client.post("/auth/v1/token", params={"grant_type": "password"},
                           headers={"apikey": SUPABASE_ANON_KEY},
                           json={"email": email, "password": password})
    if resp.status_code != 200:
        raise AuthError("E-mail ou senha incorretos.")
    return resp.json()


def refresh_session(refresh_token: str) -> dict:
    _check_config()
    with _http() as client:
        resp = client.post("/auth/v1/token", params={"grant_type": "refresh_token"},
                           headers={"apikey": SUPABASE_ANON_KEY}, json={"refresh_token": refresh_token})
    if resp.status_code != 200:
        raise AuthError("Sessão expirada. Entre novamente.")
    return resp.json()


def create_user(email: str, password: str, full_name: str) -> None:
    """Cria a conta já confirmada (o professor entra na hora, sem depender de e-mail)."""
    _check_config(service=True)
    with _http() as client:
        resp = client.post("/auth/v1/admin/users",
                           headers={"apikey": SUPABASE_SERVICE_ROLE_KEY,
                                    "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}"},
                           json={"email": email, "password": password, "email_confirm": True,
                                 "user_metadata": {"full_name": full_name, "app": "cpa-gabarito"}})
    if resp.status_code in (200, 201):
        return
    text = _error_text(resp).lower()
    if resp.status_code == 422 and ("already" in text or "exists" in text or "registered" in text):
        raise HTTPException(409, "Este e-mail já tem conta. Use \"Entrar\" com a sua senha.")
    if "password" in text:
        raise HTTPException(422, "Senha fraca: use pelo menos 8 caracteres, com letras e números.")
    raise HTTPException(502, f"Não foi possível criar a conta: {_error_text(resp)}")


def session_payload(tokens: dict) -> dict:
    return {"access_token": tokens["access_token"], "refresh_token": tokens["refresh_token"],
            "expires_in": tokens.get("expires_in", 3600)}
