"""Friends playing football together: one Xbox controller per phone."""

import asyncio
import json
import time
import unittest

import harness
import pads
from harness import FakePad, Phone

A, B = 0x1000, 0x2000


class Messages(unittest.TestCase):
    def test_limits(self):
        self.assertEqual(pads.parse("x7,4096,0,255,1,-2,3,-4"), (7, (A, 0, 255, 1, -2, 3, -4)))
        self.assertEqual(pads.parse("x1,1024,-5,999,99999,-99999,0,0")[1],
                         (0, 0, 255, 32767, -32768, 0, 0), "Guide or a wild value got through")
        for bad in ("x", "x1", "x1,2,3", "xa,0,0,0,0,0,0,0", "x1,0,0,0,0,0,0,0,0", "x1,0,0,0,nan,0,0,0"):
            with self.assertRaises(ValueError):
                pads.parse(bad)


class Places(unittest.TestCase):
    """Timing rules, by moving the clock back rather than waiting."""

    def setUp(self):
        FakePad.plugged.clear()
        FakePad.driver = True
        self.players = pads.Players()
        self.addCleanup(self.players.close)

    def quiet(self, number, seconds):
        self.players._slots[number - 1].last -= seconds

    def test_a_full_game(self):
        self.assertEqual([self.players.join(k)[0] for k in "abcd"], [1, 2, 3, 4])
        self.assertEqual(self.players.why_not("e"), "full")
        with self.assertRaises(pads.Full):
            self.players.join("e")
        self.assertIsNone(self.players.why_not("b"), "a player could not come back")
        self.players.leave("b")
        self.assertEqual(self.players.join("e")[0], 2)
        self.assertEqual(len(FakePad.plugged), 4)

    def test_a_locked_phone_keeps_its_number(self):
        self.players.join("a"), self.players.join("b")
        pad = self.players._slots[0].pad
        self.quiet(1, 60)
        time.sleep(0.3)
        self.assertEqual(self.players.join("c")[0], 3, "took a locked phone's place")
        self.assertEqual(self.players.join("a")[0], 1)
        self.assertIs(self.players._slots[0].pad, pad, "the game saw it unplugged")

    def test_controllers_are_unplugged_in_the_end(self):
        self.players.join("a"), self.players.join("b")
        self.quiet(1, pads.KEEP_SILENT + 1)
        self.players.leave("b")
        self.quiet(2, pads.KEEP_LEFT + 1)
        self.assertTrue(harness.wait_for(lambda: not FakePad.plugged, 2))
        self.assertEqual(self.players.join("c")[0], 1)
        self.players.close()
        self.assertFalse(FakePad.plugged)

    def test_silence_lets_go(self):
        _, visit = self.players.join("a")
        self.players.feed("a", visit, (B, 0, 255, 32767, 0, 0, 0))
        self.assertTrue(harness.wait_for(lambda: FakePad.plugged[0].now == pads.NEUTRAL, 1))

    def test_an_old_connection_is_ignored(self):
        _, old = self.players.join("a")
        _, new = self.players.join("a")
        self.assertFalse(self.players.feed("a", old, (A, 0, 0, 0, 0, 0, 0)))
        self.players.leave("a", old)
        self.assertTrue(self.players.feed("a", new, (A, 0, 0, 0, 0, 0, 0)))

    def test_driver_installed_later(self):
        FakePad.driver = False
        with self.assertRaises(pads.NoDriver):
            self.players.join("a")
        self.assertEqual(self.players.why_not("a"), "driver")
        FakePad.driver = True
        self.assertIsNone(self.players.why_not("a"))
        self.assertFalse(FakePad.plugged, "the check left a controller behind")


class Together(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        FakePad.plugged.clear()
        FakePad.driver = True
        self.rig = harness.Rig()

    def tearDown(self):
        self.assertTrue(self.rig.close(), "the receiver did not stop")
        self.assertFalse(FakePad.plugged, "a controller was left plugged in")

    def states(self):
        return [p.now for p in FakePad.plugged]

    async def test_four_phones_and_a_fifth(self):
        self.assertIn(b"savedLayout = ''", self.rig.http("/")[1])
        phones = [Phone(self.rig, n, pad=True) for n in "abcd"]
        for n, phone in enumerate(phones, 1):
            self.assertEqual(await phone.connect(), 200)
            self.assertEqual(phone.answer["player"], n)
            await phone.play(A if n % 2 else B, n, 0, n * 1000, 0, 0, 0)
        self.assertEqual(self.states(), [(A if n % 2 else B, n, 0, n * 1000, 0, 0, 0) for n in (1, 2, 3, 4)])
        self.assertEqual(self.rig.observer.players, [1, 2, 3, 4])
        self.assertIsNone(self.rig.feed.now, "a football phone moved the wheel")
        self.assertIn(b"savedLayout = 'football'", self.rig.http("/")[1])

        fifth = Phone(self.rig, "e", pad=True)
        self.assertEqual(await fifth.connect(), 409)
        self.assertFalse(await fifth.free())
        await phones[1].leave()
        self.assertTrue(harness.wait_for(lambda: self.rig.observer.players == [1, 3, 4], 2))
        self.assertTrue(await fifth.free())
        self.assertEqual(await fifth.connect(), 200)
        self.assertEqual(fifth.answer["player"], 2)

        # The phone that left is told so, and cannot touch the new player.
        phones[1].channel.send("p1")
        await asyncio.sleep(0.2)
        self.assertIn("b", phones[1].replies)
        phones[1].channel.send("x99999,%d,0,0,0,0,0,0" % A)
        await fifth.play(0, 0, 0, 5, 0, 0, 0)
        self.assertEqual(FakePad.plugged[1].now, (0, 0, 0, 5, 0, 0, 0))
        for phone in phones[:1] + phones[2:] + [fifth]:
            await phone.leave()

    async def test_bad_and_late_messages(self):
        phone = Phone(self.rig, "a", pad=True)
        await phone.connect()
        phone.channel.send("x5,%d,0,0,0,0,0,0" % A)
        for text in ("x4,0,0,0,0,0,0,0", "x", "xx,,", "hello", ""):
            phone.channel.send(text)
        phone.channel.send(b"\x00\x01")
        await asyncio.sleep(0.15)
        self.assertEqual(self.states(), [(A, 0, 0, 0, 0, 0, 0)])
        phone.channel.send("x6,%d,0,0,0,0,0,0" % B)
        await asyncio.sleep(0.1)
        self.assertEqual(self.states(), [(B, 0, 0, 0, 0, 0, 0)])
        await phone.leave()

    async def test_one_phone_moving_between_wheel_and_pitch(self):
        phone = Phone(self.rig, "a")
        await phone.connect()
        await phone.drive(0.5)
        await phone.silent()
        phone.pad = True
        self.assertEqual(await phone.connect(), 200)
        other = Phone(self.rig, "b")
        self.assertEqual(await other.connect(), 200, "the wheel was still taken")
        await other.leave()
        phone.pad = False
        self.assertEqual(await phone.connect(), 200)
        self.assertEqual(self.rig.observer.players, [])

    async def test_without_the_driver(self):
        FakePad.driver = False
        phone = Phone(self.rig, "a", pad=True)
        self.assertEqual(await phone.connect(), 409)
        status, reply = self.rig.http("/seat/" + phone.id + "?pad")
        self.assertEqual(json.loads(reply), {"free": False, "why": "driver"})
        wheel = Phone(self.rig, "b")
        self.assertEqual(await wheel.connect(), 200, "racing needs no such driver")
        await wheel.leave()


if __name__ == "__main__":
    unittest.main()
