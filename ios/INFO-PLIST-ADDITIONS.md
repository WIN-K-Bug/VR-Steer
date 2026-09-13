# Required Info.plist keys (iOS)

Without these two keys the app will **silently fail to discover anything** —
`NWBrowser` returns no results and you never get the local-network prompt.

In Xcode: select the target → **Info** tab → add:

| Key | Type | Value |
|---|---|---|
| `NSLocalNetworkUsageDescription` | String | `VR-Steer finds your PC on the local network and sends steering input to it.` |
| `NSBonjourServices` | Array of String | item 0 = `_wheelbridge._udp` |

Or paste into the raw Info.plist source:

```xml
<key>NSLocalNetworkUsageDescription</key>
<string>VR-Steer finds your PC on the local network and sends steering input to it.</string>
<key>NSBonjourServices</key>
<array>
    <string>_wheelbridge._udp</string>
</array>
```

## Permissions / entitlements you should expect

- **Local Network** — iOS 14+ shows a one-time system prompt the first time the
  app browses Bonjour or sends to a LAN address. You must tap **Allow**. If you
  tap Don't Allow, discovery fails permanently until you flip it back on in
  Settings → Privacy & Security → Local Network → VR-Steer.
- **Motion** — `CMMotionManager` device-motion updates (accelerometer + gyro)
  need **no** usage-description key and show no prompt. Only pedometer /
  `CMMotionActivity` would require `NSMotionUsageDescription`, and we don't use
  those.
- **No entitlements file needed** for Phase 1. `includePeerToPeer` on the browser
  does not require the Multicast entitlement — that one is only for raw multicast
  sockets, not Bonjour.
- Running on a **real iPhone** requires a signing team (a free Apple ID works).
  The Simulator has no gyroscope, so steering will read a flat 0.00 there.

## Recommended

- **Lock to landscape** (Target → General → Device Orientation: Landscape
  Left/Right only). The Android client is locked to landscape in its manifest,
  and a wheel app that auto-rotates while you tilt the phone is unusable. This
  is the one parity item that can't be done from source — it's a target setting.

## Already handled in code

- **Screen stays awake** via `UIApplication.shared.isIdleTimerDisabled` in
  `ContentView.onAppear`, released in `onDisappear`. Matches the Android
  client's `FLAG_KEEP_SCREEN_ON`.

## Steering, if it comes out wrong on the device

Two constants at the top of `MotionManager.swift`, both mirroring fixes the
Android client needed after real-device testing:

- `steeringSource` — `.pitch` by default. Android found that `roll` tracked
  forward/backward tilt rather than the turning motion, and CoreMotion's
  `pitch` is rotation about the same device axis Android settled on. If
  steering responds to the wrong movement, change it to `.roll` or `.yaw`.
- `invertSteering` — `true` by default, so tilting right reads positive. If
  right gives a negative number, set it to `false`.

Neither has been verified on an actual iPhone. Tap **Center Steering** before
judging either, since the zero-point is captured on the fly.
