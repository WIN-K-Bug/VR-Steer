"""
Lets any phone with a browser drive without installing an app.

Serves web/index.html over HTTPS and accepts a WebRTC data channel from it.
Every control packet that arrives is handed to receiver.py's own UDP port
unchanged, so validation, sequence checks, shifter pulses and the dropout
failsafe are the same code whichever phone is driving.

Why WebRTC: browsers cannot send UDP, and a WebSocket is TCP -- one lost WiFi
packet holds up everything behind it until it is resent, which is felt as the
steering freezing and then jumping. An unordered data channel with no
retransmits is the browser's equivalent of plain UDP.

Why HTTPS: iOS only exposes the tilt sensor to secure pages. The certificate
is self-signed and made on this PC, so Safari shows a warning once.
"""

import asyncio
import hashlib
import ipaddress
import json
import os
import re
import socket
import ssl
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import game_keys
import pads

# Tried in order. Windows (Hyper-V, WSL) reserves blocks of ports that can move at
# every restart, on some PCs anywhere from 1024 up: 5443 was refused that way with
# nothing using it. 443 is below those blocks; the others are for when it is taken.
HTTPS_PORTS = (443, 5443, 8443)
# Plain http, for the page that explains the certificate warning beforehand.
HTTP_PORTS = (80, 8080, 8081)
DATA_DIR = os.path.join(
    os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "VR-Steer")
# Apple rejects certificates valid for longer than 825 days.
CERT_DAYS = 800
MAX_OFFER_BYTES = 64 * 1024


def read_page(name: str) -> bytes:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(base, "web", name), "rb") as fh:
        return fh.read()


# ----------------------------------------------------------- certificate --

def cert_path() -> str:
    return os.path.join(DATA_DIR, "web-cert.pem")


def _cert_usable(host: str) -> bool:
    """Is the saved certificate still in date and for this PC's name?

    Its address is deliberately not compared. A phone has to accept the
    certificate by hand whatever it says, so one that outlives a change of
    network is worth more than one that names the current address."""
    from cryptography import x509

    try:
        with open(cert_path(), "rb") as fh:
            cert = x509.load_pem_x509_certificate(fh.read())
        names = cert.extensions.get_extension_for_class(
            x509.SubjectAlternativeName).value
        return (
            cert.not_valid_after_utc > datetime.now(timezone.utc) + timedelta(days=7)
            and host in names.get_values_for_type(x509.DNSName)
        )
    except Exception:
        return False


def ensure_cert(ip: str, host: str) -> str:
    """Reuse the saved certificate where possible: a new one means Safari
    shows its warning again."""
    path = cert_path()
    if _cert_usable(host):
        return path

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "VR-Steer")])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=CERT_DAYS))
        .add_extension(x509.SubjectAlternativeName([
            x509.DNSName(host),
            x509.IPAddress(ipaddress.ip_address(ip)),
        ]), critical=False)
        # Not a CA: accepting it can never vouch for any other site.
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),
                       critical=False)
        .sign(key, hashes.SHA256())
    )
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption()))
        fh.write(cert.public_bytes(serialization.Encoding.PEM))
    return path


# ---------------------------------------------------------------- bridge --

def reveal_candidates(sdp: str, client_ip: str) -> str:
    """Safari hides the phone's address behind a random "<uuid>.local" name.
    Looking that up over mDNS is slow and unreliable, and unnecessary: the
    phone has just told us its address by making this request."""
    return re.sub(r"(?m)^(a=candidate:(?:\S+ ){4})\S+\.local ",
                  lambda m: f"{m.group(1)}{client_ip} ", sdp)


class Busy(Exception):
    """No place for this phone now. Says why: "wheel" when another phone is
    driving, "full" or "driver" for the football layout (see pads.Players)."""


def seat_key(page_id) -> str:
    if not isinstance(page_id, str) or not re.fullmatch(r"[\w-]{8,64}", page_id):
        raise ValueError("bad page id")
    return "web:" + page_id


