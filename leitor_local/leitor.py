"""Inicia o Leitor Local CPA em http://127.0.0.1:8765 e abre o navegador."""
from __future__ import annotations

import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

HOST = "127.0.0.1"
PORT = int(os.environ.get("CPA_LEITOR_PORT", "8765"))


def main() -> None:
    import uvicorn

    from leitor_app.server import create_app

    app = create_app()
    url = f"http://{HOST}:{PORT}/"
    print("=" * 60)
    print("  CPA Leitor Local - correção de cartões-resposta")
    print(f"  Abra no navegador: {url}")
    print("  Mantenha esta janela aberta enquanto estiver corrigindo.")
    print("=" * 60)
    if "--no-browser" not in sys.argv:
        threading.Thread(target=lambda: (time.sleep(1.5), webbrowser.open(url)), daemon=True).start()
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
