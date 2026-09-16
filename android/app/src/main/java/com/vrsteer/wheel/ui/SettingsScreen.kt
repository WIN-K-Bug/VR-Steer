package com.vrsteer.wheel.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.vrsteer.wheel.WheelSettings
import java.util.Locale

/**
 * Tuning screen. Every control writes straight through to the store, and the
 * store feeds the sensor pipeline, so the live preview at the top reflects a
 * change the instant the slider moves. Tilt the phone while dragging to feel
 * the difference.
 */
@Composable
internal fun SettingsScreen(
    settings: WheelSettings,
    steering: Double,
    onChange: ((WheelSettings) -> WheelSettings) -> Unit,
    onReset: () -> Unit,
    onClose: () -> Unit,
) {
    BackHandler(onBack = onClose)

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(Brush.verticalGradient(listOf(BackdropTop, BackdropBottom)))
            .windowInsetsPadding(WindowInsets.safeDrawing)
            .padding(horizontal = 20.dp, vertical = 14.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            PillButton(
                label = "Back",
                onClick = onClose,
                icon = { backIcon(it) },
            )
            Spacer(Modifier.weight(1f))
            Column(horizontalAlignment = Alignment.End) {
                Text(
                    text = "WHEEL SETTINGS",
                    color = TextPrimary,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.ExtraBold,
                    letterSpacing = 2.sp,
                )
                Text(
                    text = "Applied instantly. Tilt the phone to feel a change.",
                    color = TextDim,
                    fontSize = 11.sp,
                )
            }
        }

        Spacer(Modifier.height(12.dp))

        Row(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(20.dp),
        ) {
            // ------------------------------------------------ steering feel --
            Panel(modifier = Modifier.weight(1.25f), title = "STEERING FEEL") {
                SliderSetting(
                    title = "Full lock",
                    valueLabel = String.format(Locale.US, "%.0f°", settings.fullLockDegrees),
                    hint = "Tilt needed each way to reach full lock. Lower is twitchier.",
                    value = settings.fullLockDegrees,
                    range = WheelSettings.LOCK_RANGE,
                    steps = 13,
                    onValue = { v -> onChange { it.copy(fullLockDegrees = v) } },
                )
                SliderSetting(
                    title = "Deadzone",
                    valueLabel = String.format(Locale.US, "%.0f%%", settings.deadzone * 100),
                    hint = "Band around centre that reads as straight ahead.",
                    value = settings.deadzone,
                    range = WheelSettings.DEADZONE_RANGE,
                    steps = 14,
                    onValue = { v -> onChange { it.copy(deadzone = v) } },
                )
                SliderSetting(
                    title = "Response curve",
                    valueLabel = String.format(Locale.US, "%.2f", settings.curve),
                    hint = "1.00 is linear. Higher gives finer control near centre.",
                    value = settings.curve,
                    range = WheelSettings.CURVE_RANGE,
                    steps = 29,
                    onValue = { v -> onChange { it.copy(curve = v) } },
                )
                SliderSetting(
                    title = "Smoothing",
                    valueLabel = String.format(Locale.US, "%.0f%%", settings.smoothing * 100),
                    hint = "Calms hand tremor. More adds a touch of lag.",
                    value = settings.smoothing,
                    range = WheelSettings.SMOOTHING_RANGE,
                    steps = 17,
                    onValue = { v -> onChange { it.copy(smoothing = v) } },
                )
            }

            // ---------------------------------------------------- preview --
            Column(
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                Panel(title = "LIVE PREVIEW") {
                    Text(
                        text = String.format(Locale.US, "%+.2f", steering),
                        color = Cyan,
                        fontSize = 34.sp,
                        fontWeight = FontWeight.Bold,
                        fontFamily = FontFamily.Monospace,
                    )
                    SteeringTrack(steering, Modifier.fillMaxWidth())
                    Text(
                        text = "What the PC receives right now, with the settings on the left applied.",
                        color = TextDim,
                        fontSize = 11.sp,
                    )
                }

                Panel(title = "OPTIONS") {
                    SwitchSetting(
                        title = "Invert steering",
                        hint = "Flip left and right.",
                        checked = settings.invertSteering,
                        onChecked = { v -> onChange { it.copy(invertSteering = v) } },
                    )
                    SwitchSetting(
                        title = "Haptics",
                        hint = "Buzz on shifts and when the link changes.",
                        checked = settings.haptics,
                        onChecked = { v -> onChange { it.copy(haptics = v) } },
                    )
                }

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.End,
                ) {
                    PillButton(
                        label = "Reset to defaults",
                        onClick = onReset,
                        tint = Red,
                        ink = RedSoft,
                    )
                }
            }
        }
    }
}

@Composable
private fun Panel(
    title: String,
    modifier: Modifier = Modifier,
    content: @Composable () -> Unit,
) {
    val shape = RoundedCornerShape(20.dp)
    Column(
        modifier = modifier
            .clip(shape)
            .background(Surface)
            .border(1.dp, Hairline, shape)
            .padding(horizontal = 18.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text(
            text = title,
            color = TextFaint,
            fontSize = 10.sp,
            fontWeight = FontWeight.Bold,
            letterSpacing = 2.sp,
        )
        content()
    }
}

@Composable
private fun SliderSetting(
    title: String,
    valueLabel: String,
    hint: String,
    value: Float,
    range: ClosedFloatingPointRange<Float>,
    steps: Int,
    onValue: (Float) -> Unit,
) {
    Column(verticalArrangement = Arrangement.spacedBy(0.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = title,
                color = TextPrimary,
                fontSize = 13.sp,
                fontWeight = FontWeight.SemiBold,
            )
            Spacer(Modifier.weight(1f))
            Text(
                text = valueLabel,
                color = CyanSoft,
                fontSize = 13.sp,
                fontWeight = FontWeight.Bold,
                fontFamily = FontFamily.Monospace,
            )
        }
        Slider(
            value = value.coerceIn(range),
            onValueChange = onValue,
            valueRange = range,
            steps = steps,
            colors = SliderDefaults.colors(
                thumbColor = Cyan,
                activeTrackColor = Cyan,
                inactiveTrackColor = Color.White.copy(alpha = 0.10f),
                activeTickColor = Color.Transparent,
                inactiveTickColor = Color.Transparent,
            ),
        )
        Text(
            text = hint,
            color = TextDim,
            fontSize = 11.sp,
        )
    }
}

@Composable
private fun SwitchSetting(
    title: String,
    hint: String,
    checked: Boolean,
    onChecked: (Boolean) -> Unit,
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = title,
                color = TextPrimary,
                fontSize = 13.sp,
                fontWeight = FontWeight.SemiBold,
            )
            Text(
                text = hint,
                color = TextDim,
                fontSize = 11.sp,
            )
        }
        Switch(
            checked = checked,
            onCheckedChange = onChecked,
            colors = SwitchDefaults.colors(
                checkedThumbColor = Color.White,
                checkedTrackColor = Cyan,
                checkedBorderColor = Color.Transparent,
                uncheckedThumbColor = ShifterInk,
                uncheckedTrackColor = Color.White.copy(alpha = 0.08f),
                uncheckedBorderColor = Color.White.copy(alpha = 0.16f),
            ),
        )
    }
}
