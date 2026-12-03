package com.elizeu.gabarito.cpa.ui

import android.net.Uri
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import com.elizeu.gabarito.MainActivity
import com.elizeu.gabarito.cpa.CpaRepository
import com.elizeu.gabarito.cpa.Grading
import com.elizeu.gabarito.cpa.data.ExamSummary
import com.elizeu.gabarito.databinding.DialogServerBinding
import com.elizeu.gabarito.databinding.FragmentCpaHomeBinding
import com.elizeu.gabarito.databinding.ItemExamBinding
import com.elizeu.gabarito.ui.HomeFragment
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.math.BigDecimal

/** Tela inicial: servidor Wi-Fi, sincronização/arquivos .JSON e Provas Cadastradas. */
class CpaHomeFragment : Fragment() {

    private var _b: FragmentCpaHomeBinding? = null
    private val b get() = _b!!
    private lateinit var repo: CpaRepository

    private val importFile = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        uri?.let { importPackage(it) }
    }

    private val exportFile = registerForActivityResult(ActivityResultContracts.CreateDocument("application/json")) { uri: Uri? ->
        uri?.let { exportGrades(it) }
    }

    override fun onCreateView(inflater: LayoutInflater, container: ViewGroup?, savedInstanceState: Bundle?): View {
        _b = FragmentCpaHomeBinding.inflate(inflater, container, false)
        return b.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        repo = CpaRepository(requireContext())
        b.btnServer.setOnClickListener { showServerDialog() }
        b.btnSync.setOnClickListener { sync() }
        b.btnImport.setOnClickListener { importFile.launch(arrayOf("application/json", "text/plain", "*/*")) }
        b.btnExport.setOnClickListener { exportFile.launch("notas_cpa_app.json") }
        b.btnGraded.setOnClickListener { (requireActivity() as MainActivity).navigate(GradedFragment()) }
        b.btnLegacy.setOnClickListener { (requireActivity() as MainActivity).navigate(HomeFragment()) }
        b.btnScanAuto.setOnClickListener { openCamera(null) }
    }

    override fun onResume() {
        super.onResume()
        refresh()
    }

    private fun refresh() {
        val prefs = repo.prefs
        b.txtServer.text = if (prefs.isConfigured) {
            "Servidor: ${prefs.baseUrl}" + if (prefs.lastSync.isNotBlank()) "\nÚltima sincronização: ${prefs.lastSync.replace('T', ' ')}" else ""
        } else {
            "Servidor não configurado. Toque em Servidor ou use Importar .JSON (modo offline)."
        }
        viewLifecycleOwner.lifecycleScope.launch {
            val exams = repo.dao.examSummaries()
            val pending = exams.sumOf { it.pendingCount }
            b.txtPending.text = if (pending > 0) "$pending nota(s) aguardando envio ao computador." else ""
            b.txtPending.visibility = if (pending > 0) View.VISIBLE else View.GONE
            b.listExams.removeAllViews()
            b.txtEmpty.visibility = if (exams.isEmpty()) View.VISIBLE else View.GONE
            b.btnScanAuto.isEnabled = exams.isNotEmpty()
            exams.forEach { b.listExams.addView(examCard(it)) }
        }
    }

    private fun examCard(e: ExamSummary): View {
        val item = ItemExamBinding.inflate(layoutInflater, b.listExams, false)
        item.txtTitle.text = e.title
        item.txtClass.text = e.className
        item.txtMeta.text = "${e.questionCount} questões · ${Grading.format(BigDecimal(e.totalPoints))} pts · " +
            "${e.gradedCount} corrigida(s)"
        item.root.setOnClickListener { openCamera(e.id) }
        item.btnCorrigir.setOnClickListener { openCamera(e.id) }
        return item.root
    }

    private fun openCamera(examId: Long?) {
        (requireActivity() as MainActivity).navigate(CameraScanFragment.newInstance(examId))
    }

    private fun showServerDialog() {
        val d = DialogServerBinding.inflate(layoutInflater)
        val prefs = repo.prefs
        d.inputHost.setText(prefs.host)
        d.inputPort.setText(prefs.port.toString())
        d.inputPin.setText(prefs.pin)
        AlertDialog.Builder(requireContext())
            .setTitle("Servidor do computador (Wi-Fi)")
            .setView(d.root)
            .setPositiveButton("Salvar e testar") { _, _ ->
                prefs.host = d.inputHost.text.toString().removePrefix("http://").substringBefore(':').trim('/')
                prefs.port = d.inputPort.text.toString().toIntOrNull() ?: 8000
                prefs.pin = d.inputPin.text.toString()
                testConnection()
            }
            .setNegativeButton("Cancelar", null)
            .show()
    }

    private fun testConnection() {
        setBusy(true, "Testando conexão...")
        viewLifecycleOwner.lifecycleScope.launch {
            try {
                val name = repo.testConnection()
                toast("Conectado ao $name. Sincronizando...")
                setBusy(false)
                sync()
            } catch (e: Exception) {
                setBusy(false)
                toast(e.message ?: "Falha na conexão.")
            }
            refresh()
        }
    }

    private fun sync() {
        if (!repo.prefs.isConfigured) {
            showServerDialog()
            return
        }
        setBusy(true, "Sincronizando com o computador...")
        viewLifecycleOwner.lifecycleScope.launch {
            try {
                toast(repo.syncWithServer())
            } catch (e: Exception) {
                toast(e.message ?: "Falha na sincronização.")
            }
            setBusy(false)
            refresh()
        }
    }

    private fun importPackage(uri: Uri) {
        setBusy(true, "Importando provas do arquivo...")
        viewLifecycleOwner.lifecycleScope.launch {
            try {
                val text = withContext(Dispatchers.IO) {
                    requireContext().contentResolver.openInputStream(uri)?.use { it.readBytes().toString(Charsets.UTF_8) }
                } ?: throw IllegalArgumentException("Não foi possível ler o arquivo.")
                repo.importPackage(text)
                toast("Provas e alunos importados do arquivo.")
            } catch (e: Exception) {
                toast("Arquivo inválido: ${e.message}")
            }
            setBusy(false)
            refresh()
        }
    }

    private fun exportGrades(uri: Uri) {
        viewLifecycleOwner.lifecycleScope.launch {
            try {
                val json = repo.exportGradesJson(onlyPending = false)
                withContext(Dispatchers.IO) {
                    requireContext().contentResolver.openOutputStream(uri)?.use { it.write(json.toByteArray()) }
                }
                toast("Notas exportadas. No computador: Provas Corrigidas > Importar notas do app (.JSON).")
            } catch (e: Exception) {
                toast(e.message ?: "Falha ao exportar.")
            }
        }
    }

    private fun setBusy(busy: Boolean, message: String = "") {
        b.progress.visibility = if (busy) View.VISIBLE else View.GONE
        b.txtStatus.text = message
        b.txtStatus.visibility = if (busy) View.VISIBLE else View.GONE
        b.btnSync.isEnabled = !busy
    }

    private fun toast(msg: String) = Toast.makeText(requireContext(), msg, Toast.LENGTH_LONG).show()

    override fun onDestroyView() {
        super.onDestroyView()
        _b = null
    }
}
