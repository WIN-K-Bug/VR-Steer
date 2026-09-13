package com.vrsteer.wheel

import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlin.math.PI

/**
 * Reads device attitude at ~100Hz and turns it into a steering value in
 * -1.0 ... 1.0. Mirrors MotionManager.swift on the iOS client.
 */
class MotionReader(private val sensorManager: SensorManager) : SensorEventListener {

    companion object {
        /**
         * How far you tilt from centre to reach full lock, in radians.
         * 45 degrees each way, matching the iOS client's fullLockAngle.
         * Tuning this properly is Phase 3 work (steering curve smoothing).
         */
        const val FULL_LOCK_ANGLE = PI / 4

        /**
         * Which value out of SensorManager.getOrientation() to steer with:
         * 0 = azimuth, 1 = pitch, 2 = roll.
         *
         * Index 2 (roll) was tried first, to match the iOS spec, but on a real
         * device it tracked forward/backward tilt instead of the wheel motion.
         * Index 1 is the one that responds to tilting the phone left and right
         * the way you'd turn a wheel.
         */
        const val STEERING_AXIS = 1

        /**
         * ~100Hz, in microseconds, matching the send rate. This is a hint --
         * Android delivers at the nearest rate the sensor supports, and never
         * faster than the hardware allows.
         */
        const val SENSOR_PERIOD_US = 10_000

        /**
         * Fold the difference back into -pi ... pi before scaling. Held like a
         * wheel the phone sits near the wrap point, where a plain subtraction
         * would flip sign and snap steering to full opposite lock.
         *
         * The subtraction is deliberately zeroPoint - angle, not the other way
         * round: getOrientation() uses the opposite sign convention to a
         * steering wheel, so tilting right would otherwise read negative.
         * Reversing it here -- the single point where a raw sensor reading
         * becomes a steering value -- means the on-screen readout and the value
         * sent to the PC can never disagree about direction. Reversing the
         * subtraction rather than negating the result also keeps dead centre at
         * +0.0; negating would produce -0.0, which formats as "-0.00".
         */
        fun normalize(angle: Double, zeroPoint: Double): Double {
            var delta = zeroPoint - angle
            while (delta > PI) delta -= 2 * PI
            while (delta < -PI) delta += 2 * PI
            return (delta / FULL_LOCK_ANGLE).coerceIn(-1.0, 1.0)
        }
    }

    private val _steering = MutableStateFlow(0.0)
    val steering: StateFlow<Double> = _steering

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
        _steering.value = normalize(latestAngle, zeroPoint)
    }

    override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) = Unit
}
