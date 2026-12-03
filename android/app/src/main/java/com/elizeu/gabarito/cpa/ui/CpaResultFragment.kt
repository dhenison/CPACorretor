package com.elizeu.gabarito.cpa.ui

import android.os.Bundle
import android.view.Gravity
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.ArrayAdapter
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.core.content.ContextCompat
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import com.elizeu.gabarito.R
import com.elizeu.gabarito.cpa.CpaRepository
import com.elizeu.gabarito.cpa.Grading
import com.elizeu.gabarito.cpa.data.ExamEntity
import com.elizeu.gabarito.cpa.data.StudentEntity
import com.elizeu.gabarito.databinding.FragmentCpaResultBinding
import kotlinx.coroutines.launch
import java.math.BigDecimal

/** Confirmação da correção: nota exata (BigDecimal), "Salvar Nota" e "Corrigir Novamente". */
class CpaResultFragment : Fragment() {

    companion object {
        private const val ARG_EXAM = "exam"
        private const val ARG_STUDENT = "student"
        private const val ARG_ANSWERS = "answers"

        /** Respostas codificadas como texto: 'A'..'E', '*' (múltipla) ou '_' (em branco). */
        fun newInstance(examId: Long, studentId: Long?, answers: Map<Int, Char?>) = CpaResultFragment().apply {
            val n = answers.keys.maxOrNull() ?: 0
            arguments = Bundle().apply {
                putLong(ARG_EXAM, examId)
                putLong(ARG_STUDENT, studentId ?: -1L)
                putString(ARG_ANSWERS, (1..n).joinToString("") { (answers[it] ?: '_').toString() })
            }
        }
    }

    private var _b: FragmentCpaResultBinding? = null
    private val b get() = _b!!
    private lateinit var repo: CpaRepository
    private lateinit var exam: ExamEntity
    private var questions: List<Grading.Question> = emptyList()
    private val answers = LinkedHashMap<Int, Char?>()
    private var student: StudentEntity? = null
    private var classStudents: List<StudentEntity> = emptyList()

    override fun onCreateView(inflater: LayoutInflater, container: ViewGroup?, savedInstanceState: Bundle?): View {
        _b = FragmentCpaResultBinding.inflate(inflater, container, false)
        return b.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        repo = CpaRepository(requireContext())
        val args = requireArguments()
        args.getString(ARG_ANSWERS, "").forEachIndexed { i, c -> answers[i + 1] = if (c == '_') null else c }
        b.btnRetry.setOnClickListener { parentFragmentManager.popBackStack() }
        b.btnSave.setOnClickListener { save() }
        b.btnSave.isEnabled = false

        viewLifecycleOwner.lifecycleScope.launch {
            val e = repo.dao.exam(args.getLong(ARG_EXAM))
            if (e == null) {
                Toast.makeText(requireContext(), "Avaliação não encontrada no celular.", Toast.LENGTH_LONG).show()
                parentFragmentManager.popBackStack()
                return@launch
            }
            exam = e
            questions = repo.gradingQuestions(e.id)
            classStudents = repo.dao.studentsOfClass(e.classId)
            val sid = args.getLong(ARG_STUDENT, -1L)
            student = classStudents.firstOrNull { it.id == sid }
            b.txtExam.text = "${e.title} · ${e.className}"
            if (student != null) {
                b.txtStudent.text = student!!.fullName
                b.spinnerStudent.visibility = View.GONE
                val prev = repo.dao.graded(e.id, student!!.id)
                if (prev != null) {
                    b.txtWarning.text = "Este aluno já tem nota ${Grading.format(BigDecimal(prev.finalScore))}. Salvar substituirá a nota."
                    b.txtWarning.visibility = View.VISIBLE
                }
            } else {
                b.txtStudent.text = "Aluno não identificado (QR Code não lido)"
                b.spinnerStudent.visibility = View.VISIBLE
                b.spinnerStudent.adapter = ArrayAdapter(requireContext(), android.R.layout.simple_spinner_dropdown_item,
                    listOf("Selecione o aluno") + classStudents.map { "${it.fullName} (${it.studentCode})" })
            }
            val multi = answers.filterValues { it == '*' }.keys
            if (multi.isNotEmpty()) {
                b.txtWarning.text = (b.txtWarning.text.toString() + "\nMarcação múltipla nas questões: " +
                    multi.joinToString(", ")).trim()
                b.txtWarning.visibility = View.VISIBLE
            }
            render()
            b.btnSave.isEnabled = true
        }
    }

