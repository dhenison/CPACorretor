package com.elizeu.gabarito.cpa

import android.content.Context
import android.content.Intent
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Rect
import android.graphics.pdf.PdfDocument
import androidx.core.content.FileProvider
import com.elizeu.gabarito.R
import com.elizeu.gabarito.cpa.data.ExamEntity
import com.elizeu.gabarito.cpa.data.StudentScore
import java.io.File
import java.math.BigDecimal
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Gera CSV e PDF das notas e compartilha via FileProvider. */
object ReportExporter {

    private fun safe(name: String) = name.replace(Regex("[^A-Za-z0-9À-ÿ_-]+"), "_").take(60)

    private fun dir(context: Context) = File(context.cacheDir, "relatorios").apply { mkdirs() }

    fun csv(context: Context, exam: ExamEntity, rows: List<StudentScore>): File {
        val f = File(dir(context), "Notas_${safe(exam.title)}_${safe(exam.className)}.csv")
        val sb = StringBuilder("﻿")
        sb.append("Avaliação;${exam.title.replace(";", ",")}\nTurma;${exam.className}\nValor;${exam.totalPoints.replace('.', ',')}\n\n")
        sb.append("Nº;Matrícula;Aluno;Acertos;Erros;Nota\n")
        rows.forEachIndexed { i, r ->
            sb.append("${i + 1};${r.studentCode};${r.fullName.replace(";", ",")};")
            sb.append("${r.correctCount ?: ""};${r.wrongCount ?: ""};")
            sb.append(r.finalScore?.let { Grading.format(BigDecimal(it)) } ?: "Pendente").append('\n')
        }
        f.writeText(sb.toString(), Charsets.UTF_8)
        return f
    }

    fun pdf(context: Context, exam: ExamEntity, rows: List<StudentScore>): File {
        val f = File(dir(context), "Relatorio_${safe(exam.title)}_${safe(exam.className)}.pdf")
        val doc = PdfDocument()
        val green = Color.parseColor("#123826")
        val orange = Color.parseColor("#E87A1E")
        val text = Paint(Paint.ANTI_ALIAS_FLAG).apply { textSize = 10f; color = Color.BLACK }
        val bold = Paint(text).apply { isFakeBoldText = true }
        val white = Paint(bold).apply { color = Color.WHITE }
        val fill = Paint().apply { color = green }
        val soft = Paint().apply { color = Color.parseColor("#E8EEEB") }
        val logo = BitmapFactory.decodeResource(context.resources, R.drawable.logo_cpa)
        val graded = rows.mapNotNull { it.finalScore?.let(::BigDecimal) }
        val avg = if (graded.isEmpty()) "—" else Grading.format(
            graded.fold(BigDecimal.ZERO, BigDecimal::add).divide(BigDecimal(graded.size), 2, java.math.RoundingMode.HALF_UP))

        var pageNo = 0
        var page: PdfDocument.Page? = null
        var y = 0f
        fun header() {
            pageNo++
            page = doc.startPage(PdfDocument.PageInfo.Builder(595, 842, pageNo).create())
            val c = page!!.canvas
            logo?.let { c.drawBitmap(it, null, Rect(40, 30, 92, 87), null) }
            c.drawText("COLÉGIO PROF. AFONSO — Tucumã/PA", 104f, 48f, Paint(bold).apply { textSize = 14f; color = green })
            c.drawText("Relatório de Notas · ${exam.title}", 104f, 66f, Paint(bold).apply { textSize = 12f })
            c.drawText("Turma: ${exam.className} · Valor: ${Grading.format(BigDecimal(exam.totalPoints))} pts · " +
                "Média: $avg · Corrigidas: ${graded.size}/${rows.size}", 104f, 82f, text)
            c.drawRect(40f, 100f, 555f, 120f, fill)
            listOf("Nº" to 46f, "Aluno" to 72f, "Matrícula" to 340f, "Acertos" to 420f, "Erros" to 470f, "Nota" to 512f)
                .forEach { (t, x) -> c.drawText(t, x, 114f, white) }
            y = 120f
        }
        header()
        rows.forEachIndexed { i, r ->
            if (y > 760f) {
                doc.finishPage(page)
                header()
            }
            val c = page!!.canvas
            if (i % 2 == 1) c.drawRect(40f, y, 555f, y + 18f, soft)
            c.drawText("${i + 1}", 46f, y + 13f, text)
            c.drawText(r.fullName.take(42), 72f, y + 13f, text)
            c.drawText(r.studentCode, 340f, y + 13f, text)
            c.drawText(r.correctCount?.toString() ?: "—", 430f, y + 13f, text)
            c.drawText(r.wrongCount?.toString() ?: "—", 476f, y + 13f, text)
            if (r.finalScore != null) c.drawText(Grading.format(BigDecimal(r.finalScore)), 512f, y + 13f, bold)
            else c.drawText("Pendente", 506f, y + 13f, Paint(text).apply { color = orange })
            y += 18f
        }
        val c = page!!.canvas
        val signY = minOf(y + 70f, 800f)
        c.drawLine(60f, signY, 260f, signY, text)
        c.drawLine(335f, signY, 535f, signY, text)
        c.drawText("Professor(a) responsável", 100f, signY + 14f, text)
        c.drawText("Coordenação Pedagógica", 380f, signY + 14f, text)
        c.drawText("Emitido em " + SimpleDateFormat("dd/MM/yyyy HH:mm", Locale("pt", "BR")).format(Date()) +
            " — CPA Gabarito (app)", 40f, 830f, Paint(text).apply { textSize = 8f; color = Color.GRAY })
        doc.finishPage(page)
        f.outputStream().use { doc.writeTo(it) }
        doc.close()
        return f
    }

    fun share(context: Context, file: File, mime: String) {
        val uri = FileProvider.getUriForFile(context, context.packageName + ".fileprovider", file)
        val intent = Intent(Intent.ACTION_SEND).apply {
            type = mime
            putExtra(Intent.EXTRA_STREAM, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        context.startActivity(Intent.createChooser(intent, "Compartilhar ${file.name}"))
    }
}
