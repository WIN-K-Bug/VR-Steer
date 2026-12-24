"""Input reaching the game, letting go of it, and who is allowed to drive."""

import time
import unittest

import harness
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
