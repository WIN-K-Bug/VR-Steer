import SwiftUI
import UIKit

struct ContentView: View {
    @StateObject private var motion = MotionManager()
    @StateObject private var client = WheelClient()

    /// 0.0 = released, 1.0 = floored.
    @State private var accel: Double = 0
    @State private var brake: Double = 0

    /// Fixed ~60 Hz send rate, independent of how often the UI redraws.
    private let tick = Timer.publish(every: 1.0 / 60.0, on: .main, in: .common).autoconnect()

    var body: some View {
        ZStack {
            Color.black.ignoresSafeArea()

            VStack(spacing: 28) {
                statusPill
                steeringReadout
                centerButton
                Spacer()
            }
            .padding(.top, 24)

            VStack {
                Spacer()
                HStack(alignment: .bottom) {
                    PedalBar(title: "BRAKE", tint: .red, value: $brake)
                    Spacer()
                    PedalBar(title: "ACCEL", tint: .green, value: $accel)
                }
                .padding(.horizontal, 24)
                .padding(.bottom, 24)
            }
        }
        .onAppear {
            motion.start()
            client.start()
            // Matches the Android client's FLAG_KEEP_SCREEN_ON: the phone is a
            // wheel, not something you are tapping, so it would otherwise doze
            // off mid-session.
            UIApplication.shared.isIdleTimerDisabled = true
        }
        .onDisappear {
            motion.stop()
            client.stop()
            UIApplication.shared.isIdleTimerDisabled = false
        }
        .onReceive(tick) { _ in
            client.send(steering: motion.steering, accel: accel, brake: brake)
        }
        .statusBarHidden()
    }

    // MARK: - Pieces

    private var statusPill: some View {
        HStack(spacing: 10) {
            Circle()
                .fill(statusColor)
                .frame(width: 10, height: 10)
            Text(client.status.label)
                .font(.system(size: 15, weight: .medium, design: .rounded))
                .foregroundColor(.white)
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 9)
        .background(Capsule().fill(Color.white.opacity(0.10)))
    }

    private var statusColor: Color {
        switch client.status {
        case .connected:    return .green
        case .searching:    return .yellow
        case .disconnected: return .red
        }
    }

    private var steeringReadout: some View {
        VStack(spacing: 12) {
            Text(String(format: "%+.2f", motion.steering))
                .font(.system(size: 52, weight: .bold, design: .monospaced))
                .foregroundColor(.cyan)

            GeometryReader { geo in
                ZStack(alignment: .leading) {
                    Capsule()
                        .fill(Color.white.opacity(0.12))

                    Rectangle()
                        .fill(Color.white.opacity(0.30))
                        .frame(width: 2)
                        .offset(x: geo.size.width / 2 - 1)

                    Circle()
                        .fill(Color.cyan)
                        .frame(width: 26, height: 26)
                        .offset(x: (geo.size.width - 26) / 2 * (1 + motion.steering))
                }
            }
            .frame(height: 26)
            .padding(.horizontal, 32)
        }
    }

    private var centerButton: some View {
        Button {
            motion.center()
        } label: {
            Text("Center Steering")
                .font(.system(size: 17, weight: .semibold, design: .rounded))
                .foregroundColor(.black)
                .padding(.horizontal, 26)
                .padding(.vertical, 12)
                .background(Capsule().fill(Color.cyan))
        }
    }
}

/// A pedal. Uses a zero-distance drag gesture rather than a Button so the
/// An analog pedal. Touch anywhere on the bar to set the value from where you
/// touched -- top is 1.0, bottom is 0.0 -- and slide up or down to modulate it
/// without lifting off. Releasing snaps back to 0.0, like lifting off a real
/// pedal.
///
/// A zero-distance DragGesture is what makes this work: it reports the initial
/// touch as well as every movement after it, so there is no need for the raw
/// pointer handling the Compose version requires.
struct PedalBar: View {
    let title: String
    let tint: Color
    @Binding var value: Double

    private let barWidth: CGFloat = 120
    private let barHeight: CGFloat = 230

    var body: some View {
        ZStack(alignment: .bottom) {
            Color.white.opacity(0.08)

            // Fill rises from the bottom in proportion to the value.
            Rectangle()
                .fill(tint.opacity(0.85))
                .frame(height: barHeight * CGFloat(clamped(value)))

            VStack {
                Text(String(format: "%.2f", value))
                    .font(.system(size: 20, weight: .bold, design: .monospaced))
                    .foregroundColor(.white)
                Spacer()
                Text(title)
                    .font(.system(size: 20, weight: .heavy, design: .rounded))
                    .foregroundColor(.white)
            }
            .padding(.vertical, 14)
        }
        .frame(width: barWidth, height: barHeight)
        .clipShape(RoundedRectangle(cornerRadius: 26))
        .contentShape(Rectangle())
        .gesture(
            DragGesture(minimumDistance: 0)
                .onChanged { gesture in
                    value = clamped(1 - Double(gesture.location.y / barHeight))
                }
                .onEnded { _ in
                    value = 0
                }
        )
    }

    private func clamped(_ v: Double) -> Double {
        min(max(v, 0), 1)
    }
}

#Preview {
    ContentView()
}
