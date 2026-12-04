"""Aplicação FastAPI — CPA Gabarito & Correção OMR."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import APP_NAME, APP_VERSION, STATIC_DIR
from .database import init_db


def create_app() -> FastAPI:
    from .routers import account, classes, exams, faces, graded, omr, provas, students, system

    init_db()
    app = FastAPI(title=APP_NAME, version=APP_VERSION, docs_url="/api/docs", redoc_url=None)
    # O app Android acessa por IP local; o painel é servido pelo próprio servidor.
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"],
                       allow_headers=["X-CPA-Pin", "Authorization", "Content-Type"])

    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if not request.url.path.startswith("/api/docs"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
                "style-src 'self'; script-src 'self'; connect-src 'self'; object-src 'none'; "
                "base-uri 'none'; frame-ancestors 'none'")
        return response

    try:
        import psycopg

        @app.exception_handler(psycopg.errors.InsufficientPrivilege)
        async def _forbidden(request, exc):
            from fastapi.responses import JSONResponse
            return JSONResponse({"detail": "Sem permissão para esta ação. Turmas e alunos são cadastrados "
                                           "pelo administrador, e cada professor corrige só as próprias "
                                           "avaliações."}, status_code=403)
        @app.exception_handler(psycopg.OperationalError)
        async def _db_down(request, exc):
            import re

            from fastapi.responses import JSONResponse
            msg = re.sub(r"://[^@\s]+@", "://***@", str(exc).strip().splitlines()[0] if str(exc).strip() else "")
            return JSONResponse({"detail": "Não foi possível conectar ao banco de dados (confira a "
                                           f"CPA_DATABASE_URL na Vercel). Detalhe: {msg[:300]}"}, status_code=503)
    except ImportError:  # pragma: no cover
        pass

    for r in (system.router, account.router, classes.router, students.router, exams.router, omr.router, graded.router, provas.router, faces.router):
        app.include_router(r)

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return FileResponse(STATIC_DIR / "img" / "icone" / "favicon.ico", media_type="image/x-icon")

    @app.get("/manifest.webmanifest", include_in_schema=False)
    def manifest():
        return FileResponse(STATIC_DIR / "manifest.webmanifest", media_type="application/manifest+json")

    return app



def _setup_error_app(message: str) -> FastAPI:
    """Na Vercel, mostra o motivo em vez de um erro 500 genérico (sem expor segredos)."""
    from fastapi.responses import HTMLResponse, JSONResponse

    fallback = FastAPI(title=APP_NAME)
    page = ("<!doctype html><meta charset='utf-8'><title>CPA Gabarito</title>"
            "<body style='font-family:sans-serif;max-width:640px;margin:60px auto;padding:0 16px'>"
            "<h2>CPA Gabarito: configuração pendente</h2><p>" + message + "</p></body>")

    @fallback.get("/api/{path:path}")
    def _api(path: str):
        return JSONResponse({"detail": message}, status_code=503)

    @fallback.get("/{path:path}", response_class=HTMLResponse)
    def _page(path: str):
        return HTMLResponse(page, status_code=503)

    return fallback


def _build() -> FastAPI:
    import html
    import os

    from .config import CLOUD, SIGNUP_CODE, SUPABASE_ANON_KEY, SUPABASE_SERVICE_ROLE_KEY, SUPABASE_URL
    if os.environ.get("VERCEL"):
        missing = [name for name, value in (
            ("CPA_DATABASE_URL", CLOUD), ("SUPABASE_URL", SUPABASE_URL),
            ("SUPABASE_ANON_KEY", SUPABASE_ANON_KEY), ("SUPABASE_SERVICE_ROLE_KEY", SUPABASE_SERVICE_ROLE_KEY),
            ("CPA_SIGNUP_CODE", SIGNUP_CODE)) if not value]
        if missing:
            return _setup_error_app(
                "Faltam variáveis de ambiente na Vercel: <b>" + ", ".join(missing) + "</b>. "
                "Cadastre em Settings → Environment Variables e faça um novo Deploy (Redeploy).")
    try:
        return create_app()
    except Exception as exc:  # pragma: no cover - só para diagnóstico na nuvem
        if not os.environ.get("VERCEL"):
            raise
        return _setup_error_app("Erro ao iniciar: " + html.escape(f"{type(exc).__name__}: {exc}"))


app = _build()
