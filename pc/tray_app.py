"""
WheelBridge tray app -- runs receiver.py with no console window.

The receive loop, Bonjour advertising, vJoy feed and failsafe are all
receiver.py's, unchanged. This only swaps the console for a tray icon, a
balloon notification for errors, and a log file.

    python tray_app.py           (for testing, still no console output)
    WheelBridge.exe              (what build_exe.py produces)
"""

import os
import sys
import threading
import time
import traceback
from datetime import datetime

APP_NAME = "WheelBridge"
LOG_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "VR-Steer")
LOG_PATH = os.path.join(LOG_DIR, "wheelbridge.log")
MAX_LOG_BYTES = 1_000_000


def _raw_log(message):
    """Append to the log using nothing but the standard library.

    This exists because the app is built with --windowed: there is no console
    and no stderr, so anything that fails before the real Logger is constructed
    leaves no trace at all. That is exactly what happened when the app silently
    failed to start at login -- an import blowing up produced an empty log and
    nothing to debug. Keep this function dependency-free.
    """
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(LOG_PATH, "a", encoding="utf-8") as fh:
            for line in str(message).splitlines() or [""]:
                fh.write(f"{stamp}  {line}\n")
    except Exception:
        pass


# First thing that happens, before any import that could fail. If the log shows
# this line and nothing after it, the process started and died during imports.
_raw_log(f"--- {APP_NAME} process starting (pid {os.getpid()}) ---")


def _log_unhandled(exc_type, exc, tb):
    _raw_log("FATAL: unhandled exception, the app is about to die")
    _raw_log("".join(traceback.format_exception(exc_type, exc, tb)))


sys.excepthook = _log_unhandled

if hasattr(threading, "excepthook"):
    def _log_thread_exc(args):
        _raw_log(f"FATAL: unhandled exception in thread {args.thread!r}")
        _raw_log("".join(traceback.format_exception(
            args.exc_type, args.exc_value, args.exc_traceback)))

    threading.excepthook = _log_thread_exc


# Third-party imports are the risky part at login: pystray needs a usable
# window station, and pyvjoy calls sys.exit() at import time if its DLL will
# not load. Catch BaseException so a SystemExit is recorded too.
try:
    import pystray
    from PIL import Image, ImageDraw

    import connect_page
    import receiver
except BaseException as exc:                       # noqa: BLE001 - deliberate
    _raw_log(f"FATAL: could not import dependencies: {exc!r}")
    _raw_log(traceback.format_exc())
    raise SystemExit(1)

# How often to write a "still alive" line while traffic is flowing. Logging
# every packet would be 60 lines a second.
HEARTBEAT_SECONDS = 60

TONE_COLORS = {
    "idle": (120, 120, 120),
    "waiting": (234, 179, 8),
    "live": (34, 197, 94),
    "error": (239, 68, 68),
}


# ------------------------------------------------------- single instance --

# Named after the app, in the Local namespace so it is per-session -- two
# different logged-in users each get their own receiver, which is correct,
# because the Startup shortcut and vJoy feed are both per-session.
MUTEX_NAME = "Local\\VRSteer.WheelBridge.SingleInstance"
PID_FILE = os.path.join(LOG_DIR, "wheelbridge.pid")

ERROR_ALREADY_EXISTS = 183


class SingleInstance:
    """Lets exactly one WheelBridge run at a time.

    This sits in front of the readiness retry loop rather than replacing it.
    A bind failure alone cannot tell "the network stack is not up yet" from
    "another copy already owns the port" -- the first should be retried, the
    second should exit. The mutex answers that question directly.

    Windows drops a mutex when its owning process dies, however it dies, so
    there is no such thing as a stale lock here: a Task Manager kill releases
    it just as cleanly as a tray Quit. The PID file alongside is advisory only,
    used to name the offending process in the log; it is never what decides.
    """

    def __init__(self):
        self.handle = None
        self.acquired = False

    def acquire(self) -> bool:
        try:
            import ctypes
            from ctypes import wintypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CreateMutexW.argtypes = [wintypes.LPCVOID, wintypes.BOOL,
                                              wintypes.LPCWSTR]
            kernel32.CreateMutexW.restype = wintypes.HANDLE

            handle = kernel32.CreateMutexW(None, True, MUTEX_NAME)
            last_error = ctypes.get_last_error()

            if not handle:
                # Could not even create it. Rather than refuse to start over a
                # lock problem, carry on -- worst case is the old behaviour.
                _raw_log(f"could not create the single-instance mutex "
                         f"(error {last_error}); continuing anyway")
                self.acquired = True
                return True

            if last_error == ERROR_ALREADY_EXISTS:
                kernel32.CloseHandle(handle)
                return False

            self.handle = handle
            self.acquired = True
            self._write_pid()
            return True
        except Exception as exc:
            _raw_log(f"single-instance check failed ({exc!r}); continuing anyway")
            self.acquired = True
            return True

    def _write_pid(self):
        try:
            with open(PID_FILE, "w", encoding="utf-8") as fh:
                fh.write(str(os.getpid()))
        except OSError:
            pass

    def holder_pid(self):
        """Best-effort: who is holding it? Advisory, may be missing or stale."""
        try:
            with open(PID_FILE, encoding="utf-8") as fh:
                return int(fh.read().strip())
        except (OSError, ValueError):
            return None

    def release(self):
        if not self.acquired:
            return
        if self.handle:
            try:
                import ctypes
                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel32.ReleaseMutex(self.handle)
                kernel32.CloseHandle(self.handle)
            except Exception:
                pass
            self.handle = None
        try:
            if os.path.exists(PID_FILE) and self.holder_pid() == os.getpid():
                os.remove(PID_FILE)
        except OSError:
            pass
        self.acquired = False


