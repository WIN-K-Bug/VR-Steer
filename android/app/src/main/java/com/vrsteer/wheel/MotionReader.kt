package com.vrsteer.wheel

import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.pow
import kotlin.math.sign

/**
 * Reads device attitude at ~100Hz and turns it into a steering value in
 * -1.0 ... 1.0, shaped by the driver's [WheelSettings].
 *
 * The pipeline, in order: wrap the angle relative to the zero point, scale by
 * the lock angle, apply the centre deadzone, apply the response curve, then
 * low-pass the result. Each stage is a pure function so the whole thing can
 * be reasoned about and tested without a sensor.
 */
class MotionReader(private val sensorManager: SensorManager) : SensorEventListener {

    companion object {
        /**
         * Which value out of SensorManager.getOrientation() to steer with:
         * 0 = azimuth, 1 = pitch, 2 = roll.
         *
         * Index 2 (roll) was tried first, but on a real device it tracked
         * forward/backward tilt instead of the wheel motion. Index 1 responds
         * to tilting the phone left and right the way you'd turn a wheel.
         */
        const val STEERING_AXIS = 1

        /**
         * ~100Hz, in microseconds, matching the send rate. A hint -- Android
         * delivers at the nearest rate the sensor supports.
         */
        const val SENSOR_PERIOD_US = 10_000

        /**
         * Angle difference folded into -pi ... pi. Held like a wheel the phone
         * sits near the wrap point, where a plain subtraction would flip sign
         * and snap steering to full opposite lock.
         *
         * Deliberately zeroPoint - angle: getOrientation() uses the opposite
         * sign convention to a steering wheel. Reversing the subtraction rather
         * than negating the result keeps dead centre at +0.0, which formats as
         * "+0.00" instead of "-0.00".
         */
        fun wrappedDelta(angle: Double, zeroPoint: Double): Double {
            var delta = zeroPoint - angle
            while (delta > PI) delta -= 2 * PI
            while (delta < -PI) delta += 2 * PI
            return delta
        }

        /**
         * Shapes a raw wrapped angle into the final steering value.
         *
         * Deadzone is applied with a rescale, not a clip: past the deadzone
         * the output starts from 0 and still reaches 1.0 at full lock, so
         * there is no dead step to jump over on the way out of centre.
         *
         * The curve is |x|^curve with the sign restored. curve = 1 is linear;
         * larger values flatten the response near centre for precision while
         * leaving the extremes untouched.
         */
        fun shape(delta: Double, s: WheelSettings): Double {
            var x = delta
            if (s.invertSteering) x = -x

            val lock = Math.toRadians(s.fullLockDegrees.toDouble())
            x = (x / lock).coerceIn(-1.0, 1.0)

            val dz = s.deadzone.toDouble()
            x = if (abs(x) <= dz) 0.0 else sign(x) * (abs(x) - dz) / (1.0 - dz)

            x = sign(x) * abs(x).pow(s.curve.toDouble())
            return x.coerceIn(-1.0, 1.0)
        }

        /** Convenience for tests and the readout: the full unsmoothed mapping. */
        fun normalize(angle: Double, zeroPoint: Double, s: WheelSettings): Double =
            shape(wrappedDelta(angle, zeroPoint), s)
    }

    private val _steering = MutableStateFlow(0.0)
    val steering: StateFlow<Double> = _steering

    /** Updated by the activity whenever the user changes a setting. Read on
     *  the sensor thread, hence volatile. */
    @Volatile var settings: WheelSettings = WheelSettings()

    /** Game rotation vector has no magnetometer in it, so it does not drift
     *  toward magnetic north or get upset by the metal in a desk. Fall back to
     *  the ordinary rotation vector where it is unavailable. */
    private val sensor: Sensor? =
        sensorManager.getDefaultSensor(Sensor.TYPE_GAME_ROTATION_VECTOR)
            ?: sensorManager.getDefaultSensor(Sensor.TYPE_ROTATION_VECTOR)

    val isAvailable: Boolean get() = sensor != null

    private val rotationMatrix = FloatArray(9)
    private val orientation = FloatArray(3)
    private val vector = FloatArray(4)

    private var latestAngle = 0.0
    private var zeroPoint = 0.0
    private var smoothed = 0.0

    fun start() {
        sensor?.let { sensorManager.registerListener(this, it, SENSOR_PERIOD_US) }
    }

    fun stop() {
        sensorManager.unregisterListener(this)
    }

    /** Capture the current tilt as the new straight-ahead position, so you
     *  don't have to hold the phone at any particular angle. */
    fun center() {
        zeroPoint = latestAngle
        smoothed = 0.0
        _steering.value = 0.0
    }

    override fun onSensorChanged(event: SensorEvent) {
        // Some devices report 5 values for the rotation vector; passing an
        // oversized array to getRotationMatrixFromVector throws on older
        // Android, so copy only the 4 the API expects.
        val count = minOf(event.values.size, vector.size)
        System.arraycopy(event.values, 0, vector, 0, count)

        SensorManager.getRotationMatrixFromVector(rotationMatrix, vector)
        SensorManager.getOrientation(rotationMatrix, orientation)

        latestAngle = orientation[STEERING_AXIS].toDouble()
        val s = settings
        val target = shape(wrappedDelta(latestAngle, zeroPoint), s)

        // Exponential moving average on the shaped output. Smoothing the final
        // value rather than the raw angle sidesteps the wrap-around problem
        // entirely, and at 100Hz even 0.5 is only a sample or two of lag.
        // Unlike the pedal-bar animation this IS the control signal -- the
        // driver asked for calmer steering, so calmer steering is what is
        // sent.
        val alpha = 1.0 - s.smoothing.toDouble()
        smoothed += alpha * (target - smoothed)
        _steering.value = smoothed
    }

    override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) = Unit
}