class WebBridge:
    """Runs on its own threads. Nothing here can stop the UDP receiver: if it
    fails to start, on_status says why and the Android app works as before."""

    def __init__(self, ip: str, pc_name: str, udp_port: int, on_status, seat,
                 https_ports=HTTPS_PORTS, log=None, http_ports=HTTP_PORTS,
                 progress=None, on_players=None):
        self.ip = ip
        self.host = f"{pc_name}.local"
        self.udp_port = udp_port
        self.https_ports = https_ports
        self.http_ports = http_ports
        self._progress = progress           # progress(stage, phone's address)
        self.seat = seat                    # receiver.Seat: who is driving
        self._log = log                     # log(message): how far a phone got
        self._last_logged = (None, 0.0)
        self.players = pads.Players(on_players, self.log)
        self.on_status = on_status          # on_status(url or None, message)
        self.url = None                     # known once a port is ours
        # Selector rather than Windows' default Proactor loop: it shrugs off
        # the "port unreachable" errors a phone leaving the network causes.
        self.loop = asyncio.SelectorEventLoop()
        self.httpd = None
        self.guide = None                   # the plain http server
        self._peers = {}                    # "wheel" or a player's key -> peer
        self._stopped = False
        self.build = ""
        self.failed = False                 # receiver.Presence tries again
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def log(self, message: str):
        # A phone that keeps retrying repeats itself; now and then is enough.
        last, when = self._last_logged
        now = time.monotonic()
        if self._log and (message != last or now - when > 10):
            self._last_logged = (message, now)
            self._log("web app: " + message)

    def _run(self):
        asyncio.set_event_loop(self.loop)
        try:
            # Slow import, so it happens here and never delays the receiver.
            import aiortc  # noqa: F401

            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(ensure_cert(self.ip, self.host))
            self.httpd, address = self._listen(
                self.https_ports, 443, _make_handler(self, self._controls_page()))
            self.url = "https://" + address
            # The handshake waits until the per-connection thread first reads,
            # so one stalled client cannot block the others.
            self.httpd.socket = context.wrap_socket(
                self.httpd.socket, server_side=True, do_handshake_on_connect=False)
            threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        except Exception as exc:
            self.failed = True
            self.on_status(None, f"web app unavailable: {exc!r}")
            return
        if self._stopped:       # stop() came while we were still starting
            self.stop()
            return
        start_at = self._start_guide() or self.url
        self.on_status(start_at, f"web app: open {start_at} on a phone")
        self.loop.run_forever()

    def progress(self, stage: str, phone: str):
        if self._progress and phone != self.ip:     # not this PC's own browser
            self._progress(stage, phone)

    def _controls_page(self) -> bytes:
        """The page, stamped with its own version. A phone's tab outlives an
        update of this program, and would go on running the old page's bugs:
        the page compares this with the version in each /offer reply."""
        page = read_page("index.html")
        self.build = hashlib.sha256(page).hexdigest()[:12]
        return page.replace(b"__BUILD__", self.build.encode())

    def _start_guide(self):
        """Serve the page a phone sees first. Returns its address, or None:
        without it, phones go straight to the warning and still work."""
        page = read_page("hello.html").replace(b"__SECURE__", self.url.encode())
        try:
            self.guide, address = self._listen(
                self.http_ports, 80, _make_guide_handler(self, page))
        except OSError as exc:
            self.log(f"no guide page: {exc!r}")
            return None
        threading.Thread(target=self.guide.serve_forever, daemon=True).start()
        return "http://" + address

    def _listen(self, ports, default_port, handler):
        """Returns (server, "address[:port]") for the first port we can have."""
        error = OSError("no port to try")
        for port in ports:
            try:
                httpd = _Server(("", port), handler)
            except OSError as exc:
                error = exc
                continue
            return httpd, self.ip + ("" if port == default_port else f":{port}")
        raise error

    def stop(self):
        self._stopped = True
        for server in (self.guide, self.httpd):
            if server is not None:
                server.shutdown()
                server.server_close()
        if self.loop.is_running():
            try:
                asyncio.run_coroutine_threadsafe(
                    self._close_peers(), self.loop).result(timeout=2)
            except Exception:
                pass
            self.loop.call_soon_threadsafe(self.loop.stop)
        self.players.close()

    async def _close_peers(self):
        peers, self._peers = self._peers, {}
        for peer in peers.values():
            await peer.close()

    def why_not(self, key: str, pad: bool):
        """None if this phone could connect now, else the reason (see Busy)."""
        if pad:
            return self.players.why_not(key)
        return None if self.seat.free_for(key) else "wheel"

    def answer(self, offer: dict, client_ip: str) -> dict:
        """Called on an HTTP thread. Raises Busy if there is no place."""
        key = seat_key(offer["id"])
        if offer.get("pad") is True:
            return self._answer_player(offer, client_ip, key)
        if not self.seat.claim(key):
            raise Busy("wheel")
        self.players.leave(key)         # it may have come from the pitch
        try:
            return self._on_loop(self._answer(offer, client_ip, key))
        except Exception:
            self.seat.release(key)      # a failed attempt must not hold it
            raise

    def _answer_player(self, offer: dict, client_ip: str, key: str) -> dict:
        try:
            number, visit = self.players.join(key)
        except pads.Full:
            raise Busy("full")
        except pads.NoDriver as exc:
            self.log(f"no controller for {client_ip}: {exc}")
            raise Busy("driver")
        self.seat.release(key)          # it may have come from the wheel
        try:
            reply = self._on_loop(self._answer(offer, client_ip, key, visit))
        except Exception:
            self.players.leave(key, visit)
            raise
        return {**reply, "player": number}

    def _on_loop(self, work):
        return asyncio.run_coroutine_threadsafe(work, self.loop).result(timeout=10)

    async def _answer(self, offer: dict, client_ip: str, key: str, visit=None) -> dict:
        """visit: from Players.join for a phone that is a controller, or None
        for one that is the wheel."""
        from aiortc import RTCConfiguration, RTCPeerConnection, RTCSessionDescription

        if "m=application" not in offer["sdp"]:
            raise ValueError("offer has no data channel")
        description = RTCSessionDescription(
            sdp=reveal_candidates(offer["sdp"], client_ip), type="offer")
        # No ICE servers: aiortc otherwise contacts a public STUN server, and
        # both ends are on the same network.
        peer = RTCPeerConnection(RTCConfiguration(iceServers=[]))

        role = "wheel" if visit is None else key
        if visit is None:
            close_out = self._wheel(peer, client_ip, key)
        else:
            close_out = self._player(peer, client_ip, key, visit)

        @peer.on("connectionstatechange")
        async def on_state():
            self.log(f"{client_ip} link {peer.connectionState}")
            if peer.connectionState == "connected":
                # A player is shown on the laptop by number, and the QR code
                # stays up for the next friend.
                self.progress("connected" if visit is None else "left", client_ip)
            elif (visit is None and peer.connectionState == "closed"
                    and self._peers.get(role) in (peer, None)):
                self.progress("left", client_ip)
            if peer.connectionState == "failed":
                await peer.close()
            if peer.connectionState == "closed":
                close_out()

        try:
            await peer.setRemoteDescription(description)
            await peer.setLocalDescription(await peer.createAnswer())
        except Exception:
            await peer.close()
            close_out()
            raise
        # The place is ours, so any older connection is this phone's own, or
        # belongs to one that went silent.
        previous, self._peers[role] = self._peers.get(role), peer
        if previous is not None:
            asyncio.ensure_future(previous.close())
        return {"type": peer.localDescription.type, "sdp": peer.localDescription.sdp,
                "build": self.build}

    def _player(self, peer, client_ip, key, visit):
        """Feeds a phone's messages to its own Xbox controller."""
        newest = 0

        @peer.on("datachannel")
        def on_datachannel(channel):
            @channel.on("message")
            def on_message(message):
                nonlocal newest
                if not isinstance(message, str):
                    return
                if message.startswith("x"):
                    try:
                        seq, state = pads.parse(message)
                    except ValueError:
                        return
                    if seq > newest:            # else overtaken on the way
                        newest = seq
                        self.players.feed(key, visit, state)
                elif message.startswith("p"):
                    channel.send(message if self.players.has(key, visit) else "b")
                elif message == "q":
                    self.players.leave(key, visit)

        def closed():
            if self._peers.get(key) is peer:
                del self._peers[key]
        return closed

    def _wheel(self, peer, client_ip, key):
        """Passes a phone's messages on to the receiver, and so to vJoy."""
        # A new socket per connection, so the receiver sees a new peer and
        # starts its sequence check afresh. Sharing one would make it discard
        # a reloaded page's packets as stale. This machine's LAN address
        # rather than 127.0.0.1, which Store Python silently drops.
        out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        out.setblocking(False)
        out.bind((self.ip, 0))
        source = out.getsockname()
        self.seat.aliases[source] = key

        def close_out():
            self.seat.aliases.pop(source, None)
            out.close()

        target = (self.ip, self.udp_port)

        @peer.on("datachannel")
        def on_datachannel(channel):
            @channel.on("message")
            def on_message(message):
                if not isinstance(message, str):
                    return
                if message.startswith("p"):     # latency probe: echo it back,
                    # or say that another phone took the wheel meanwhile
                    channel.send(message if self.seat.free_for(key) else "b")
                    return
                if message == "g":              # truck layout: can the
                    # switches work, or is another window in front?
                    channel.send("g1" if game_keys.game_in_front() else "g0")
                    return
                if message == "q":              # page closed: next phone's turn
                    self.seat.release(key)
                    self.progress("left", client_ip)
                    return
                try:
                    out.sendto(message.encode("utf-8"), target)
                except OSError:
                    pass                        # the next packet is ms away

        return close_out


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    # Same reasoning as receiver.py's socket: on Windows, address reuse lets
    # two programs share a port and steal each other's connections.
    allow_reuse_address = False

    def handle_error(self, request, client_address):
        pass        # phones drop connections constantly; not worth a traceback


