package com.vrsteer.wheel.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.snapshotFlow
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.unit.dp
import com.vrsteer.wheel.Haptics
import com.vrsteer.wheel.MotionReader
import com.vrsteer.wheel.WheelClient

/** One complete set of control values, so snapshotFlow can emit them
 *  together and only when something actually changed. */
private data class Controls(
    val steering: Double,
    val accel: Float,
    val brake: Float,
    val gearUp: Boolean,
    val gearDown: Boolean,
    val buttons: Int,
)

/**
 * The driving screen. Brake column on the left, throttle on the right, and
 * everything that is glanced at rather than gripped in the middle: connection
 * state, the steering readout, the extra buttons, and the two actions.
 */
@Composable
internal fun WheelScreen(
    motion: MotionReader,
    client: WheelClient,
    haptics: Haptics,
    onCenter: () -> Unit,
    onOpenSettings: () -> Unit,
) {
    val steering by motion.steering.collectAsState()
    val status by client.status.collectAsState()

    // 0.0 = released, 1.0 = floored.
    var accel by remember { mutableFloatStateOf(0f) }
    var brake by remember { mutableFloatStateOf(0f) }
    var gearUp by remember { mutableStateOf(false) }
    var gearDown by remember { mutableStateOf(false) }
    var extraButtons by remember { mutableIntStateOf(0) }

    // The send loop reads these at its own fixed rate (SEND_HZ); this just
    // keeps it fed with whatever the UI currently shows.
    //
    // snapshotFlow, NOT SideEffect. A SideEffect only runs after a
    // recomposition, and a value that is read *only* inside the effect never
    // causes one -- so pressing a centre button changed `extraButtons` and
    // nothing was ever sent. It appeared to work purely because the steering
    // readout recomposes as the phone moves; resting the phone flat on a
    // desk made button presses vanish. snapshotFlow observes the state
    // itself, so every change is pushed regardless of what is drawn.
    LaunchedEffect(client) {
        snapshotFlow {
            Controls(steering, accel, brake, gearUp, gearDown, extraButtons)
        }.collect { c ->
            client.setControls(
                c.steering, c.accel.toDouble(), c.brake.toDouble(),
                c.gearUp, c.gearDown, c.buttons,
            )
        }
    }

    // Opening Settings removes this screen even with a finger on a pedal, and
    // the client goes on sending whatever it was last given.
    DisposableEffect(client) {
        onDispose { client.setControls(0.0, 0.0, 0.0, false, false, 0) }
    }

    Row(
        modifier = Modifier
            .fillMaxSize()
            .background(Brush.verticalGradient(listOf(BackdropTop, BackdropBottom)))
            .windowInsetsPadding(WindowInsets.safeDrawing)
            .padding(16.dp),
        horizontalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        PedalColumn(
            title = "BRAKE",
            tint = Red,
            edge = RedSoft,
            value = brake,
            onValue = { brake = it },
            shifterLabel = "GEAR DN",
            shifterPointsDown = true,
            onShift = { down ->
                gearDown = down
                if (down) haptics.shift()
            },
        )

        Column(
            modifier = Modifier
                .weight(1f)
                .fillMaxHeight(),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(14.dp, Alignment.CenterVertically),
        ) {
            StatusPill(status)
            SteeringReadout(steering, Modifier.fillMaxWidth())
            ExtraButtons(
                onMaskChange = { extraButtons = it },
                onPress = { haptics.tap() },
                modifier = Modifier.fillMaxWidth(),
            )
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                PillButton(
                    label = "Center",
                    onClick = onCenter,
                    icon = { crosshairIcon(it) },
                )
                PillButton(
                    label = "Settings",
                    onClick = onOpenSettings,
                    tint = ShifterInk,
                    ink = ShifterInk,
                    icon = { slidersIcon(it) },
                )
            }
        }

        PedalColumn(
            title = "ACCEL",
            tint = Green,
            edge = GreenSoft,
            value = accel,
            onValue = { accel = it },
            shifterLabel = "GEAR UP",
            shifterPointsDown = false,
            onShift = { down ->
                gearUp = down
                if (down) haptics.shift()
            },
        )
    }
}