# ------------------------------------------------------------------- log --

class Logger:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self._rotate_if_large()
        self.write(f"--- {APP_NAME} started ---")

    def _rotate_if_large(self):
        try:
            if os.path.exists(self.path) and os.path.getsize(self.path) > MAX_LOG_BYTES:
                backup = self.path + ".1"
                if os.path.exists(backup):
                    os.remove(backup)
                os.rename(self.path, backup)
        except OSError:
            pass

    def write(self, message):
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.lock:
            try:
                with open(self.path, "a", encoding="utf-8") as fh:
                    for line in str(message).splitlines() or [""]:
                        fh.write(f"{stamp}  {line}\n")
            except OSError:
                pass


# ----------------------------------------------------------------- state --

class State:
    """Whatever the menu and tooltip need to show."""

    def __init__(self):
        self.lock = threading.Lock()
        self.tone = "idle"
        self.connection = "starting up"
        self.listening = ""
        self.vjoy = "not checked yet"
        self.steering = 0.0
        self.accel = 0.0
        self.brake = 0.0
        self.hz = 0.0
        self.packets = 0
        self.last_error = None

    def set(self, **kwargs):
        with self.lock:
            for key, value in kwargs.items():
                setattr(self, key, value)

    def snapshot(self):
        with self.lock:
            return dict(self.__dict__)

    def status_line(self):
        s = self.snapshot()
        return f"Status: {s['connection']}"

    def activity_line(self):
        s = self.snapshot()
        if s["packets"] == 0:
            return "No packets received yet"
        return (f"steering {s['steering']:+.2f}  "
                f"accel {s['accel']:.2f}  "
                f"brake {s['brake']:.2f}  "
                f"({s['hz']:.0f} Hz, {s['packets']} pkts)")

    def vjoy_line(self):
        return f"vJoy: {self.snapshot()['vjoy']}"

    def summary(self):
        s = self.snapshot()
        parts = [self.status_line(), self.activity_line(), self.vjoy_line()]
        if s["listening"]:
            parts.insert(1, f"Listening on {s['listening']}")
        if s["last_error"]:
            parts.append(f"Last error: {s['last_error']}")
        return "\n".join(parts)


# -------------------------------------------------------------- observer --

