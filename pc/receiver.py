"""
Phase 2 PC receiver for the phone-as-steering-wheel bridge.

Advertises a Bonjour/mDNS service (_wheelbridge._udp) so the iOS app can find
this PC automatically, listens on a UDP socket, and feeds every packet into
vJoy Device 1 -- steering to the X axis, accel/brake to buttons 1 and 2.

The Phase 1 live console printout is kept alongside, for debugging.

No Assetto Corsa calibration yet -- that is Phase 3.

    pip install -r requirements.txt
    python receiver.py
"""

import json
import socket
import sys
import time

from zeroconf import ServiceInfo, Zeroconf

# ---------------------------------------------------------------- settings --
UDP_PORT = 5005                       # change this and the app follows along,
SERVICE_TYPE = "_wheelbridge._udp.local."   # because the port is published in
                                            # the Bonjour record itself.

VJOY_DEVICE_ID = 1
AXIS_MIN, AXIS_MAX = 0x0000, 0x8000   # vJoy's axis range
AXIS_CENTER = AXIS_MAX // 2
# Pedals are analog axes: Y = accel, Z = brake.
# Buttons 1 and 2 are the paddle shifters.
BUTTON_GEAR_UP = 1
BUTTON_GEAR_DOWN = 2
# A shift is one press, however long the finger stays down: the button is
# pulsed on the press edge and released again, so holding cannot repeat-shift
# and a game that shifts on the rising edge sees exactly one.
GEAR_PULSE_SECONDS = 0.12

# If no packet arrives for this long, recentre the axis and release the
# buttons -- otherwise a WiFi drop mid-corner leaves the wheel stuck at full
# lock with the throttle pinned.
SIGNAL_TIMEOUT = 0.5
RECV_TIMEOUT = 0.1                    # how often the loop wakes to check that

# Startup timing. At Windows login the network adapters, the mDNS stack and the
# vJoy driver are not necessarily up yet, and failing hard there meant the app
# died before it could even say why. Wait a moment, then keep trying.
STARTUP_DELAY = 5.0                   # grace period before the first attempt
STARTUP_RETRY_INTERVAL = 3.0          # between attempts inside the window
STARTUP_RETRY_WINDOW = 60.0           # after this, slow down but never give up
SLOW_RETRY_INTERVAL = 30.0


# pyvjoy's _sdk module calls sys.exit() at import time if it cannot load
# vJoyInterface.dll, so SystemExit has to be caught here too.
try:
    import pyvjoy
    _PYVJOY_ERROR = None
except (ImportError, SystemExit, OSError) as exc:   # pragma: no cover
    pyvjoy = None
    _PYVJOY_ERROR = exc


def unit_to_axis(value: float) -> int:
    """Map 0.0 .. 1.0 onto vJoy's 0 .. 0x8000.

    The single scaling primitive. Steering remaps its -1..1 into this range
    first; the pedals are already 0..1 and go straight through, so there is one
    piece of conversion arithmetic rather than three.
    """
    unit = max(0.0, min(1.0, float(value)))
    scaled = int(round(unit * AXIS_MAX))
    return max(AXIS_MIN, min(AXIS_MAX, scaled))


def steering_to_axis(steering: float) -> int:
    """Map steering -1.0 (full left) .. +1.0 (full right) onto vJoy's 0..0x8000."""
    value = max(-1.0, min(1.0, float(steering)))
    return unit_to_axis((value + 1.0) / 2.0)


def pedal_to_axis(value: float) -> int:
    """Map a pedal 0.0 (released) .. 1.0 (floored) onto vJoy's 0..0x8000."""
    return unit_to_axis(value)


