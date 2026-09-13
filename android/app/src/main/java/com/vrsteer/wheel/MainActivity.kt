package com.vrsteer.wheel

import android.content.Context
import android.hardware.SensorManager
import android.net.nsd.NsdManager
import android.net.wifi.WifiManager
import android.os.Build
import android.os.Bundle
import android.util.Log
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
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
import androidx.lifecycle.lifecycleScope
import java.util.Locale
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

// -------------------------------------------------------------- palette --
// Accent hues are the ones the app already used; the surfaces around them are
// new, so the bright colours read as signal rather than decoration.
private val Cyan = Color(0xFF22D3EE)
private val CyanSoft = Color(0xFF67E8F9)
private val Green = Color(0xFF22C55E)
private val GreenSoft = Color(0xFF86EFAC)
private val Red = Color(0xFFEF4444)
private val RedSoft = Color(0xFFFCA5A5)
private val Amber = Color(0xFFEAB308)

private val BackdropTop = Color(0xFF101720)
private val BackdropBottom = Color(0xFF06090C)
private val BarBase = Color(0xFF0D1218)
private val Hairline = Color(0x11FFFFFF)
private val TextPrimary = Color(0xFFDCEAF2)
private val TextDim = Color(0x57FFFFFF)
private val TextFaint = Color(0x38FFFFFF)
private val ShifterBase = Color(0xFF161D26)
private val ShifterPressed = Color(0xFF243040)
private val ShifterInk = Color(0xFFB6C6D4)

private const val TAG = "VRSteer"

/** Bars are as tall as the screen allows; only the width is fixed. The
 *  shifter above each bar fills the same column, so this one value sets the
 *  width of both. */
private val PedalWidth = 160.dp
private val PedalCorner = 28.dp
private val ShifterHeight = 54.dp

class MainActivity : ComponentActivity() {

    private lateinit var motion: MotionReader
    private lateinit var client: WheelClient
    private var multicastLock: WifiManager.MulticastLock? = null
    private var wifiLock: WifiManager.WifiLock? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

        motion = MotionReader(getSystemService(Context.SENSOR_SERVICE) as SensorManager)
        client = WheelClient(getSystemService(Context.NSD_SERVICE) as NsdManager)

        setContent {
            WheelScreen(
                motion = motion,
                client = client,
                onCenter = { motion.center() },
            )
        }
    }

    override fun onStart() {
        super.onStart()
        acquireRadioLocks()
        motion.start()
        client.start(lifecycleScope)
    }

    /**
     * Both locks are optimisations, not requirements: discovery and streaming
     * work without them, just less reliably. So neither is allowed to take the
     * app down -- a missing permission or an OEM that refuses the lock gets
     * logged and shrugged off.
     */
    private fun acquireRadioLocks() {
        val wifi = getSystemService(Context.WIFI_SERVICE) as WifiManager

        // Some devices drop inbound mDNS without the multicast lock held.
        runCatching {
            multicastLock = wifi.createMulticastLock("vrsteer:lock").apply {
                setReferenceCounted(false)
                acquire()
            }
        }.onFailure { Log.w(TAG, "multicast lock unavailable, discovery may be flaky", it) }

        // Without this the WiFi radio power-saves: it sleeps between beacons
        // and delivers our stream in bursts, which shows up as tens of ms of
        // jitter and as short dropouts that recover on their own. LOW_LATENCY
        // is the mode Android added for exactly this; it only applies while the
        // app is foreground with the screen on, which is when we are driving.
        //
        // acquire() needs WAKE_LOCK -- declared in the manifest.
        runCatching {
            val wifiMode = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                WifiManager.WIFI_MODE_FULL_LOW_LATENCY
            } else {
                @Suppress("DEPRECATION")
                WifiManager.WIFI_MODE_FULL_HIGH_PERF
            }
            wifiLock = wifi.createWifiLock(wifiMode, "vrsteer:lowlatency").apply {
                setReferenceCounted(false)
                acquire()
            }
        }.onFailure { Log.w(TAG, "low-latency wifi lock unavailable, expect more jitter", it) }
    }

    override fun onStop() {
        super.onStop()
        motion.stop()
        client.stop()
        runCatching { multicastLock?.release() }
        multicastLock = null
        runCatching { wifiLock?.release() }
        wifiLock = null
    }
}

@Composable
private fun WheelScreen(
    motion: MotionReader,
    client: WheelClient,
    onCenter: () -> Unit,
) {
    val steering by motion.steering.collectAsState()
    val status by client.status.collectAsState()

    // 0.0 = released, 1.0 = floored.
    var accel by remember { mutableStateOf(0f) }
    var brake by remember { mutableStateOf(0f) }
    var gearUp by remember { mutableStateOf(false) }
    var gearDown by remember { mutableStateOf(false) }

    // The send loop reads these at its own fixed rate (SEND_HZ); this just
    // keeps it fed.
    client.setControls(steering, accel.toDouble(), brake.toDouble(), gearUp, gearDown)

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
            onShift = { gearDown = it },
        )

        Column(
            modifier = Modifier
                .weight(1f)
                .fillMaxHeight(),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
        ) {
            StatusPill(status)
            Spacer(Modifier.height(22.dp))
            SteeringReadout(steering)
            Spacer(Modifier.height(22.dp))
            CenterButton(onCenter)
        }

        PedalColumn(
            title = "ACCEL",
            tint = Green,
            edge = GreenSoft,
            value = accel,
            onValue = { accel = it },
            shifterLabel = "GEAR UP",
            shifterPointsDown = false,
            onShift = { gearUp = it },
        )
    }
}

