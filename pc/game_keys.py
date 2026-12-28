"""Presses a truck game's own keyboard keys for the web app's truck layout.

A truck has far more switches than the 8 buttons a vJoy device usually has,
and binding them all by hand is a chore. Euro Truck Simulator 2 and American
Truck Simulator already have a key for each, so the phone's switches press
those and work without any setup.

Two rules keep this safe. The phone can only name a switch from KEYS, never a
key of its choosing. And nothing is pressed unless one of GAMES is the window
in front, so a switch can never type into a chat or a document.
"""

import ctypes
import ntpath
import sys
import time

GAMES = {"eurotrucks2.exe", "amtrucks.exe"}

# The games' default keys, as keyboard scan codes (positions, which is what
# the games read). Bit n of a packet's "keys" is entry n; web/index.html has
# the same list in the same order.
KEYS = (
    ("engine", 0x12),       # E
    ("parking", 0x39),      # Space
    ("trailer", 0x14),      # T
    ("enter", 0x1C),        # Enter: fuel, rest, load
    ("lights", 0x26),       # L
    ("highbeam", 0x25),     # K
    ("hazard", 0x21),       # F
    ("wipers", 0x19),       # P
    ("cruise", 0x2E),       # C
    ("camera", 0x0A),       # 9
    ("map", 0x32),          # M
    ("airhorn", 0x31),      # N
    ("horn", 0x23),         # H
    ("left", 0x1A),         # [
    ("right", 0x1B),        # ]
    ("retarderup", 0x27),   # ;
    ("retarderdown", 0x28),  # '
)
MASK = (1 << len(KEYS)) - 1

# The game looks at the keyboard once per frame. A quick tap has to last long
# enough to be seen even at a low frame rate.
MIN_HOLD = 0.06
FRONT_CACHE = 0.2

if sys.platform == "win32":
    from ctypes import wintypes

    class _KeyInput(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                    ("dwExtraInfo", ctypes.c_size_t)]

    class _MouseInput(ctypes.Structure):    # only here to size the union right
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                    ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _Union(ctypes.Union):
        _fields_ = [("ki", _KeyInput), ("mi", _MouseInput)]

    class _Input(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _Union)]

    # Own handles, so these prototypes cannot clash with another module's.
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.GetWindowThreadProcessId.argtypes = [
        wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_Input), ctypes.c_int]
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD)]


def front_program() -> str:
    """File name of the program whose window is in front, or ''."""
    if sys.platform != "win32":
        return ""
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(_user32.GetForegroundWindow(), ctypes.byref(pid))
    if not pid.value:
        return ""
    process = _kernel32.OpenProcess(0x1000, False, pid)     # query limited info
    if not process:
        return ""
    try:
        path = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(path))
        if not _kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)):
            return ""
        return ntpath.basename(path.value).lower()
    finally:
        _kernel32.CloseHandle(process)


def send_key(scan: int, down: bool) -> None:
    if sys.platform != "win32":
        return
    event = _Input(type=1)                                  # keyboard
    event.u.ki = _KeyInput(0, scan, 0x8 | (0 if down else 0x2), 0, 0)
    _user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(_Input))


_front = (float("-inf"), False)


def game_in_front() -> bool:
    global _front
    now = time.monotonic()
    if now - _front[0] > FRONT_CACHE:
        _front = (now, front_program() in GAMES)
    return _front[1]


class GameKeys:
    """Turns the phone's held switches into key presses."""

    def __init__(self):
        self._wanted = 0
        self._down = {}             # bit -> when it was pressed

    def update(self, mask: int) -> None:
        mask &= MASK
        pressed, self._wanted = mask & ~self._wanted, mask
        if pressed and game_in_front():
            for bit, (_, scan) in enumerate(KEYS):
                if pressed >> bit & 1:
                    if bit in self._down:       # second tap of a quick pair
                        send_key(scan, False)
                    self._down[bit] = time.monotonic()
                    send_key(scan, True)
        self.tick()

    def tick(self) -> None:
        """Every pass of the receive loop: lift what is no longer held."""
        if not self._down:
            return
        if not game_in_front():
            self.release()          # never leave a key down in another window
            return
        now = time.monotonic()
        for bit, since in list(self._down.items()):
            if not self._wanted >> bit & 1 and now - since >= MIN_HOLD:
                self._lift(bit)

    def release(self) -> None:
        for bit in list(self._down):
            self._lift(bit)
        self._wanted = 0

    def _lift(self, bit: int) -> None:
        del self._down[bit]
        send_key(KEYS[bit][1], False)
