package com.vrsteer.wheel.ui

import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.vrsteer.wheel.WheelClient

/**
 * Connection state as a pill. The pill carries the colour so nothing else on
 * the screen has to: green streaming, amber searching (with a slow breath so
 * it reads as working rather than stuck), red with no glow when disconnected
 * -- a dead indicator should look dead.
 */
@Composable
internal fun StatusPill(status: WheelClient.Status, modifier: Modifier = Modifier) {
    val accent = when (status) {
        is WheelClient.Status.Connected -> Green
        is WheelClient.Status.Searching -> Amber
        is WheelClient.Status.Reconnecting -> Cyan
        is WheelClient.Status.Disconnected -> Red
    }
    // Both of these are "working on it" states, and both breathe.
    val searching = status is WheelClient.Status.Searching ||
        status is WheelClient.Status.Reconnecting

    val transition = rememberInfiniteTransition(label = "statusPulse")
    val pulse by transition.animateFloat(
        initialValue = 0.35f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(1400), RepeatMode.Reverse),
        label = "statusPulseAlpha",
    )
    val dotAlpha = if (searching) pulse else 1f
    val haloAlpha = when (status) {
        is WheelClient.Status.Disconnected -> 0.14f
        else -> 0.16f * dotAlpha
    }

    Row(
        modifier = modifier
            .clip(CircleShape)
            .background(accent.copy(alpha = 0.09f))
            .border(1.dp, accent.copy(alpha = 0.26f), CircleShape)
            .padding(start = 13.dp, end = 16.dp, top = 8.dp, bottom = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Box(
            modifier = Modifier
                .size(17.dp)
                .clip(CircleShape)
                .background(accent.copy(alpha = haloAlpha)),
            contentAlignment = Alignment.Center,
        ) {
            Box(
                Modifier
                    .size(9.dp)
                    .clip(CircleShape)
                    .background(accent.copy(alpha = dotAlpha))
            )
        }
        Text(
            text = status.label,
            color = TextPrimary,
            fontSize = 13.sp,
            fontWeight = FontWeight.SemiBold,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}
