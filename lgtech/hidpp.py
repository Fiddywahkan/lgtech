"""HID++ 2.0 over hidraw: only the calls LGTECH needs, all of them volatile.

Nothing in this file writes the mouse's onboard memory. Every setting made
here is gone after the mouse is unplugged or power-cycled.

All I/O happens on the calling thread. See docs/protocol.md for wire formats.
"""
from collections import deque
import os
import select
import time

SHORT, LONG = 0x10, 0x11
SELF_INDEX = 0xFF            # the kernel rewrites this for mice behind a receiver

ROOT = 0x0000
WIRELESS_STATUS = 0x1D4B
DPI = 0x2201
DPI_EXTENDED = 0x2202
RATE = 0x8060
RATE_EXTENDED = 0x8061
LEDS = 0x8070
RGB = 0x8071                 # the newer lighting feature: G502 X PLUS, G705
ONBOARD = 0x8100
SPY = 0x8110

MODE_ONBOARD, MODE_HOST = 1, 2

ERRORS = {1: "unknown error", 2: "invalid argument", 3: "out of range", 4: "hardware error", 5: "not allowed",
          6: "invalid feature index", 7: "unsupported function", 8: "device busy", 9: "unsupported"}
EFFECTS = {"off": 0x0000, "fixed": 0x0001, "cycle": 0x0003, "breathing": 0x000A}
_RATES = {8: 125, 4: 250, 2: 500, 1: 1000}                       # 0x8060, interval in ms
_RATES_EXTENDED = (125, 250, 500, 1000, 2000, 4000, 8000)        # 0x8061, by index

_NO_REPLY = 0x0C
_SWIDS = (0x03, 0x05, 0x06, 0x09, 0x0E)   # avoid 1 and 8, used by libratbag and Solaar tools


class HidppError(RuntimeError):
    """Base for all HID++ failures; messages are fit to show."""


class Timeout(HidppError):
    pass


class Unsupported(HidppError):
    pass


class DeviceError(HidppError):
    def __init__(self, code):
        self.code = code
        super().__init__(f"The mouse refused the request ({ERRORS.get(code, f'error {code}')}).")


def _u16(data, at=0):
    if len(data) < at + 2:
        raise HidppError("The mouse sent a truncated reply.")
    return data[at] << 8 | data[at + 1]


def parse_dpi_list(data):
    """(minimum, maximum, step) from a 0x2201/0x2202 DPI list; ranges are lo, 0xE000|step, hi."""
    values, step = [], None
    for at in range(0, len(data) - 1, 2):
        value = _u16(data, at)
        if value == 0:
            break
        if value >> 13 == 7:
            step = min(step or 0xFFFF, value & 0x1FFF)
        else:
            values.append(value)
    if not values:
        raise HidppError("The mouse sent no DPI range.")
    if not step:
        ordered = sorted(set(values))
        step = min((b - a for a, b in zip(ordered, ordered[1:])), default=50)
    return min(values), max(values), step