def _make_handler(bridge, page):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 15

        def handle(self):
            phone = self.client_address[0]
            try:
                self.connection.do_handshake()
                super().handle()
            except ssl.SSLError as exc:
                # Expected once per phone: its browser hangs up to show the
                # certificate warning.
                bridge.log(f"{phone} has not accepted the certificate ({exc.reason})")
                bridge.progress("warning", phone)
            except OSError as exc:
                bridge.log(f"{phone} hung up ({exc!r})")

        def _reply(self, code, body=b"", content_type="text/plain"):
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.split("?")[0] == "/":
                bridge.log(f"{self.client_address[0]} opened the page")
                bridge.progress("opened", self.client_address[0])
                # A friend joining a football game should land on its controls.
                hint = b"football" if bridge.players.playing() else b""
                self._reply(200, page.replace(b"__LAYOUT__", hint), "text/html; charset=utf-8")
            elif self.path == "/ok":        # hello.html: already accepted?
                self._reply(200)
            elif self.path.startswith("/seat/"):    # a waiting phone asking
                page_id, _, query = self.path[6:].partition("?")
                try:
                    why = bridge.why_not(seat_key(page_id), query == "pad")
                except ValueError:
                    self._reply(400)
                    return
                self._reply(200, json.dumps({"free": why is None, "why": why}).encode(),
                            "application/json")
            else:
                self._reply(404)

        def do_POST(self):
            # Requiring JSON stops other websites from posting here: a browser
            # must ask permission first for that type, and we never grant it.
            length = self.headers.get("Content-Length", "")
            if (self.path != "/offer"
                    or self.headers.get_content_type() != "application/json"
                    or not length.isdigit() or int(length) > MAX_OFFER_BYTES):
                self.close_connection = True
                self._reply(400)
                return
            try:
                offer = json.loads(self.rfile.read(int(length)))
                reply = bridge.answer(offer, self.client_address[0])
            except Busy as exc:
                bridge.log(f"{self.client_address[0]} is waiting: {exc}")
                self._reply(409, str(exc).encode())
                return
            except Exception as exc:
                bridge.log(f"{self.client_address[0]} could not connect: {exc!r}")
                self._reply(400, repr(exc).encode("utf-8"))
                return
            self._reply(200, json.dumps(reply).encode("utf-8"), "application/json")

        def log_message(self, *args):
            pass

    return Handler

def _make_guide_handler(bridge, page):
    class Guide(BaseHTTPRequestHandler):
        timeout = 15

        def do_GET(self):
            if self.path.split("?")[0] != "/":
                self.send_error(404)
                return
            bridge.log(f"{self.client_address[0]} found this PC")
            bridge.progress("found", self.client_address[0])
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(page)

        def log_message(self, *args):
            pass

    return Guide
