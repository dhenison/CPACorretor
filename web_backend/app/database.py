"""Banco SQLite ``cpa_gabarito.db`` (contrato de dados compartilhado com o app)."""
from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterator
from datetime import datetime

from fastapi import Depends, HTTPException

from .auth import auth_claims
from .config import CLOUD, DATABASE_URL, DB_PATH

try:  # Modo nuvem (Postgres/Supabase). No computador sem internet o psycopg não é necessário.
    import psycopg
    from psycopg.rows import dict_row
    _PG_INTEGRITY: tuple = (psycopg.errors.IntegrityError,)
except ImportError:  # pragma: no cover
    psycopg = None
    _PG_INTEGRITY = ()

# Use em ``except IntegrityError`` nos dois modos (SQLite e Postgres).
IntegrityError = (sqlite3.IntegrityError, *_PG_INTEGRITY)


SEGMENTS_SQL = "'Educação Infantil', 'Ensino Fundamental I', 'Ensino Fundamental II', 'Ensino Médio'"

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS classes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    segment     TEXT    NOT NULL CHECK (segment IN ('Educação Infantil', 'Ensino Fundamental I', 'Ensino Fundamental II', 'Ensino Médio')),
    name        TEXT    NOT NULL,
    created_at  TEXT    NOT NULL,
    UNIQUE (segment, name)
);