class Mouse:
    def __init__(self, path, *, wireless=False, timeout=1.0):
        self._fd = path if isinstance(path, int) else os.open(path, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
        self._timeout = timeout
        self._replies = {SELF_INDEX} | (set(range(1, 7)) if wireless else set())
        self._features = {ROOT: 0}
        self._swid = 0
        self._masks = deque()
        self._spying = False
        self._leds_owned = False
        self._effects = {}
        self._shown = {}        # zone -> effect number last written
        self.woke = False       # a wireless mouse came back and lost its volatile state

    def fileno(self):
        return self._fd

    def close(self):
        """Close the descriptor. Undoing settings is the caller's job."""
        if self._fd is not None:
            fd, self._fd = self._fd, None
            os.close(fd)

    # -- transport
    def _write(self, feature, function, params, swid):
        params = bytes(params)
        size = 7 if len(params) <= 3 else 20
        if len(params) > 16:
            raise ValueError("HID++ request too long")
        frame = bytes((SHORT if size == 7 else LONG, SELF_INDEX, feature, function << 4 | swid)) + params
        try:
            written = os.write(self._fd, frame.ljust(size, b"\0"))
        except OSError as exc:
            raise HidppError(f"Could not reach the mouse ({exc.strerror}).") from exc
        if written != size:
            raise HidppError("Could not send a full request to the mouse.")

    def _read(self):
        """One HID++ frame as (feature, address, payload); None if nothing usable is queued."""
        try:
            data = os.read(self._fd, 64)
        except BlockingIOError:
            return None
        except OSError as exc:
            raise HidppError("Mouse disconnected.") from exc
        if not data:
            raise HidppError("Mouse disconnected.")
        if data[0] not in (SHORT, LONG) or len(data) < 7 or data[1] not in self._replies:
            return ()           # keyboard reports share this interface
        return data[2], data[3], data[4:]

    def _event(self, frame):
        feature, address, payload = frame
        if address != 0:
            return
        if self._spying and feature == self._features.get(SPY) and len(payload) >= 2:
            self._masks.append(_u16(payload))
        elif feature and feature == self._features.get(WIRELESS_STATUS):
            self.woke = True

    def _call_index(self, feature, function, params=b""):
        swid = _SWIDS[self._swid]
        self._swid = (self._swid + 1) % len(_SWIDS)
        address = function << 4 | swid
        self._write(feature, function, params, swid)
        deadline = time.monotonic() + self._timeout
        while True:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([self._fd], [], [], left)[0]:
                raise Timeout("The mouse did not answer. It may be asleep or in use by another program.")
            frame = self._read()
            if not frame:
                continue
            got, sub, payload = frame
            if got in (0xFF, 0x8F) and sub == feature and payload[0] == address:
                raise DeviceError(payload[1])
            if got == feature and sub == address:
                return payload
            self._event(frame)

    def index(self, feature):
        if feature not in self._features:
            self._features[feature] = self._call_index(0, 0, feature.to_bytes(2, "big"))[0]
        if feature != ROOT and not self._features[feature]:
            raise Unsupported(f"This mouse has no HID++ feature {feature:#06x}.")
        return self._features[feature]

    def has(self, feature):
        try:
            return bool(self.index(feature)) or feature == ROOT
        except (Unsupported, DeviceError):
            return False

    def call(self, feature, function, params=b""):
        return self._call_index(self.index(feature), function, params)

    def post(self, feature, function, params=b""):
        """Send without waiting. Its own software id keeps the late reply from being mistaken for another."""
        self._write(self.index(feature), function, params, _NO_REPLY)

    # -- button spy
    def button_count(self):
        return min(self.call(SPY, 0)[0], 16)

    def start_spy(self):
        self.index(SPY)
        self.has(WIRELESS_STATUS)
        self._masks.clear()
        self._spying = True
        try:
            self.call(SPY, 1)
        except HidppError:
            self._spying = False
            raise

    def stop_spy(self):
        if self._spying:
            self._spying = False
            self.call(SPY, 2)

    def masks(self):
        """Button states received since the last call, oldest first."""
        while (frame := self._read()) is not None:
            if frame:
                self._event(frame)
        out = list(self._masks)
        self._masks.clear()
        return out

    def mapping(self):
        return list(self.call(SPY, 3)[:self.button_count()])

    def set_mapping(self, mapping):
        self.call(SPY, 4, bytes(mapping).ljust(16, b"\0"))
        return self.mapping()

    # -- onboard profile engine (state only, never its memory)
    def mode(self):
        return self.call(ONBOARD, 2)[0] if self.has(ONBOARD) else None

    def set_mode(self, mode):
        self.call(ONBOARD, 1, (mode,))
        return self.mode()

    def slot(self):
        return _u16(self.call(ONBOARD, 4))

    def set_slot(self, sector):
        self.call(ONBOARD, 3, sector.to_bytes(2, "big"))

    # -- sensitivity
    def _dpi_feature(self):
        return DPI if self.has(DPI) else DPI_EXTENDED

    def dpi_range(self):
        if self._dpi_feature() == DPI:
            return parse_dpi_list(self.call(DPI, 1, b"\0")[1:])
        data = b""
        for page in range(16):
            data += self.call(DPI_EXTENDED, 2, bytes((0, 0, page)))[3:]
            if data[-2:] == b"\0\0":
                break
        return parse_dpi_list(data)

    def dpi(self):
        extended = self._dpi_feature() == DPI_EXTENDED
        reply = self.call(DPI_EXTENDED, 5, b"\0") if extended else self.call(DPI, 2, b"\0")
        return _u16(reply, 1) or _u16(reply, 3)

    def set_dpi(self, dpi, wait=True):
        value = dpi.to_bytes(2, "big")
        if self._dpi_feature() == DPI:
            args = (DPI, 3, b"\0" + value)
        else:
            now = self.call(DPI_EXTENDED, 5, b"\0")     # keep the lift-off distance
            has_y = _u16(now, 5) or _u16(now, 7)
            args = (DPI_EXTENDED, 6, b"\0" + value + (value if has_y else b"\0\0") + now[9:10])
        if not wait:
            self.post(*args)
            return dpi
        self.call(*args)
        return self.dpi()

    # -- report rate (needs host mode)
    def rates(self):
        if self.has(RATE):
            flags = self.call(RATE, 0)[0]
            return sorted(hz for ms, hz in _RATES.items() if flags >> (ms - 1) & 1)
        if self.has(RATE_EXTENDED):
            flags = _u16(self.call(RATE_EXTENDED, 1))
            return [hz for i, hz in enumerate(_RATES_EXTENDED) if flags >> i & 1]
        return []

    def rate(self):
        if self.has(RATE):
            return round(1000 / (self.call(RATE, 1)[0] or 1))
        value = self.call(RATE_EXTENDED, 2)[0]
        return _RATES_EXTENDED[value] if value < len(_RATES_EXTENDED) else None

    def set_rate(self, hz):
        if self.has(RATE):
            self.call(RATE, 2, (round(1000 / hz),))
        else:
            self.call(RATE_EXTENDED, 3, (_RATES_EXTENDED.index(hz),))
        return self.rate()

    # -- lighting (0x8070, or 0x8071 on newer mice)
    def zone_count(self):
        if self.has(LEDS):
            return min(self.call(LEDS, 0)[0], 8)
        return min(self.call(RGB, 0, b"\xff\xff\0")[2], 8) if self.has(RGB) else 0

    def _effect(self, zone, effect):
        if zone not in self._effects:
            table = {}
            old = self.has(LEDS)
            count = self.call(LEDS, 1, (zone,))[3] if old else self.call(RGB, 0, (zone, 0xFF, 0))[4]
            for i in range(min(count, 32)):
                reply = self.call(LEDS, 2, (zone, i)) if old else self.call(RGB, 0, (zone, i, 0))
                table[_u16(reply, 2)] = i
            self._effects[zone] = table
        if effect not in self._effects[zone]:
            raise Unsupported("This light does not support that effect.")
        return self._effects[zone][effect]

    def set_zone(self, zone, mode, color, period_ms, brightness):
        index = self._effect(zone, EFFECTS[mode])
        rgb = bytes.fromhex(color.lstrip("#"))
        period = period_ms.to_bytes(2, "big")
        old = self.has(LEDS)
        if mode == "fixed":
            params = bytes(c * brightness // 100 for c in rgb) + (b"\x02" if old else b"")
        elif mode == "breathing":
            params = rgb + period + b"\0" + bytes((brightness,))
        elif mode == "cycle":
            params = bytes(5) + period + bytes((brightness,))
        else:
            params = b""
        self.claim_leds()
        if old:     # The trailing persistence byte stays 0: RAM only.
            self.call(LEDS, 3, bytes((zone, index)) + params.ljust(11, b"\0"))
        else:
            self.call(RGB, 1, bytes((zone, index)) + params.ljust(10, b"\0") + b"\x01")
        self._shown[zone] = index

    def claim_leds(self, again=False):
        """Take the lights over from the firmware, which would otherwise repaint them."""
        if again or not self._leds_owned:
            self.call(LEDS, 8, b"\x01\x01") if self.has(LEDS) else self.call(RGB, 5, b"\x01\x03\x04")
            self._leds_owned = True

    def leds_intact(self):
        """False if the firmware took the lights back; None if this mouse cannot say."""
        if not self._leds_owned or not self.has(LEDS):
            return None
        try:
            return self.call(LEDS, 7)[0] == 1 and all(
                self.call(LEDS, 14, (zone,))[1] == index for zone, index in self._shown.items())
        except DeviceError:
            return None

    def release_leds(self):
        if self._leds_owned:
            self._leds_owned = False
            self._shown.clear()
            self.call(LEDS, 8, b"\0\0") if self.has(LEDS) else self.call(RGB, 5, b"\x01\0\0")

    # -- diagnostics
    def feature_table(self):
        """[(feature id, version)] for compatibility reports. Read-only."""
        count = self.call(0x0001, 0)[0]
        out = []
        for i in range(1, count + 1):
            reply = self.call(0x0001, 1, (i,))
            out.append((_u16(reply), reply[3]))
        return out
