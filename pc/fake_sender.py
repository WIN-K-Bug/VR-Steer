"""
Stand-in for the iPhone, for testing the Phase 2 vJoy pipeline without a Mac.

Discovers receiver.py over Bonjour exactly the way the app does (browsing for
_wheelbridge._udp rather than hardcoding an address), then streams the same
JSON packets at the same ~60Hz rate, running a scripted sequence so you can
watch the vJoy Test panel react.

Touches nothing in receiver.py -- this is a pure client.

    pip install -r requirements.txt
    python fake_sender.py

Run receiver.py in another terminal first.
"""

import json
import math
import socket
import sys
import time

from zeroconf import ServiceBrowser, ServiceListener, Zeroconf

# ---------------------------------------------------------------- settings --
SERVICE_TYPE = "_wheelbridge._udp.local."
SEND_HZ = 60                  # matches the app's fixed send rate
DISCOVERY_TIMEOUT = 10.0      # seconds to wait for the receiver to show up

SWEEP_SECONDS = 3.0           # per half-sweep (centre-out-and-back is 2 of these)
PEDAL_SECONDS = 2.0           # how long each pedal stage is held
SILENCE_SECONDS = 2.0         # failsafe test: must exceed receiver's 0.5s window
STAGE_PAUSE = 1.5             # breather between stages so you can look up


class _Listener(ServiceListener):
    """Collects the first _wheelbridge._udp service that appears."""

    def __init__(self):
        self.found = None

    def add_service(self, zc: Zeroconf, type_: str, name: str) -> None:
        info = zc.get_service_info(type_, name)
        if info and info.addresses and self.found is None:
            self.found = (socket.inet_ntoa(info.addresses[0]), info.port, name)

    def update_service(self, *args) -> None:
        pass

    def remove_service(self, *args) -> None:
        pass


def discover(zc: Zeroconf):
    """Browse for the receiver the same way the iOS app's NWBrowser does."""
    listener = _Listener()
    ServiceBrowser(zc, SERVICE_TYPE, listener)

    print(f"browsing for {SERVICE_TYPE} ...")
    deadline = time.monotonic() + DISCOVERY_TIMEOUT
    while listener.found is None and time.monotonic() < deadline:
        time.sleep(0.1)

    return listener.found


class Sender:
    """Sends packets in the app's format, at the app's rate."""

    def __init__(self, addr):
        self.addr = addr
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sent = 0

    def send(self, steering: float, accel: float, brake: float) -> None:
        # seq is what the receiver uses to drop late or reordered packets;
        # the phone sends it too, so the fake must or it would look ancient.
        packet = {"steering": round(float(steering), 3),
                  "accel": round(max(0.0, min(1.0, float(accel))), 3),
                  "brake": round(max(0.0, min(1.0, float(brake))), 3),
                  "seq": self.sent + 1}
        self.sock.sendto(json.dumps(packet).encode("utf-8"), self.addr)
        self.sent += 1

    def stream(self, seconds: float, value_at) -> None:
        """Send at SEND_HZ for `seconds`. `value_at(t)` returns
        (steering, accel, brake) for elapsed time t."""
        interval = 1.0 / SEND_HZ
        start = time.monotonic()
        next_tick = start
        while True:
            elapsed = time.monotonic() - start
            if elapsed >= seconds:
                return
            steering, accel, brake = value_at(elapsed)
            self.send(steering, accel, brake)
            sys.stdout.write(
                f"\r    steering {steering:+.2f} | accel {accel:.2f}"
                f" | brake {brake:.2f} | {self.sent} sent "
            )
            sys.stdout.flush()
            next_tick += interval
            sleep_for = next_tick - time.monotonic()
            if sleep_for > 0:
                time.sleep(sleep_for)
            else:
                next_tick = time.monotonic()

    def hold(self, seconds: float, steering: float, accel: float, brake: float) -> None:
        self.stream(seconds, lambda _t: (steering, accel, brake))

    def ramp_pedal(self, seconds: float, which: str) -> None:
        """Sweep one pedal 0 -> 1 -> 0, so the axis can be seen moving smoothly
        rather than snapping between two positions."""
        def value_at(t: float):
            half = seconds / 2.0
            level = (t / half) if t < half else 1.0 - ((t - half) / half)
            level = max(0.0, min(1.0, level))
            accel = level if which == "accel" else 0.0
            brake = level if which == "brake" else 0.0
            return (0.0, accel, brake)
        self.stream(seconds, value_at)

    def close(self) -> None:
        self.sock.close()


