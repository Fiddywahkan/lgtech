"""Simulated mice, a G502 HERO by default: HID++ over a socketpair, with the firmware's own habits.

Behaviour follows the published c08b notes: in onboard mode the DPI and
profile buttons act by themselves, the button map is ignored and report rate
is refused; in host mode none of that happens. Using a DPI or profile button,
or setting the DPI, makes it take the lights back and paint an indicator, and
its stored lighting again a moment later. ``FakeMouse.of(model)`` is any other
mouse from the model table, with the features its owners have published.
"""
import contextlib
import os
import socket
import threading
import time

from lgtech import models
from lgtech.discovery import Found

FEATURES = [0x0000, 0x0001, 0x8070, 0x0003, 0x0005, 0x2201, 0x8060, 0x8100, 0x8110]
EFFECTS = [0x0000, 0x0001, 0x000A, 0x0003]
FIRMWARE_LIGHT = bytes((9,))     # what the firmware paints
INDICATOR = 0.25                # seconds until it paints its stored lighting (about 3 on a real mouse)
FOUND = Found("c08b", "G502 HERO", "/dev/null", "/dev/null", False, None)


class FakeMouse:
    def __init__(self, features=FEATURES, silent=False, model=None, strict_map=False):
        self.model = model or models.BY_ID["c08b"]
        self.bits = {c.id: c.bit for c in self.model.controls}
        self.native = {c.bit: c.native for c in self.model.controls}
        self.count = len(self.bits) + (self.model.art in ("g900", "g903"))      # these count one too many
        self.features, self.silent, self.strict_map = features, silent, strict_map
        self.lights = 2 if model is None else len(self.model.zones)
        self.host, self.device = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.host.setblocking(False)
        self.mode, self.slot, self.rate = 1, 1, 1
        self.slots = [800, 1200, 2400]
        self.dpi, self.level = 1200, 1
        self.map = list(range(1, self.count + 1))
        self.spying = False
        self.mask = 0
        self.leds, self.led_control = {}, 0
        self.log = []
        self.lock = threading.Lock()
        threading.Thread(target=self._serve, daemon=True).start()

    @classmethod
    def of(cls, model):
        x_family, new = model.art == "g502x", "X 2" in model.name
        lights = [] if not model.zones else [0x8071] if model.zones == ("Light Strip",) else [0x8070]
        return cls([0x0000, 0x0001, *lights, 0x2202 if new else 0x2201, 0x8061 if new else 0x8060, 0x8100, 0x8110],
                   model=model, strict_map=x_family)

    def found(self):
        return Found(self.model.ids[0], self.model.name, "/dev/null", "/dev/null", False, None)

    def open(self, path=None, wireless=False):
        from lgtech.hidpp import Mouse
        return Mouse(os.dup(self.host.fileno()), wireless=wireless, timeout=0.5)

    def press(self, *controls):
        self._set(self.mask | sum(1 << self.bits[c] for c in controls))

    def release(self, *controls):
        self._set(self.mask & ~sum(1 << self.bits[c] for c in controls))

    def _set(self, mask):
        with self.lock:
            fresh, gone = mask & ~self.mask, self.mask & ~mask
            self.mask = mask
            if self.mode == 1:
                for bit, native in self.native.items():
                    if (fresh | gone) >> bit & 1:
                        self._act(native, bool(fresh >> bit & 1))
            if self.spying:
                self._send(self.features.index(0x8110), 0, mask.to_bytes(2, "big"))

    def _act(self, native, down):
        if native in ("DPI_UP", "DPI_DOWN") and down:
            self.level = max(0, min(2, self.level + (1 if native == "DPI_UP" else -1)))
            self.dpi = self.slots[self.level]
        elif native == "DPI_CYCLE" and down:
            self.level = (self.level + 1) % 3
            self.dpi = self.slots[self.level]
        elif native == "DPI_SHIFT":
            self.dpi = 400 if down else self.slots[self.level]
        elif native == "PROFILE_NEXT" and down:
            self.slot = self.slot % 5 + 1
            self.dpi = 1000 + self.slot
        else:
            return
        self._indicate()

    def _indicate(self):
        def paint():
            if self.leds:
                self.leds, self.led_control = dict.fromkeys(self.leds, FIRMWARE_LIGHT), 0
        paint()
        threading.Timer(INDICATOR, paint).start()

    def unplug(self):
        self.device.close()

    def _send(self, index, address, payload=b""):
        with contextlib.suppress(OSError):
            self.device.send((bytes((0x11, 0xFF, index, address)) + bytes(payload)).ljust(20, b"\0"))

    def _serve(self):
        while True:
            try:
                data = self.device.recv(64)
            except OSError:
                return
            if not data:
                return
            assert (data[0], len(data)) in ((0x10, 7), (0x11, 20)), data.hex()
            if self.silent:
                continue
            with self.lock:
                index, address, args = data[2], data[3], data[4:]
                feature = self.features[index]
                self.log.append((feature, address >> 4, args))
                try:
                    reply = self._answer(feature, address >> 4, args)
                except ValueError as exc:
                    self._send(0xFF, index, bytes((address, exc.args[0])))
                else:
                    self._send(index, address, reply or b"")

    def _answer(self, feature, function, a):
        if feature == 0x0000:
            wanted = a[0] << 8 | a[1]
            return bytes((self.features.index(wanted) if wanted in self.features else 0,))
        if feature == 0x0001:
            return bytes((len(self.features) - 1,)) if function == 0 else self.features[a[0]].to_bytes(2, "big")
        if feature == 0x8110:
            if function == 0:
                return bytes((self.count,))
            if function in (1, 2):
                self.spying = function == 1
            elif function == 3:
                return bytes(self.map)
            elif function == 4:
                if self.strict_map and self.mode == 1:
                    raise ValueError(5)
                self.map = list(a[:self.count])
        elif feature == 0x8100:
            if function == 1:
                self.mode = a[0]
                if self.mode == 1:
                    self.dpi, self.rate = self.slots[self.level], 1
            elif function == 2:
                return bytes((self.mode,))
            elif function == 3:
                if self.mode == 2:
                    raise ValueError(2)
                self.slot = a[0] << 8 | a[1]
            elif function == 4:
                return self.slot.to_bytes(2, "big")
        elif feature == 0x2201:
            if function == 1:
                return b"\0" + (100).to_bytes(2, "big") + (0xE000 | 50).to_bytes(2, "big") + (25600).to_bytes(2, "big")
            if function == 2:
                return b"\0" + self.dpi.to_bytes(2, "big") + (1000).to_bytes(2, "big")
            if function == 3:
                self.dpi = a[1] << 8 | a[2]
                if self.mode == 1:
                    self._indicate()
        elif feature == 0x2202:
            if function == 2:
                return bytes((0, 0, a[2])) + b"".join(v.to_bytes(2, "big") for v in (100, 0xE001, 32000, 0))
            if function == 5:
                return b"\0" + b"".join(v.to_bytes(2, "big") for v in (self.dpi, 800, self.dpi, 800)) + b"\1"
            if function == 6:
                assert a[5] == 1, "lift-off distance changed"
                self.dpi = a[1] << 8 | a[2]
                if self.mode == 1:
                    self._indicate()
        elif feature == 0x8061:
            if function == 1:
                return (0b1111111).to_bytes(2, "big")
            if function == 2:
                return bytes((self.rate,))
            if self.mode == 1:
                raise ValueError(2)
            self.rate = a[0]
        elif feature == 0x8060:
            if function == 0:
                return bytes((0b10001011,))
            if function == 1:
                return bytes((self.rate,))
            if self.mode == 1:
                raise ValueError(2)
            self.rate = a[0]
        elif feature == 0x8070:
            if function == 0:
                return bytes((self.lights,))
            if function == 1:
                return bytes((a[0], 0, a[0] + 1, len(EFFECTS)))
            if function == 2:
                return bytes((a[0], a[1])) + EFFECTS[a[1]].to_bytes(2, "big")
            if function == 3:
                assert self.led_control == 1
                self.leds[a[0]] = bytes(a[1:13])
            if function == 7:
                return bytes((self.led_control, 1))
            if function == 14:
                return bytes((a[0],)) + self.leds.get(a[0], b"")
            if function == 8:
                self.led_control = a[0]
        elif feature == 0x8071:
            if function == 0:
                if a[0] == 0xFF:
                    return bytes((0xFF, 0xFF, self.lights))
                if a[1] == 0xFF:
                    return bytes((a[0], 0xFF, 0, 1, len(EFFECTS)))
                return bytes((a[0], a[1])) + EFFECTS[a[1]].to_bytes(2, "big")
            if function == 1:
                if not self.led_control:
                    raise ValueError(5)
                assert a[12] == 1
                self.leds[a[0]] = bytes(a[1:12])
            if function == 5:
                self.led_control = int(a[1] == 3)
        return None


class FakeOutput:
    def __init__(self):
        self.log = []
        self.held = set()

    def open(self):
        pass

    def close(self):
        pass

    def __call__(self, key, pressed):
        assert (key in self.held) != pressed, f"unbalanced {key}"
        (self.held.add if pressed else self.held.discard)(key)
        self.log.append(("+" if pressed else "-") + key.split("_", 1)[1])

    def wheel(self, x, y):
        self.log.append(f"wheel{x:+d}{y:+d}")


class FakeRelay:
    active = False
    last = None

    def __init__(self, path):
        FakeRelay.last = self
        self.blocked, self.closed, self.pressed = frozenset(), False, []
        self.r, self.w = os.pipe()

    def fileno(self):
        return self.r

    def engage(self):
        self.active = True
        return True

    def block(self, controls):
        self.blocked = controls

    def pump(self):
        pass

    def hits(self):
        out, self.pressed = self.pressed, []
        return out

    def close(self):
        self.closed = True
        os.close(self.r)
        os.close(self.w)


def until(check, timeout=3, what="condition"):
    deadline = time.monotonic() + timeout
    while not check():
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(0.002)
