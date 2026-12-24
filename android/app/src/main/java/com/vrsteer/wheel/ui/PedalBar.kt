package com.vrsteer.wheel.ui

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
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
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/**
 * One side of the screen: a shifter paddle above, a pedal bar filling the rest.
 *
 * The paddle sits ABOVE the bar rather than on it. The top of a bar is
 * maximum for both pedals, so a shifter overlapping it would be caught every
 * time you reached for full brake or full throttle.
 */
@Composable
internal fun RowScope.PedalColumn(
    title: String,
    tint: Color,
    edge: Color,
    value: Float,
    onValue: (Float) -> Unit,
    shifterLabel: String,
    shifterPointsDown: Boolean,
    onShift: (Boolean) -> Unit,
) {
    Column(
        modifier = Modifier
            .width(PedalWidth)
            .fillMaxHeight(),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        ShifterButton(
            label = shifterLabel,
            pointsDown = shifterPointsDown,
            onPressedChange = onShift,
        )
        PedalBar(
            title = title,
            tint = tint,
            edge = edge,
            value = value,
            onValue = onValue,
            modifier = Modifier.weight(1f),
        )
    }
}

/**
 * An analog pedal. Touch anywhere to set the value from where you touched, and
 * slide to modulate without lifting off; releasing snaps back to 0.
 *
 * The top of the bar is 1.0 and the bottom is 0.0, for both pedals; the fill
 * rises from the bottom so its bright edge sits under the fingertip.
 *
 * Raw pointer events rather than detectTapGestures or detectDragGestures: a tap
 * gesture reports only the initial touch and the release, and a drag gesture
 * will not fire until the finger passes the touch-slop threshold. A pedal needs
 * the value from the first touch AND every movement after it.
 */
@Composable
internal fun PedalBar(
    title: String,
    tint: Color,
    edge: Color,
    value: Float,
    onValue: (Float) -> Unit,
    modifier: Modifier = Modifier,
) {
    // Display only -- takes the edge off a jump-touch. The value sent over the
    // network is always the raw one.
    val shown by animateFloatAsState(
        targetValue = value.coerceIn(0f, 1f),
        animationSpec = tween(durationMillis = 45),
        label = "pedalFill",
    )

    var heightPx by remember { mutableIntStateOf(0) }
    val density = LocalDensity.current
    val fillHeight = with(density) { (heightPx * shown).toDp() }

    val shape = RoundedCornerShape(PedalCorner)

    Box(
        modifier = modifier
            .fillMaxWidth()
            .clip(shape)
            .background(BarBase)
            .border(1.dp, Hairline, shape)
            .onSizeChanged { heightPx = it.height }
            .pointerInput(Unit) {
                fun valueAt(y: Float): Float {
                    if (size.height <= 0) return 0f
                    return (1f - (y / size.height)).coerceIn(0f, 1f)
                }

                awaitPointerEventScope {
                    while (true) {
                        val down = awaitFirstDown(requireUnconsumed = false)
                        onValue(valueAt(down.position.y))
                        down.consume()

                        while (true) {
                            val event = awaitPointerEvent()
                            val change = event.changes.firstOrNull { it.id == down.id }
                            if (change == null || !change.pressed) break
                            onValue(valueAt(change.position.y))
                            change.consume()
                        }

                        onValue(0f)
                    }
                }
            },
        contentAlignment = Alignment.BottomCenter,
    ) {
        // The fill, rising from the bottom.
        Box(
            Modifier
                .fillMaxWidth()
                .height(fillHeight)
                .background(
                    Brush.verticalGradient(
                        listOf(tint.copy(alpha = 0.42f), tint.copy(alpha = 0.92f))
                    )
                )
        ) {
            // Bright line marking the current value; sits under the fingertip.
            Box(
                Modifier
                    .align(Alignment.TopCenter)
                    .fillMaxWidth()
                    .height(2.dp)
                    .background(edge)
            )
        }

        // Something to aim for mid-travel.
        Canvas(Modifier.fillMaxSize()) {
            listOf(0.25f, 0.5f, 0.75f).forEach { fraction ->
                val y = size.height * fraction
                drawLine(
                    color = Color.White.copy(alpha = if (fraction == 0.5f) 0.14f else 0.09f),
                    start = Offset(0f, y),
                    end = Offset(size.width, y),
                    strokeWidth = 1f,
                )
            }
        }

        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(vertical = 16.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.SpaceBetween,
        ) {
            val engaged = shown > 0.004f
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                Text(
                    text = (shown * 100f).toInt().toString(),
                    color = if (engaged) Color.White else TextDim,
                    fontSize = 30.sp,
                    fontWeight = FontWeight.Bold,
                    fontFamily = FontFamily.Monospace,
                )
                Text(
                    text = "PERCENT",
                    color = if (engaged) Color.White.copy(alpha = 0.62f) else TextFaint,
                    fontSize = 11.sp,
                    fontWeight = FontWeight.Bold,
                    letterSpacing = 1.4.sp,
                )
            }

            Column(
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(7.dp),
            ) {
                Text(
                    text = title,
                    color = Color(0xFFF8FAFC),
                    fontSize = 18.sp,
                    fontWeight = FontWeight.ExtraBold,
                    letterSpacing = 1.8.sp,
                )
                // Points the way that increases the value: up, for both pedals.
                Chevron(pointsDown = false)
            }
        }
    }
}