// ------------------------------------------------------------- controls --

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
private fun PedalBar(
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

    var heightPx by remember { mutableStateOf(0) }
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
 * One side of the screen: a shifter paddle above, a pedal bar filling the rest.
 *
 * The paddle sits ABOVE the bar rather than on it. The top of a bar is now
 * maximum for both pedals, so a shifter overlapping it would be caught every
 * time you reached for full brake or full throttle.
 */
@Composable
private fun RowScope.PedalColumn(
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
 * A paddle shifter. Reports pressed while the finger is down; the receiver
 * shifts on the press edge only, so one press is one gear change however long
 * you hold it.
 */
@Composable
private fun ShifterButton(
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
            .pointerInput(Unit) {
                awaitPointerEventScope {
                    while (true) {
                        val down = awaitFirstDown(requireUnconsumed = false)
                        pressed = true
                        onPressedChange(true)
                        down.consume()

                        while (true) {
                            val event = awaitPointerEvent()
                            val change = event.changes.firstOrNull { it.id == down.id }
                            if (change == null || !change.pressed) break
                            change.consume()
                        }

                        pressed = false
                        onPressedChange(false)
                    }
                }
            },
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
                fontSize = 10.sp,
                fontWeight = FontWeight.ExtraBold,
                letterSpacing = 1.2.sp,
            )
        }
    }
}

@Composable
private fun Chevron(pointsDown: Boolean, tint: Color = TextDim) {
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

@Composable
private fun StatusPill(status: WheelClient.Status) {
    val accent = when (status) {
        is WheelClient.Status.Connected -> Green
        is WheelClient.Status.Searching -> Amber
        is WheelClient.Status.Disconnected -> Red
    }
    val searching = status is WheelClient.Status.Searching

    // A slow breath while searching, so it reads as working rather than stuck.
    val transition = rememberInfiniteTransition(label = "statusPulse")
    val pulse by transition.animateFloat(
        initialValue = 0.35f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(1400), RepeatMode.Reverse),
        label = "statusPulseAlpha",
    )
    val dotAlpha = if (searching) pulse else 1f
    // A dead indicator should look dead: no halo when disconnected.
    val haloAlpha = when (status) {
        is WheelClient.Status.Disconnected -> 0.14f
        else -> 0.16f * dotAlpha
    }

    Row(
        modifier = Modifier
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
        )
    }
}

@Composable
private fun SteeringReadout(steering: Double) {
    Column(
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(12.dp),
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
            fontSize = 58.sp,
            fontWeight = FontWeight.Bold,
            fontFamily = FontFamily.Monospace,
        )

        var trackWidth by remember { mutableStateOf(0) }
        val density = LocalDensity.current
        val knob = 18.dp
        val fraction = ((1f + steering.toFloat()) / 2f).coerceIn(0f, 1f)

        Box(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 8.dp)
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

            // Deflection band, drawn from the centre out to the thumb, so how
            // far you are turned reads without looking at the number.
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

@Composable
private fun CenterButton(onCenter: () -> Unit) {
    Row(
        modifier = Modifier
            .clip(CircleShape)
            .background(Cyan.copy(alpha = 0.09f))
            .border(1.dp, Cyan.copy(alpha = 0.32f), CircleShape)
            .pointerInput(Unit) { detectTapGestures(onTap = { onCenter() }) }
            .padding(horizontal = 20.dp, vertical = 11.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Canvas(Modifier.size(15.dp)) {
            val stroke = 1.6.dp.toPx()
            val r = size.minDimension * 0.33f
            drawCircle(CyanSoft, radius = r, style =
                androidx.compose.ui.graphics.drawscope.Stroke(width = stroke))
            val c = size.width / 2f
            val tick = size.width * 0.16f
            drawLine(CyanSoft, Offset(c, 0f), Offset(c, tick), strokeWidth = stroke, cap = StrokeCap.Round)
            drawLine(CyanSoft, Offset(c, size.height - tick), Offset(c, size.height), strokeWidth = stroke, cap = StrokeCap.Round)
            drawLine(CyanSoft, Offset(0f, c), Offset(tick, c), strokeWidth = stroke, cap = StrokeCap.Round)
            drawLine(CyanSoft, Offset(size.width - tick, c), Offset(size.width, c), strokeWidth = stroke, cap = StrokeCap.Round)
        }
        Text(
            text = "Center Steering",
            color = CyanSoft,
            fontSize = 13.sp,
            fontWeight = FontWeight.SemiBold,
        )
    }
}