class VJoyFeed:
    """Thin wrapper around vJoy Device 1 that degrades to a no-op if it is
    unavailable, so the receiver still prints values for debugging."""

    def __init__(self, device_id: int = VJOY_DEVICE_ID, on_error=None,
                 on_retry=None, on_recovered=None):
        self.device_id = device_id
        self.on_error = on_error
        self.on_retry = on_retry
        self.on_recovered = on_recovered
        self.device = None
        self.error = None
        # Set while the device is lost and a retry is pending.
        self.lost_at = None
        self.next_retry_at = None
        self.retry_attempt = 0
        # Shifter edge detection and the pulse currently in flight.
        self._gear_held = {"up": False, "down": False}
        self._pulse_until = {"up": 0.0, "down": 0.0}
        self._open()
        if not self.active:
            # Came up without a device. That happens when the startup retry
            # window expires and the receiver proceeds in print-only mode --
            # without this the feed would sit there forever, which is the same
            # permanent give-up as losing it mid-session, just a different way
            # in. Arm the retry so tick() keeps trying either way.
            self.lost_at = time.monotonic()
            self._schedule_retry()

    @property
    def active(self) -> bool:
        return self.device is not None

    def _open(self) -> None:
        if pyvjoy is None:
            self._fail("pyvjoy could not be loaded ({})".format(_PYVJOY_ERROR))
            return
        try:
            device = pyvjoy.VJoyDevice(self.device_id)
            # Probe before trusting it: these raise if Device 1 is missing
            # any of the three axes, which is exactly the misconfiguration
            # worth reporting up front rather than mid-drive.
            device.set_axis(pyvjoy.HID_USAGE_X, AXIS_CENTER)
            device.set_axis(pyvjoy.HID_USAGE_Y, AXIS_MIN)
            device.set_axis(pyvjoy.HID_USAGE_Z, AXIS_MIN)
            device.set_button(BUTTON_GEAR_UP, 0)
            device.set_button(BUTTON_GEAR_DOWN, 0)
        except Exception as exc:
            self._fail(str(exc) or exc.__class__.__name__)
            return
        self.device = device
        self.error = None

    def _fail(self, reason: str) -> None:
        self.device = None
        self.error = reason

    def update(self, steering: float, accel: float, brake: float,
               gear_up: bool = False, gear_down: bool = False) -> None:
        if not self.active:
            return
        try:
            self.device.set_axis(pyvjoy.HID_USAGE_X, steering_to_axis(steering))
            self.device.set_axis(pyvjoy.HID_USAGE_Y, pedal_to_axis(accel))
            self.device.set_axis(pyvjoy.HID_USAGE_Z, pedal_to_axis(brake))

            # Press edge only. Holding the button sends `true` at 60Hz, but
            # only the first one starts a pulse -- one press, one gear change.
            now = time.monotonic()
            for name, button, pressed in (
                ("up", BUTTON_GEAR_UP, bool(gear_up)),
                ("down", BUTTON_GEAR_DOWN, bool(gear_down)),
            ):
                if pressed and not self._gear_held[name]:
                    if self._pulse_until[name]:
                        # Previous pulse still in flight. Drop it first, or the
                        # game sees a button that was already down and misses
                        # the second shift of a fast double-tap.
                        self.device.set_button(button, 0)
                    self.device.set_button(button, 1)
                    self._pulse_until[name] = now + GEAR_PULSE_SECONDS
                self._gear_held[name] = pressed
        except Exception as exc:
            # Lost the device mid-session (vJoyConf reconfigured, driver
            # restarted, another program grabbed it). Keep receiving and
            # printing, and keep trying to get it back -- another program can
            # reclaim vJoy at any time, so this is a normal thing to recover
            # from rather than a reason to stay dead until restart.
            self._lose(str(exc) or exc.__class__.__name__)
            return

        self.service_pulses()

    def service_pulses(self) -> None:
        """Release a shifter button once its pulse has run. Called from the
        receive loop as well as from update(), so a press still ends cleanly
        even if packets stop arriving the instant after it."""
        if not self.active:
            return
        now = time.monotonic()
        for name, button in (("up", BUTTON_GEAR_UP), ("down", BUTTON_GEAR_DOWN)):
            until = self._pulse_until[name]
            if until and now >= until:
                self._pulse_until[name] = 0.0
                try:
                    self.device.set_button(button, 0)
                except Exception as exc:
                    self._lose(str(exc) or exc.__class__.__name__)
                    return

    def _relinquish_quietly(self) -> None:
        """Drop any claim we still hold, so the next acquire starts clean."""
        try:
            pyvjoy._sdk.RelinquishVJD(self.device_id)
        except Exception:
            pass

    def _lose(self, reason: str) -> None:
        """Mid-session loss: report it once, then start retrying."""
        self._fail(reason)
        self._relinquish_quietly()
        self.lost_at = time.monotonic()
        self.retry_attempt = 0
        self._schedule_retry()

        message = ("!! lost vJoy device {}: {}\n"
                   "   continuing in print-only mode, retrying every {:.0f}s."
                   ).format(self.device_id, self.error, STARTUP_RETRY_INTERVAL)
        if self.on_error:
            self.on_error(message)
        else:
            print("\n" + message)

    def _schedule_retry(self) -> None:
        """Same cadence the startup retries use: brisk for the first minute,
        then slow, and never stopping."""
        within_window = (
            self.lost_at is not None
            and time.monotonic() - self.lost_at < STARTUP_RETRY_WINDOW
        )
        interval = STARTUP_RETRY_INTERVAL if within_window else SLOW_RETRY_INTERVAL
        self.next_retry_at = time.monotonic() + interval

    def tick(self) -> None:
        """Called every pass of the receive loop. Cheap when there is nothing
        to do; retries the device when one is due."""
        if self.active:
            self.service_pulses()
            return
        if self.next_retry_at is None:
            return
        if time.monotonic() < self.next_retry_at:
            return

        self.retry_attempt += 1
        attempt = self.retry_attempt
        self._relinquish_quietly()
        self._open()

        if self.active:
            self.lost_at = None
            self.next_retry_at = None
            self.retry_attempt = 0
            if self.on_recovered:
                self.on_recovered(attempt, self.describe())
        else:
            within_window = (
                self.lost_at is not None
                and time.monotonic() - self.lost_at < STARTUP_RETRY_WINDOW
            )
            if self.on_retry:
                self.on_retry(attempt, self.error, within_window)
            self._schedule_retry()

    def recenter(self) -> None:
        """Return to a safe neutral state: centred steering, pedals released,
        no shift in flight."""
        self._pulse_until = {"up": 0.0, "down": 0.0}
        self._gear_held = {"up": False, "down": False}
        if self.active:
            for button in (BUTTON_GEAR_UP, BUTTON_GEAR_DOWN):
                try:
                    self.device.set_button(button, 0)
                except Exception:
                    pass
        self.update(0.0, 0.0, 0.0)

    def close(self) -> None:
        if not self.active:
            return
        self.recenter()
        self._relinquish_quietly()
        self.next_retry_at = None
        self.device = None

    def describe(self) -> str:
        if self.active:
            return ("vJoy device {}: X axis = steering, Y axis = accel, "
                    "Z axis = brake, buttons {}/{} = gear up/down").format(
                        self.device_id, BUTTON_GEAR_UP, BUTTON_GEAR_DOWN)
        return "vJoy device {}: UNAVAILABLE ({})".format(self.device_id, self.error)


