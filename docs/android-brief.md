# Android Client Prompt (Parallel Track — No Mac Needed)

## Context
This project turns a phone into a wireless steering wheel + pedals for PC racing games. The PC side is already fully built and verified: `pc/receiver.py` advertises itself over Bonjour/mDNS as `_wheelbridge._udp`, listens for UDP packets in the format `{"steering": <float -1.0 to 1.0>, "accel": <bool>, "brake": <bool>}`, and feeds them into vJoy Device 1 (X axis + buttons 1/2).

The original client was being built for iOS, but there's no Mac available right now to compile it. In the meantime, build an **Android client** that speaks the exact same protocol, so it works with the receiver exactly as-is — no changes to `pc/receiver.py` needed.

For reference on general approach (not for copying code), this project is architecturally similar to https://github.com/teamclouday/AndroidSteering and https://github.com/imkh778/SimWheeel_Receiver_ — both do phone-tilt-to-vJoy over WiFi. Use them only to sanity-check the general approach; do not copy their code, since our packet format and PC-side receiver are already fixed and different from theirs.

## What to build (Kotlin, native Android app)
- **Motion**: use `SensorManager` with `TYPE_ROTATION_VECTOR` (or `TYPE_GAME_ROTATION_VECTOR`), convert to a rotation matrix, extract roll via `SensorManager.getOrientation()`. Normalize to -1.0 to 1.0 the same way the iOS spec did: a "Center Steering" button captures the current roll as zero-point, full lock at a tunable constant (match the iOS app's 45°, kept as a named constant so it's easy to change later).
- **Discovery**: use Android's `NsdManager` to browse for `_wheelbridge._udp` on the local network — this is Android's equivalent of Bonjour/NWBrowser and should discover the same PC receiver with no code changes on the PC side.
- **UI**: match the iOS app's layout — connection status indicator, steering readout, "Center Steering" button, and two large corner buttons (bottom-left = Brake, bottom-right = Accelerate).
- **Networking**: once discovered, open a UDP socket to the resolved host/port and send the JSON packet format above at a fixed ~60Hz, same as the iOS spec.
- Keep this scoped to parity with what the iOS app was supposed to do in Phase 1 — motion + pedals + discovery + streaming. Nothing about vJoy (that's already handled PC-side and doesn't change).

## Deliverables
1. A buildable Android Studio project implementing the above.
2. Clear instructions for installing it on a real Android phone (APK build + sideload, or `adb install` — whichever is simpler) for testing over WiFi with the existing `receiver.py`.
3. Note any Android-specific permissions needed (e.g. local network / WiFi state access) explicitly, the same way the iOS INFO-PLIST-ADDITIONS.md called those out.

## Working style
- Same as prior phases: check in before structural decisions not covered above, and stop once it's built and ready for me to sideload and test — don't attempt to test it yourself since you don't have the physical device.
