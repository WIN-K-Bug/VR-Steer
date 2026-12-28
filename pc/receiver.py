"""
PC receiver for the phone-as-steering-wheel bridge.

Advertises a Bonjour/mDNS service (_wheelbridge._udp) so the phone app can find
this PC automatically, listens on a UDP socket, and feeds every packet into
vJoy Device 1 -- steering to the X axis, accel and brake to Y and Z, shifters
to buttons 1 and 2, extra buttons to 3-8. Also serves the iPhone web app
(web_bridge.py), whose packets arrive on the same socket.

Run directly it prints live values, for debugging.

    pip install -r requirements.txt
    python receiver.py
"""

import json
import math
import socket
import sys
import threading
import time

from zeroconf import ServiceInfo, Zeroconf

import game_keys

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
# Buttons 3-8 are free for the driver to assign in the game (handbrake, pit
# limiter, DRS...). The phone sends them as a bit mask -- bit 0 is button 3 --
# and, unlike the paddles, they are HELD for as long as the finger is down.
EXTRA_BUTTON_FIRST = 3
EXTRA_BUTTON_COUNT = 6
EXTRA_BUTTON_MASK = (1 << EXTRA_BUTTON_COUNT) - 1

# If no packet arrives for this long, release the buttons and bring the axes
# back to neutral -- otherwise a WiFi drop mid-corner leaves the wheel stuck
# at full lock with the throttle pinned.
SIGNAL_TIMEOUT = 0.5
# ...and rather than snapping there, ease over this long. A snap from full
# lock to centre on a half-second WiFi blip is exactly the kind of jolt that
# puts a car in the wall; a ramp this short still lands at neutral well
# before a real disconnect could do any harm.
FAILSAFE_RAMP_SECONDS = 0.3
# While a ramp is running the receive loop wakes this often instead of
# RECV_TIMEOUT, so the ramp is ~15 small steps rather than 3 big ones.
RAMP_TICK = 0.02
# Packets carry a sequence number. Anything at or below the last one seen is
# late or reordered and is dropped -- unless it is this far back, which means
# the phone restarted its counter rather than the network reordering.
SEQ_RESET_GAP = 1000
# Largest possible UDP payload. Our packets are ~100 bytes, but Windows raises
# from recvfrom() if a datagram is bigger than the buffer, so a smaller value
# would let one oversized packet end the receive loop.
MAX_DATAGRAM = 65535
RECV_TIMEOUT = 0.1                    # how often the loop wakes to check that

# Startup timing. At Windows login the network adapters, the mDNS stack and the
# vJoy driver are not necessarily up yet, and failing hard there meant the app
# died before it could even say why. Wait a moment, then keep trying.
STARTUP_DELAY = 5.0                   # grace period before the first attempt
STARTUP_RETRY_INTERVAL = 3.0          # between attempts inside the window
STARTUP_RETRY_WINDOW = 60.0           # after this, slow down but never give up
SLOW_RETRY_INTERVAL = 30.0

# First come, first served: whoever is driving keeps the wheel until they have
# been silent this long. Longer than SIGNAL_TIMEOUT on purpose -- the car goes
# neutral quickly on a WiFi blip, but the blip must not cost the driver the
# wheel. Closing the web page gives it up at once.
SEAT_HOLD_SECONDS = 5.0

# How often to check whether this PC's address has changed.
NETWORK_CHECK_INTERVAL = 5.0
# At most one malformed-packet message per this many seconds. A broken or
# hostile sender at 100Hz would otherwise fill the log.
BAD_PACKET_LOG_INTERVAL = 5.0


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


def is_stale(seq: int, last_seq) -> bool:
    """True if a packet numbered `seq` arrived after one numbered `last_seq`
    and should be dropped: it is a duplicate or was overtaken on the way.
    A jump backwards of SEQ_RESET_GAP or more is a restarted client, not a
    reordering, and is accepted."""
    if last_seq is None:
        return False
    return seq <= last_seq and last_seq - seq < SEQ_RESET_GAP


