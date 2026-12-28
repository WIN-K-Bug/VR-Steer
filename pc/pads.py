"""An Xbox 360 controller for each phone, for the web app's football layout.

vJoy gives this PC one wheel, which one phone drives at a time. Friends playing
a football game together each need a controller of their own, and the games
expect Xbox ones. The ViGEmBus driver provides those. It is talked to directly:
there are only a handful of calls, listed in the driver's BusShared.h.

Closing a controller's handle unplugs it, so none can outlive this program.
"""

import ctypes
import struct
import sys
import threading
import time
import uuid

MAX_PLAYERS = 4             # as many as Windows' XInput has
# A phone sends every 25 ms or so. Longer than this and the player would run on
# by himself.
SILENCE = 0.35
# Unplugging a controller pauses the game, so it stays through a locked phone or
# a page reload. Within that time its place is given away only if needed.
KEEP_SILENT, KEEP_LEFT, SPARE_AFTER = 120.0, 20.0, 10.0

BUTTONS = 0xF3FF            # every XInput button except Guide
NEUTRAL = (0, 0, 0, 0, 0, 0, 0)


class NoDriver(Exception):
    """ViGEmBus is not installed, or would not give us a controller."""


class Full(Exception):
    """Every place is taken."""


# --------------------------------------------------------------- driver --

_BUS = uuid.UUID("96E42B22-F5E9-42F8-B043-ED0F932F014F").bytes_le


def _code(index, access):   # CTL_CODE(FILE_DEVICE_BUS_EXTENDER, ...)
    return 0x2A << 16 | access << 14 | (0x801 + index) << 2


_PLUG, _UNPLUG, _VERSION, _READY = (_code(i, 2) for i in range(4))
_REPORT = _code(0x201, 2)
_INVALID = ctypes.c_void_p(-1).value

if sys.platform == "win32":
    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel.CreateFileW.restype = ctypes.c_void_p
    _kernel.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32,
                                    ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
                                    ctypes.c_void_p]
    _kernel.DeviceIoControl.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p,
                                        ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                                        ctypes.c_void_p, ctypes.c_void_p]
    _kernel.CloseHandle.argtypes = [ctypes.c_void_p]


def _bus_paths():
    config = ctypes.WinDLL("cfgmgr32")
    size = ctypes.c_uint32()
    if config.CM_Get_Device_Interface_List_SizeW(ctypes.byref(size), _BUS, None, 0):
        return []
    text = ctypes.create_unicode_buffer(size.value)
    if config.CM_Get_Device_Interface_ListW(_BUS, None, text, size, 0):
        return []
    return [path for path in text[:].split("\0") if path]


class XboxPad:
    """One controller. Each has its own handle, so that plugging one in, which
    takes a moment, cannot hold up the others."""

    def __init__(self):
        if sys.platform != "win32":
            raise NoDriver("needs Windows")
        self._handle = None
        for path in _bus_paths():
            handle = _kernel.CreateFileW(path, 0xC0000000, 3, None, 3, 0x80, None)
            if handle in (None, _INVALID):
                continue
            self._handle = handle
            if self._call(_VERSION, struct.pack("<II", 8, 1)) and self._plug():
                return
            self.close()
        raise NoDriver("the ViGEmBus driver is not installed or not responding")

    def _plug(self):
        for self._serial in range(1, 17):       # skips those of other programs
            if self._call(_PLUG, struct.pack("<IIIHH", 16, self._serial, 0, 0x045E, 0x028E)):
                # Drivers before 1.17 cannot say when it is ready.
                if not self._call(_READY, struct.pack("<II", 8, self._serial)):
                    time.sleep(0.5)
                return True
        return False

    def _call(self, code, data):
        done = ctypes.c_uint32()
        return bool(_kernel.DeviceIoControl(self._handle, code, data, len(data), None, 0,
                                            ctypes.byref(done), None))

    def send(self, state):
        """state: buttons, left trigger, right trigger, lx, ly, rx, ry."""
        return self._call(_REPORT, struct.pack("<IIHBBhhhh", 20, self._serial, *state))

    def close(self):
        handle, self._handle = self._handle, None
        if handle is not None:
            if hasattr(self, "_serial"):
                self._handle = handle
                self._call(_UNPLUG, struct.pack("<II", 8, self._serial))
                self._handle = None
            _kernel.CloseHandle(handle)


# -------------------------------------------------------------- players --

def parse(message: str):
    """"x<seq>,<buttons>,<lt>,<rt>,<lx>,<ly>,<rx>,<ry>" -> (seq, state)"""
    seq, buttons, *rest = (int(part) for part in message[1:].split(","))
    if len(rest) != 6:
        raise ValueError("bad pad message")
    triggers = [min(255, max(0, v)) for v in rest[:2]]
    sticks = [min(32767, max(-32768, v)) for v in rest[2:]]
    return seq, (buttons & BUTTONS, *triggers, *sticks)


