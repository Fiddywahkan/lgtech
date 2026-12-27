"""Hides chosen buttons from the desktop, for mice left in onboard mode.

The physical pointer is grabbed and re-emitted through an identical virtual
one, minus the blocked buttons. The kernel drops the grab if this process
dies, so a crash always gives the real mouse back.
"""
import contextlib

from evdev import InputDevice, UInput, ecodes as e

CODES = {
    "left": {e.BTN_LEFT}, "right": {e.BTN_RIGHT}, "middle": {e.BTN_MIDDLE},
    "back": {e.BTN_SIDE, e.BTN_BACK}, "forward": {e.BTN_EXTRA, e.BTN_FORWARD},
}
TILT = {e.REL_HWHEEL, e.REL_HWHEEL_HI_RES}
# Ambidextrous mice send the same click from both sides.
CODES |= {"right_back": CODES["back"], "right_forward": CODES["forward"]}
BLOCKABLE = frozenset(CODES) | {"tilt_left", "tilt_right"}


class Filter:
    """Decides which events pass. Tracks forwarded presses so none get stuck."""

    def __init__(self):
        self.codes = set()
        self.tilts = set()
        self.down = set()
        self.controls = frozenset()
        self.hits = []          # (control, pressed) for blocked buttons, oldest first

    def block(self, controls):
        """Update the blocked set; returns button codes that must be released now."""
        self.controls = frozenset(controls)
        self.codes = set().union(*(CODES[c] for c in controls if c in CODES))
        self.tilts = {sign for c, sign in (("tilt_left", -1), ("tilt_right", 1)) if c in controls}
        stuck = self.down & self.codes
        self.down -= stuck
        return stuck

    def _hit(self, kind, code, value):
        for control in sorted(self.controls):
            if kind == e.EV_KEY and code in CODES.get(control, ()):
                if value != 2:
                    self.hits.append((control, bool(value)))
                return
        if kind == e.EV_REL and code == e.REL_HWHEEL:
            self.hits += [("tilt_right" if value > 0 else "tilt_left", down) for down in (True, False)]

    def passes(self, kind, code, value):
        if kind == e.EV_KEY:
            if value == 0:
                if code in self.down:
                    self.down.discard(code)
                    return True
                if code in self.codes:
                    self._hit(kind, code, 0)
                return False
            if code in self.codes:
                self._hit(kind, code, value)
                return False
            self.down.add(code)
        elif kind == e.EV_REL and code in TILT and value:
            if (1 if value > 0 else -1) in self.tilts:
                self._hit(kind, code, value)
                return False
        return True


class Relay:
    def __init__(self, path):
        self.filter = Filter()
        self._out = None
        self.active = self._dropped = False
        self._in = InputDevice(path)
        try:
            caps = self._in.capabilities()
            if e.BTN_LEFT not in caps.get(e.EV_KEY, ()) or e.REL_X not in caps.get(e.EV_REL, ()):
                raise RuntimeError("The mouse pointer device could not be identified.")
            info = self._in.info
            # Same name and ids as the real mouse, so desktop pointer settings
            # (acceleration, speed) keep applying to it.
            self._out = UInput({k: caps[k] for k in (e.EV_KEY, e.EV_REL, e.EV_MSC) if k in caps}, name=self._in.name,
                               vendor=info.vendor, product=info.product, version=info.version, bustype=info.bustype)
        except BaseException:
            self.close()
            raise

    def fileno(self):
        return self._in.fd

    def hits(self):
        """Presses of blocked buttons since the last call."""
        out, self.filter.hits = self.filter.hits, []
        return out

    def engage(self):
        """Take over once no button is held; grabbing mid-click would strand it. True when active."""
        if not self.active and not self._in.active_keys():
            self._in.grab()
            # The desktop already has whatever was queued before the grab; do not repeat it.
            with contextlib.suppress(BlockingIOError):
                for _ in self._in.read():
                    pass
            if self._in.active_keys():      # pressed in that very moment: let it finish first
                self._in.ungrab()
            else:
                self.active = True
        return self.active

    def block(self, controls):
        self._release(self.filter.block(controls))

    def _release(self, codes):
        for code in codes:
            self._out.write(e.EV_KEY, code, 0)
        if codes:
            self._out.syn()

    def pump(self):
        try:
            events = list(self._in.read())
        except BlockingIOError:
            return
        if not self.active:
            return
        for event in events:
            if event.type == e.EV_SYN and event.code == e.SYN_DROPPED:
                self._dropped = True
            elif self._dropped:             # the kernel overflowed: skip to the next full report
                if event.type == e.EV_SYN and event.code == e.SYN_REPORT:
                    self._dropped = False
                    self._resync()
            elif self.filter.passes(event.type, event.code, event.value):
                self._out.write(event.type, event.code, event.value)

    def _resync(self):
        now = set(self._in.active_keys())
        for code in self.filter.down - now:
            self.filter.passes(e.EV_KEY, code, 0)
            self._out.write(e.EV_KEY, code, 0)
        for code in now - self.filter.down:
            if self.filter.passes(e.EV_KEY, code, 1):
                self._out.write(e.EV_KEY, code, 1)
        self._out.syn()

    def close(self):
        if self.active:
            self.active = False
            with contextlib.suppress(OSError):
                self._in.ungrab()
        for device in (self._out, self._in):
            if device is not None:
                with contextlib.suppress(OSError):
                    device.close()
        self._out = None
