"""Funções comuns aos relatórios de notas."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal


def br_number(value: str | Decimal | None) -> str:
    if value is None or value == "":
        return "—"
    return f"{Decimal(str(value)):.2f}".replace(".", ",")


def br_datetime(iso: str | None) -> str:
    if not iso:
        return "—"
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return iso


def summary(students: list[dict]) -> dict:
    graded = [s for s in students if s.get("graded_id")]
    scores = [Decimal(s["final_score"]) for s in graded]
    avg = (sum(scores) / len(scores)) if scores else None
    return {
        "graded": len(graded),
        "total": len(students),
        "average": avg.quantize(Decimal("0.01")) if avg is not None else None,
        "max": max(scores) if scores else None,
        "min": min(scores) if scores else None,
    }
