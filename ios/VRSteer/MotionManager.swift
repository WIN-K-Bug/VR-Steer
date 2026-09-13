import CoreMotion
import Foundation

/// Reads device attitude at ~60 Hz and turns it into a steering value in the
/// range -1.0 ... 1.0. Mirrors MotionReader.kt on the Android client.
final class MotionManager: ObservableObject {

    /// Which component of `CMAttitude` to steer with.
    ///
    /// `pitch` is rotation about the device X axis, `roll` about Y, `yaw`
    /// about Z -- the same physical axes Android's `SensorManager.getOrientation()`
    /// reports, in a different order.
    enum Source {
        case roll, pitch, yaw
    }

    /// How far you tilt from centre to reach full lock, in radians.
    /// 45 degrees each way, matching the Android client. Tuning this properly
    /// is Phase 3 work (steering curve smoothing).
    static let fullLockAngle = Double.pi / 4

    /// Which attitude component tracks the wheel.
    ///
    /// On Android this needed changing from roll to pitch: held like a wheel,
    /// roll tracked forward/backward tilt rather than the turning motion.
    /// CoreMotion's `pitch` is rotation about the same device axis Android
    /// settled on, so it is the best starting guess -- but this has never been
    /// verified on an actual iPhone. If steering responds to the wrong
    /// movement, change this one line to `.roll` or `.yaw`.
    static let steeringSource: Source = .pitch

    /// Whether to flip the sign so that tilting right reads positive.
    ///
    /// Android needed this. Whether CoreMotion shares the sign convention is
    /// untested -- if tilting right gives a negative number, flip this to
    /// `false`.
    static let invertSteering = true

    @Published private(set) var steering: Double = 0
    @Published private(set) var isActive = false

    private let motion = CMMotionManager()
    private var zeroPoint: Double = 0
    private var latestAngle: Double = 0

    func start() {
        guard motion.isDeviceMotionAvailable else { return }
        motion.deviceMotionUpdateInterval = 1.0 / 60.0
        motion.startDeviceMotionUpdates(using: .xArbitraryZVertical, to: .main) { [weak self] data, _ in
            guard let self, let data else { return }
            self.latestAngle = Self.angle(from: data.attitude)
            self.steering = Self.normalize(angle: self.latestAngle, zeroPoint: self.zeroPoint)
            self.isActive = true
        }
    }

    func stop() {
        motion.stopDeviceMotionUpdates()
        isActive = false
    }

    /// Capture the current tilt as the new straight-ahead position, so you
    /// don't have to hold the phone at any particular angle.
    func center() {
        zeroPoint = latestAngle
        steering = 0
    }

    static func angle(from attitude: CMAttitude) -> Double {
        switch steeringSource {
        case .roll:  return attitude.roll
        case .pitch: return attitude.pitch
        case .yaw:   return attitude.yaw
        }
    }

    static func normalize(angle: Double, zeroPoint: Double) -> Double {
        // The angle wraps at +/- pi. Held like a wheel the phone can sit near
        // that wrap point, where a plain subtraction would flip sign and snap
        // steering to full opposite lock -- fold the difference back into
        // -pi ... pi before scaling.
        //
        // The subtraction order carries the sign flip, rather than negating the
        // result: negating would turn dead centre into -0.0, which formats as
        // "-0.00" in the readout.
        var delta = invertSteering ? (zeroPoint - angle) : (angle - zeroPoint)
        while delta > .pi { delta -= 2 * .pi }
        while delta < -.pi { delta += 2 * .pi }

        return max(-1, min(1, delta / fullLockAngle))
    }
}
