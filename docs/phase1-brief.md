# Project: Phone-as-Steering-Wheel for PC Racing Games (Phase 1)

## Goal
Build a system where an iPhone acts as a wireless steering wheel + pedals for PC racing games (starting with Assetto Corsa). Phase 1 only: get motion data flowing from phone to PC over WiFi and printed live. No vJoy / game integration yet — that's Phase 2+.

## Architecture (Phase 1 scope)
Two components:

### 1. iOS App (Swift)
- Use `CoreMotion` to read device motion at ~60Hz, specifically `attitude.roll`.
- Normalize roll into a steering value from -1.0 to 1.0, clamped at the extremes.
- Add a "Center Steering" button: when tapped, capture the current roll angle as the new zero-point, so the driver doesn't have to hold the phone perfectly flat.
- UI: two large buttons pinned to the bottom corners of the screen — bottom-left = Brake, bottom-right = Accelerate. These are simple booleans (pressed/not pressed), not analog.
- Show a connection status indicator (Searching... / Connected to <PC name> / Disconnected).
- Networking:
  - Use Apple's `Network` framework.
  - Use Bonjour/mDNS service discovery (`NWBrowser`) to find the PC automatically — browse for service type `_wheelbridge._udp`.
  - Once discovered, open a UDP connection to that host/port and start streaming.
  - Send packets at a fixed ~60Hz rate. Packet format: simple JSON for now, e.g.
    ```json
    {"steering": -0.42, "accel": true, "brake": false}
    ```
- No need for reconnection polish, error UI, or background modes yet — just get it working in the foreground on the same WiFi network.

### 2. PC Receiver (Python)
- Use the `zeroconf` library to advertise a Bonjour service named `_wheelbridge._udp` on the local network, on a chosen UDP port, so the iOS app can discover it.
- Open a UDP socket listener on that same port.
- On each received packet, parse the JSON and print the values live to the console (e.g. `steering: -0.42 | accel: True | brake: False`).
- Keep this minimal — a single script is fine. No vJoy integration, no GUI.

## Deliverables for Phase 1
1. A buildable iOS app (Swift/SwiftUI is fine) implementing the above.
2. A Python script (`receiver.py`) implementing the above, with a short note on what to `pip install`.
3. Basic instructions for testing: run the Python script on the PC, launch the app on the phone (same WiFi network), confirm it auto-connects and the PC console shows live steering/accel/brake values as you tilt the phone and tap the buttons.

## Working style
- This is Phase 1 of a multi-phase build (later phases: vJoy virtual joystick integration, Assetto Corsa calibration, steering curve smoothing). Only build what's described above — don't jump ahead to vJoy or game integration yet.
- Work incrementally and check in before making significant structural decisions (e.g. project structure, package choices beyond what's specified above).
- Flag any iOS entitlements/permissions needed (e.g. local network access permission, which iOS will prompt for with Bonjour/UDP on local network) rather than silently working around them.
