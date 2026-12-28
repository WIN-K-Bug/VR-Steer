"""
The "Connect a phone" page, shown in this PC's own browser.

It exists because connecting has several steps on two devices, and either one
alone cannot tell you which step you are stuck on. The page always shows the QR
code for the network the PC is on right now, and follows the phone's progress as
web_bridge.py reports it.

Served on 127.0.0.1 only: nothing here is reachable from the network.
"""

import json
import os
import re
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DATA_DIR = os.path.join(
    os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "VR-Steer")
# Lets a second launch of WheelBridge.exe find the running copy's page.
URL_FILE = os.path.join(DATA_DIR, "connect-page.txt")
# A steady port keeps an open tab working after a restart. 0 = any free one.
PORTS = (8770, 0)
# A phone that got part of the way and gave up should not look half-connected.
STAGE_EXPIRES = 300.0


def html_path(name: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "web", name)


def wifi_name():
    """The WiFi network's name, or None if unknown or on a cable."""
    try:
        out = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"], capture_output=True, timeout=3,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        match = re.search(r"(?m)^\s*SSID\s*:\s*(.+?)\s*$", out.decode("utf-8", "replace"))
        return match.group(1) if match else None
    except Exception:
        return None


def open_running_page() -> bool:
    """Open the page of a WheelBridge that is already running."""
    try:
        with open(URL_FILE, encoding="utf-8") as fh:
            url = fh.read().strip()
        return url.startswith("http://127.0.0.1:") and webbrowser.open(url)
    except OSError:
        return False


class Progress:
    """How far a phone has got: waiting, found, opened, connected."""

    def __init__(self):
        self._lock = threading.Lock()
        self._stage, self._phone, self._at = "waiting", None, 0.0

    def update(self, stage: str, phone: str):
        with self._lock:
            if self._stage == "connected" and stage != "connected":
                # Someone else looking at the page does not disconnect the driver.
                if stage != "left" or phone != self._phone:
                    return
            if stage == "warning":
                # Browsers open spare connections that are refused even after
                # the certificate was accepted, so this never moves backwards.
                if self._stage == "opened":
                    return
                stage = "found"
            if stage == "left":
                stage = "waiting"
            self._stage, self._phone, self._at = stage, phone, time.monotonic()

    def reset(self):
        with self._lock:
            self._stage, self._phone = "waiting", None

    def stage(self) -> str:
        with self._lock:
            if (self._stage not in ("waiting", "connected")
                    and time.monotonic() - self._at > STAGE_EXPIRES):
                self._stage = "waiting"
            return self._stage


class ConnectPage:
    def __init__(self, local_ip):
        self._local_ip = local_ip           # receiver.local_ip
        self.progress = Progress()
        self.players = []                   # football: the numbers of who is in
        self.phone_url = None               # what the QR code holds
        self.url = None                     # this page's own address
        self._qr = (None, "")
        self._wifi = (None, 0.0)

    def start(self):
        for port in PORTS:
            try:
                httpd = _Server(("127.0.0.1", port), _make_handler(self))
                break
            except OSError as exc:
                error = exc
        else:
            raise error
        self.url = f"http://127.0.0.1:{httpd.server_address[1]}/"
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(URL_FILE, "w", encoding="utf-8") as fh:
            fh.write(self.url)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def set_phone_url(self, url):
        if url != self.phone_url:
            self.phone_url = url
            self.progress.reset()

    def open(self):
        webbrowser.open(self.url)

    def state(self) -> dict:
        ip, url = self._local_ip(), self.phone_url
        if ip.startswith("127."):
            return {"stage": "offline"}
        if url is None or f"//{ip}" not in url:
            return {"stage": "starting"}    # still moving to this network
        return {"stage": self.progress.stage(), "url": url,
                "qr": self._qr_for(url), "wifi": self._wifi_now(),
                "players": self.players}

    def _qr_for(self, url):
        if self._qr[0] != url:
            import segno
            self._qr = (url, segno.make(url, error="m").svg_inline(
                scale=8, border=2, omitsize=True))
        return self._qr[1]

    def _wifi_now(self):
        name, at = self._wifi
        if time.monotonic() - at > 5 or not at:
            name = wifi_name()
            self._wifi = (name, time.monotonic())
        return name


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False         # see web_bridge._Server

    def handle_error(self, request, client_address):
        pass


def _make_handler(page):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            # Checking Host stops a website from reading this through a domain
            # name it has pointed at 127.0.0.1.
            if self.headers.get("Host") != page.url[7:-1]:
                self.send_error(403)
                return
            if self.path == "/state":
                body, kind = json.dumps(page.state()).encode(), "application/json"
            elif self.path == "/":
                with open(html_path("connect.html"), "rb") as fh:
                    body, kind = fh.read(), "text/html; charset=utf-8"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return Handler
