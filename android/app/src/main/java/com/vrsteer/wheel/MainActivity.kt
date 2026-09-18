package com.vrsteer.wheel

import android.content.Context
import android.hardware.SensorManager
import android.net.nsd.NsdManager
import android.net.wifi.WifiManager
import android.os.Build
import android.os.Bundle
import android.util.Log
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import com.vrsteer.wheel.ui.SettingsScreen
import com.vrsteer.wheel.ui.WheelScreen
import kotlinx.coroutines.launch

private const val TAG = "VRSteer"

/**
 * Owns the three long-lived pieces -- sensor reader, network client, settings
 * store -- and the radio locks that keep WiFi awake while driving. Everything
 * visual lives under ui/.
 */
class MainActivity : ComponentActivity() {

    private lateinit var motion: MotionReader
    private lateinit var client: WheelClient
    private lateinit var settingsStore: SettingsStore
    private lateinit var haptics: Haptics
    private var multicastLock: WifiManager.MulticastLock? = null
    private var wifiLock: WifiManager.WifiLock? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

        motion = MotionReader(getSystemService(Context.SENSOR_SERVICE) as SensorManager)
        client = WheelClient(
            getSystemService(Context.NSD_SERVICE) as NsdManager,
            EndpointCache(this),
        )
        settingsStore = SettingsStore(this)
        haptics = Haptics(window.decorView) { settingsStore.current.haptics }

        // Settings flow straight into the sensor pipeline, so a slider on the
        // settings screen changes the feel of the very next sample.
        motion.settings = settingsStore.current
        lifecycleScope.launch {
            settingsStore.settings.collect { motion.settings = it }
        }

        // A buzz when the PC appears or disappears -- only while the app is
        // actually in front, so leaving it does not register as a "drop".
        lifecycleScope.launch {
            var previous: WheelClient.Status? = null
            client.status.collect { status ->
                val wasLinked = previous is WheelClient.Status.Connected
                val isLinked = status is WheelClient.Status.Connected
                val visible = lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)
                if (previous != null && wasLinked != isLinked && visible) {
                    if (isLinked) haptics.connected() else haptics.disconnected()
                }
                previous = status
            }
        }

        setContent {
            val settings by settingsStore.settings.collectAsState()
            var showSettings by rememberSaveable { mutableStateOf(false) }

            if (showSettings) {
                // Steering keeps streaming so the preview is live; pedals and
                // buttons are released because nothing on this screen holds
                // them.
                val steering by motion.steering.collectAsState()
                LaunchedEffect(steering) {
                    client.setControls(steering, 0.0, 0.0, false, false, 0)
                }

                SettingsScreen(
                    settings = settings,
                    steering = steering,
                    onChange = settingsStore::update,
                    onReset = settingsStore::resetToDefaults,
                    onClose = { showSettings = false },
                )
            } else {
                WheelScreen(
                    motion = motion,
                    client = client,
                    haptics = haptics,
                    onCenter = motion::center,
                    onOpenSettings = { showSettings = true },
                )
            }
        }
    }

    override fun onStart() {
        super.onStart()
        acquireRadioLocks()
        motion.start()
        client.start(lifecycleScope)
    }

    /**
     * Both locks are optimisations, not requirements: discovery and streaming
     * work without them, just less reliably. So neither is allowed to take the
     * app down -- a missing permission or an OEM that refuses the lock gets
     * logged and shrugged off.
     */
    private fun acquireRadioLocks() {
        val wifi = getSystemService(Context.WIFI_SERVICE) as WifiManager

        // Some devices drop inbound mDNS without the multicast lock held.
        runCatching {
            multicastLock = wifi.createMulticastLock("vrsteer:lock").apply {
                setReferenceCounted(false)
                acquire()
            }
        }.onFailure { Log.w(TAG, "multicast lock unavailable, discovery may be flaky", it) }

        // Without this the WiFi radio power-saves: it sleeps between beacons
        // and delivers our stream in bursts, which shows up as tens of ms of
        // jitter and as short dropouts that recover on their own. LOW_LATENCY
        // is the mode Android added for exactly this; it only applies while the
        // app is foreground with the screen on, which is when we are driving.
        //
        // acquire() needs WAKE_LOCK -- declared in the manifest.
        runCatching {
            val wifiMode = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                WifiManager.WIFI_MODE_FULL_LOW_LATENCY
            } else {
                @Suppress("DEPRECATION")
                WifiManager.WIFI_MODE_FULL_HIGH_PERF
            }
            wifiLock = wifi.createWifiLock(wifiMode, "vrsteer:lowlatency").apply {
                setReferenceCounted(false)
                acquire()
            }
        }.onFailure { Log.w(TAG, "low-latency wifi lock unavailable, expect more jitter", it) }
    }

    override fun onStop() {
        super.onStop()
        motion.stop()
        client.stop()
        runCatching { multicastLock?.release() }
        multicastLock = null
        runCatching { wifiLock?.release() }
        wifiLock = null
    }
}
