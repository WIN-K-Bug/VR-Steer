package com.vrsteer.wheel.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** A tap button in the pill style the status indicator uses. */
@Composable
internal fun PillButton(
    label: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    tint: Color = Cyan,
    ink: Color = CyanSoft,
    icon: (DrawScope.(Color) -> Unit)? = null,
) {
    Row(
        modifier = modifier
            .clip(CircleShape)
            .background(tint.copy(alpha = 0.09f))
            .border(1.dp, tint.copy(alpha = 0.32f), CircleShape)
            .pointerInput(Unit) { detectTapGestures(onTap = { onClick() }) }
            .padding(horizontal = 18.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        if (icon != null) {
            Canvas(Modifier.size(15.dp)) { icon(ink) }
        }
        Text(
            text = label,
            color = ink,
            fontSize = 13.sp,
            fontWeight = FontWeight.SemiBold,
        )
    }
}

/** Crosshair: a ring with four ticks. */
internal fun DrawScope.crosshairIcon(ink: Color) {
    val stroke = 1.6.dp.toPx()
    val r = size.minDimension * 0.33f
    drawCircle(ink, radius = r, style = Stroke(width = stroke))
    val c = size.width / 2f
    val tick = size.width * 0.16f
    drawLine(ink, Offset(c, 0f), Offset(c, tick), strokeWidth = stroke, cap = StrokeCap.Round)
    drawLine(ink, Offset(c, size.height - tick), Offset(c, size.height), strokeWidth = stroke, cap = StrokeCap.Round)
    drawLine(ink, Offset(0f, c), Offset(tick, c), strokeWidth = stroke, cap = StrokeCap.Round)
    drawLine(ink, Offset(size.width - tick, c), Offset(size.width, c), strokeWidth = stroke, cap = StrokeCap.Round)
}

/** Three slider rails with knobs at different positions. */
internal fun DrawScope.slidersIcon(ink: Color) {
    val stroke = 1.6.dp.toPx()
    val knobR = size.width * 0.11f
    val rows = listOf(0.2f to 0.68f, 0.5f to 0.32f, 0.8f to 0.56f)
    rows.forEach { (yFrac, knobFrac) ->
        val y = size.height * yFrac
        drawLine(ink.copy(alpha = 0.7f), Offset(0f, y), Offset(size.width, y),
            strokeWidth = stroke, cap = StrokeCap.Round)
        drawCircle(ink, radius = knobR, center = Offset(size.width * knobFrac, y))
    }
}

/** A left-pointing chevron, for "back". */
internal fun DrawScope.backIcon(ink: Color) {
    val stroke = 2.dp.toPx()
    val w = size.width
    val h = size.height
    drawLine(ink, Offset(w * 0.62f, h * 0.18f), Offset(w * 0.32f, h * 0.5f),
        strokeWidth = stroke, cap = StrokeCap.Round)
    drawLine(ink, Offset(w * 0.62f, h * 0.82f), Offset(w * 0.32f, h * 0.5f),
        strokeWidth = stroke, cap = StrokeCap.Round)
}
