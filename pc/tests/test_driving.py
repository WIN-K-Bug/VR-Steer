"""Input reaching the game, letting go of it, and who is allowed to drive."""

import re
import time
import unittest

import harness
import game_keys
import receiver


class Receiving(unittest.TestCase):
    def setUp(self):
        self.rig = harness.Rig()

    def tearDown(self):
        self.assertTrue(self.rig.close(), "did not stop cleanly")

    def test_bad_numbers_never_become_full_brake(self):
        self.rig.udp_send(b'{"steering":0.1,"brake":0.2}')
        self.assertTrue(harness.wait_for(lambda: self.rig.feed.now == (0.1, 0.0, 0.2)))
        for bad in (b'{"brake":NaN}', b'{"steering":NaN}', b'{"accel":Infinity}',
                    b'{"brake":"x"}', b'{"buttons":Infinity}', b"[1]", b"\xff", b"[" * 5000):
            self.rig.udp_send(bad)
        time.sleep(0.2)
        self.assertEqual([s for s in self.rig.feed.seen if s != "neutral"], [(0.1, 0.0, 0.2)])
        self.assertTrue(self.rig.thread.is_alive())

    def test_lets_go_when_the_phone_goes_silent_even_under_junk(self):
        self.rig.udp_send(b'{"brake":1.0}')
        self.assertTrue(harness.wait_for(lambda: self.rig.feed.now == (0.0, 0.0, 1.0)))
        started = time.monotonic()
        while self.rig.feed.now != "neutral" and time.monotonic() - started < 2:
            self.rig.udp_send(b"[1]")
            time.sleep(0.01)
        self.assertLess(time.monotonic() - started, receiver.SIGNAL_TIMEOUT + 0.4)
        self.assertLessEqual(len(self.rig.observer.bad), 1, "junk floods the log")

    def test_survives_a_network_error(self):
        self.rig.sock.fault = OSError(10054, "connection reset")
        time.sleep(0.3)
        self.rig.udp_send(b'{"accel":0.5}')
        self.assertTrue(harness.wait_for(lambda: self.rig.feed.now == (0.0, 0.5, 0.0)))

    def test_web_app_follows_the_pc_to_a_new_address(self):
        old = self.rig.observer.url
        receiver.local_ip = lambda: "127.0.0.2"
        self.assertTrue(harness.wait_for(
            lambda: self.rig.observer.url not in (old, None)), self.rig.observer.log)
        self.assertIn("127.0.0.2", self.rig.observer.url)
        self.assertEqual(self.rig.http("/")[0], 200)

    def test_page_and_replies_carry_the_same_version(self):
        page = self.rig.http("/")[1]
        self.assertNotIn(b"__BUILD__", page)

    def test_bad_requests_are_refused(self):
        self.assertEqual(self.rig.http("/seat/..%2f")[0], 400)
        self.assertEqual(self.rig.http("/offer", b'{"id":5,"sdp":"m=application"}')[0], 400)


