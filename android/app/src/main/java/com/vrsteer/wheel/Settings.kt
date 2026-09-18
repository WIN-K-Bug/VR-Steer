package com.vrsteer.wheel

import android.content.Context
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

/**
 * Everything a driver might want to tune, with the ranges the UI offers.
 *
 * Every value here used to be a hardcoded constant that needed an Android
 * Studio rebuild to change. Now it lives on the phone, survives restarts, and
 * is adjustable from the settings screen while the app is connected -- so you
 * can feel the difference straight away.
 */
data class WheelSettings(
    /** Tilt, in degrees each way, that reaches full lock. Smaller = twitchier. */
    val fullLockDegrees: Float = 45f,
    /**
     * Fraction of travel around centre that reads as exactly zero, so a
     * resting hand does not wander the car.
     *
     * Off by default. A deadzone is the one setting here that makes the
     * wheel do *nothing* in response to real movement, and at the default
     * 45-degree lock even 3% is a 2.7-degree band where the car does not
     * respond at all -- which reads as the steering sticking at centre
     * before it breaks free. Worth switching on if you rest the phone on
     * your lap; not worth paying for if you hold it.
     */
    val deadzone: Float = 0f,
    /** Response curve exponent. 1.0 is linear; higher gives finer control near
     *  centre and keeps full lock at the extremes. */
    val curve: Float = 1.0f,
    /**
     * Low-pass strength on the steering signal. 0 is raw; higher is calmer
     * but adds a little lag.
     *
     * Also off by default, for the same reason: this is a filter you should
     * reach for if your hands shake, not something to pay for unasked. The
     * defaults reproduce the direct, unfiltered response the app had before
     * these settings existed, and every knob here is opt-in from there.
     */
    val smoothing: Float = 0f,
    /** Flip left/right, for anyone whose device reads the other way. */
    val invertSteering: Boolean = false,
    /** Buzz on shifts and on connection changes. */
    val haptics: Boolean = true,
) {
    companion object {
        val LOCK_RANGE = 20f..90f
        val DEADZONE_RANGE = 0f..0.15f
        val CURVE_RANGE = 1f..2.5f
        val SMOOTHING_RANGE = 0f..0.9f
    }

    /** Never trust a stored value blindly -- an older build may have written
     *  something outside today's range. */
    fun clamped(): WheelSettings = copy(
        fullLockDegrees = fullLockDegrees.coerceIn(LOCK_RANGE),
        deadzone = deadzone.coerceIn(DEADZONE_RANGE),
        curve = curve.coerceIn(CURVE_RANGE),
        smoothing = smoothing.coerceIn(SMOOTHING_RANGE),
    )
}

/**
 * Persists [WheelSettings] in SharedPreferences and publishes changes as a
 * flow, so the sensor pipeline and the UI both react immediately.
 */
class SettingsStore(context: Context) {

    private val prefs = context.applicationContext
        .getSharedPreferences("vrsteer_settings", Context.MODE_PRIVATE)

    private val _settings = MutableStateFlow(load())
    val settings: StateFlow<WheelSettings> = _settings

    val current: WheelSettings get() = _settings.value

    private fun load(): WheelSettings {
        val defaults = WheelSettings()
        return WheelSettings(
            fullLockDegrees = prefs.getFloat(KEY_LOCK, defaults.fullLockDegrees),
            deadzone = prefs.getFloat(KEY_DEADZONE, defaults.deadzone),
            curve = prefs.getFloat(KEY_CURVE, defaults.curve),
            smoothing = prefs.getFloat(KEY_SMOOTHING, defaults.smoothing),
            invertSteering = prefs.getBoolean(KEY_INVERT, defaults.invertSteering),
            haptics = prefs.getBoolean(KEY_HAPTICS, defaults.haptics),
        ).clamped()
    }

    fun update(transform: (WheelSettings) -> WheelSettings) {
        val next = transform(_settings.value).clamped()
        _settings.value = next
        prefs.edit()
            .putFloat(KEY_LOCK, next.fullLockDegrees)
            .putFloat(KEY_DEADZONE, next.deadzone)
            .putFloat(KEY_CURVE, next.curve)
            .putFloat(KEY_SMOOTHING, next.smoothing)
            .putBoolean(KEY_INVERT, next.invertSteering)
            .putBoolean(KEY_HAPTICS, next.haptics)
            .apply()
    }

    fun resetToDefaults() = update { WheelSettings() }

    private companion object {
        const val KEY_LOCK = "full_lock_degrees"
        const val KEY_DEADZONE = "deadzone"
        const val KEY_CURVE = "curve"
        const val KEY_SMOOTHING = "smoothing"
        const val KEY_INVERT = "invert_steering"
        const val KEY_HAPTICS = "haptics"
    }
}
