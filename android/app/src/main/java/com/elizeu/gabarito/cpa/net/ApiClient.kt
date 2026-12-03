package com.elizeu.gabarito.cpa.net

import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/** Cliente HTTP simples (sem dependências) para a API do servidor CPA. */
class ApiClient(private val prefs: ServerPrefs) {

    class ApiException(message: String, val status: Int = 0) : IOException(message)

    fun get(path: String): String = request("GET", path, null)

    fun postJson(path: String, body: JSONObject): String = request("POST", path, body.toString())

    private fun request(method: String, path: String, body: String?): String {
        if (!prefs.isConfigured) throw ApiException("Servidor não configurado.")
        val conn = (URL(prefs.baseUrl + path).openConnection() as HttpURLConnection).apply {
            requestMethod = method
            connectTimeout = 6000
            readTimeout = 20000
            setRequestProperty("X-CPA-Pin", prefs.pin)
            setRequestProperty("Accept", "application/json")
            if (body != null) {
                doOutput = true
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
            }
        }
        try {
            if (body != null) conn.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val text = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
            if (code !in 200..299) {
                val detail = try { JSONObject(text).optString("detail", "") } catch (_: Exception) { "" }
                throw ApiException(
                    when (code) {
                        401 -> "PIN incorreto. Confira o PIN exibido no terminal do servidor."
                        else -> detail.ifBlank { "Erro $code no servidor." }
                    }, code
                )
            }
            return text
        } catch (e: ApiException) {
            throw e
        } catch (e: IOException) {
            throw ApiException("Sem conexão com ${prefs.baseUrl}. Verifique o Wi-Fi e se o servidor está ligado.")
        } finally {
            conn.disconnect()
        }
    }
}
