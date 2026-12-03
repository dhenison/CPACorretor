package com.elizeu.gabarito.cpa.ui

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import android.widget.Toast
import androidx.core.content.ContextCompat
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import com.elizeu.gabarito.R
import com.elizeu.gabarito.cpa.CpaRepository
import com.elizeu.gabarito.cpa.Grading
import com.elizeu.gabarito.cpa.ReportExporter
import com.elizeu.gabarito.cpa.data.ExamEntity
import com.elizeu.gabarito.cpa.data.StudentScore
import com.elizeu.gabarito.databinding.FragmentGradedBinding
import com.elizeu.gabarito.databinding.ItemExamBinding
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.math.BigDecimal

/** Provas Corrigidas no celular, com compartilhamento de CSV e PDF. */
class GradedFragment : Fragment() {

    private var _b: FragmentGradedBinding? = null
    private val b get() = _b!!
    private lateinit var repo: CpaRepository
    private var current: ExamEntity? = null
    private var rows: List<StudentScore> = emptyList()

    override fun onCreateView(inflater: LayoutInflater, container: ViewGroup?, savedInstanceState: Bundle?): View {
        _b = FragmentGradedBinding.inflate(inflater, container, false)
        return b.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        repo = CpaRepository(requireContext())
        b.btnBack.setOnClickListener {
            if (current != null) showExams() else parentFragmentManager.popBackStack()
        }
        b.btnCsv.setOnClickListener { share(pdf = false) }
        b.btnPdf.setOnClickListener { share(pdf = true) }
        showExams()
    }

    private fun showExams() {
        current = null
        b.txtTitle.text = "Provas Corrigidas"
        b.actions.visibility = View.GONE
        viewLifecycleOwner.lifecycleScope.launch {
            val exams = repo.dao.examSummaries().filter { it.gradedCount > 0 }
            b.list.removeAllViews()
            b.txtEmpty.visibility = if (exams.isEmpty()) View.VISIBLE else View.GONE
            for (e in exams) {
                val item = ItemExamBinding.inflate(layoutInflater, b.list, false)
                item.txtTitle.text = e.title
                item.txtClass.text = e.className
                item.txtMeta.text = "${e.gradedCount} corrigida(s)" +
                    if (e.pendingCount > 0) " · ${e.pendingCount} aguardando envio" else " · tudo enviado"
                item.btnCorrigir.text = "Ver notas"
                item.btnCorrigir.setOnClickListener { showExam(e.id) }
                item.root.setOnClickListener { showExam(e.id) }
                b.list.addView(item.root)
            }
        }
    }

    private fun showExam(examId: Long) {
        viewLifecycleOwner.lifecycleScope.launch {
            val exam = repo.dao.exam(examId) ?: return@launch
            current = exam
            rows = repo.dao.scores(examId)
            b.txtTitle.text = "${exam.title} · ${exam.className}"
            b.actions.visibility = View.VISIBLE
            b.txtEmpty.visibility = View.GONE
            b.list.removeAllViews()
            val green = ContextCompat.getColor(requireContext(), R.color.primary)
            val orange = ContextCompat.getColor(requireContext(), R.color.secondary)
            rows.forEachIndexed { i, r ->
                val tv = TextView(requireContext()).apply {
                    textSize = 15f
                    setPadding(dp(8), dp(12), dp(8), dp(12))
                    setBackgroundResource(R.drawable.bg_row)
                    text = "${i + 1}. ${r.fullName}\n" + if (r.finalScore != null) {
                        "Nota ${Grading.format(BigDecimal(r.finalScore))} · ${r.correctCount} acertos" +
                            if (r.synced == false) " · aguardando envio" else ""
                    } else "Pendente"
                    setTextColor(if (r.finalScore != null) green else orange)
                }
                b.list.addView(tv)
            }
        }
    }

    private fun share(pdf: Boolean) {
        val exam = current ?: return
        viewLifecycleOwner.lifecycleScope.launch {
            try {
                val file = withContext(Dispatchers.IO) {
                    if (pdf) ReportExporter.pdf(requireContext(), exam, rows) else ReportExporter.csv(requireContext(), exam, rows)
                }
                ReportExporter.share(requireContext(), file, if (pdf) "application/pdf" else "text/csv")
            } catch (e: Exception) {
                Toast.makeText(requireContext(), e.message ?: "Falha ao gerar arquivo.", Toast.LENGTH_LONG).show()
            }
        }
    }

    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    override fun onDestroyView() {
        super.onDestroyView()
        _b = null
    }
}