def format_buttons(mask: int) -> str:
    """'3,5' for a mask with bits 0 and 2 set; '--' for none."""
    names = [str(EXTRA_BUTTON_FIRST + i)
             for i in range(EXTRA_BUTTON_COUNT) if mask >> i & 1]
    return ",".join(names) if names else "--"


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
        # Extra buttons: which ones the device actually has, and which are
        # currently down (so only changes are written).
        self._extra_mask = 0
        self._extra_down = 0
        # Last axes written, and the failsafe ramp in progress, if any.
        self._last_axes = (0.0, 0.0, 0.0)
        self._ramp_from = None
        self._ramp_start = 0.0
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
            # Only the extra buttons the device is configured with. A device
            # set up with just the two paddle buttons must not turn every
            # packet with a handbrake press into a "lost device" error.
            extra_mask = self._probe_extra_buttons()
            for i in range(EXTRA_BUTTON_COUNT):
                if not (extra_mask >> i & 1):
                    continue
                try:
                    device.set_button(EXTRA_BUTTON_FIRST + i, 0)
                except Exception:
                    # The count said it exists but the driver disagrees.
                    # Believe the driver; the paddles still matter more.
                    extra_mask &= ~(1 << i)
        except Exception as exc:
            self._fail(str(exc) or exc.__class__.__name__)
            return
        self.device = device
        self.error = None
        self._extra_mask = extra_mask
        self._extra_down = 0
        self._ramp_from = None

    def _probe_extra_buttons(self) -> int:
        """Bit mask of the extra buttons Device 1 actually has.

        pyvjoy does not wrap GetVJDButtonNumber; it is reached through the
        raw DLL handle the wrapper keeps as _sdk._vj.

        If the count cannot be read, assume NO extra buttons rather than all
        six. Writing to a button the device does not have raises
        vJoyButtonException, which is indistinguishable from losing the
        device -- so an optimistic guess on a 2-button configuration would
        turn every handbrake press into a disconnect-and-retry cycle
        mid-race. Guessing low only costs the extra buttons, and
        _forget_missing_button() promotes the mask back down if a write ever
        does fail."""
        sdk = pyvjoy._sdk
        count = None
        for owner in (sdk, getattr(sdk, "_vj", None)):
            fn = getattr(owner, "GetVJDButtonNumber", None)
            if fn is None:
                continue
            try:
                count = int(fn(self.device_id))
                break
            except Exception:
                continue
        if count is None:
            return 0
        available = max(0, min(EXTRA_BUTTON_COUNT, count - (EXTRA_BUTTON_FIRST - 1)))
        return (1 << available) - 1

    def _forget_missing_button(self, index: int) -> None:
        """A write to extra button `index` failed. Assume the device simply
        does not have it and stop addressing it, instead of treating a
        missing button as a lost device."""
        bit = 1 << index
        self._extra_mask &= ~bit
        self._extra_down &= ~bit
        message = ("!! vJoy device {} rejected button {}; disabling it for "
                   "this session (check the button count in vJoyConf)").format(
                       self.device_id, EXTRA_BUTTON_FIRST + index)
        if self.on_error:
            self.on_error(message)
        else:
            print("\n" + message)

    def _fail(self, reason: str) -> None:
        self.device = None
        self.error = reason

    def _write_axes(self, steering: float, accel: float, brake: float) -> None:
        """Raw axis write. Raises on a lost device; callers decide."""
        self.device.set_axis(pyvjoy.HID_USAGE_X, steering_to_axis(steering))
        self.device.set_axis(pyvjoy.HID_USAGE_Y, pedal_to_axis(accel))
        self.device.set_axis(pyvjoy.HID_USAGE_Z, pedal_to_axis(brake))
        self._last_axes = (steering, accel, brake)

    def update(self, steering: float, accel: float, brake: float,
               gear_up: bool = False, gear_down: bool = False,
               extra: int = 0) -> None:
        # A fresh packet supersedes any failsafe ramp in progress.
        self._ramp_from = None
        if not self.active:
            self._last_axes = (steering, accel, brake)
            return
        try:
            self._write_axes(steering, accel, brake)

            # Press edge only. Holding the button sends `true` at 100Hz, but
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

            # Extra buttons are held, so they mirror the mask directly. Only
            # the bits that changed are written -- at 100Hz the driver call is
            # the expensive part, not the arithmetic.
            wanted = int(extra) & self._extra_mask
            changed = wanted ^ self._extra_down
            for i in range(EXTRA_BUTTON_COUNT):
                if not (changed >> i & 1):
                    continue
                try:
                    self.device.set_button(EXTRA_BUTTON_FIRST + i, (wanted >> i) & 1)
                except Exception:
                    # The axes above wrote fine, so the device is alive and
                    # this is a button it does not have. Drop it and carry on
                    # rather than reporting a lost device.
                    self._forget_missing_button(i)
                    continue
                self._extra_down ^= 1 << i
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

    def _release_buttons(self) -> None:
        """Every button up, right now, whatever state the pulses were in."""
        self._pulse_until = {"up": 0.0, "down": 0.0}
        self._gear_held = {"up": False, "down": False}
        if not self.active:
            self._extra_down = 0
            return
        buttons = [BUTTON_GEAR_UP, BUTTON_GEAR_DOWN] + [
            EXTRA_BUTTON_FIRST + i
            for i in range(EXTRA_BUTTON_COUNT) if self._extra_down >> i & 1
        ]
        self._extra_down = 0
        for button in buttons:
            try:
                self.device.set_button(button, 0)
            except Exception:
                pass

    def fade_to_neutral(self) -> None:
        """Signal lost. Buttons come up immediately -- a stuck handbrake or a
        phantom shift is never acceptable -- but the axes ease to neutral over
        FAILSAFE_RAMP_SECONDS, driven by tick(). A packet arriving mid-ramp
        cancels it and takes over from wherever the ramp had got to."""
        self._release_buttons()
        start = self._last_axes
        self._last_axes = (0.0, 0.0, 0.0)
        if not self.active or start == (0.0, 0.0, 0.0):
            self._ramp_from = None
            return
        self._ramp_from = start
        self._ramp_start = time.monotonic()

    @property
    def ramping(self) -> bool:
        return self._ramp_from is not None

    def _service_ramp(self) -> None:
        if self._ramp_from is None:
            return
        if not self.active:
            self._ramp_from = None
            return
        t = (time.monotonic() - self._ramp_start) / FAILSAFE_RAMP_SECONDS
        if t >= 1.0:
            t = 1.0
        s0, a0, b0 = self._ramp_from
        k = 1.0 - t
        try:
            self._write_axes(s0 * k, a0 * k, b0 * k)
        except Exception as exc:
            self._ramp_from = None
            self._lose(str(exc) or exc.__class__.__name__)
            return
        if t >= 1.0:
            self._ramp_from = None

    def tick(self) -> None:
        """Called every pass of the receive loop. Cheap when there is nothing
        to do; retries the device when one is due."""
        if self.active:
            self.service_pulses()
            self._service_ramp()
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
        no shift in flight, every extra button up. Instant -- the ramped
        version is fade_to_neutral()."""
        self._ramp_from = None
        self._release_buttons()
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
            extras = bin(self._extra_mask).count("1")
            if extras:
                extra_text = "buttons {}-{} = extra (held)".format(
                    EXTRA_BUTTON_FIRST, EXTRA_BUTTON_FIRST + extras - 1)
            else:
                extra_text = "no extra buttons (device has fewer than {})".format(
                    EXTRA_BUTTON_FIRST)
            return ("vJoy device {}: X axis = steering, Y axis = accel, "
                    "Z axis = brake, buttons {}/{} = gear up/down, {}").format(
                        self.device_id, BUTTON_GEAR_UP, BUTTON_GEAR_DOWN, extra_text)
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

    def on_web(self, url, message):
        print(f"\n{message}")

    def on_players(self, players):
        """The football players whose phone is connected, by number."""

    def on_phone(self, stage, phone):
        """A phone opening the web app got this far: see connect_page.Progress."""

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

    def on_network(self, message):
        print(f"\n{message}")

    def on_peer(self, addr):
        print(f"\n-- phone connected from {addr[0]}:{addr[1]} --")

    def on_bad_packet(self, message):
        print(f"\n{message}")

    def on_signal_lost(self):
        print("\n-- signal lost, easing to neutral --")

    def on_signal_back(self):
        print("\n-- signal back --")

    def on_sample(self, steering, accel, brake, axes, hz, packets, gear="--",
                  buttons=0, stale=0):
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
            f"| gear: {gear} | btn: {format_buttons(buttons):<11} "
            f"| {hz:4.0f} Hz | {packets} pkts | {stale} stale "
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


class Seat:
    """Who has the wheel. One phone at a time, first come, first served.

    Shared by the receive loop and the web app's threads. A phone is known by
    its IP address, or for the web app, whose packets all arrive from this PC,
    by the id its page sent (see `aliases`).
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._holder = None
        self._last = 0.0
        self.aliases = {}               # (ip, port) of a web socket -> its key

    def key_for(self, addr):
        return self.aliases.get(addr, addr[0])

    def _free_for(self, key):
        return (self._holder in (None, key)
                or time.monotonic() - self._last > SEAT_HOLD_SECONDS)

    def free_for(self, key) -> bool:
        with self._lock:
            return self._free_for(key)

    def claim(self, key) -> bool:
        """Take or keep the wheel. False if someone else has it."""
        with self._lock:
            if not self._free_for(key):
                return False
            self._holder, self._last = key, time.monotonic()
            return True

    def release(self, key) -> None:
        with self._lock:
            if self._holder == key:
                self._holder = None


