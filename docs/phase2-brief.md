# Phase 2 Prompt: vJoy Integration

I'm continuing the phone-as-steering-wheel project. Phase 1 is built and verified: an iOS app streams steering (-1.0 to 1.0) plus accel/brake booleans over UDP to `pc/receiver.py`, which currently just prints the values live.

**Goal for Phase 2:** instead of printing the values, feed them into a virtual joystick (vJoy) so Windows — and eventually Assetto Corsa — sees a real controller device.

## Before you start — manual step on my end, not yours
vJoy is a signed kernel-mode driver and can't be installed by a script. I will install the vJoy driver myself and use its bundled configuration tool to set up **vJoy Device 1** with at least one analog axis (X) and 2 buttons, before you touch any code. Please stop and tell me to do this if it looks like it hasn't been done yet, rather than trying to work around a missing device.

## What to build
- Add `pyvjoy` as a dependency (`pip install pyvjoy`) — update `requirements.txt`.
- Extend `receiver.py` (don't throw away the existing print statements — keep them for debugging, just add the vJoy feed alongside):
  - On each received packet, convert `steering` from its -1.0..1.0 range into vJoy's expected axis range (0 to 0x8000) and set it on vJoy Device 1's X axis.
  - Map `accel` and `brake` booleans to vJoy buttons 1 and 2 respectively (pressed = button down, not pressed = button up).
- Keep the existing Bonjour advertising and UDP listening logic exactly as-is — this only changes what happens after a packet is parsed.
- Handle the case where the vJoy device isn't available or isn't configured (e.g. device open fails) — print a clear error telling me to check the vJoy config, rather than crashing silently or retrying forever.

## Testing (do this before touching Assetto Corsa)
1. Confirm vJoy Device 1 shows up in Windows' "Set up USB game controllers" / Game Controllers panel.
2. Run the updated receiver, connect from the phone, and confirm the on-screen controller test in that Windows panel shows the X axis and buttons moving live as I tilt the phone and tap the pedal buttons.
3. Only after that's confirmed working, we'll move to Assetto Corsa's Controls menu for calibration — that's Phase 3, not part of this prompt.

## Working style
- Same as before: check in before making structural decisions not covered above, and stop once the Windows controller test panel confirms it's working — don't proceed into Assetto Corsa setup yourself.
