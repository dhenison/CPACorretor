package com.elizeu.gabarito.cpa

import kotlin.math.ceil
import kotlin.math.min

/**
 * Geometria do Cartão-Resposta CPA (A4, milímetros, origem no canto superior esquerdo).
 * Espelho exato de `web_backend/app/omr/layout.py`: o PDF impresso pelo servidor
 * desenha estas mesmas posições. Altere os dois arquivos juntos.
 */
object CardLayout {
    const val OPTIONS = "ABCDE"
    const val MAX_QUESTIONS = 60

    const val FIDUCIAL_SIZE_MM = 10.0
    /** Centros dos marcadores em ordem horária: TL, TR, BR, BL. */
    val FIDUCIAL_CENTERS_MM: List<Pair<Double, Double>> = listOf(
        15.0 to 15.0, 195.0 to 15.0, 195.0 to 282.0, 15.0 to 282.0
    )

    const val GRID_TOP_MM = 90.0
    const val GRID_HEIGHT_MM = 176.0
    val BLOCK_LEFTS_MM = doubleArrayOf(20.0, 82.0, 144.0)
    const val BUBBLE_FIRST_OFFSET_MM = 14.0
    const val BUBBLE_PITCH_X_MM = 8.0
    const val BUBBLE_RADIUS_MM = 3.0
    const val MAX_ROW_PITCH_MM = 14.0

    /** Caixa do QR Code (x, y, largura, altura) — junto do canto superior direito. */
    val QR_BOX_MM = doubleArrayOf(163.0, 21.0, 25.0, 25.0)

    data class Grid(val questionCount: Int, val blocks: Int, val rowsPerBlock: Int, val rowPitch: Double) {
        fun bubbleCenter(question: Int, option: Int): Pair<Double, Double> {
            val idx = question - 1
            val block = idx / rowsPerBlock
            val row = idx % rowsPerBlock
            val x = BLOCK_LEFTS_MM[block] + BUBBLE_FIRST_OFFSET_MM + option * BUBBLE_PITCH_X_MM
            val y = GRID_TOP_MM + rowPitch * (row + 0.5)
            return x to y
        }
    }

    fun gridFor(questionCount: Int): Grid {
        require(questionCount in 1..MAX_QUESTIONS) { "Quantidade de questões deve estar entre 1 e $MAX_QUESTIONS." }
        val rows = if (questionCount <= 30) min(10, questionCount) else ceil(questionCount / 3.0).toInt()
        val blocks = ceil(questionCount / rows.toDouble()).toInt()
        val pitch = min(MAX_ROW_PITCH_MM, GRID_HEIGHT_MM / rows)
        return Grid(questionCount, blocks, rows, pitch)
    }
}