class ConsoleObserver:
    """Prints exactly what the script has always printed.

    Everything the receive loop wants to say goes through an observer, so the
    tray app can present the same events without a console. The loop's logic
    is unchanged -- only the destination of the text moved.
    """

    def on_start(self, pc_name, ip, port, feed):
        print(f"WheelBridge receiver")
        print(f"  advertising : {pc_name}.{SERVICE_TYPE}")
        print(f"  listening   : {ip}:{port} (UDP)")
        print(f"  output      : {feed.describe()}")
        if not feed.active:
            print("")
            print("  !! Nothing will reach the game until this is fixed.")
            print("     Open vJoyConf and confirm Device {} is enabled with".format(VJOY_DEVICE_ID))
            print("     X, Y and Z axes, and that no other program")
            print("     (a game, another copy of this script) already owns it.")
            print("     Then restart this script.")
            print("     Carrying on in print-only mode so you can still test the phone.")
        print(f"  waiting for the phone... (Ctrl+C to stop)\n")

    def on_error(self, message):
        print(message)

    def on_startup_wait(self, seconds):
        print(f"waiting {seconds:.0f}s for the system to settle before starting...")

    def on_startup_failed(self, attempt, error, within_window):
        pace = "retrying" if within_window else "still retrying, slowly"
        # Some exceptions (zeroconf's, notably) stringify to nothing, which
        # makes for a useless log line -- fall back to the class name.
        reason = str(error) or error.__class__.__name__
        print(f"startup attempt {attempt} failed: {reason} ({pace})")

    def on_vjoy_retry(self, attempt, error, within_window):
        pace = "retrying" if within_window else "still retrying, slowly"
        print(f"\nvJoy reconnect attempt {attempt} failed: {error} ({pace})")

    def on_vjoy_recovered(self, attempt, description):
        print(f"\nvJoy reconnected after {attempt} attempt(s): {description}")

    def on_peer(self, addr):
        print(f"\n-- phone connected from {addr[0]}:{addr[1]} --")

    def on_bad_packet(self, message):
        print(f"\n{message}")

    def on_signal_lost(self):
        print("\n-- signal lost, recentered --")

    def on_signal_back(self):
        print("\n-- signal back --")

    def on_sample(self, steering, accel, brake, axes, hz, packets, gear="--"):
        bar_pos = int(round((steering + 1.0) * 10))
        bar = "".join("|" if i == bar_pos else "-" for i in range(21))
        if axes is None:
            axis_text = "X: ----- Y: ----- Z: -----"
        else:
            axis_text = f"X: {axes[0]:>5} Y: {axes[1]:>5} Z: {axes[2]:>5}"
        sys.stdout.write(
            f"\rsteering: {steering:+.2f} [{bar}] "
            f"| accel: {accel:.2f} | brake: {brake:.2f} "
            f"| {axis_text} "
            f"| gear: {gear} "
            f"| {hz:4.0f} Hz | {packets} pkts "
        )
        sys.stdout.flush()

    def on_stop(self):
        print("\n\nshutting down...")


