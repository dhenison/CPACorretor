"""Modelos de entrada da API (validação com Pydantic)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Segment = Literal["Educação Infantil", "Ensino Fundamental I", "Ensino Fundamental II", "Ensino Médio"]


class ClassIn(BaseModel):
    segment: Segment
    name: str = Field(min_length=1, max_length=60)


class StudentIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    class_id: int
    student_code: str | None = Field(default=None, max_length=30)


class StudentBulkIn(BaseModel):
    class_id: int
    names: str = Field(min_length=1, max_length=50_000)


class QuestionIn(BaseModel):
    question_number: int = Field(ge=1, le=60)
    correct_option: Literal["A", "B", "C", "D", "E"]
    points: str = Field(min_length=1, max_length=12)


class ExamIn(BaseModel):
    class_id: int
    title: str = Field(min_length=2, max_length=100)
    teacher_name: str = Field(min_length=2, max_length=80)
    subject: str = Field(min_length=2, max_length=60)
    exam_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    question_count: int = Field(ge=1, le=60)
    questions: list[QuestionIn]
    subjective_count: int = Field(default=0, ge=0, le=30)
    subjective_points: str | float = Field(default="0")


class GradeIn(BaseModel):
    exam_id: int
    student_id: int
    answers: dict[str, str | None]
    source: str = Field(default="web", max_length=20)
    graded_at: str | None = Field(default=None, max_length=32)


class GradeBatchIn(BaseModel):
    grades: list[GradeIn] = Field(max_length=5000)


class PinIn(BaseModel):
    pin: str = Field(min_length=1, max_length=20)


class SubjectiveIn(BaseModel):
    score: str | float | None = None     # None/vazio = apagar a nota subjetiva


class ProvaSpacing(BaseModel):
    """Espaçamento das folhas (em mm). Página 1 tem o cabeçalho; as demais só têm o conteúdo."""
    p1_top: float = Field(default=12.7, ge=5, le=40)      # margem superior da página 1
    p1_gap: float = Field(default=5.0, ge=0, le=30)       # espaço entre o cabeçalho e a 1ª questão
    p1_bottom: float = Field(default=12.7, ge=5, le=40)   # margem inferior da página 1
    pn_top: float = Field(default=12.7, ge=5, le=40)      # margem superior das demais páginas
    pn_bottom: float = Field(default=12.7, ge=5, le=40)   # margem inferior das demais páginas


class ProvaIn(BaseModel):
    """Prova montada no editor: campos do cabeçalho + conteúdo (HTML limpo no servidor)."""
    spacing: ProvaSpacing = Field(default_factory=ProvaSpacing)
    teacher_name: str = Field(default="", max_length=80)
    class_label: str = Field(default="", max_length=80)
    subject: str = Field(default="", max_length=60)
    test_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    total_value: str = Field(default="", max_length=12)
    columns: Literal[1, 2] = 1
    content_html: str = Field(default="", max_length=20_000_000)
