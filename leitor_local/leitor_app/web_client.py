"""Comunicação com o sistema web CPA (mesma API usada pelo painel e pelo app Android).

* Nuvem (Vercel + Supabase): login do professor com e-mail e senha; o Leitor guarda só o
  token de sessão (a senha nunca é gravada) e renova sozinho quando expira.
* Servidor local da escola (web_backend em modo local): PIN de acesso.
"""
from __future__ import annotations

import json
from urllib.parse import urlparse

import httpx

from .paths import CONFIG_PATH, ensure_dirs

TIMEOUT = httpx.Timeout(60.0, connect=15.0)
SOURCE = "leitor-local"


class WebError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def load_config() -> dict:
    if CONFIG_PATH.exists():
        try:
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    return {}


def save_config(cfg: dict) -> None:
    ensure_dirs()
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


def public_config() -> dict:
    cfg = load_config()
    return {"base_url": cfg.get("base_url", ""), "mode": cfg.get("mode"),
            "email": cfg.get("email", ""), "teacher": cfg.get("teacher"),
            "connected": bool(cfg.get("access_token") or cfg.get("pin"))}


def normalize_url(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if not url:
        raise WebError("Informe o endereço do sistema web.", 422)
    if "://" not in url:
        url = ("http://" if url.startswith(("localhost", "127.", "192.168.", "10.")) else "https://") + url
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.netloc:
        raise WebError("Endereço inválido. Exemplo: https://cpa-corretor.vercel.app", 422)
    return f"{p.scheme}://{p.netloc}{p.path.rstrip('/')}"


def _detail(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        d = data.get("detail") if isinstance(data, dict) else None
        if isinstance(d, list):
            d = "; ".join(str(x.get("msg", x)) for x in d)
        return str(d or data)[:300]
    except ValueError:
        return resp.text[:300] or f"HTTP {resp.status_code}"


def _client(base_url: str) -> httpx.Client:
    return httpx.Client(base_url=base_url, timeout=TIMEOUT, follow_redirects=True,
                        headers={"User-Agent": "CPA-Leitor-Local/1.0"})


def connect(base_url: str, email: str | None, password: str | None, pin: str | None) -> dict:
    url = normalize_url(base_url)
    try:
        with _client(url) as c:
            h = c.get("/api/health")
            if h.status_code != 200:
                raise WebError(f"O endereço não respondeu como o sistema CPA ({h.status_code}).")
            mode = h.json().get("mode", "local")
            cfg = {"base_url": url, "mode": mode}
            if mode == "cloud":
                if not email or not password:
                    raise WebError("Informe o e-mail e a senha do sistema web.", 422)
                r = c.post("/api/auth/signin", json={"email": email.strip(), "password": password})
                if r.status_code != 200:
                    raise WebError(_detail(r), r.status_code)
                data = r.json()
                if data.get("needs_profile"):
                    raise WebError("Conclua o primeiro acesso no sistema web antes de usar o Leitor.", 403)
                cfg.update(email=email.strip().lower(), access_token=data["access_token"],
                           refresh_token=data["refresh_token"],
                           teacher=(data.get("teacher") or {}).get("full_name"))
            else:
                if not pin:
                    raise WebError("Informe o PIN do servidor local.", 422)
                r = c.post("/api/auth/login", json={"pin": pin.strip()})
                if r.status_code != 200:
                    raise WebError(_detail(r), r.status_code)
                cfg.update(pin=pin.strip(), teacher=None)
    except httpx.HTTPError as exc:
        raise WebError(f"Sem conexão com {url}: {type(exc).__name__}. Confira a internet e o endereço.") from None
    save_config(cfg)
    return public_config()


def disconnect() -> None:
    cfg = load_config()
    save_config({"base_url": cfg.get("base_url", ""), "email": cfg.get("email", "")})


def _headers(cfg: dict) -> dict:
    if cfg.get("mode") == "cloud":
        return {"Authorization": f"Bearer {cfg.get('access_token', '')}"}
    return {"X-CPA-Pin": cfg.get("pin", "")}


def _refresh(c: httpx.Client, cfg: dict) -> bool:
    if cfg.get("mode") != "cloud" or not cfg.get("refresh_token"):
        return False
    r = c.post("/api/auth/refresh", json={"refresh_token": cfg["refresh_token"]})
    if r.status_code != 200:
        return False
    data = r.json()
    cfg["access_token"], cfg["refresh_token"] = data["access_token"], data["refresh_token"]
    save_config(cfg)
    return True


def request(method: str, path: str, **kw) -> dict | list:
    cfg = load_config()
    if not cfg.get("base_url") or not (cfg.get("access_token") or cfg.get("pin")):
        raise WebError("Conecte-se ao sistema web primeiro (botão Conectar).", 401)
    try:
        with _client(cfg["base_url"]) as c:
            r = c.request(method, path, headers=_headers(cfg), **kw)
            if r.status_code == 401 and _refresh(c, cfg):
                r = c.request(method, path, headers=_headers(cfg), **kw)
    except httpx.HTTPError as exc:
        raise WebError(f"Sem conexão com o sistema web: {type(exc).__name__}. "
                       "As correções continuam salvas neste computador.") from None
    if r.status_code == 401:
        raise WebError("Sessão expirada. Clique em Conectar e entre novamente.", 401)
    if r.status_code >= 400:
        raise WebError(_detail(r), r.status_code)
    return r.json()


def fetch_package() -> dict:
    return request("GET", "/api/sync/package")


def send_grades(grades: list[dict]) -> dict:
    """Envia as notas conferidas (o servidor recalcula a nota com o gabarito dele)."""
    return request("POST", "/api/omr/grades/batch", json={"grades": grades})
