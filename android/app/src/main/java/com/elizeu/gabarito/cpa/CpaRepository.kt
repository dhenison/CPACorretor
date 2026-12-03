package com.elizeu.gabarito.cpa

import android.content.Context
import com.elizeu.gabarito.cpa.data.ClassEntity
import com.elizeu.gabarito.cpa.data.CpaDatabase
import com.elizeu.gabarito.cpa.data.ExamEntity
import com.elizeu.gabarito.cpa.data.ExamQuestionEntity
import com.elizeu.gabarito.cpa.data.GradedExamEntity
import com.elizeu.gabarito.cpa.data.StudentEntity
import com.elizeu.gabarito.cpa.net.ApiClient
import com.elizeu.gabarito.cpa.net.ServerPrefs
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Fonte única de dados do app: banco local (Room) + sincronização com o servidor
 * (Wi-Fi) ou por arquivos .JSON (modo offline).
 */
class CpaRepository(context: Context) {
    val prefs = ServerPrefs(context)
    val dao = CpaDatabase.get(context).dao()
    private val api = ApiClient(prefs)

    data class SaveResult(val outcome: Grading.Outcome, val sentToServer: Boolean, val message: String?)

    private fun now(): String = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US).format(Date())

    suspend fun gradingQuestions(examId: Long): List<Grading.Question> =
        dao.questions(examId).map {
            Grading.Question(it.questionNumber, it.correctOption.first(), Grading.parsePoints(it.points))
        }

    // ------------------------------------------------------------- sincronização Wi-Fi

    suspend fun testConnection(): String = withContext(Dispatchers.IO) {
        val health = JSONObject(api.get("/api/health"))
        api.get("/api/stats")
        health.optString("school", "Servidor CPA")
    }

    /** Baixa turmas/alunos/provas e envia as notas pendentes. Retorna resumo. */
    suspend fun syncWithServer(): String = withContext(Dispatchers.IO) {
        val sent = pushPending()
        importPackage(api.get("/api/sync/package"))
        prefs.lastSync = now()
        val exams = dao.examSummaries().size
        "Sincronizado: $exams avaliações baixadas, $sent notas enviadas."
    }

    /** Envia as notas corrigidas offline. Retorna quantas foram aceitas. */
    suspend fun pushPending(): Int = withContext(Dispatchers.IO) {
        val pending = dao.pending()
        if (pending.isEmpty() || !prefs.isConfigured) return@withContext 0
        val arr = JSONArray()
        pending.forEach { arr.put(gradeJson(it, "app")) }
        val res = JSONObject(api.postJson("/api/omr/grades/batch", JSONObject().put("grades", arr)))
        val failed = HashSet<Pair<Long, Long>>()
        val errors = res.optJSONArray("errors") ?: JSONArray()
        for (i in 0 until errors.length()) {
            val e = errors.getJSONObject(i)
            failed.add(e.getLong("exam_id") to e.getLong("student_id"))
        }
        pending.filter { (it.examId to it.studentId) !in failed }.forEach { dao.markSynced(it.examId, it.studentId) }
        res.optInt("saved", 0)
    }

    private fun gradeJson(g: GradedExamEntity, source: String) = JSONObject()
        .put("exam_id", g.examId)
        .put("student_id", g.studentId)
        .put("answers", JSONObject(g.answersJson))
        .put("source", source)
        .put("graded_at", g.gradedAt)

    // ------------------------------------------------------------- modo offline (.JSON)

    /** Importa o pacote do servidor (formato cpa-gabarito/1) vindo da API ou de arquivo. */
    suspend fun importPackage(json: String) = withContext(Dispatchers.IO) {
        val o = JSONObject(json)
        if (!o.optString("format").startsWith("cpa-gabarito/")) {
            throw IllegalArgumentException("Arquivo não é um pacote do CPA Gabarito.")
        }
        val classes = o.getJSONArray("classes").objects().map {
            ClassEntity(it.getLong("id"), it.getString("segment"), it.getString("name"))
        }
        val students = o.getJSONArray("students").objects().map {
            StudentEntity(it.getLong("id"), it.getString("student_code"), it.getString("full_name"), it.getLong("class_id"))
        }
        val exams = ArrayList<ExamEntity>()
        val questions = ArrayList<ExamQuestionEntity>()
        for (e in o.getJSONArray("exams").objects()) {
            exams.add(ExamEntity(e.getLong("id"), e.getString("title"), e.getLong("class_id"),
                e.getString("class_name"), e.getInt("question_count"), e.getString("total_points")))
            for (q in e.getJSONArray("questions").objects()) {
                questions.add(ExamQuestionEntity(e.getLong("id"), q.getInt("question_number"),
                    q.getString("correct_option"), q.getString("points")))
            }
        }
        dao.replaceCatalog(classes, students, exams, questions)
    }

    /** Arquivo .JSON com as notas para importar no painel (Provas Corrigidas > Importar). */
    suspend fun exportGradesJson(onlyPending: Boolean): String = withContext(Dispatchers.IO) {
        val list = if (onlyPending) dao.pending() else dao.allGraded()
        val arr = JSONArray()
        list.forEach { arr.put(gradeJson(it, "app-json")) }
        JSONObject().put("format", "cpa-gabarito-notas/1").put("generated_at", now()).put("grades", arr).toString(2)
    }

    // ------------------------------------------------------------- correção

    /** Salvar Nota: grava no celular e tenta enviar imediatamente ao computador. */
    suspend fun saveGrade(examId: Long, studentId: Long, answers: Map<Int, Char?>): SaveResult =
        withContext(Dispatchers.IO) {
            val outcome = Grading.grade(gradingQuestions(examId), answers)
            val entity = GradedExamEntity(
                examId = examId, studentId = studentId,
                answersJson = Grading.answersToJson(outcome.details.associate { it.number to it.detected }),
                correctCount = outcome.correct, wrongCount = outcome.wrongTotal, blankCount = outcome.blank,
                finalScore = outcome.score.toPlainString(), gradedAt = now(), synced = false
            )
            dao.upsertGraded(entity)
            if (!prefs.isConfigured) return@withContext SaveResult(outcome, false, null)
            try {
                api.postJson("/api/omr/grades", gradeJson(entity, "app"))
                dao.markSynced(examId, studentId)
                SaveResult(outcome, true, null)
            } catch (e: Exception) {
                SaveResult(outcome, false, e.message)
            }
        }

    private fun JSONArray.objects(): List<JSONObject> = (0 until length()).map { getJSONObject(it) }
}
