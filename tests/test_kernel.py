"""The relay against real kernel input devices.

Skipped without /dev/uinput. The virtual mouse is grabbed before any event is
sent, so nothing reaches the desktop.
"""
import os
import time
import unittest

from evdev import InputDevice, UInput, ecodes as e, list_devices

from lgtech.relay import Relay

NAME = "LGTECH relay test mouse"


@unittest.skipUnless(os.access("/dev/uinput", os.W_OK) and os.access("/dev/input", os.R_OK), "needs /dev/uinput")
class KernelRelayTest(unittest.TestCase):
    def setUp(self):
        self.source = UInput({e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE, e.BTN_SIDE, e.BTN_EXTRA],
                              e.EV_REL: [e.REL_X, e.REL_Y, e.REL_WHEEL, e.REL_HWHEEL]}, name=NAME)
        self.addCleanup(self.source.close)
        time.sleep(0.3)
        try:
            self.relay = Relay(self.source.device.path)
        except PermissionError:
            self.skipTest("no access to input devices")
        self.addCleanup(self.relay.close)
        self.assertTrue(self.relay.engage())
        time.sleep(0.3)
        paths = [p for p in list_devices() if InputDevice(p).name == NAME and p != self.source.device.path]
        self.assertEqual(len(paths), 1)
        self.sink = InputDevice(paths[0])
        self.sink.grab()
        self.addCleanup(self.sink.close)

    def send(self, *events):
        for kind, code, value in events:
            self.source.write(kind, code, value)
        self.source.syn()

    def received(self):
        self.relay.pump()
        out = []
        while (event := self.sink.read_one()) is not None:
            if event.type != e.EV_SYN:
                out.append((event.type, event.code, event.value))
        return out

    def test_relay(self):
        self.relay.block({"right"})
        move = ((e.EV_REL, e.REL_X, 5), (e.EV_REL, e.REL_Y, -2))
        self.send((e.EV_KEY, e.BTN_RIGHT, 1), *move)
        self.assertEqual(self.received(), list(move))
        self.send((e.EV_KEY, e.BTN_RIGHT, 0))
        self.assertEqual(self.received(), [])
        self.send((e.EV_KEY, e.BTN_LEFT, 1))
        self.assertEqual(self.received(), [(e.EV_KEY, e.BTN_LEFT, 1)])
        self.relay.block({"right", "middle"})
        self.send((e.EV_KEY, e.BTN_LEFT, 0))
        self.assertEqual(self.received(), [(e.EV_KEY, e.BTN_LEFT, 0)])

    def test_overflow_does_not_strand_a_button(self):
        self.send((e.EV_KEY, e.BTN_LEFT, 1))
        self.received()
        for i in range(3000):
            self.send((e.EV_REL, e.REL_X, 1 if i % 2 else -1))
        self.send((e.EV_KEY, e.BTN_LEFT, 0))
        for _ in range(5):
            self.received()
        self.assertNotIn(e.BTN_LEFT, self.sink.active_keys())

    def test_cost_per_event(self):
        total, start = 0.0, time.monotonic()
        for i in range(1000):
            self.send((e.EV_REL, e.REL_X, 1), (e.EV_REL, e.REL_Y, 1))
            t = time.perf_counter()
            self.relay.pump()
            total += time.perf_counter() - t
            if i % 20 == 0:
                self.received()
        print(f"\nrelay: {total * 1000:.0f} µs per report ({time.monotonic() - start:.2f}s)")
        self.assertLess(total / 1000, 0.0005)


if __name__ == "__main__":
    unittest.main()