class TruckSwitches(unittest.TestCase):
    ENGINE, HORN = (dict(game_keys.KEYS)[k] for k in ("engine", "horn"))

    def setUp(self):
        self.rig = harness.Rig()
        harness.typed.clear()
        harness.front["program"] = "eurotrucks2.exe"

    def tearDown(self):
        harness.front["program"] = ""
        self.assertTrue(self.rig.close(), "did not stop cleanly")

    def hold(self, mask, seconds=0.3):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.rig.udp_send(b'{"keys":%d}' % mask)
            time.sleep(0.02)

    def test_a_tap_is_one_press_long_enough_to_be_seen(self):
        started = time.monotonic()
        self.rig.udp_send(b'{"keys":1}')
        self.rig.udp_send(b'{"keys":0}')
        self.assertTrue(harness.wait_for(lambda: len(harness.typed) == 2, 2))
        self.assertGreaterEqual(time.monotonic() - started, game_keys.MIN_HOLD)
        self.hold(0)
        self.assertEqual(harness.typed, [(self.ENGINE, True), (self.ENGINE, False)])

    def test_nothing_is_typed_into_other_programs(self):
        harness.front["program"] = "chrome.exe"
        self.hold(game_keys.MASK)
        harness.front["program"] = "eurotrucks2.exe"    # still held: not a new press
        self.hold(game_keys.MASK)
        self.assertEqual(harness.typed, [])

    def test_leaving_the_game_lifts_the_key(self):
        horn = 1 << [k for k, _ in game_keys.KEYS].index("horn")
        self.hold(horn)
        self.assertEqual(harness.typed, [(self.HORN, True)])
        harness.front["program"] = "chrome.exe"
        self.hold(horn)
        self.assertEqual(harness.typed, [(self.HORN, True), (self.HORN, False)])

    def test_a_silent_phone_lifts_the_key(self):
        self.hold(1)
        self.assertTrue(harness.wait_for(lambda: (self.ENGINE, False) in harness.typed, 2))

    def test_the_phone_and_pc_agree_on_the_switches(self):
        page = self.rig.http("/")[1].decode()
        names = re.findall(r"'(\w+)'", re.search(r"const KEYS = \[(.*?)\];", page, re.S)[1])
        self.assertEqual(names, [name for name, _ in game_keys.KEYS])
        used = set(re.findall(r'data-key="(\w+)"', page)) | set(re.findall(r"^  \['(\w+)', '", page, re.M))
        self.assertEqual(used & set(names), set(names), "a switch is missing from the page")


class OneDriver(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.rig = harness.Rig()

    def tearDown(self):
        self.assertTrue(self.rig.close(), "did not stop cleanly")

    def steering(self):
        now = self.rig.feed.now
        return now if now == "neutral" else now[0]

    async def test_first_come_first_served(self):
        import asyncio
        a, b, c = (harness.Phone(self.rig, n) for n in "abc")
        self.assertEqual(await a.connect(), 200)
        self.assertIn(a.answer["build"].encode(), self.rig.http("/")[1])
        await a.drive(0.1)
        self.assertEqual(self.steering(), 0.1)
        for program, answer in (("chrome.exe", "g0"), ("eurotrucks2.exe", "g1")):
            harness.front["program"] = program
            a.channel.send("g")                 # can the truck switches work?
            await asyncio.sleep(0.2)
            self.assertEqual(a.replies[-1], answer)
        harness.front["program"] = ""
        self.assertEqual([await b.connect(), await c.connect()], [409, 409])
        self.assertFalse(await b.free())

        for _ in range(10):                     # the Android app cannot barge in
            self.rig.udp_send(b'{"steering":-1,"android":1}')
            await asyncio.sleep(0.02)
        self.assertNotIn((-1.0, 0.0, 0.0), self.rig.feed.seen)

        await a.silent()                        # a WiFi blip: neutral, seat kept
        await asyncio.sleep(1.2)
        self.assertEqual(self.steering(), "neutral")
        self.assertEqual(await b.connect(), 409)
        self.assertEqual(await a.connect(), 200)    # so is a page reload
        await a.drive(0.1)
        self.assertEqual(self.steering(), 0.1)

        await a.leave()                         # closing the page: free at once
        self.assertTrue(await b.free())
        self.assertEqual(await b.connect(), 200)
        await b.drive(0.2)
        self.assertEqual(self.steering(), 0.2)
        self.assertEqual(await a.connect(), 409)

        await b.silent()                        # gone without a word: 5 s
        started = time.monotonic()
        while not await c.free() and time.monotonic() - started < 9:
            await asyncio.sleep(0.05)
        self.assertAlmostEqual(time.monotonic() - started, receiver.SEAT_HOLD_SECONDS, delta=1)


if __name__ == "__main__":
    unittest.main()