CREATE TABLE IF NOT EXISTS students (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    student_code  TEXT    NOT NULL UNIQUE,
    full_name     TEXT    NOT NULL,
    class_id      INTEGER NOT NULL REFERENCES classes(id) ON DELETE RESTRICT,
    created_at    TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_students_class ON students(class_id);

CREATE TABLE IF NOT EXISTS exams (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    title           TEXT    NOT NULL,
    class_id        INTEGER NOT NULL REFERENCES classes(id) ON DELETE RESTRICT,
    question_count  INTEGER NOT NULL CHECK (question_count BETWEEN 1 AND 60),
    total_points    TEXT    NOT NULL,
    teacher_name    TEXT    NOT NULL DEFAULT '',
    subject         TEXT    NOT NULL DEFAULT '',
    exam_date       TEXT,
    subjective_count  INTEGER NOT NULL DEFAULT 0,
    subjective_points TEXT    NOT NULL DEFAULT '0.00',
    created_at      TEXT    NOT NULL,
    updated_at      TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_exams_class ON exams(class_id);

CREATE TABLE IF NOT EXISTS exam_questions (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    exam_id          INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
    question_number  INTEGER NOT NULL,
    correct_option   TEXT    NOT NULL CHECK (correct_option IN ('A','B','C','D','E')),
    points           TEXT    NOT NULL,
    UNIQUE (exam_id, question_number)
);

CREATE TABLE IF NOT EXISTS graded_exams (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    exam_id                INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
    student_id             INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    detected_answers_json  TEXT    NOT NULL,
    correct_count          INTEGER NOT NULL,
    wrong_count            INTEGER NOT NULL,
    blank_count            INTEGER NOT NULL DEFAULT 0,
    final_score            TEXT    NOT NULL,
    source                 TEXT    NOT NULL DEFAULT 'web',
    graded_at              TEXT    NOT NULL,
    UNIQUE (exam_id, student_id)
);

-- Provas montadas no editor (menu Provas): cabeçalho fixo do CPA + conteúdo em HTML.
CREATE TABLE IF NOT EXISTS provas (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    title         TEXT    NOT NULL DEFAULT '',
    teacher_name  TEXT    NOT NULL DEFAULT '',
    class_label   TEXT    NOT NULL DEFAULT '',
    subject       TEXT    NOT NULL DEFAULT '',
    test_date     TEXT,
    total_value   TEXT    NOT NULL DEFAULT '',
    columns       INTEGER NOT NULL DEFAULT 1 CHECK (columns IN (1, 2)),
    content_html  TEXT    NOT NULL DEFAULT '',
    spacing       TEXT    NOT NULL DEFAULT '',
    created_at    TEXT    NOT NULL,
    updated_at    TEXT    NOT NULL
);

-- Cadastro Facial (só administrador): todas as fotos ficam guardadas, inclusive as substituídas.
-- Se o aluno for excluído, a foto continua (student_id vira NULL e os dados ficam copiados aqui).
CREATE TABLE IF NOT EXISTS student_photos (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id  INTEGER REFERENCES students(id) ON DELETE SET NULL,
    student_name TEXT   NOT NULL,
    class_name  TEXT    NOT NULL DEFAULT '',
    birth_date  TEXT    NOT NULL,
    file_name   TEXT    NOT NULL,
    mime        TEXT    NOT NULL DEFAULT 'image/jpeg',
    width       INTEGER NOT NULL DEFAULT 0,
    height      INTEGER NOT NULL DEFAULT 0,
    size_bytes  INTEGER NOT NULL DEFAULT 0,
    photo       BLOB    NOT NULL,
    thumb       BLOB,
    is_current  INTEGER NOT NULL DEFAULT 1,
    taken_by    TEXT    NOT NULL DEFAULT '',
    taken_at    TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_photos_student ON student_photos(student_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_photos_one_current ON student_photos(student_id)
    WHERE is_current = 1 AND student_id IS NOT NULL;

-- Nota das questões subjetivas (lançada pelo professor; não vai para o cartão-resposta).
CREATE TABLE IF NOT EXISTS subjective_scores (
    exam_id     INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
    student_id  INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    score       TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL,
    PRIMARY KEY (exam_id, student_id)
);
"""


def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def init_db() -> None:
    if CLOUD:
        return  # na nuvem as tabelas vêm das migrações em supabase/migrations
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(SCHEMA)
        _migrate(conn)


# Colunas acrescentadas depois da primeira versão (bancos já existentes recebem via ALTER TABLE).
_EXAM_COLUMNS = {
    "teacher_name": "TEXT NOT NULL DEFAULT ''",
    "subject": "TEXT NOT NULL DEFAULT ''",
    "exam_date": "TEXT",
    "subjective_count": "INTEGER NOT NULL DEFAULT 0",
    "subjective_points": "TEXT NOT NULL DEFAULT '0.00'",
}


_STUDENT_COLUMNS = {
    "birth_date": "TEXT",      # AAAA-MM-DD (Cadastro Facial)
    "face_code": "TEXT",       # primeiro nome + ddmmaaaa, ex.: dhenison10041988
}


_PROVA_COLUMNS = {
    "spacing": "TEXT NOT NULL DEFAULT ''",   # JSON com as margens da página 1 e das demais (mm)
}


SEGMENT_ORDER = ("CASE c.segment WHEN 'Educação Infantil' THEN 0 WHEN 'Ensino Fundamental I' THEN 1 "
                 "WHEN 'Ensino Fundamental II' THEN 2 ELSE 3 END")


def _migrate_segments(conn: sqlite3.Connection) -> None:
    """Bancos antigos só aceitavam EF II e Ensino Médio: recria a tabela de turmas com os 4 segmentos."""
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'classes'").fetchone()
    if not row or "Educação Infantil" in row["sql"]:
        return
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.executescript(f"""
        BEGIN;
        CREATE TABLE classes_new (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            segment     TEXT    NOT NULL CHECK (segment IN ({SEGMENTS_SQL})),
            name        TEXT    NOT NULL,
            created_at  TEXT    NOT NULL,
            UNIQUE (segment, name)
        );
        INSERT INTO classes_new (id, segment, name, created_at) SELECT id, segment, name, created_at FROM classes;
        DROP TABLE classes;
        ALTER TABLE classes_new RENAME TO classes;
        COMMIT;
    """)
    conn.execute("PRAGMA foreign_keys = ON")


def _migrate(conn: sqlite3.Connection) -> None:
    _migrate_segments(conn)
    for table, columns in (("exams", _EXAM_COLUMNS), ("students", _STUDENT_COLUMNS), ("provas", _PROVA_COLUMNS)):
        existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        for name, decl in columns.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")


def get_db(claims: dict | None = Depends(auth_claims)) -> Iterator[sqlite3.Connection]:
    if CLOUD:
        yield from _get_pg(claims)
        return
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def rows(cur: sqlite3.Cursor) -> list[dict]:
    return [dict(r) for r in cur.fetchall()]


def one(cur: sqlite3.Cursor) -> dict | None:
    r = cur.fetchone()
    return dict(r) if r else None


# =====================================================================
# Modo nuvem: Postgres do Supabase com as MESMAS consultas do SQLite.
# Cada requisição roda como o professor logado (role ``authenticated`` + claims do token),
# então as regras de segurança (RLS) do schema cpa valem também para o servidor.
# =====================================================================
_TABLES_WITH_ID = ("classes", "students", "exams", "exam_questions", "graded_exams", "provas", "student_photos")
_INSERT_RE = re.compile(r"^\s*INSERT\s+(OR\s+IGNORE\s+)?INTO\s+(\w+)", re.IGNORECASE)
_NOCASE_RE = re.compile(r"([\w.]+)\s+COLLATE\s+NOCASE", re.IGNORECASE)


def translate_sql(sql: str) -> tuple[str, bool]:
    """SQLite -> Postgres: placeholders, COLLATE NOCASE, INSERT OR IGNORE, LIKE e RETURNING id."""
    out = sql.replace("?", "%s")
    out = _NOCASE_RE.sub(r"lower(\1)", out)
    out = re.sub(r"\bLIKE\b", "ILIKE", out)
    want_id = False
    m = _INSERT_RE.match(out)
    if m:
        if m.group(1):
            out = _INSERT_RE.sub(lambda mm: f"INSERT INTO {mm.group(2)}", out, count=1)
            out = out.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"
        if m.group(2).lower() in _TABLES_WITH_ID and "RETURNING" not in out.upper():
            out = out.rstrip().rstrip(";") + " RETURNING id"
            want_id = True
    return out, want_id


class PgCursor:
    def __init__(self, cur, lastrowid=None, first_row=None, consumed=False):
        self._cur = cur
        self.lastrowid = lastrowid
        self._first = first_row
        self._consumed = consumed

    @property
    def rowcount(self) -> int:
        return self._cur.rowcount

    def fetchone(self):
        if self._consumed:
            return None
        return self._cur.fetchone()

    def fetchall(self):
        if self._consumed:
            return []
        return self._cur.fetchall()


class PgConnection:
    """Interface igual à do sqlite3 usada pelas rotas (execute/executemany/commit)."""

    def __init__(self, raw):
        self.raw = raw

    def execute(self, sql: str, params=()) -> PgCursor:
        text, want_id = translate_sql(sql)
        is_write = text.lstrip()[:6].upper() in ("INSERT", "UPDATE", "DELETE")
        cur = self.raw.cursor(row_factory=dict_row)
        if is_write:
            # savepoint: um erro (ex.: matrícula repetida) não invalida o resto da requisição
            with self.raw.transaction():
                cur.execute(text, tuple(params))
        else:
            cur.execute(text, tuple(params))
        if want_id:
            row = cur.fetchone()
            return PgCursor(cur, lastrowid=row["id"] if row else None, consumed=True)
        return PgCursor(cur)

    def executemany(self, sql: str, seq) -> None:
        text, _ = translate_sql(sql)
        text = text.removesuffix(" RETURNING id")
        with self.raw.transaction(), self.raw.cursor() as cur:
            cur.executemany(text, [tuple(p) for p in seq])

    def commit(self) -> None:
        self.raw.commit()

    def rollback(self) -> None:
        self.raw.rollback()

    def close(self) -> None:
        self.raw.close()


def pg_connect(claims: dict | None):
    if psycopg is None:  # pragma: no cover
        raise RuntimeError("Instale o psycopg para o modo nuvem: pip install 'psycopg[binary]'")
    try:
        raw = psycopg.connect(DATABASE_URL, autocommit=False, prepare_threshold=None, connect_timeout=10)
    except psycopg.Error as exc:
        import re
        text = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
        text = re.sub(r"://[^@\s]+@", "://***@", text)
        raise HTTPException(503, "Não foi possível conectar ao banco de dados (confira a CPA_DATABASE_URL "
                                 f"na Vercel). Detalhe: {text[:300]}") from None
    with raw.cursor() as cur:
        cur.execute("SET LOCAL search_path TO cpa, public")
        if claims:
            cur.execute("SELECT set_config('request.jwt.claims', %s, true)", (json.dumps(claims),))
            cur.execute("SET LOCAL ROLE authenticated")
        else:
            cur.execute("SET LOCAL ROLE anon")
    return PgConnection(raw)


def _get_pg(claims: dict | None) -> Iterator[PgConnection]:
    conn = pg_connect(claims)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def ensure_admin(conn) -> None:
    """Modo nuvem: turmas e alunos só o administrador altera (no modo local o PIN já basta)."""
    if not CLOUD:
        return
    row = conn.execute("SELECT is_admin() AS ok").fetchone()
    if not row or not row["ok"]:
        from fastapi import HTTPException
        raise HTTPException(403, "Somente o administrador cadastra ou altera turmas e alunos.")
