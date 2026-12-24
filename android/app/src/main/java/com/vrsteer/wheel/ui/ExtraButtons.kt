package com.vrsteer.wheel.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.vrsteer.wheel.WheelClient

/**
 * Six held buttons mapped straight through to vJoy buttons 3-8. What each one
 * does is decided in the game's control binding screen, exactly as with a
 * real button box; the labels here are only the assignments most drivers
 * reach for first.
 *
 * Unlike the paddles these are HELD: the button stays down as long as the
 * finger does, which is what a handbrake, a look-back or a push-to-talk
 * needs.
 */
private data class ExtraButton(val label: String, val vjoyNumber: Int)

private val EXTRA_BUTTONS = listOf(
    ExtraButton("HANDBRAKE", 3),
    ExtraButton("PIT LIMIT", 4),
    ExtraButton("DRS", 5),
    ExtraButton("KERS", 6),
    ExtraButton("LIGHTS", 7),
    ExtraButton("LOOK BACK", 8),
)

@Composable
internal fun ExtraButtons(
    onMaskChange: (Int) -> Unit,
    onPress: () -> Unit,
    modifier: Modifier = Modifier,
) {
    check(EXTRA_BUTTONS.size == WheelClient.EXTRA_BUTTON_COUNT)
    var mask by remember { mutableIntStateOf(0) }

    fun setBit(index: Int, down: Boolean) {
        val bit = 1 shl index
        mask = if (down) mask or bit else mask and bit.inv()
        onMaskChange(mask)
    }

    Column(
        modifier = modifier,
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        EXTRA_BUTTONS.chunked(3).forEachIndexed { rowIndex, row ->
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                row.forEachIndexed { colIndex, button ->
                    val index = rowIndex * 3 + colIndex
                    HeldButton(
                        button = button,
                        onDown = { setBit(index, true); onPress() },
                        onUp = { setBit(index, false) },
                    )
                }
            }
        }
    }
}

@Composable
private fun RowScope.HeldButton(
    button: ExtraButton,
    onDown: () -> Unit,
    onUp: () -> Unit,
) {
    var pressed by remember { mutableStateOf(false) }
    val shape = RoundedCornerShape(14.dp)

    Box(
        modifier = Modifier
            .weight(1f)
            .height(44.dp)
            .clip(shape)
            .background(if (pressed) Cyan.copy(alpha = 0.22f) else ShifterBase)
            .border(
                1.dp,
                if (pressed) Cyan.copy(alpha = 0.7f) else Color.White.copy(alpha = 0.09f),
                shape,
            )
            .heldPointer(
                onDown = { pressed = true; onDown() },
                onUp = { pressed = false; onUp() },
            ),
        contentAlignment = Alignment.Center,
    ) {
        Column(
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(2.dp),
        ) {
            Text(
                text = button.label,
                color = if (pressed) Color.White else ShifterInk,
                fontSize = 11.sp,
                fontWeight = FontWeight.ExtraBold,
                letterSpacing = 0.4.sp,
                maxLines = 1,
            )
            Text(
                text = "BTN ${button.vjoyNumber}",
                color = if (pressed) CyanSoft else TextFaint,
                fontSize = 10.sp,
                fontWeight = FontWeight.Bold,
                letterSpacing = 0.4.sp,
            )
        }
    }
}