class TrayObserver:
    """Same interface receiver.ConsoleObserver implements -- the loop can't
    tell the difference."""

    def __init__(self, state, log, notifier, page):
        self.state = state
        self.page = page
        self.log = log
        self.notifier = notifier
        self._last_heartbeat = 0.0
        self._slow_notified = False

    def on_start(self, pc_name, ip, port, feed):
        self.state.set(
            listening=f"{ip}:{port}",
            vjoy=feed.describe(),
            connection="waiting for the phone",
            tone="waiting" if feed.active else "error",
        )
        self.log.write(f"advertising {pc_name}.{receiver.SERVICE_TYPE}")
        self.log.write(f"listening on {ip}:{port} (UDP)")
        self.log.write(f"output: {feed.describe()}")
        if not feed.active:
            message = (
                "vJoy device is not available, so nothing will reach the game. "
                "Open vJoyConf and check Device 1 has X, Y and Z axes, "
                "and that nothing else owns it."
            )
            self.state.set(last_error="vJoy unavailable")
            self.log.write("!! " + message)
            self.notifier(message, "vJoy unavailable")

    def on_web(self, url, message):
        previous = self.page.phone_url
        self.page.set_phone_url(url)
        self.log.write(message)
        # Phones cannot follow the PC to another network by themselves.
        if url and previous and url != previous and "//127." not in previous:
            self.notifier("Phones need the new code. Click the steering wheel "
                          "icon to show it.", "This PC changed networks")

    def on_phone(self, stage, phone):
        self.page.progress.update(stage, phone)

    def on_players(self, players):
        self.page.players = players

    def on_error(self, message):
        self.log.write(message)
        first = str(message).splitlines()[0] if message else "unknown error"
        self.state.set(last_error=first, tone="error")
        self.notifier(str(message), f"{APP_NAME} error")

    def on_startup_wait(self, seconds):
        self.state.set(connection=f"starting in {seconds:.0f}s", tone="waiting")
        self.log.write(f"waiting {seconds:.0f}s for the system to settle "
                       f"(network and drivers may still be coming up)")

    def on_startup_failed(self, attempt, error, within_window):
        reason = str(error) or error.__class__.__name__
        self.log.write(f"startup attempt {attempt} failed: {reason}")
        self.state.set(
            connection=f"waiting for system (attempt {attempt})",
            tone="error",
            last_error=str(error),
        )
        # One balloon on the first stumble, and one more if it is still failing
        # when the fast retries run out. Not one every three seconds.
        if attempt == 1:
            self.notifier(
                f"Not ready yet: {error}\nRetrying for the next "
                f"{receiver.STARTUP_RETRY_WINDOW:.0f} seconds.",
                f"{APP_NAME} starting",
            )
        elif not within_window and not self._slow_notified:
            self._slow_notified = True
            self.notifier(
                f"Still cannot start: {error}\nWill keep retrying every "
                f"{receiver.SLOW_RETRY_INTERVAL:.0f} seconds.",
                f"{APP_NAME} still waiting",
            )

    def on_vjoy_retry(self, attempt, error, within_window):
        pace = "retrying" if within_window else "still retrying, slowly"
        self.log.write(f"vJoy reconnect attempt {attempt} failed: {error} ({pace})")
        self.state.set(vjoy=f"reconnecting (attempt {attempt})",
                       last_error=f"vJoy lost: {error}")

    def on_vjoy_recovered(self, attempt, description):
        message = f"vJoy reconnected after {attempt} attempt(s)"
        self.log.write(f"{message}: {description}")
        self.state.set(vjoy=description, last_error=None, tone="live")
        self.notifier(message, f"{APP_NAME} recovered")

    def on_network(self, message):
        self.log.write(message)

    def on_peer(self, addr):
        self.state.set(connection=f"phone connected ({addr[0]})", tone="live")
        self.log.write(f"phone connected from {addr[0]}:{addr[1]}")

    def on_bad_packet(self, message):
        # Logged but never a balloon: a burst of malformed packets would
        # otherwise bury the desktop in notifications.
        self.log.write(message)

    def on_signal_lost(self):
        self.state.set(connection="signal lost, easing to neutral", tone="waiting", hz=0.0)
        self.log.write("-- signal lost, easing to neutral --")

    def on_signal_back(self):
        self.state.set(connection="phone connected", tone="live")
        self.log.write("-- signal back --")

    def on_sample(self, steering, accel, brake, axes, hz, packets, gear="--",
                  buttons=0, stale=0):
        self.state.set(steering=steering, accel=accel, brake=brake,
                       hz=hz, packets=packets,
                       # Green has to mean the game is getting input. Packets
                       # arriving with no vJoy device is not that.
                       tone="live" if axes is not None else "error")
        now = time.monotonic()
        if now - self._last_heartbeat >= HEARTBEAT_SECONDS:
            self._last_heartbeat = now
            self.log.write(
                f"active: steering {steering:+.2f} accel {accel:.2f} "
                f"brake {brake:.2f} "
                f"axes {axes if axes is not None else '(vJoy inactive)'} "
                f"gear {gear} buttons {receiver.format_buttons(buttons)} "
                f"{hz:.0f}Hz {packets} pkts {stale} stale"
            )

    def on_stop(self):
        self.state.set(connection="stopped", tone="idle")
        self.log.write("shutting down")


# ------------------------------------------------------------------- ui --

def make_image(tone):
    """Steering-wheel glyph, tinted by state."""
    colour = TONE_COLORS.get(tone, TONE_COLORS["idle"])
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((4, 4, 60, 60), outline=colour, width=7)
    d.ellipse((26, 26, 38, 38), fill=colour)
    d.line((32, 6, 32, 26), fill=colour, width=6)
    d.line((11, 46, 27, 36), fill=colour, width=6)
    d.line((53, 46, 37, 36), fill=colour, width=6)
    return img


