"""Configuração do servidor CPA Gabarito (caminhos, PIN de acesso)."""
from __future__ import annotations

import json
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent          # web_backend/
STATIC_DIR = BASE_DIR / "static"
LOGO_PATH = STATIC_DIR / "img" / "logo_cpa.png"
# Logos das parcerias impressas no rodapé do cartão-resposta (na ordem abaixo).
PARTNER_LOGO_DIR = STATIC_DIR / "img" / "parceiros"
PARTNER_LOGO_FILES = (
    "logo_inteligencia.png",
    "logo_genio.png",
    "logo_pes.png",
    "logo_navevela.png",
    "logo_maralto.png",
    "logo_isaac.png",
)
DB_PATH = Path(os.environ.get("CPA_DB_PATH", BASE_DIR / "cpa_gabarito.db"))
CONFIG_PATH = Path(os.environ.get("CPA_CONFIG_PATH", BASE_DIR / "cpa_config.json"))

# ---- Modo nuvem (Vercel + Supabase) ----
# Com CPA_DATABASE_URL definido, o servidor usa o Postgres do Supabase (schema cpa) e o
# login de professores (Supabase Auth). Sem ela, usa o SQLite local com PIN (sem internet).
DATABASE_URL = os.environ.get("CPA_DATABASE_URL", "").strip()
CLOUD = bool(DATABASE_URL)
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_ANON_KEY = os.environ.get("SUPABASE_ANON_KEY", "").strip()
SUPABASE_SERVICE_ROLE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
SIGNUP_CODE = os.environ.get("CPA_SIGNUP_CODE", "").strip()   # código da escola p/ o 1º acesso

SCHOOL_NAME = "Colégio Prof. Afonso"
SCHOOL_CITY = "Tucumã/PA"
APP_NAME = "CPA Gabarito & Correção OMR"
APP_VERSION = "1.0.0"


def _load_config() -> dict:
    if CONFIG_PATH.exists():
        try:
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    return {}


def get_access_pin() -> str:
    """PIN de 6 dígitos exigido pelo painel e pelo app (gerado na 1ª execução).

    Pode ser fixado pela variável de ambiente ``CPA_PIN``.
    """
    env_pin = os.environ.get("CPA_PIN")
    if env_pin:
        return env_pin.strip()
    cfg = _load_config()
    pin = str(cfg.get("access_pin", "")).strip()
    if not pin:
        pin = f"{secrets.randbelow(1_000_000):06d}"
        cfg["access_pin"] = pin
        CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return pin
