package com.elizeu.gabarito.cpa

import com.elizeu.gabarito.OmrEngine
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sqrt

/**
 * Leitor do Cartão-Resposta CPA (multi-bloco, com marcadores nos cantos).
 *
 * Reaproveita o limiar de Bradley e os componentes conexos do [OmrEngine] original
 * e acrescenta: detecção dos 4 marcadores, homografia e amostragem de cada bolha
 * na posição exata de [CardLayout]. É a mesma lógica de `web_backend/app/omr/reader.py`.
 *
 * Funções puras (array de cinza), testáveis na JVM.
 */
object CpaCardReader {

    private const val BRADLEY_T = 0.15
    private const val MARK_MIN_DARKNESS = 0.30
    private const val MARK_MEDIAN_MARGIN = 0.18
    private const val MULTI_RATIO = 0.70
    private const val MAX_CANDIDATES = 24

    /** Resposta: 'A'..'E', null (em branco) ou '*' (marcação múltipla). */
    data class Result(
        val answers: Map<Int, Char?>,
        val darkness: Array<DoubleArray>,
        val threshold: Double,
        val fiducials: List<Pair<Double, Double>>
    )

    class ReadException(message: String) : Exception(message)

    private data class Blob(val cx: Double, val cy: Double, val size: Double)

    fun bradleyWindow(w: Int, h: Int): Int = max(45, (min(w, h) / 8) or 1)

    /**
     * @param qrCenter centro do QR Code na imagem (px) se o ML Kit o encontrou; define a orientação.
     */
    fun read(gray: IntArray, w: Int, h: Int, questionCount: Int, qrCenter: Pair<Double, Double>?): Result {
        val fids = locateFiducials(gray, w, h)
        val ordered = assignCorners(fids, qrCenter)
        return readWithCorners(gray, w, h, questionCount, ordered)
    }

    /** Localiza os 4 marcadores (ordem horária, sem definir o primeiro canto). */
    fun locateFiducials(gray: IntArray, w: Int, h: Int): List<Pair<Double, Double>> {
        val ink = OmrEngine.bradleyThreshold(gray, w, h, bradleyWindow(w, h), BRADLEY_T)
        val (lab, nc) = OmrEngine.connectedComponents(ink, w, h)
        val cands = candidates(lab, nc, w, h)
        val quad = chooseQuad(cands) ?: throw ReadException(
            "Não encontrei os 4 marcadores dos cantos. Enquadre a folha inteira, com boa luz e sem cortar os quadrados pretos."
        )
        return quad.map { it.cx to it.cy }
    }

    /** Todas as 4 rotações possíveis da ordem dos cantos (para testar o QR em cada uma). */
    fun rotations(fids: List<Pair<Double, Double>>): List<List<Pair<Double, Double>>> =
        (0 until 4).map { k -> (0 until 4).map { fids[(k + it) % 4] } }

    fun readWithCorners(
        gray: IntArray, w: Int, h: Int, questionCount: Int, corners: List<Pair<Double, Double>>
    ): Result {
        val grid = CardLayout.gridFor(questionCount)
        val hm = homography(CardLayout.FIDUCIAL_CENTERS_MM, corners)
        val dark = readDarkness(gray, w, h, hm, grid)
        val (answers, thr) = decide(dark)
        return Result(answers, dark, thr, corners)
    }

    // ------------------------------------------------------------------ marcadores

    private fun candidates(lab: IntArray, nc: Int, w: Int, h: Int): List<Blob> {
        val xs = IntArray(nc + 1) { w }
        val xe = IntArray(nc + 1) { -1 }
        val ys = IntArray(nc + 1) { h }
        val ye = IntArray(nc + 1) { -1 }
        val area = IntArray(nc + 1)
        for (y in 0 until h) {
            val off = y * w
            for (x in 0 until w) {
                val v = lab[off + x]
                if (v == 0) continue
                area[v]++
                if (x < xs[v]) xs[v] = x
                if (x > xe[v]) xe[v] = x
                if (y < ys[v]) ys[v] = y
                if (y > ye[v]) ye[v] = y
            }
        }
        val minDim = 0.012 * min(w, h)
        val maxDim = 0.15 * min(w, h)
        val out = ArrayList<Pair<Double, Blob>>()
        for (c in 1..nc) {
            if (area[c] == 0) continue
            val bw = xe[c] - xs[c] + 1
            val bh = ye[c] - ys[c] + 1
            val dim = max(bw, bh)
            if (dim < minDim || dim > maxDim) continue
            if (dim.toDouble() / max(1, min(bw, bh)) > 1.45) continue
            val fill = area[c].toDouble() / (bw * bh)
            if (fill < 0.45) continue
            val qx0 = xs[c] + bw / 4
            val qx1 = xs[c] + bw - bw / 4
            val qy0 = ys[c] + bh / 4
            val qy1 = ys[c] + bh - bh / 4
            var tot = 0
            var hit = 0
            for (y in qy0 until qy1) for (x in qx0 until qx1) {
                tot++
                if (lab[y * w + x] == c) hit++
            }
            if (tot == 0 || hit.toDouble() / tot < 0.90) continue
            out.add(fill to Blob(xs[c] + bw / 2.0, ys[c] + bh / 2.0, sqrt(area[c].toDouble())))
        }
        return out.sortedByDescending { it.first }.take(MAX_CANDIDATES).map { it.second }
    }