def main():
    # Before anything else, and before the readiness retry loop inside
    # receiver.main(): if another copy is already running, say so and go.
    instance = SingleInstance()
    if not instance.acquire():
        other = instance.holder_pid()
        who = f" (pid {other})" if other else ""
        _raw_log(f"another instance is already running{who} -- exiting")
        # Whoever opened WheelBridge again wanted something from it, and the
        # tray icon is easy to miss: show them how to connect.
        connect_page.open_running_page()
        return 0

    log = Logger(LOG_PATH)
    state = State()
    stop_event = threading.Event()

    icon_holder = {}

    def notify(message, title=APP_NAME):
        icon = icon_holder.get("icon")
        if icon is None:
            return
        try:
            icon.notify(str(message)[:250], title)
        except Exception:
            log.write(f"(could not show notification: {title})")

    page = connect_page.ConnectPage(receiver.local_ip)
    try:
        page.start()
    except Exception as exc:
        log.write(f"no connect page: {exc!r}")

    observer = TrayObserver(state, log, notify, page)

    def on_show_status(icon, _item):
        notify(state.summary(), f"{APP_NAME} status")

    def on_connect_phone(icon, _item):
        try:
            page.open()
        except Exception as exc:
            log.write(f"could not open the connect page: {exc!r}")
            notify("Could not open the connect page. See the log file.")

    def on_open_log(icon, _item):
        try:
            os.startfile(LOG_PATH)          # noqa: S606 - intentional, Windows only
        except Exception as exc:
            log.write(f"could not open log: {exc}")

    def on_quit(icon, _item):
        log.write("quit requested from tray menu")
        stop_event.set()
        icon.visible = False
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem(lambda _i: state.status_line(), None, enabled=False),
        pystray.MenuItem(lambda _i: state.activity_line(), None, enabled=False),
        pystray.MenuItem(lambda _i: state.vjoy_line(), None, enabled=False),
        pystray.Menu.SEPARATOR,
        # default: also what a plain click on the icon does.
        pystray.MenuItem("Connect a phone (QR code)", on_connect_phone, default=True),
        pystray.MenuItem("Show status notification", on_show_status),
        pystray.MenuItem("Open log file", on_open_log),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", on_quit),
    )

    icon = pystray.Icon(APP_NAME, make_image("idle"), APP_NAME, menu)
    icon_holder["icon"] = icon

    def run_receiver():
        while True:
            started = time.monotonic()
            try:
                code = receiver.main(observer=observer, stop_event=stop_event)
                break
            except Exception as exc:
                log.write("receiver crashed: " + traceback.format_exc())
                # Start over rather than leave the driver without a wheel,
                # unless it dies straight away every time.
                if stop_event.is_set() or time.monotonic() - started < 10:
                    notify(f"Receiver stopped unexpectedly: {exc}", f"{APP_NAME} crashed")
                    code = 1
                    break
                stop_event.wait(1)
        if code != 0 and not stop_event.is_set():
            # Startup failure (port busy, most likely). The balloon is already
            # up; give it a moment to be seen, then close the tray rather than
            # sit there pretending to work.
            state.set(tone="error", connection="failed to start")
            time.sleep(6)
            stop_event.set()
            try:
                icon.stop()
            except Exception:
                pass

    def refresh_ui():
        last_tone = last_menu = None
        while not stop_event.is_set():
            snap = state.snapshot()
            if snap["tone"] != last_tone:
                last_tone = snap["tone"]
                try:
                    icon.icon = make_image(last_tone)
                except Exception:
                    pass
            # Windows shows the menu as it was last built, so without this its
            # status lines stay as they were at startup. Only on a change,
            # because rebuilding closes a menu that is open.
            menu_state = (snap["connection"], snap["vjoy"])
            if menu_state != last_menu:
                last_menu = menu_state
                try:
                    icon.update_menu()
                except Exception:
                    pass
            try:
                icon.title = f"{APP_NAME} - {snap['connection']}"
            except Exception:
                pass
            time.sleep(1.0)

    receiver_thread = threading.Thread(target=run_receiver, daemon=True)

    def setup(icon):
        icon.visible = True
        receiver_thread.start()
        threading.Thread(target=refresh_ui, daemon=True).start()

    try:
        icon.run(setup=setup)
    finally:
        stop_event.set()
        # Let the receiver centre the axes and release the buttons. As a daemon
        # thread it would otherwise be killed with the last input still held.
        if receiver_thread.is_alive():
            receiver_thread.join(timeout=8)
        instance.release()
        log.write(f"--- {APP_NAME} exited ---")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