def start_web_bridge(ip, pc_name, observer, seat):
    """Serve the iPhone web app. Optional: without it, or without the
    packages it needs, the UDP receiver carries on exactly as before."""
    try:
        import web_bridge
        bridge = web_bridge.WebBridge(ip, pc_name, UDP_PORT, observer.on_web, seat,
                                      log=observer.on_network,
                                      progress=observer.on_phone,
                                      on_players=observer.on_players)
        bridge.start()
        return bridge
    except Exception as exc:
        observer.on_web(None, f"iPhone web app unavailable: {exc!r}")
        return None


class Presence:
    """Everything tied to this PC's address: the Bonjour record and the web
    app. Watches the address and moves both when it changes.

    The receiver starts at login, often before WiFi is up, and laptops change
    networks. Publishing the address once meant advertising 127.0.0.1, or a
    dead address, until the next restart. Runs on its own thread because
    registering with Bonjour takes long enough to be felt while driving.
    """

    def __init__(self, zc, info, ip, pc_name, observer, seat):
        self.zc, self.info, self.ip = zc, info, ip
        self.pc_name = pc_name
        self.observer = observer
        self.seat = seat
        self._retry_at, self._retry_wait = 0.0, NETWORK_CHECK_INTERVAL
        self.bridge = start_web_bridge(ip, pc_name, observer, seat)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self._thread.start()

    def _watch(self):
        while not self._stop.wait(NETWORK_CHECK_INTERVAL):
            try:
                self._check()
            except Exception as exc:
                # This thread is what follows the PC to a new network, so it
                # has to outlive any single failure.
                self.observer.on_network(f"network check failed: {exc!r}")

    def _check(self):
        ip = local_ip()
        if ip == self.ip or ip == "127.0.0.1":
            self._revive_bridge()
            return
        self._withdraw()
        try:
            self.zc = Zeroconf()
            self.info = advertise(self.zc, ip, self.pc_name)
        except Exception as exc:
            self.ip = None              # not published: try again shortly
            self.observer.on_network(f"could not advertise on {ip}: {exc!r}")
            return
        self.ip = ip
        self.observer.on_network(f"network changed, now reachable at {ip}")
        self.bridge = start_web_bridge(ip, self.pc_name, self.observer, self.seat)

    def _revive_bridge(self):
        """Try again if the web app could not start, less often each time:
        its port may only have been busy for a moment."""
        if self.bridge is None or not self.bridge.failed:
            return
        now = time.monotonic()
        if now < self._retry_at:
            return
        self._retry_wait = min(self._retry_wait * 2, 600.0)
        self._retry_at = now + self._retry_wait
        self.bridge.stop()
        self.bridge = start_web_bridge(self.ip, self.pc_name, self.observer, self.seat)

    def _withdraw(self):
        bridge, self.bridge = self.bridge, None
        if bridge is not None:
            bridge.stop()
        zc, info, self.zc, self.info = self.zc, self.info, None, None
        _close_quietly(zc=zc, info=info)

    def close(self):
        self._stop.set()
        self._thread.join(timeout=10)
        self._withdraw()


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
    keys = game_keys.GameKeys()
    seat = Seat()
    presence = Presence(zc, info, ip, pc_name, observer, seat)

    peer = None
    ignored = None
    last_bad_log = None
    packets = 0
    stale = 0
    last_seq = None
    window_start = time.monotonic()
    window_count = 0
    hz = 0.0
    last_packet = None
    signal_lost = False

    def bad_packet(message):
        nonlocal last_bad_log
        now = time.monotonic()
        if last_bad_log is None or now - last_bad_log >= BAD_PACKET_LOG_INTERVAL:
            last_bad_log = now
            observer.on_bad_packet(message)

    try:
        while stop_event is None or not stop_event.is_set():
            # Retries a lost vJoy device when one is due, finishes shifter
            # pulses, and drives the failsafe ramp. Runs on every pass,
            # including the idle ones, so none of that waits for a packet.
            feed.tick()
            keys.tick()

            # If the driver has gone quiet for longer than the failsafe window,
            # ease the output back to neutral. Checked on every pass, not only
            # when nothing arrives: packets that get dropped below (malformed,
            # stale, from another phone) must not hold the failsafe off.
            if (
                last_packet is not None
                and not signal_lost
                and time.monotonic() - last_packet > SIGNAL_TIMEOUT
            ):
                feed.fade_to_neutral()
                keys.release()
                signal_lost = True
                hz = 0.0
                # The phone may come back with a fresh counter (app restarted);
                # do not hold it to the old one.
                last_seq = None
                observer.on_signal_lost()

            try:
                sock.settimeout(RAMP_TICK if feed.ramping else RECV_TIMEOUT)
                data, addr = sock.recvfrom(MAX_DATAGRAM)
            except socket.timeout:
                continue
            except OSError as exc:
                # Windows reports network trouble here (sleep, WiFi going
                # away). Dying would take the wheel away until a restart.
                bad_packet(f"[network error, carrying on: {exc!r}]")
                time.sleep(0.05)
                continue

            # One driver at a time. Obeying whichever packet came last makes
            # the car flick between two phones a hundred times a second.
            driver = seat.key_for(addr)
            if not seat.free_for(driver):
                if ignored != driver:
                    ignored = driver
                    observer.on_network(
                        f"ignoring a second phone ({driver}): "
                        "another one is driving")
                continue

            try:
                msg = json.loads(data.decode("utf-8"))
                if not isinstance(msg, dict):
                    raise ValueError("not a JSON object")
            except (ValueError, RecursionError):
                # ValueError covers bad UTF-8 and bad JSON; RecursionError is
                # absurdly nested JSON. Anything on the network can send to
                # this port, so no packet may be able to end the loop.
                bad_packet(f"[skipped unparseable packet: {data[:60]!r}]")
                continue

            if peer != addr:
                peer = addr
                ignored = None
                last_seq = None
                observer.on_peer(addr)

            # Late or reordered packet? A stale steering sample applied after
            # a fresh one is a visible twitch, so it is dropped rather than
            # played. Clients that predate "seq" simply skip this check.
            seq = msg.get("seq")
            if seq is not None:
                try:
                    seq = int(seq)
                except (TypeError, ValueError, OverflowError):
                    seq = None
            if seq is not None:
                if is_stale(seq, last_seq):
                    stale += 1
                    continue
                last_seq = seq

            try:
                values = [float(msg.get(k, 0.0)) for k in ("steering", "accel", "brake")]
                # json accepts NaN, and clamping turns it into 1.0: full brake.
                if not all(math.isfinite(v) for v in values):
                    raise ValueError("not a finite number")
                steering = max(-1.0, min(1.0, values[0]))
                # Pedals are 0.0..1.0 floats now. float() also accepts the old
                # booleans, so a client still sending true/false keeps working.
                accel = max(0.0, min(1.0, values[1]))
                brake = max(0.0, min(1.0, values[2]))
                buttons = int(msg.get("buttons", 0)) & EXTRA_BUTTON_MASK
                switches = int(msg.get("keys", 0))
            except (TypeError, ValueError, OverflowError):
                # OverflowError: json accepts Infinity, int() does not.
                bad_packet(
                    "[skipped packet with bad control value: steering={!r} "
                    "accel={!r} brake={!r} buttons={!r}]".format(
                        msg.get("steering"), msg.get("accel"), msg.get("brake"),
                        msg.get("buttons")))
                continue
            # Only a real control packet takes or keeps the wheel.
            if not seat.claim(driver):
                continue
            gear_up = bool(msg.get("gear_up", False))
            gear_down = bool(msg.get("gear_down", False))

            if signal_lost:
                observer.on_signal_back()
                signal_lost = False
            last_packet = time.monotonic()

            feed.update(steering, accel, brake, gear_up, gear_down, buttons)
            keys.update(switches)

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
            observer.on_sample(steering, accel, brake, axes, hz, packets, gear,
                               buttons=buttons, stale=stale)
    except KeyboardInterrupt:
        observer.on_stop()
    finally:
        keys.release()
        feed.close()
        presence.close()
        sock.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