    private fun orderClockwise(p: List<Blob>): List<Blob> {
        val cx = p.sumOf { it.cx } / 4.0
        val cy = p.sumOf { it.cy } / 4.0
        return p.sortedBy { atan2(it.cy - cy, it.cx - cx) }
    }

    private fun dist(a: Blob, b: Blob) = hypot(a.cx - b.cx, a.cy - b.cy)

    private fun quadArea(p: List<Blob>): Double {
        var s = 0.0
        for (i in 0 until 4) {
            val j = (i + 1) % 4
            s += p[i].cx * p[j].cy - p[j].cx * p[i].cy
        }
        return abs(s) / 2.0
    }

    private val EXP_TOP = CardLayout.FIDUCIAL_CENTERS_MM[1].first - CardLayout.FIDUCIAL_CENTERS_MM[0].first
    private val EXP_SIDE = CardLayout.FIDUCIAL_CENTERS_MM[3].second - CardLayout.FIDUCIAL_CENTERS_MM[0].second
    private val EXP_ASPECT = EXP_TOP / EXP_SIDE
    private val EXP_SIZE_RATIO = CardLayout.FIDUCIAL_SIZE_MM / EXP_TOP

    private fun chooseQuad(c: List<Blob>): List<Blob>? {
        var best: List<Blob>? = null
        var bestArea = 0.0
        val n = c.size
        for (a in 0 until n) for (b in a + 1 until n) for (d in b + 1 until n) for (e in d + 1 until n) {
            val combo = listOf(c[a], c[b], c[d], c[e])
            val sizes = combo.map { it.size }
            if (sizes.max() > 1.6 * sizes.min()) continue
            val q = orderClockwise(combo)
            val s = DoubleArray(4) { dist(q[it], q[(it + 1) % 4]) }
            if (max(s[0], s[2]) > 1.5 * min(s[0], s[2]) || max(s[1], s[3]) > 1.5 * min(s[1], s[3])) continue
            val l1 = (s[0] + s[2]) / 2.0
            val l2 = (s[1] + s[3]) / 2.0
            val short = min(l1, l2)
            if (abs(short / max(l1, l2) - EXP_ASPECT) > 0.18) continue
            val ratio = sizes.average() / short
            if (ratio < 0.55 * EXP_SIZE_RATIO || ratio > 1.8 * EXP_SIZE_RATIO) continue
            val area = quadArea(q)
            if (area > bestArea) {
                bestArea = area
                best = q
            }
        }
        return best
    }

    /** Reordena para começar no canto superior esquerdo (QR fica no superior direito). */
    fun assignCorners(q: List<Pair<Double, Double>>, qrCenter: Pair<Double, Double>?): List<Pair<Double, Double>> {
        fun d(i: Int, j: Int) = hypot(q[i].first - q[j].first, q[i].second - q[j].second)
        val start = if (qrCenter != null) {
            val tr = (0 until 4).minByOrNull { hypot(q[it].first - qrCenter.first, q[it].second - qrCenter.second) }!!
            (tr + 3) % 4
        } else {
            val shortStarts = (0 until 4).filter { d(it, (it + 1) % 4) <= d((it + 1) % 4, (it + 2) % 4) }
                .ifEmpty { listOf(0, 2) }
            shortStarts.minByOrNull { q[it].second + q[(it + 1) % 4].second }!!
        }
        return (0 until 4).map { q[(start + it) % 4] }
    }

    // ------------------------------------------------------------------ homografia

    /** H (3x3, h33 = 1) com dst ~ H * src, por eliminação de Gauss com pivoteamento. */
    fun homography(src: List<Pair<Double, Double>>, dst: List<Pair<Double, Double>>): DoubleArray {
        val a = Array(8) { DoubleArray(9) }
        for (i in 0 until 4) {
            val (x, y) = src[i]
            val (u, v) = dst[i]
            a[2 * i] = doubleArrayOf(x, y, 1.0, 0.0, 0.0, 0.0, -u * x, -u * y, u)
            a[2 * i + 1] = doubleArrayOf(0.0, 0.0, 0.0, x, y, 1.0, -v * x, -v * y, v)
        }
        for (col in 0 until 8) {
            var piv = col
            for (r in col + 1 until 8) if (abs(a[r][col]) > abs(a[piv][col])) piv = r
            val tmp = a[col]; a[col] = a[piv]; a[piv] = tmp
            val p = a[col][col]
            if (abs(p) < 1e-12) throw ReadException("Marcadores desalinhados. Tire a foto novamente.")
            for (k in col until 9) a[col][k] /= p
            for (r in 0 until 8) {
                if (r == col) continue
                val f = a[r][col]
                if (f == 0.0) continue
                for (k in col until 9) a[r][k] -= f * a[col][k]
            }
        }
        return DoubleArray(9) { if (it < 8) a[it][8] else 1.0 }
    }

