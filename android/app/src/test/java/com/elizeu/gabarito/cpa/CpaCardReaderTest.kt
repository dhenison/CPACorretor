package com.elizeu.gabarito.cpa

import org.json.JSONArray
import org.junit.Assert.assertEquals
import org.junit.Test
import java.io.File
import java.math.BigDecimal

/**
 * Fotos sintéticas do Cartão-Resposta CPA (PDF real do servidor, marcado, com
 * perspectiva, sombra e ruído), em cinza 8 bits. As respostas esperadas são as
 * mesmas lidas pelo leitor Python do servidor: os dois leitores devem concordar.
 * Casos: 30 questões, folha de cabeça para baixo, sem QR Code e marcação múltipla/em branco.
 */
class CpaCardReaderTest {

    private fun res(name: String) = File(javaClass.classLoader!!.getResource("cpa/$name")!!.toURI())

    @Test
    fun readsSyntheticPhotosLikeServer() {
        val cases = JSONArray(res("cases.json").readText())
        for (i in 0 until cases.length()) {
            val c = cases.getJSONObject(i)
            val w = c.getInt("w")
            val h = c.getInt("h")
            val bytes = res(c.getString("file")).readBytes()
            val gray = IntArray(w * h) { bytes[it].toInt() and 0xff }
            val qr = if (c.isNull("qr")) null else c.getJSONArray("qr").let { it.getDouble(0) to it.getDouble(1) }
            val r = CpaCardReader.read(gray, w, h, c.getInt("n"), qr)
            val got = (1..c.getInt("n")).joinToString("") { (r.answers[it] ?: '_').toString() }
            assertEquals(c.getString("file"), c.getString("expected"), got)
        }
    }

    @Test
    fun gradingIsExact() {
        val qs = (1..3).map { Grading.Question(it, 'A', Grading.parsePoints("0,1")) }
        val o = Grading.grade(qs, mapOf(1 to 'A', 2 to 'A', 3 to '*'))
        assertEquals(BigDecimal("0.20"), o.score)
        assertEquals(1, o.wrong)
        assertEquals(7L to 42L, Grading.parseQr("{\"exam_id\":7,\"student_id\":42}"))
    }

    @Test
    fun layoutMatchesServer() {
        val g = CardLayout.gridFor(30)
        assertEquals(3, g.blocks)
        assertEquals(10, g.rowsPerBlock)
        assertEquals(20.0 + 14.0 to 90.0 + 7.0, g.bubbleCenter(1, 0))
        assertEquals(3, CardLayout.gridFor(60).blocks)
    }
}
