"""Aplicação FastAPI — CPA Gabarito & Correção OMR."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import APP_NAME, APP_VERSION, STATIC_DIR
from .database import init_db
from .routers import account, classes, exams, graded, omr, students, system


def create_app() -> FastAPI:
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
            return JSONResponse({"detail": "Sem permissão para esta ação. Turmas e alunos são "
                                           "cadastrados pelo administrador."}, status_code=403)
    except ImportError:  # pragma: no cover
        pass

    for r in (system.router, account.router, classes.router, students.router, exams.router, omr.router, graded.router):
        app.include_router(r)

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/manifest.webmanifest", include_in_schema=False)
    def manifest():
        return FileResponse(STATIC_DIR / "manifest.webmanifest", media_type="application/manifest+json")

    return app


app = create_app()
