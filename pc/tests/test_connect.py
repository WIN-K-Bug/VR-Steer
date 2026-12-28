"""Connecting a phone: the QR page, the guide, the certificate, the ports."""

import json
import socket
import time
import unittest
import urllib.error
import urllib.request

import harness
import connect_page
import receiver
import web_bridge


class Certificate(unittest.TestCase):
    def test_outlives_network_changes(self):
        def cert(ip, host="PC.local"):
            with open(web_bridge.ensure_cert(ip, host), "rb") as fh:
                return fh.read()
        first = cert("192.168.1.5")
        self.assertEqual(cert("127.0.0.1"), first)      # login before WiFi is up
        self.assertEqual(cert("10.0.0.3"), first)
        self.assertNotEqual(cert("10.0.0.3", "RENAMED.local"), first)


class Progress(unittest.TestCase):
    def test_stages(self):
        p = connect_page.Progress()
        for stage in ("found", "warning", "opened", "warning"):
            p.update(stage, "a")
        self.assertEqual(p.stage(), "opened")
        p.update("connected", "a")
        p.update("found", "b")
        p.update("left", "b")
        self.assertEqual(p.stage(), "connected", "another phone hid the driver")
        p.update("left", "a")
        self.assertEqual(p.stage(), "waiting")
        p.update("opened", "a")
        p._at -= connect_page.STAGE_EXPIRES + 1
        self.assertEqual(p.stage(), "waiting")


class ConnectFlow(unittest.TestCase):
    def setUp(self):
        connect_page.PORTS = (0,)
        self.ip = receiver.local_ip()
        self.page = connect_page.ConnectPage(lambda: self.ip)
        self.page.start()
        self.log = []

    def bridge(self, https_ports, http_ports):
        bridge = web_bridge.WebBridge(
            self.ip, "x", 5999, lambda url, message: self.page.set_phone_url(url),
            receiver.Seat(), https_ports, self.log.append, http_ports)
        bridge.progress = self.page.progress.update     # count this PC as a phone
        bridge.start()
        self.addCleanup(bridge.stop)
        self.assertTrue(harness.wait_for(lambda: self.page.phone_url or bridge.failed, 30))
        return bridge

    def state(self):
        return json.loads(harness.request(self.page.url + "state")[1])

    def test_scan_to_page(self):
        self.assertEqual(self.state(), {"stage": "starting"})
        bridge = self.bridge((harness.free_port(),), (harness.free_port(),))
        state = self.state()
        self.assertEqual(state["stage"], "waiting")
        self.assertIn("<svg", state["qr"])
        guide = harness.request(state["url"])[1].decode()
        self.assertIn(f"'{bridge.url}'", guide)
        self.assertEqual(self.state()["stage"], "found")
        harness.request(bridge.url + "/ok")
        self.assertEqual(self.state()["stage"], "found")
        harness.request(bridge.url + "/")
        self.assertEqual(self.state()["stage"], "opened")

        real, self.ip = self.ip, "127.0.0.1"
        self.assertEqual(self.state()["stage"], "offline")
        self.ip = "10.9.9.9"
        self.assertEqual(self.state()["stage"], "starting", "showed a code for the old network")
        self.ip = real

    def test_other_websites_cannot_read_it(self):
        req = urllib.request.Request(self.page.url + "state", headers={"Host": "evil.example"})
        with self.assertRaises(urllib.error.HTTPError):
            urllib.request.urlopen(req)

    def test_busy_ports(self):
        with socket.socket() as busy:
            busy.bind(("", 0))
            busy.listen()
            taken, spare = busy.getsockname()[1], harness.free_port()
            self.assertTrue(self.bridge((taken, spare), ()).url.endswith(f":{spare}"))
            self.page.set_phone_url(None)
            self.assertTrue(self.bridge((taken,), ()).failed)


class Revival(unittest.TestCase):
    def test_web_app_is_retried_after_failing_to_start(self):
        rig = harness.Rig()
        self.addCleanup(rig.close)
        # What a failed start leaves behind, seen from the watcher.
        started = []
        presence = receiver.Presence.__new__(receiver.Presence)
        presence.ip, presence.pc_name, presence.seat = rig.ip, "x", None
        presence.observer = rig.observer
        presence._retry_at, presence._retry_wait = 0.0, 0.1
        presence.bridge = type("B", (), {"failed": True, "stop": lambda self: None})()
        real, receiver.start_web_bridge = receiver.start_web_bridge, lambda *a: started.append(a)
        try:
            presence._check()
        finally:
            receiver.start_web_bridge = real
        self.assertEqual(len(started), 1)


if __name__ == "__main__":
    unittest.main()
