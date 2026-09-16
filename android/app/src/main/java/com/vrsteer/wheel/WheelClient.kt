package com.vrsteer.wheel

import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.util.Log
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.util.ArrayDeque
import java.util.Locale

/**
 * Finds the PC receiver over mDNS and streams control packets to it by UDP.
 * Mirrors WheelClient.swift on the iOS client and speaks the protocol
 * pc/receiver.py expects.
 *
 * Packet, one per tick at [SEND_HZ]:
 *
 *   {"steering":-0.420,"accel":0.000,"brake":1.000,
 *    "gear_up":false,"gear_down":false,"seq":1234,"buttons":5}
 *
 * "seq" climbs by one per packet so the receiver can throw away anything that
 * arrives late or out of order -- UDP over WiFi reorders more often than
 * people expect, and a stale steering sample applied after a fresh one is a
 * visible twitch. "buttons" is a bit mask of the six extra held buttons,
 * bit 0 = vJoy button 3 through bit 5 = vJoy button 8.
 */
class WheelClient(private val nsdManager: NsdManager) {

    companion object {
        const val SERVICE_TYPE = "_wheelbridge._udp"
        // 100Hz rather than 60: the send timer quantises input, so this is
        // ~10ms of worst-case delay instead of ~17ms. At ~90 bytes a packet
        // that is still only about 9 KB/s.
        const val SEND_HZ = 100L
        /** Number of extra held buttons carried in the mask. */
        const val EXTRA_BUTTON_COUNT = 6
        private const val EXTRA_MASK = (1 shl EXTRA_BUTTON_COUNT) - 1
        private const val TAG = "WheelClient"
    }

    sealed class Status {
        data object Searching : Status()
        data class Connected(val name: String) : Status()
        data object Disconnected : Status()

        val label: String
            get() = when (this) {
                is Searching -> "Searching..."
                is Connected -> "Connected to $name"
                is Disconnected -> "Disconnected"
            }
    }

    private val _status = MutableStateFlow<Status>(Status.Searching)
    val status: StateFlow<Status> = _status

    @Volatile private var steering: Double = 0.0
    @Volatile private var accel: Double = 0.0
    @Volatile private var brake: Double = 0.0
    @Volatile private var gearUp: Boolean = false
    @Volatile private var gearDown: Boolean = false
    @Volatile private var extraButtons: Int = 0

    @Volatile private var host: InetAddress? = null
    @Volatile private var port: Int = 0
    @Volatile private var isStarted = false

    private var discoveryListener: NsdManager.DiscoveryListener? = null
    private var sendJob: Job? = null

    // NsdManager.resolveService fails with FAILURE_ALREADY_ACTIVE if a resolve
    // is already in flight, so resolves are queued and run one at a time.
    private val pendingResolves = ArrayDeque<NsdServiceInfo>()
    private var resolveInProgress = false
    private val resolveLock = Any()

    // MARK: - Discovery

    fun start(scope: CoroutineScope) {
        isStarted = true
        startDiscovery()
        startSending(scope)
    }

    fun stop() {
        isStarted = false
        sendJob?.cancel()
        sendJob = null
        discoveryListener?.let {
            runCatching { nsdManager.stopServiceDiscovery(it) }
        }
        discoveryListener = null
        host = null
        _status.value = Status.Disconnected
    }

    private fun startDiscovery() {
        val listener = object : NsdManager.DiscoveryListener {
            override fun onDiscoveryStarted(serviceType: String) {
                if (!isStarted) return
                _status.value = Status.Searching
            }

            override fun onServiceFound(service: NsdServiceInfo) {
                if (!isStarted) return
                if (!service.serviceType.contains("wheelbridge")) return
                enqueueResolve(service)
            }

            override fun onServiceLost(service: NsdServiceInfo) {
                if (!isStarted) return
                // Deliberately does NOT drop the endpoint.
                //
                // mDNS announcements travel by multicast, which is the first
                // thing a congested or power-saving network throws away -- so
                // "service lost" fires routinely while the PC is sitting there
                // perfectly reachable. Tearing down a working UDP stream on
                // that signal produced outages of 20-60s, because nothing was
                // sent again until rediscovery happened to succeed.
                //
                // UDP is connectionless: there is no session to lose. Keep
                // streaming to the last known address. Discovery is still
                // running, so if the PC really did move we pick up the new
                // address from the next resolve; if it really is gone, the
                // receiver's own failsafe recentres everything.
                Log.i(TAG, "mDNS reported ${service.serviceName} lost; " +
                    "still streaming to the last known address")
            }

            override fun onDiscoveryStopped(serviceType: String) {
                _status.value = Status.Disconnected
            }

            override fun onStartDiscoveryFailed(serviceType: String, errorCode: Int) {
                if (!isStarted) return
                Log.e(TAG, "discovery start failed: $errorCode")
                _status.value = Status.Disconnected
            }

            override fun onStopDiscoveryFailed(serviceType: String, errorCode: Int) {
                Log.e(TAG, "discovery stop failed: $errorCode")
            }
        }

        discoveryListener = listener
        nsdManager.discoverServices(SERVICE_TYPE, NsdManager.PROTOCOL_DNS_SD, listener)
    }