def stage(number: int, name: str, expect: str) -> None:
    print(f"\n\n[{number}] {name}")
    print(f"    watch for: {expect}")


def main() -> int:
    zc = Zeroconf()
    try:
        found = discover(zc)
        if found is None:
            print(f"\nNo {SERVICE_TYPE} service found after {DISCOVERY_TIMEOUT:.0f}s.")
            print("Is receiver.py running in another terminal, on this same network?")
            return 1

        ip, port, name = found
        print(f"discovered {name}")
        print(f"  -> streaming to {ip}:{port} at {SEND_HZ}Hz\n")
        print("Open the vJoy Test panel now:  Win+R  ->  joy.cpl  ->  vJoy Device  ->  Properties")
        print("Starting in 3 seconds...")
        time.sleep(3.0)

        sender = Sender((ip, port))

        # -- 1 -------------------------------------------------------------
        stage(1, "Steering sweep: -1.0 -> +1.0 -> -1.0, no pedals",
              "X axis sweeping full left to full right and back, Y and Z at rest")
        # Triangle ramp, so the extremes are hit exactly and the crossing
        # through centre happens at a steady speed.
        def sweep(t: float):
            half = SWEEP_SECONDS
            steering = -1.0 + 2.0 * (t / half) if t < half else 1.0 - 2.0 * ((t - half) / half)
            return (steering, 0.0, 0.0)

        sender.stream(SWEEP_SECONDS * 2, sweep)

        sender.hold(STAGE_PAUSE, 0.0, 0.0, 0.0)

        # -- 2 -------------------------------------------------------------
        stage(2, "Accel swept 0 -> 1 -> 0, steering centred",
              "Y axis rising smoothly to full and back down, Z axis still")
        sender.ramp_pedal(PEDAL_SECONDS * 2, "accel")
        sender.hold(STAGE_PAUSE, 0.0, 0.0, 0.0)

        # -- 3 -------------------------------------------------------------
        stage(3, "Brake swept 0 -> 1 -> 0, steering centred",
              "Z axis rising smoothly to full and back down, Y axis still")
        sender.ramp_pedal(PEDAL_SECONDS * 2, "brake")
        sender.hold(STAGE_PAUSE, 0.0, 0.0, 0.0)

        # -- 4 -------------------------------------------------------------
        stage(4, "Both pedals part-way, steering centred",
              "Y axis around 75%, Z axis around 30% -- held, and independent")
        sender.hold(PEDAL_SECONDS, 0.0, 0.75, 0.30)
        sender.hold(STAGE_PAUSE, 0.0, 0.0, 0.0)

        # -- 5 -------------------------------------------------------------
        stage(5, "Failsafe: hold full-right + both pedals, then go silent",
              "held at full right with both pedals down, then after ~0.5s of "
              "silence all three axes snap back to neutral")
        # Park somewhere obviously non-neutral first, otherwise the recentre
        # is invisible -- the axis would already be at centre.
        sender.hold(1.5, 1.0, 1.0, 1.0)

        print(f"\n    ... sending nothing for {SILENCE_SECONDS:.0f}s "
              f"(receiver should print '-- signal lost, recentered --')")
        time.sleep(SILENCE_SECONDS)

        print("    ... resuming, receiver should print '-- signal back --'")
        sender.hold(2.0, -0.5, 0.0, 0.0)
        print("\n    recovered: X axis should be tracking again, left of centre")

        # Leave the receiver in a neutral state rather than wherever we stopped.
        sender.hold(0.5, 0.0, 0.0, 0.0)

        print(f"\n\nsequence complete -- {sender.sent} packets sent")
        sender.close()
        return 0

    except KeyboardInterrupt:
        print("\n\ninterrupted")
        return 1
    finally:
        zc.close()


if __name__ == "__main__":
    raise SystemExit(main())
