"""Inicia o servidor CPA Gabarito em 0.0.0.0:8000 e mostra o endereço para o celular.

Uso:  python run.py            (porta 8000)
      python run.py --port 8080
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def main() -> None:
    parser = argparse.ArgumentParser(description="Servidor CPA Gabarito & Correção OMR")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    os.environ["CPA_PORT"] = str(args.port)

    import uvicorn

    from app.config import APP_NAME, DB_PATH, get_access_pin
    from app.routers.system import local_ips

    pin = get_access_pin()
    ips = local_ips()
    line = "=" * 64
    print(line)
    print(f"  {APP_NAME}")
    print(f"  Colégio Prof. Afonso — Tucumã/PA")
    print(line)
    print(f"  Neste computador:     http://localhost:{args.port}")
    for ip in ips:
        print(f"  Celular (mesmo Wi-Fi): http://{ip}:{args.port}")
    print(f"  App Android -> Servidor: {ips[0]}  Porta: {args.port}")
    print(f"  PIN de acesso:          {pin}")
    print(f"  Banco de dados:         {DB_PATH}")
    print(line)
    print("  Se o celular não conectar, libere a porta no Firewall do Windows")
    print("  (Rede privada) ou execute este terminal como administrador uma vez.")
    print(line, flush=True)

    uvicorn.run("app.main:app", host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
