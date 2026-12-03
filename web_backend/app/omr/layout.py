"""Geometria única do Cartão-Resposta CPA (A4, medidas em milímetros).

Este módulo é a fonte de verdade da posição de cada marcador e de cada bolha.
O gerador de PDF desenha exatamente estas coordenadas e os leitores ópticos
(Python neste backend e Kotlin no app Android, em ``CardLayout.kt``) usam as
mesmas fórmulas. Qualquer alteração aqui precisa ser replicada no Kotlin.

Sistema de coordenadas: origem no canto superior esquerdo da folha,
x para a direita e y para baixo.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

PAGE_W_MM = 210.0
PAGE_H_MM = 297.0

OPTIONS = "ABCDE"
MAX_QUESTIONS = 60

# Marcadores fiduciais: quadrados pretos sólidos (10 mm) nos quatro cantos.
# Ordem horária a partir do canto superior esquerdo.
FIDUCIAL_SIZE_MM = 10.0
FIDUCIAL_CENTERS_MM = {
    "tl": (15.0, 15.0),
    "tr": (195.0, 15.0),
    "br": (195.0, 282.0),
    "bl": (15.0, 282.0),
}

# Grade de respostas
GRID_TOP_MM = 90.0
GRID_HEIGHT_MM = 176.0
BLOCK_LEFTS_MM = (20.0, 82.0, 144.0)
BUBBLE_FIRST_OFFSET_MM = 14.0
BUBBLE_PITCH_X_MM = 8.0
BUBBLE_RADIUS_MM = 3.0
MAX_ROW_PITCH_MM = 14.0

# Cabeçalho
LOGO_BOX_MM = (22.0, 20.0, 22.0, 24.0)          # x, y, largura, altura
QR_BOX_MM = (163.0, 21.0, 25.0, 25.0)            # x, y, largura, altura
INSTRUCTIONS_BOX_MM = (20.0, 69.5, 170.0, 15.0)  # x, y, largura, altura
OPTICAL_LINE_Y_MM = 273.0


@dataclass(frozen=True)
class Bubble:
    question: int
    option_index: int
    cx: float
    cy: float


@dataclass(frozen=True)
class GridGeometry:
    question_count: int
    blocks: int
    rows_per_block: int
    row_pitch: float

    def question_position(self, question: int) -> tuple[int, int]:
        """Retorna (bloco, linha) da questão (1-based) em ordem por colunas."""
        idx = question - 1
        return idx // self.rows_per_block, idx % self.rows_per_block

    def row_center_y(self, row: int) -> float:
        return GRID_TOP_MM + self.row_pitch * (row + 0.5)

    def bubble_center(self, question: int, option_index: int) -> tuple[float, float]:
        block, row = self.question_position(question)
        x = BLOCK_LEFTS_MM[block] + BUBBLE_FIRST_OFFSET_MM + option_index * BUBBLE_PITCH_X_MM
        return x, self.row_center_y(row)

    def number_anchor(self, question: int) -> tuple[float, float]:
        """Ponto (x direito, y centro) onde o número da questão é alinhado."""
        block, row = self.question_position(question)
        return BLOCK_LEFTS_MM[block] + 9.0, self.row_center_y(row)

    def bubbles(self) -> list[Bubble]:
        out: list[Bubble] = []
        for q in range(1, self.question_count + 1):
            for o in range(len(OPTIONS)):
                cx, cy = self.bubble_center(q, o)
                out.append(Bubble(q, o, cx, cy))
        return out

    def separators_x(self) -> list[float]:
        return [BLOCK_LEFTS_MM[b] - 3.0 for b in range(1, self.blocks)]

    @property
    def grid_bottom(self) -> float:
        return GRID_TOP_MM + self.row_pitch * self.rows_per_block


def grid_for(question_count: int) -> GridGeometry:
    """Distribui as questões em até 3 blocos, como no modelo oficial do CPA.

    Até 30 questões: blocos de 10 linhas (1-10, 11-20, 21-30).
    De 31 a 60 questões: 3 blocos com ceil(n/3) linhas.
    """
    if question_count < 1 or question_count > MAX_QUESTIONS:
        raise ValueError(f"Quantidade de questões deve estar entre 1 e {MAX_QUESTIONS}.")
    if question_count <= 30:
        rows = min(10, question_count)
    else:
        rows = math.ceil(question_count / 3)
    blocks = math.ceil(question_count / rows)
    pitch = min(MAX_ROW_PITCH_MM, GRID_HEIGHT_MM / rows)
    return GridGeometry(question_count, blocks, rows, pitch)

# Faixa das logos das parcerias (rodapé, entre os marcadores inferiores; fora da grade).
PARTNER_LOGO_TOP_MM = 277.5
PARTNER_LOGO_HEIGHT_MM = 9.0
PARTNER_LOGO_X_RANGE_MM = (24.0, 186.0)

# Cabeçalho de identificação (só impressão; não entra na leitura óptica).
ID_ROWS_Y_MM = (52.5, 59.0, 65.5)               # Aluno · Turma/Nº/Data · Professor/Componente
GRADE_BOX_MM = (160.0, 48.5, 30.0, 19.0)        # quadro "NOTA" (x, y, largura, altura)
