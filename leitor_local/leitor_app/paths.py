"""Caminhos do Leitor Local (pasta de dados e o backend do sistema web)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent            # leitor_local/leitor_app
LEITOR_DIR = APP_DIR.parent                           # leitor_local
REPO_DIR = LEITOR_DIR.parent                          # raiz do repositório
BACKEND_DIR = Path(os.environ.get("CPA_BACKEND_DIR", REPO_DIR / "web_backend"))
STATIC_DIR = APP_DIR / "static"
DATA_DIR = Path(os.environ.get("CPA_LEITOR_DATA", LEITOR_DIR / "dados"))
DB_PATH = DATA_DIR / "leitor_local.db"
LOTES_DIR = DATA_DIR / "lotes"
CONFIG_PATH = DATA_DIR / "config.json"


def ensure_backend_path() -> None:
    """Permite ``import app.omr...`` do web_backend (leitor óptico e cálculo da nota)."""
    if not (BACKEND_DIR / "app" / "omr" / "reader.py").exists():
        raise RuntimeError(f"Pasta web_backend não encontrada em {BACKEND_DIR}. "
                           "O Leitor Local precisa ficar dentro da pasta do sistema (cpacorretor).")
    p = str(BACKEND_DIR)
    if p not in sys.path:
        sys.path.insert(0, p)


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOTES_DIR.mkdir(parents=True, exist_ok=True)
