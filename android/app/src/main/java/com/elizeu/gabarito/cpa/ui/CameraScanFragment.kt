package com.elizeu.gabarito.cpa.ui

import android.Manifest
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.ArrayAdapter
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.core.content.ContextCompat
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import com.elizeu.gabarito.ImageUtils
import com.elizeu.gabarito.MainActivity
import com.elizeu.gabarito.cpa.CardProcessor
import com.elizeu.gabarito.cpa.CpaCardReader
import com.elizeu.gabarito.cpa.CpaRepository
import com.elizeu.gabarito.cpa.data.ExamSummary
import com.elizeu.gabarito.databinding.FragmentCameraScanBinding
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

/** Câmera nativa (CameraX) para fotografar o Cartão-Resposta CPA. */
class CameraScanFragment : Fragment() {

    companion object {
        private const val ARG_EXAM = "exam_id"

        fun newInstance(examId: Long?) = CameraScanFragment().apply {
            arguments = Bundle().apply { putLong(ARG_EXAM, examId ?: -1L) }
        }
    }

    private var _b: FragmentCameraScanBinding? = null
    private val b get() = _b!!
    private lateinit var repo: CpaRepository
    private var imageCapture: ImageCapture? = null
    private var exams: List<ExamSummary> = emptyList()
    private var processing = false
    private var askedPermission = false

    private val requestCamera = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) startCamera() else status("Permissão da câmera negada. Use o botão Galeria.")
    }

    private val pickImage = registerForActivityResult(ActivityResultContracts.GetContent()) { uri: Uri? ->
        uri?.let { processUri(it) }
    }

    override fun onCreateView(inflater: LayoutInflater, container: ViewGroup?, savedInstanceState: Bundle?): View {
        _b = FragmentCameraScanBinding.inflate(inflater, container, false)
        return b.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        repo = CpaRepository(requireContext())
        b.btnCapture.setOnClickListener { capture() }
        b.btnGallery.setOnClickListener { pickImage.launch("image/*") }
        b.btnBack.setOnClickListener { parentFragmentManager.popBackStack() }
        viewLifecycleOwner.lifecycleScope.launch {
            exams = repo.dao.examSummaries()
            val labels = listOf("Identificar pelo QR Code") + exams.map { "${it.title} — ${it.className}" }
            b.spinnerExam.adapter = ArrayAdapter(requireContext(), android.R.layout.simple_spinner_dropdown_item, labels)
            val preset = requireArguments().getLong(ARG_EXAM, -1L)
            val idx = exams.indexOfFirst { it.id == preset }
            if (idx >= 0) b.spinnerExam.setSelection(idx + 1)
        }
    }

    override fun onResume() {
        super.onResume()
        processing = false
        setBusy(false)
        status("Enquadre a folha inteira com os 4 quadrados pretos dentro da moldura.")
        if (ContextCompat.checkSelfPermission(requireContext(), Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            startCamera()
        } else if (!askedPermission) {
            askedPermission = true
            requestCamera.launch(Manifest.permission.CAMERA)
        } else {
            status("Sem permissão da câmera. Use o botão Galeria ou libere a câmera nas configurações.")
        }
    }

    private fun selectedExamId(): Long? {
        val pos = b.spinnerExam.selectedItemPosition
        return if (pos > 0 && pos - 1 < exams.size) exams[pos - 1].id else null
    }

    private fun startCamera() {
        val ctx = requireContext()
        val future = ProcessCameraProvider.getInstance(ctx)
        future.addListener({
            val binding = _b ?: return@addListener
            val provider = future.get()
            val preview = Preview.Builder().build().also { it.setSurfaceProvider(binding.previewView.surfaceProvider) }
            imageCapture = ImageCapture.Builder()
                .setCaptureMode(ImageCapture.CAPTURE_MODE_MAXIMIZE_QUALITY)
                .build()
            try {
                provider.unbindAll()
                provider.bindToLifecycle(viewLifecycleOwner, CameraSelector.DEFAULT_BACK_CAMERA, preview, imageCapture)
            } catch (e: Exception) {
                status("Não foi possível abrir a câmera: ${e.message}")
            }
        }, ContextCompat.getMainExecutor(ctx))
    }

    private fun capture() {
        val ic = imageCapture ?: return
        if (processing) return
        processing = true
        setBusy(true)
        status("Fotografando...")
        val file = ImageUtils.createCameraFile(requireContext())
        ic.takePicture(ImageCapture.OutputFileOptions.Builder(file).build(), ContextCompat.getMainExecutor(requireContext()),
            object : ImageCapture.OnImageSavedCallback {
                override fun onImageSaved(output: ImageCapture.OutputFileResults) = processFile(file)
                override fun onError(exception: ImageCaptureException) {
                    processing = false
                    setBusy(false)
                    status("Falha ao fotografar: ${exception.message}")
                }
            })
    }

    private fun processUri(uri: Uri) {
        processing = true
        setBusy(true)
        viewLifecycleOwner.lifecycleScope.launch {
            val bmp = withContext(Dispatchers.IO) { ImageUtils.decodeUri(requireContext(), uri) }
            if (bmp == null) {
                fail("Erro ao abrir a imagem.")
                return@launch
            }
            analyze(bmp)
        }
    }

    private fun processFile(file: File) {
        viewLifecycleOwner.lifecycleScope.launch {
            val bmp = withContext(Dispatchers.IO) { ImageUtils.decodeFile(file.absolutePath) }
            file.delete()
            if (bmp == null) {
                fail("Erro ao abrir a foto.")
                return@launch
            }
            analyze(bmp)
        }
    }

    private suspend fun analyze(bmp: android.graphics.Bitmap) {
        status("Lendo QR Code e bolhas...")
        val selected = selectedExamId()
        try {
            val read = CardProcessor.process(bmp, selected) { id -> repo.dao.exam(id)?.questionCount }
            if (selected != null && read.examId != selected) {
                val other = read.examId?.let { repo.dao.exam(it)?.title } ?: "outra avaliação"
                fail("Este cartão pertence a \"$other\". Escolha a avaliação correta.")
                return
            }
            (requireActivity() as MainActivity).navigate(
                CpaResultFragment.newInstance(read.examId!!, read.studentId, read.answers)
            )
        } catch (e: CpaCardReader.ReadException) {
            fail(e.message ?: "Não foi possível ler o cartão.")
        } catch (e: IllegalArgumentException) {
            fail(e.message ?: "Cartão incompatível com a avaliação.")
        }
    }

    private fun fail(msg: String) {
        processing = false
        setBusy(false)
        status(msg)
    }

    private fun setBusy(busy: Boolean) {
        val binding = _b ?: return
        binding.progress.visibility = if (busy) View.VISIBLE else View.GONE
        binding.btnCapture.isEnabled = !busy
        binding.btnGallery.isEnabled = !busy
    }

    private fun status(msg: String) {
        _b?.txtStatus?.text = msg
    }

    override fun onDestroyView() {
        super.onDestroyView()
        _b = null
    }
}