def local_ip() -> str:
    """Best-guess LAN address of this machine (no packets are actually sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def advertise(zc: Zeroconf, ip: str, pc_name: str) -> ServiceInfo:
    info = ServiceInfo(
        SERVICE_TYPE,
        f"{pc_name}.{SERVICE_TYPE}",
        addresses=[socket.inet_aton(ip)],
        port=UDP_PORT,
        properties={"role": "wheelbridge", "phase": "2"},
        server=f"{pc_name}.local.",
    )
    zc.register_service(info)
    return info


def _close_quietly(sock=None, zc=None, info=None, feed=None):
    """Undo a partial startup so the next attempt begins from a clean slate."""
    if feed is not None:
        try:
            feed.close()
        except Exception:
            pass
    if zc is not None:
        if info is not None:
            try:
                zc.unregister_service(info)
            except Exception:
                pass
        try:
            zc.close()
        except Exception:
            pass
    if sock is not None:
        try:
            sock.close()
        except Exception:
            pass


def _sleep_interruptible(stop_event, seconds) -> bool:
    """Sleep, waking early if asked to stop. True means "we were told to stop"."""
    if stop_event is None:
        time.sleep(seconds)
        return False
    return stop_event.wait(seconds)


def open_endpoints(observer, require_vjoy: bool):
    """One attempt at the whole startup sequence: bind the UDP socket, register
    the Bonjour service, open vJoy. Raises if any part is not ready yet.

    `require_vjoy` treats a missing vJoy device as a retryable failure. Once the
    retry window has expired it goes False, so the receiver still comes up in
    print-only mode exactly as it always did rather than waiting forever for a
    driver that may simply not be installed.
    """
    sock = zc = info = feed = None
    try:
        ip = local_ip()
        pc_name = socket.gethostname().split(".")[0]

        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # Deliberately no SO_REUSEADDR: on Windows it would let a second copy of
        # this script bind the same port and silently steal half the packets.
        # Better to fail loudly if one is already running.
        sock.bind(("", UDP_PORT))
        sock.settimeout(RECV_TIMEOUT)

        zc = Zeroconf()
        info = advertise(zc, ip, pc_name)

        feed = VJoyFeed(
            on_error=observer.on_error,
            on_retry=observer.on_vjoy_retry,
            on_recovered=observer.on_vjoy_recovered,
        )
        if require_vjoy and not feed.active:
            raise RuntimeError(f"vJoy not ready ({feed.error})")

        return sock, zc, info, feed, ip, pc_name
    except BaseException:
        _close_quietly(sock, zc, info, feed)
        raise


def open_with_retries(observer, stop_event=None):
    """Keep attempting the startup sequence until it works. Returns None only
    if we were asked to stop while waiting."""
    if STARTUP_DELAY > 0:
        observer.on_startup_wait(STARTUP_DELAY)
        if _sleep_interruptible(stop_event, STARTUP_DELAY):
            return None

    deadline = time.monotonic() + STARTUP_RETRY_WINDOW
    attempt = 0

    while stop_event is None or not stop_event.is_set():
        attempt += 1
        within_window = time.monotonic() < deadline
        try:
            return open_endpoints(observer, require_vjoy=within_window)
        except Exception as exc:
            observer.on_startup_failed(attempt, exc, within_window)

        interval = STARTUP_RETRY_INTERVAL if within_window else SLOW_RETRY_INTERVAL
        if _sleep_interruptible(stop_event, interval):
            return None

    return None


def main(observer=None, stop_event=None) -> int:
    """Run the receiver. Behaviour is identical however it is called; only
    where the output goes changes."""
    if observer is None:
        observer = ConsoleObserver()

    endpoints = open_with_retries(observer, stop_event)
    if endpoints is None:
        # Only reachable when we were asked to stop while still starting up.
        return 1
    sock, zc, info, feed, ip, pc_name = endpoints

    observer.on_start(pc_name, ip, UDP_PORT, feed)

    peer = None
    packets = 0
    window_start = time.monotonic()
    window_count = 0
    hz = 0.0
    last_packet = None
    signal_lost = False

    try:
        while stop_event is None or not stop_event.is_set():
            # Retries a lost vJoy device when one is due. Runs on every pass,
            # including the idle ones, so recovery does not wait for a packet.
            feed.tick()

            try:
                data, addr = sock.recvfrom(2048)
            except socket.timeout:
                # No packet this tick. If the phone has gone quiet for longer
                # than the failsafe window, drop the output back to neutral.
                if (
                    last_packet is not None
                    and not signal_lost
                    and time.monotonic() - last_packet > SIGNAL_TIMEOUT
                ):
                    feed.recenter()
                    signal_lost = True
                    hz = 0.0
                    observer.on_signal_lost()
                continue

            if peer != addr:
                peer = addr
                observer.on_peer(addr)

            try:
                msg = json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                observer.on_bad_packet(f"[skipped unparseable packet: {data[:60]!r}]")
                continue

            try:
                steering = float(msg.get("steering", 0.0))
                # Pedals are 0.0..1.0 floats now. float() also accepts the old
                # booleans, so a client still sending true/false keeps working.
                accel = max(0.0, min(1.0, float(msg.get("accel", 0.0))))
                brake = max(0.0, min(1.0, float(msg.get("brake", 0.0))))
            except (TypeError, ValueError):
                observer.on_bad_packet(
                    "[skipped packet with bad control value: steering={!r} "
                    "accel={!r} brake={!r}]".format(
                        msg.get("steering"), msg.get("accel"), msg.get("brake")))
                continue
            gear_up = bool(msg.get("gear_up", False))
            gear_down = bool(msg.get("gear_down", False))

            if signal_lost:
                observer.on_signal_back()
                signal_lost = False
            last_packet = time.monotonic()

            feed.update(steering, accel, brake, gear_up, gear_down)

            packets += 1
            window_count += 1
            now = time.monotonic()
            if now - window_start >= 0.5:
                hz = window_count / (now - window_start)
                window_start, window_count = now, 0

            axes = (
                (steering_to_axis(steering), pedal_to_axis(accel), pedal_to_axis(brake))
                if feed.active else None
            )
            gear = "UP" if gear_up else ("DN" if gear_down else "--")
            observer.on_sample(steering, accel, brake, axes, hz, packets, gear)
    except KeyboardInterrupt:
        observer.on_stop()
    finally:
        feed.close()
        zc.unregister_service(info)
        zc.close()
        sock.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