/**
 * A paddle shifter. Reports pressed while the finger is down; the receiver
 * shifts on the press edge only, so one press is one gear change however long
 * you hold it.
 */
@Composable
internal fun ShifterButton(
    label: String,
    pointsDown: Boolean,
    onPressedChange: (Boolean) -> Unit,
) {
    var pressed by remember { mutableStateOf(false) }
    val shape = RoundedCornerShape(18.dp)

    Box(
        modifier = Modifier
            .fillMaxWidth()
            .height(ShifterHeight)
            .clip(shape)
            .background(if (pressed) ShifterPressed else ShifterBase)
            .border(1.dp, Color.White.copy(alpha = if (pressed) 0.22f else 0.09f), shape)
            .heldPointer(
                onDown = { pressed = true; onPressedChange(true) },
                onUp = { pressed = false; onPressedChange(false) },
            ),
        contentAlignment = Alignment.Center,
    ) {
        Column(
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(3.dp),
        ) {
            Chevron(pointsDown = pointsDown, tint = if (pressed) Color.White else ShifterInk)
            Text(
                text = label,
                color = if (pressed) Color.White else ShifterInk,
                fontSize = 12.sp,
                fontWeight = FontWeight.ExtraBold,
                letterSpacing = 1.2.sp,
            )
        }
    }
}

/**
 * Press-and-hold semantics for a button: [onDown] the instant a finger lands,
 * [onUp] when that same finger lifts or is cancelled. Tracks one pointer by
 * id, so a second finger elsewhere on the screen (the other pedal, say) does
 * not release this one.
 */
internal fun Modifier.heldPointer(onDown: () -> Unit, onUp: () -> Unit): Modifier =
    pointerInput(Unit) {
        awaitPointerEventScope {
            while (true) {
                val down = awaitFirstDown(requireUnconsumed = false)
                onDown()
                down.consume()

                while (true) {
                    val event = awaitPointerEvent()
                    val change = event.changes.firstOrNull { it.id == down.id }
                    if (change == null || !change.pressed) break
                    change.consume()
                }

                onUp()
            }
        }
    }

@Composable
internal fun Chevron(pointsDown: Boolean, tint: Color = TextDim) {
    Canvas(Modifier.size(15.dp)) {
        val w = size.width
        val h = size.height
        val outer = if (pointsDown) h * 0.34f else h * 0.66f
        val inner = if (pointsDown) h * 0.66f else h * 0.34f
        val stroke = 2.5.dp.toPx()
        drawLine(tint, Offset(w * 0.16f, outer), Offset(w * 0.5f, inner),
            strokeWidth = stroke, cap = StrokeCap.Round)
        drawLine(tint, Offset(w * 0.84f, outer), Offset(w * 0.5f, inner),
            strokeWidth = stroke, cap = StrokeCap.Round)
    }
}
