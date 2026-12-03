package com.elizeu.gabarito.cpa.net

import android.content.Context

/** Endereço do servidor FastAPI no Wi-Fi da escola e PIN de acesso. */
class ServerPrefs(context: Context) {
    private val prefs = context.getSharedPreferences("cpa_server", Context.MODE_PRIVATE)

    var host: String
        get() = prefs.getString("host", "") ?: ""
        set(v) = prefs.edit().putString("host", v.trim()).apply()

    var port: Int
        get() = prefs.getInt("port", 8000)
        set(v) = prefs.edit().putInt("port", v).apply()

    var pin: String
        get() = prefs.getString("pin", "") ?: ""
        set(v) = prefs.edit().putString("pin", v.trim()).apply()

    var lastSync: String
        get() = prefs.getString("last_sync", "") ?: ""
        set(v) = prefs.edit().putString("last_sync", v).apply()

    val isConfigured: Boolean get() = host.isNotBlank() && pin.isNotBlank()

    val baseUrl: String get() = "http://$host:$port"
}