    private fun render() {
        val outcome = Grading.grade(questions, answers)
        b.txtNota.text = Grading.format(outcome.score)
        b.txtSummary.text = "de ${Grading.format(outcome.total)} pontos · ${outcome.correct} acertos · " +
            "${outcome.wrong} erros · ${outcome.blank} em branco"
        b.listContainer.removeAllViews()
        val ok = ContextCompat.getColor(requireContext(), R.color.correct)
        val bad = ContextCompat.getColor(requireContext(), R.color.wrong)
        val muted = ContextCompat.getColor(requireContext(), R.color.text_secondary)
        for (d in outcome.details) {
            val row = LinearLayout(requireContext()).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(8), dp(10), dp(8), dp(10))
                setBackgroundResource(R.drawable.bg_row)
                isClickable = true
                setOnClickListener { editAnswer(d.number) }
            }
            val detected = when (d.detected) { null -> "—"; '*' -> "múltipla"; else -> d.detected.toString() }
            row.addView(TextView(requireContext()).apply {
                text = String.format("%02d", d.number)
                textSize = 16f
                setTypeface(typeface, android.graphics.Typeface.BOLD)
                layoutParams = LinearLayout.LayoutParams(dp(44), ViewGroup.LayoutParams.WRAP_CONTENT)
            })
            row.addView(TextView(requireContext()).apply {
                text = "Aluno: $detected   ·   Correta: ${d.correct}"
                textSize = 15f
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            })
            row.addView(TextView(requireContext()).apply {
                text = when { d.ok -> "✓"; d.detected == null -> "branco"; else -> "✗" }
                textSize = 16f
                setTextColor(when { d.ok -> ok; d.detected == null -> muted; else -> bad })
            })
            b.listContainer.addView(row)
        }
    }

    /** Ajuste manual de uma leitura duvidosa. */
    private fun editAnswer(q: Int) {
        val items = arrayOf("A", "B", "C", "D", "E", "Em branco")
        AlertDialog.Builder(requireContext())
            .setTitle("Questão $q — resposta do aluno")
            .setItems(items) { _, which ->
                answers[q] = if (which < 5) items[which][0] else null
                render()
            }
            .show()
    }

    private fun save() {
        val target = student ?: run {
            val pos = b.spinnerStudent.selectedItemPosition
            if (pos <= 0) {
                Toast.makeText(requireContext(), "Selecione o aluno.", Toast.LENGTH_SHORT).show()
                return
            }
            classStudents[pos - 1]
        }
        b.btnSave.isEnabled = false
        b.btnRetry.isEnabled = false
        viewLifecycleOwner.lifecycleScope.launch {
            val res = repo.saveGrade(exam.id, target.id, answers)
            val nota = Grading.format(res.outcome.score)
            val msg = when {
                res.sentToServer -> "Nota $nota de ${target.fullName} enviada para Provas Corrigidas."
                res.message != null -> "Nota $nota salva no celular. Envio pendente: ${res.message}"
                else -> "Nota $nota salva no celular (modo offline). Exporte o .JSON ou sincronize depois."
            }
            Toast.makeText(requireContext(), msg, Toast.LENGTH_LONG).show()
            // Volta para a câmera, pronta para o próximo cartão.
            parentFragmentManager.popBackStack()
        }
    }

    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    override fun onDestroyView() {
        super.onDestroyView()
        _b = null
    }
}
