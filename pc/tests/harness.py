"""The real receive loop and web app, with a fake vJoy, on spare ports."""

import asyncio
import json
import os
import socket
import ssl
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import connect_page  # noqa: E402
import game_keys  # noqa: E402
import pads  # noqa: E402
import receiver  # noqa: E402
import web_bridge  # noqa: E402

# Never touch the certificate or files of an installed WheelBridge.
SCRATCH = tempfile.mkdtemp(prefix="vrsteer-tests-")
web_bridge.DATA_DIR = connect_page.DATA_DIR = SCRATCH
connect_page.URL_FILE = os.path.join(SCRATCH, "connect-page.txt")

# Never press a real key. Tests read `typed` and choose which program is in front.
typed = []
front = {"program": ""}
game_keys.send_key = lambda scan, down: typed.append((scan, down))
game_keys.front_program = lambda: front["program"]
game_keys.FRONT_CACHE = 0



class FakePad:
    """Stands in for an Xbox controller, so tests need no driver and never
    press anything in a running game."""
    plugged, driver = [], True

    def __init__(self):
        if not FakePad.driver:
            raise pads.NoDriver("not installed")
        self.now, self.seen = None, []
        FakePad.plugged.append(self)

    def send(self, state):
        self.now = state
        self.seen.append(state)

    def close(self):
        if self in FakePad.plugged:
            FakePad.plugged.remove(self)


pads.XboxPad = FakePad
TLS = ssl._create_unverified_context()


def free_port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("", 0))
        return s.getsockname()[1]


def wait_for(condition, seconds=10.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.02)
    return bool(condition())


def request(url, body=None):
    """(status, body), whatever the status."""
    req = urllib.request.Request(
        url, body, {"Content-Type": "application/json"} if body else {})
    try:
        with urllib.request.urlopen(req, context=TLS, timeout=8) as reply:
            return reply.status, reply.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


class _Ignore:
    def __getattr__(self, name):
        return lambda *a, **k: None


class FakeFeed(_Ignore):
    """Stands in for vJoy and remembers what the game would have seen."""
    active, ramping = True, False

    def __init__(self):
        self.seen = []

    def update(self, steering, accel, brake, *rest):
        self.seen.append((steering, accel, brake))

    def fade_to_neutral(self):
        self.seen.append("neutral")

    @property
    def now(self):
        return self.seen[-1] if self.seen else None


class FakeSocket(socket.socket):
    """Marks packets containing "android" as coming from another device, and
    raises `fault` once if set."""
    fault = None

    def recvfrom(self, size):
        if self.fault:
            fault, self.fault = self.fault, None
            raise fault
        data, addr = super().recvfrom(size)
        return data, (("10.0.0.9", 7) if b"android" in data else addr)


class Observer(receiver.ConsoleObserver):
    def __init__(self):
        self.url, self.log, self.bad, self.stages = None, [], [], []
        self.players = []

    def on_start(self, *a): pass
    def on_sample(self, *a, **k): pass
    def on_peer(self, addr): pass
    def on_signal_lost(self): pass
    def on_signal_back(self): pass
    def on_web(self, url, message): self.url = url; self.log.append(message)
    def on_players(self, players): self.players = players
    def on_network(self, message): self.log.append(message)
    def on_bad_packet(self, message): self.bad.append(message)


class Rig:
    def __init__(self):
        self.ip = receiver.local_ip()
        self.udp = free_port(socket.SOCK_DGRAM)
        self.https = free_port()
        self.feed, self.observer = FakeFeed(), Observer()
        self.stop_event = threading.Event()
        self.sock = FakeSocket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("", self.udp))
        self._saved = {n: getattr(receiver, n) for n in (
            "UDP_PORT", "open_with_retries", "Zeroconf", "advertise", "local_ip",
            "NETWORK_CHECK_INTERVAL")}
        self._defaults = web_bridge.WebBridge.__init__.__defaults__
        # https_ports, log, http_ports, progress, on_players
        web_bridge.WebBridge.__init__.__defaults__ = ((self.https,), None, (), None, None)
        receiver.UDP_PORT = self.udp
        receiver.NETWORK_CHECK_INTERVAL = 0.3
        receiver.Zeroconf, receiver.advertise = _Ignore, lambda *a: None
        receiver.open_with_retries = lambda o, s=None: (
            self.sock, _Ignore(), None, self.feed, self.ip, "testpc")
        self.thread = threading.Thread(
            target=receiver.main, args=(self.observer, self.stop_event), daemon=True)
        self.thread.start()
        if not wait_for(lambda: self.observer.url, 30):
            raise RuntimeError(f"web app did not start: {self.observer.log}")

    def close(self):
        self.stop_event.set()
        self.thread.join(15)
        for name, value in self._saved.items():
            setattr(receiver, name, value)
        web_bridge.WebBridge.__init__.__defaults__ = self._defaults
        return not self.thread.is_alive()

    def udp_send(self, data):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(data, (self.ip, self.udp))

    def http(self, path, body=None):
        return request(self.observer.url + path, body)


class Phone:
    """A phone with the web app open, down to the WebRTC connection."""

    def __init__(self, rig, name, pad=False):
        self.pad, self.state = pad, None
        self.rig, self.id = rig, (name * 12)[:12]
        self.steering, self.driving, self.replies, self.task = 0.0, False, [], None

    async def connect(self):
        from aiortc import RTCConfiguration, RTCPeerConnection, RTCSessionDescription
        self.pc = RTCPeerConnection(RTCConfiguration(iceServers=[]))
        self.channel = self.pc.createDataChannel("wheel", ordered=False, maxRetransmits=0)
        self.channel.on("message", self.replies.append)
        is_open = asyncio.Event()
        self.channel.on("open", is_open.set)
        await self.pc.setLocalDescription(await self.pc.createOffer())
        body = json.dumps({"id": self.id, "pad": self.pad,
                           "sdp": self.pc.localDescription.sdp}).encode()
        status, reply = await asyncio.to_thread(self.rig.http, "/offer", body)
        if status != 200:
            await self.pc.close()
            return status
        self.answer = json.loads(reply)
        await self.pc.setRemoteDescription(
            RTCSessionDescription(self.answer["sdp"], self.answer["type"]))
        await asyncio.wait_for(is_open.wait(), 10)
        return status

    async def drive(self, steering):
        self.steering, self.driving = steering, True
        if self.task is None or self.task.done():
            self.task = asyncio.ensure_future(self._send())
        await asyncio.sleep(0.3)

    async def _send(self):
        seq = 0
        while self.driving:
            seq += 1
            self.channel.send("x%d,%s" % (seq, ",".join(map(str, self.state))) if self.pad
                              else json.dumps({"steering": self.steering, "seq": seq}))
            await asyncio.sleep(0.02)

    async def play(self, *state):
        """Hold these football controls: see pads.parse."""
        self.state, self.driving = state, True
        if self.task is None or self.task.done():
            self.task = asyncio.ensure_future(self._send())
        await asyncio.sleep(0.2)

    async def silent(self):
        self.driving = False
        if self.task:
            await self.task

    async def leave(self):
        await self.silent()
        self.channel.send("q")
        await asyncio.sleep(0.2)

    async def free(self):
        _, reply = await asyncio.to_thread(self.rig.http, "/seat/" + self.id + ("?pad" if self.pad else ""))
        return json.loads(reply)["free"]
