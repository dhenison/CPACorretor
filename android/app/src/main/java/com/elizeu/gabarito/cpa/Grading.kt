package com.elizeu.gabarito.cpa

import org.json.JSONObject
import java.math.BigDecimal
import java.math.RoundingMode

/** Cálculo exato da nota (BigDecimal), igual a `web_backend/app/services/grading.py`. */
object Grading {

    data class Question(val number: Int, val correct: Char, val points: BigDecimal)

    data class Detail(val number: Int, val detected: Char?, val correct: Char, val points: BigDecimal) {
        val ok: Boolean get() = detected != null && detected == correct
    }

    data class Outcome(
        val details: List<Detail>,
        val correct: Int,
        val wrong: Int,
        val blank: Int,
        val score: BigDecimal,
        val total: BigDecimal
    ) {
        /** Erros no boletim = tudo que não foi acerto (inclui em branco). */
        val wrongTotal: Int get() = wrong + blank
    }

    fun parsePoints(text: String): BigDecimal =
        BigDecimal(text.trim().replace(',', '.')).setScale(2, RoundingMode.HALF_UP)

    fun grade(questions: List<Question>, answers: Map<Int, Char?>): Outcome {
        var ok = 0
        var wrong = 0
        var blank = 0
        var score = BigDecimal.ZERO
        var total = BigDecimal.ZERO
        val details = questions.sortedBy { it.number }.map { q ->
            total += q.points
            val a = answers[q.number]
            when {
                a == null -> blank++
                a == q.correct -> {
                    ok++
                    score += q.points
                }
                else -> wrong++
            }
            Detail(q.number, a, q.correct, q.points)
        }
        return Outcome(details, ok, wrong, blank, score.setScale(2, RoundingMode.HALF_UP), total.setScale(2, RoundingMode.HALF_UP))
    }

    fun format(value: BigDecimal): String =
        value.setScale(2, RoundingMode.HALF_UP).toPlainString().replace('.', ',')

    fun answersToJson(answers: Map<Int, Char?>): String {
        val o = JSONObject()
        for ((k, v) in answers.toSortedMap()) o.put(k.toString(), v?.toString() ?: JSONObject.NULL)
        return o.toString()
    }

    fun answersFromJson(json: String): Map<Int, Char?> {
        val o = JSONObject(json)
        val out = LinkedHashMap<Int, Char?>()
        for (key in o.keys()) {
            val n = key.toIntOrNull() ?: continue
            out[n] = if (o.isNull(key)) null else o.getString(key).firstOrNull()
        }
        return out
    }

    /** QR Code do cartão: {"exam_id": X, "student_id": Y}. */
    fun parseQr(text: String?): Pair<Long, Long>? = try {
        val o = JSONObject(text ?: "")
        o.getLong("exam_id") to o.getLong("student_id")
    } catch (_: Exception) {
        null
    }
}
