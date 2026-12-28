package com.vrsteer.wheel.ui

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp

// -------------------------------------------------------------- palette --
// Accent hues carry meaning and are used sparingly; everything else is a
// near-black surface so the bright colours read as signal, not decoration.

internal val Cyan = Color(0xFF22D3EE)
internal val CyanSoft = Color(0xFF67E8F9)
internal val Green = Color(0xFF22C55E)
internal val GreenSoft = Color(0xFF86EFAC)
internal val Red = Color(0xFFEF4444)
internal val RedSoft = Color(0xFFFCA5A5)
internal val Amber = Color(0xFFEAB308)

internal val BackdropTop = Color(0xFF101720)
internal val BackdropBottom = Color(0xFF06090C)
internal val BarBase = Color(0xFF0D1218)
internal val Hairline = Color(0x1FFFFFFF)
internal val TextPrimary = Color(0xFFDCEAF2)
internal val TextDim = Color(0xFF9FB0BD)
internal val TextFaint = Color(0xFF8495A3)
internal val ShifterBase = Color(0xFF161D26)
internal val ShifterPressed = Color(0xFF243040)
internal val ShifterInk = Color(0xFFB6C6D4)
internal val Surface = Color(0xFF121A24)
internal val SurfaceRaised = Color(0xFF1A2431)

// ----------------------------------------------------------- dimensions --

/** Bars are as tall as the screen allows; only the width is fixed. The
 *  shifter above each bar fills the same column, so this one value sets the
 *  width of both. */
internal val PedalWidth = 160.dp
internal val PedalCorner = 28.dp
internal val ShifterHeight = 54.dp