class _Player:
    def __init__(self, key, pad):
        self.key, self.pad = key, pad
        self.last = time.monotonic()
        self.left = False
        self.neutral = True
        self.visit = 0          # which of the phone's connections is current


class Players:
    """Who has which controller. A phone is known by the id its page sent."""

    def __init__(self, on_change=None, log=None):
        self._lock = threading.RLock()
        self._joining = threading.Lock()
        self._slots = [None] * MAX_PLAYERS
        self._on_change = on_change         # on_change([player number or 0, ...])
        self._log = log or (lambda message: None)
        self._shown = None
        self._no_driver = False
        self._closed = threading.Event()
        self._thread = None

    def _find(self, key):
        return next((i for i, p in enumerate(self._slots) if p and p.key == key), None)

    def _place(self, key):
        """The slot this phone would get, or None."""
        mine = self._find(key)
        if mine is not None:
            return mine
        if None in self._slots:
            return self._slots.index(None)
        now = time.monotonic()
        spare = [i for i, p in enumerate(self._slots)
                 if p.left or now - p.last > SPARE_AFTER]
        return spare[0] if spare else None

    def why_not(self, key):
        """None if this phone could join now, else "driver" or "full"."""
        if self._no_driver:
            try:                            # installed in the meantime?
                XboxPad().close()
                self._no_driver = False
            except NoDriver:
                return "driver"
        with self._lock:
            return "full" if self._place(key) is None else None

    def join(self, key):
        """(player number, visit). May block while Windows adds a controller."""
        with self._joining:
            with self._lock:
                at = self._place(key)
                if at is None:
                    raise Full
                player = self._slots[at]
            if player is None:
                try:
                    player = _Player(key, XboxPad())
                except NoDriver:
                    self._no_driver = True
                    raise
                self._no_driver = False
                self._log(f"controller {at + 1} plugged in")
            with self._lock:
                if self._closed.is_set():
                    player.pad.close()
                    raise Full
                self._neutral(player)
                self._slots[at] = player
                player.key, player.left = key, False
                player.last = time.monotonic()
                player.visit += 1
                visit = player.visit
                if self._thread is None:
                    self._thread = threading.Thread(target=self._watch, daemon=True)
                    self._thread.start()
        self._changed()
        return at + 1, visit

    def feed(self, key, visit, state):
        """False if this connection no longer has the controller."""
        with self._lock:
            at = self._find(key)
            player = self._slots[at] if at is not None else None
            if player is None or player.visit != visit or player.left:
                return False
            player.last = time.monotonic()
            player.neutral = state == NEUTRAL
            player.pad.send(state)
            return True

    def has(self, key, visit):
        """Whether this connection still has its controller."""
        with self._lock:
            at = self._find(key)
            return (at is not None and self._slots[at].visit == visit
                    and not self._slots[at].left)

    def leave(self, key, visit=None):
        with self._lock:
            at = self._find(key)
            if at is None or visit not in (None, self._slots[at].visit):
                return
            player = self._slots[at]
            player.left, player.last = True, time.monotonic()
            self._neutral(player)
        self._changed()

    def _neutral(self, player):
        player.neutral = True
        player.pad.send(NEUTRAL)

    def playing(self):
        """The numbers of the players whose phone is here now."""
        now = time.monotonic()
        with self._lock:
            return [i + 1 for i, p in enumerate(self._slots)
                    if p and not p.left and now - p.last < 3]

    def _changed(self):
        playing = self.playing()
        if playing != self._shown:
            self._shown = playing
            self._log("players: " + (", ".join(map(str, playing)) or "none"))
            if self._on_change:
                self._on_change(playing)

    def _watch(self):
        while not self._closed.wait(0.1):
            now, unplugged = time.monotonic(), []
            with self._lock:
                for i, p in enumerate(self._slots):
                    if p is None:
                        continue
                    quiet = now - p.last
                    if quiet > SILENCE and not p.neutral:
                        self._neutral(p)
                    if quiet > (KEEP_LEFT if p.left else KEEP_SILENT):
                        self._slots[i] = None
                        unplugged.append((i + 1, p.pad))
            for number, pad in unplugged:
                pad.close()
                self._log(f"controller {number} unplugged")
            self._changed()

    def close(self):
        with self._lock:
            self._closed.set()
            gone, self._slots = [p for p in self._slots if p], [None] * MAX_PLAYERS
        for player in gone:
            player.pad.close()
        self._changed()
