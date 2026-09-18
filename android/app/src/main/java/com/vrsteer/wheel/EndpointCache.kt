package com.vrsteer.wheel

import android.content.Context

/**
 * Remembers the address the PC was last reached at.
 *
 * mDNS discovery on a busy network has taken 40 seconds or more to resolve,
 * during which the app looks broken even though everything is fine. UDP has
 * no handshake and the receiver ignores anything it does not understand, so
 * there is nothing to wait for: streaming to last-known-good the moment the
 * app opens costs nothing and is almost always right on your own network.
 * Discovery keeps running and corrects the address if it has moved.
 */
class EndpointCache(context: Context) {

    data class Endpoint(val host: String, val port: Int, val name: String)

    private val prefs = context.applicationContext
        .getSharedPreferences("vrsteer_endpoint", Context.MODE_PRIVATE)

    fun load(): Endpoint? {
        val host = prefs.getString(KEY_HOST, null) ?: return null
        val port = prefs.getInt(KEY_PORT, 0)
        if (host.isBlank() || port <= 0) return null
        return Endpoint(host, port, prefs.getString(KEY_NAME, "").orEmpty())
    }

    fun save(host: String, port: Int, name: String) {
        prefs.edit()
            .putString(KEY_HOST, host)
            .putInt(KEY_PORT, port)
            .putString(KEY_NAME, name)
            .apply()
    }

    private companion object {
        const val KEY_HOST = "host"
        const val KEY_PORT = "port"
        const val KEY_NAME = "name"
    }
}
