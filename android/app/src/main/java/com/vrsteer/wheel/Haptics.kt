package com.vrsteer.wheel

import android.os.Build
import android.view.HapticFeedbackConstants
import android.view.View

/**
 * Short physical confirmations, routed through the view's haptic feedback
 * rather than the Vibrator service. That keeps the app free of the VIBRATE
 * permission and, more importantly, respects the system-wide "touch
 * feedback" setting the way every other control on the phone does.
 *
 * The receiver is silent on shifts -- there is no gear indicator on the
 * phone -- so this is the only way to know a paddle press registered without
 * taking your eyes off the game.
 */
class Haptics(private val view: View, private val enabled: () -> Boolean) {

    /** A paddle was pressed. */
    fun shift() = play(
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) HapticFeedbackConstants.CONFIRM
        else HapticFeedbackConstants.KEYBOARD_TAP
    )

    /** An extra button went down. Lighter than a shift, so the two are
     *  distinguishable by feel. */
    fun tap() = play(
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O_MR1) HapticFeedbackConstants.KEYBOARD_PRESS
        else HapticFeedbackConstants.KEYBOARD_TAP
    )

    /** The PC was found (or found again). */
    fun connected() = play(
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) HapticFeedbackConstants.CONFIRM
        else HapticFeedbackConstants.LONG_PRESS
    )

    /** The link went away. A different pattern from [connected], so a drop
     *  mid-lap is felt as a drop and not mistaken for a reconnect. */
    fun disconnected() = play(
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) HapticFeedbackConstants.REJECT
        else HapticFeedbackConstants.LONG_PRESS
    )

    private fun play(constant: Int) {
        if (!enabled()) return
        runCatching { view.performHapticFeedback(constant) }
    }
}
