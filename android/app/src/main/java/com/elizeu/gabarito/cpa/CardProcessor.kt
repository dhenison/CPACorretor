package com.elizeu.gabarito.cpa

import android.graphics.Bitmap
import com.elizeu.gabarito.OmrEngine
import com.google.android.gms.tasks.Task
import com.google.mlkit.vision.barcode.BarcodeScannerOptions
import com.google.mlkit.vision.barcode.BarcodeScanning
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.common.InputImage
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/** Foto -> QR Code (ML Kit) + leitura das bolhas (CpaCardReader). */
object CardProcessor {

    data class Read(
        val examId: Long?,
        val studentId: Long?,
        val answers: Map<Int, Char?>
    )

    private val scanner by lazy {
        BarcodeScanning.getClient(BarcodeScannerOptions.Builder().setBarcodeFormats(Barcode.FORMAT_QR_CODE).build())
    }

    private suspend fun <T> Task<T>.await(): T = suspendCancellableCoroutine { cont ->
        addOnSuccessListener { cont.resume(it) }
        addOnFailureListener { cont.resumeWithException(it) }
        addOnCanceledListener { cont.cancel() }
    }

    private data class Qr(val payload: Pair<Long, Long>?, val center: Pair<Double, Double>?)

    private suspend fun readQr(bmp: Bitmap): Qr = try {
        val codes = scanner.process(InputImage.fromBitmap(bmp, 0)).await()
        val code = codes.firstOrNull { Grading.parseQr(it.rawValue) != null } ?: codes.firstOrNull()
        val box = code?.boundingBox
        Qr(Grading.parseQr(code?.rawValue), box?.let { it.exactCenterX().toDouble() to it.exactCenterY().toDouble() })
    } catch (_: Exception) {
        Qr(null, null)
    }

    /**
     * @param questionCountFor nº de questões da avaliação (pelo id lido no QR ou escolhido na lista).
     */
    suspend fun process(bmp: Bitmap, selectedExamId: Long?, questionCountFor: suspend (Long) -> Int?): Read {
        val qr = readQr(bmp)
        val examId = qr.payload?.first ?: selectedExamId
            ?: throw CpaCardReader.ReadException("QR Code não lido. Escolha a avaliação na lista e tente novamente.")
        val count = questionCountFor(examId)
            ?: throw CpaCardReader.ReadException("Avaliação #$examId não está no celular. Sincronize com o computador.")
        return withContext(Dispatchers.Default) {
            val gray = OmrEngine.toGray(bmp)
            val res = CpaCardReader.read(gray, bmp.width, bmp.height, count, qr.center)
            Read(examId, qr.payload?.second, res.answers)
        }
    }
}