    private fun project(hm: DoubleArray, x: Double, y: Double, out: DoubleArray) {
        val den = hm[6] * x + hm[7] * y + hm[8]
        out[0] = (hm[0] * x + hm[1] * y + hm[2]) / den
        out[1] = (hm[3] * x + hm[4] * y + hm[5]) / den
    }

    private fun bilinear(gray: IntArray, w: Int, h: Int, u0: Double, v0: Double): Double {
        val u = u0.coerceIn(0.0, w - 1.001)
        val v = v0.coerceIn(0.0, h - 1.001)
        val x0 = u.toInt()
        val y0 = v.toInt()
        val fx = u - x0
        val fy = v - y0
        val i = y0 * w + x0
        return gray[i] * (1 - fx) * (1 - fy) + gray[i + 1] * fx * (1 - fy) +
            gray[i + w] * (1 - fx) * fy + gray[i + w + 1] * fx * fy
    }

    private val INNER: List<Pair<Double, Double>> = run {
        val lim = 0.6 * CardLayout.BUBBLE_RADIUS_MM
        val steps = ArrayList<Double>()
        var k = 0
        while (true) {
            val v = -lim + 0.4 * k
            if (v > lim + 1e-9) break
            steps.add(v)
            k++
        }
        val pts = ArrayList<Pair<Double, Double>>()
        for (gy in steps) for (gx in steps) if (gx * gx + gy * gy <= lim * lim) pts.add(gx to gy)
        pts
    }

    private fun percentile(values: DoubleArray, p: Double): Double {
        val s = values.sortedArray()
        val pos = p * (s.size - 1)
        val lo = pos.toInt()
        val hi = min(lo + 1, s.size - 1)
        return s[lo] + (s[hi] - s[lo]) * (pos - lo)
    }

    private fun readDarkness(gray: IntArray, w: Int, h: Int, hm: DoubleArray, grid: CardLayout.Grid): Array<DoubleArray> {
        val nopt = CardLayout.OPTIONS.length
        val r = CardLayout.BUBBLE_RADIUS_MM
        val blockW = (nopt - 1) * CardLayout.BUBBLE_PITCH_X_MM + 2 * r
        val tmp = DoubleArray(2)
        return Array(grid.questionCount) { qi ->
            val q = qi + 1
            val (xFirst, cy) = grid.bubbleCenter(q, 0)
            val xs = ArrayList<Double>()
            var k = 0
            while (true) {
                val x = xFirst - r + 0.5 * k
                if (x > xFirst - r + blockW + 1e-9) break
                xs.add(x)
                k++
            }
            val off = grid.rowPitch / 2.0
            val paperSamples = DoubleArray(xs.size * 2)
            for ((i, x) in xs.withIndex()) {
                project(hm, x, cy - off, tmp)
                paperSamples[i] = bilinear(gray, w, h, tmp[0], tmp[1])
                project(hm, x, cy + off, tmp)
                paperSamples[xs.size + i] = bilinear(gray, w, h, tmp[0], tmp[1])
            }
            val paper = max(percentile(paperSamples, 0.75), 1.0)
            DoubleArray(nopt) { o ->
                val (bx, by) = grid.bubbleCenter(q, o)
                var sum = 0.0
                for ((dx, dy) in INNER) {
                    project(hm, bx + dx, by + dy, tmp)
                    sum += bilinear(gray, w, h, tmp[0], tmp[1])
                }
                (1.0 - (sum / INNER.size) / paper).coerceIn(0.0, 1.0)
            }
        }
    }

    fun decide(dark: Array<DoubleArray>): Pair<Map<Int, Char?>, Double> {
        val all = dark.flatMap { it.asIterable() }.toDoubleArray()
        val med = percentile(all, 0.5)
        val thr = max(MARK_MIN_DARKNESS, med + MARK_MEDIAN_MARGIN)
        val out = LinkedHashMap<Int, Char?>()
        for ((i, row) in dark.withIndex()) {
            val order = row.indices.sortedByDescending { row[it] }
            val d1 = row[order[0]]
            val d2 = row[order[1]]
            out[i + 1] = when {
                d1 < thr -> null
                d2 >= thr && d2 >= MULTI_RATIO * d1 -> '*'
                else -> CardLayout.OPTIONS[order[0]]
            }
        }
        return out to thr
    }
}