    private fun enqueueResolve(service: NsdServiceInfo) {
        synchronized(resolveLock) {
            pendingResolves.add(service)
            if (resolveInProgress) return
            resolveInProgress = true
        }
        resolveNext()
    }

    private fun resolveNext() {
        val next = synchronized(resolveLock) {
            val item = pendingResolves.poll()
            if (item == null) resolveInProgress = false
            item
        } ?: return

        @Suppress("DEPRECATION")   // registerServiceInfoCallback is API 34+; this
                                   // still works there and we support API 24+.
        nsdManager.resolveService(next, object : NsdManager.ResolveListener {
            override fun onServiceResolved(info: NsdServiceInfo) {
                if (!isStarted) return
                host = info.host
                port = info.port
                _status.value = Status.Connected(info.serviceName)
                Log.i(TAG, "resolved ${info.serviceName} -> ${info.host}:${info.port}")
                resolveNext()
            }

            override fun onResolveFailed(info: NsdServiceInfo, errorCode: Int) {
                if (!isStarted) return
                Log.e(TAG, "resolve failed for ${info.serviceName}: $errorCode")
                resolveNext()
            }
        })
    }

    // MARK: - Sending

    /**
     * Called from the UI whenever tilt, a pedal or a button changes. Cheap on
     * purpose: the send loop below runs at its own fixed rate regardless.
     *
     * accel and brake are 0.0 (released) .. 1.0 (floored). The gear flags are
     * true while the paddle is held; the receiver shifts on the press edge, so
     * holding one does not repeat. [extraButtons] is a mask of the six extra
     * buttons (bit 0 = vJoy 3 ... bit 5 = vJoy 8) and those ARE held: a
     * handbrake stays on for as long as your thumb is on it.
     */
    fun setControls(
        steering: Double,
        accel: Double,
        brake: Double,
        gearUp: Boolean,
        gearDown: Boolean,
        extraButtons: Int = 0,
    ) {
        this.steering = steering
        this.accel = accel
        this.brake = brake
        this.gearUp = gearUp
        this.gearDown = gearDown
        this.extraButtons = extraButtons and EXTRA_MASK
    }

    private fun startSending(scope: CoroutineScope) {
        sendJob?.cancel()
        sendJob = scope.launch(Dispatchers.IO) {
            val intervalMs = 1000L / SEND_HZ
            // Recreate the socket after this many consecutive send failures
            // (~250ms of them, whatever SEND_HZ is) rather than on every one.
            // A single dropped packet at 100Hz is nothing -- the next one is
            // 10ms behind it -- so this only fires on a sustained problem.
            val failureThreshold = (250L / intervalMs).coerceAtLeast(1)

            var socket = DatagramSocket()
            var consecutiveFailures = 0
            // Only the send loop touches this, so no atomics needed. Starts
            // at 1 so the receiver's "nothing seen yet" state (0) is distinct.
            var seq = 0L

            try {
                while (isActive) {
                    val target = host
                    if (target != null) {
                        seq++
                        val payload = packet(
                            steering, accel, brake, gearUp, gearDown, extraButtons, seq,
                        )
                        val bytes = payload.toByteArray(Charsets.UTF_8)
                        val result = runCatching {
                            socket.send(DatagramPacket(bytes, bytes.size, target, port))
                        }

                        if (result.isSuccess) {
                            consecutiveFailures = 0
                        } else {
                            consecutiveFailures++
                            Log.e(TAG, "send failed ($consecutiveFailures in a row)",
                                result.exceptionOrNull())

                            // A UDP socket created before a WiFi hiccup -- a
                            // reconnect, a hotspot going idle, a network
                            // switch -- can keep returning ENETUNREACH on
                            // every send even after the radio itself has
                            // recovered, on some Android network stacks.
                            // Recreating it forces a fresh route lookup
                            // instead of reusing whatever the OS cached, so a
                            // transient drop cannot turn into a session that
                            // silently never resumes.
                            if (consecutiveFailures >= failureThreshold) {
                                Log.w(TAG, "recreating UDP socket after " +
                                    "$consecutiveFailures failed sends in a row")
                                runCatching { socket.close() }
                                socket = DatagramSocket()
                                consecutiveFailures = 0
                            }
                        }
                    }
                    delay(intervalMs)
                }
            } finally {
                socket.close()
            }
        }
    }

    /**
     * Builds the exact packet pc/receiver.py expects.
     *
     * Locale.US is not optional: on a phone set to a locale that uses a comma
     * decimal separator, the default-locale format would emit {"steering":-0,42}
     * and the receiver would reject the packet as malformed.
     */
    private fun packet(
        steering: Double,
        accel: Double,
        brake: Double,
        gearUp: Boolean,
        gearDown: Boolean,
        buttons: Int,
        seq: Long,
    ): String {
        val s = String.format(Locale.US, "%.3f", steering.coerceIn(-1.0, 1.0))
        val a = String.format(Locale.US, "%.3f", accel.coerceIn(0.0, 1.0))
        val b = String.format(Locale.US, "%.3f", brake.coerceIn(0.0, 1.0))
        return """{"steering":$s,"accel":$a,"brake":$b,"gear_up":$gearUp,"gear_down":$gearDown,"seq":$seq,"buttons":$buttons}"""
    }
}
