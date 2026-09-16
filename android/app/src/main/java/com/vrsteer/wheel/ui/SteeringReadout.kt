package com.vrsteer.wheel.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.util.Locale
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/** The big number plus a deflection track underneath it. */
@Composable
internal fun SteeringReadout(steering: Double, modifier: Modifier = Modifier) {
    Column(
        modifier = modifier,
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text(
            text = "STEERING",
            color = TextFaint,
            fontSize = 10.sp,
            fontWeight = FontWeight.Bold,
            letterSpacing = 2.4.sp,
        )

        // Sign is always shown so the number never changes width as it crosses
        // zero -- a jittering readout is hard to read at a glance.
        Text(
            text = String.format(Locale.US, "%+.2f", steering),
            color = Cyan,
            fontSize = 46.sp,
            fontWeight = FontWeight.Bold,
            fontFamily = FontFamily.Monospace,
        )

        SteeringTrack(steering, Modifier.fillMaxWidth().padding(horizontal = 8.dp))

        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 8.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text("LEFT", color = TextFaint, fontSize = 9.sp,
                fontWeight = FontWeight.Bold, letterSpacing = 1.6.sp)
            Text("RIGHT", color = TextFaint, fontSize = 9.sp,
                fontWeight = FontWeight.Bold, letterSpacing = 1.6.sp)
        }
    }
}

/**
 * A horizontal track with a centre tick and a band drawn from the centre out
 * to the thumb, so how far you are turned reads without looking at the
 * number. Shared by the main screen and the settings live preview.
 */
@Composable
internal fun SteeringTrack(steering: Double, modifier: Modifier = Modifier) {
    var trackWidth by remember { mutableIntStateOf(0) }
    val density = LocalDensity.current
    val knob = 18.dp
    val fraction = ((1f + steering.toFloat()) / 2f).coerceIn(0f, 1f)

    Box(
        modifier = modifier
            .height(knob)
            .onSizeChanged { trackWidth = it.width },
        contentAlignment = Alignment.CenterStart,
    ) {
        Box(
            Modifier
                .fillMaxWidth()
                .height(14.dp)
                .clip(CircleShape)
                .background(Color.White.copy(alpha = 0.055f))
                .border(1.dp, Color.White.copy(alpha = 0.05f), CircleShape)
        )

        val startFrac = min(0.5f, fraction)
        val spanFrac = abs(fraction - 0.5f)
        val startDp = with(density) { (trackWidth * startFrac).toDp() }
        val spanDp = with(density) { (trackWidth * spanFrac).toDp() }
        Box(
            Modifier
                .padding(start = startDp)
                .width(spanDp)
                .height(14.dp)
                .clip(CircleShape)
                .background(Cyan.copy(alpha = 0.42f))
        )

        // Centre tick.
        Box(
            Modifier
                .padding(start = with(density) { (trackWidth / 2f).toDp() })
                .width(1.dp)
                .height(knob)
                .background(Color.White.copy(alpha = 0.20f))
        )

        val thumbStart = with(density) {
            (max(0f, trackWidth * fraction - knob.toPx() / 2f)).toDp()
        }
        Box(
            Modifier
                .padding(start = thumbStart)
                .size(knob)
                .clip(CircleShape)
                .background(Cyan)
        )
    }
}
