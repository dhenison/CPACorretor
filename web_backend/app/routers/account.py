"""Modo nuvem: primeiro acesso (cadastro), entrar, renovar sessão e perfil do professor."""
from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import auth
from ..config import CLOUD, SIGNUP_CODE
from ..database import get_db, one, pg_connect
from ..security import clean_text

router = APIRouter(prefix="/api/auth", tags=["Professores"])


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=80)
    email: str = Field(min_length=5, max_length=120)
    password: str = Field(min_length=8, max_length=72)
    school_code: str = Field(min_length=1, max_length=60)


class SignInIn(BaseModel):
    email: str = Field(min_length=5, max_length=120)
    password: str = Field(min_length=1, max_length=72)


class RefreshIn(BaseModel):
    refresh_token: str = Field(min_length=10, max_length=4000)


class ProfileIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=80)
    school_code: str = Field(min_length=1, max_length=60)


def _cloud_only() -> None:
    if not CLOUD:
        raise HTTPException(404, "Disponível só na versão online (o computador local usa o PIN).")


def _check_code(code: str) -> None:
    if not SIGNUP_CODE:
        raise HTTPException(500, "O código da escola ainda não foi configurado no servidor (CPA_SIGNUP_CODE).")
    if not secrets.compare_digest(code.strip().upper(), SIGNUP_CODE.upper()):
        raise HTTPException(403, "Código da escola incorreto. Peça o código à coordenação.")


def _email(value: str) -> str:
    email = value.strip().lower()
    if "@" not in email or " " in email or len(email.split("@")[-1]) < 3:
        raise HTTPException(422, "E-mail inválido.")
    return email


def _teacher(claims: dict) -> dict | None:
    conn = pg_connect(claims)
    try:
        row = one(conn.execute("SELECT id, full_name, email, role FROM teachers WHERE id = ? AND active",
                               (claims["sub"],)))
        conn.commit()
    finally:
        conn.close()
    if row:
        row["id"] = str(row["id"])
    return row


def _register_profile(claims: dict, full_name: str) -> dict:
    conn = pg_connect(claims)
    try:
        row = one(conn.execute("SELECT id, full_name, email, role FROM register_me(?)", (full_name,)))
        conn.commit()
    finally:
        conn.close()
    row["id"] = str(row["id"])
    return row


def _claims_from(tokens: dict) -> dict:
    user = tokens.get("user") or {}
    return {"sub": user["id"], "email": (user.get("email") or "").lower(), "role": "authenticated"}


@router.post("/register", status_code=201)
def register(body: RegisterIn):
    """Primeiro acesso: nome, e-mail, senha e o código da escola."""
    _cloud_only()
    _check_code(body.school_code)
    name = clean_text(body.full_name, 80)
    if len(name) < 2:
        raise HTTPException(422, "Informe seu nome.")
    email = _email(body.email)
    auth.create_user(email, body.password, name)
    tokens = auth.password_login(email, body.password)
    teacher = _register_profile(_claims_from(tokens), name)
    return {**auth.session_payload(tokens), "teacher": teacher}


@router.post("/signin")
def signin(body: SignInIn):
    _cloud_only()
    tokens = auth.password_login(_email(body.email), body.password)
    teacher = _teacher(_claims_from(tokens))
    return {**auth.session_payload(tokens), "teacher": teacher, "needs_profile": teacher is None}


@router.post("/refresh")
def refresh(body: RefreshIn):
    _cloud_only()
    return auth.session_payload(auth.refresh_session(body.refresh_token))


@router.post("/profile")
def complete_profile(body: ProfileIn, claims: dict | None = Depends(auth.auth_claims)):
    """Conta que já existia no Supabase (outro sistema) entrando no CPA pela primeira vez."""
    _cloud_only()
    _check_code(body.school_code)
    name = clean_text(body.full_name, 80)
    if len(name) < 2:
        raise HTTPException(422, "Informe seu nome.")
    return {"teacher": _register_profile(claims, name)}


@router.get("/me")
def me(claims: dict | None = Depends(auth.auth_claims)):
    _cloud_only()
    teacher = _teacher(claims)
    if not teacher:
        raise HTTPException(403, "Complete o primeiro acesso (nome e código da escola).")
    return teacher
