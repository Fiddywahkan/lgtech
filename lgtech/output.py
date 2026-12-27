"""Virtual keyboard and mouse. Must be created inside the desktop session."""
import contextlib

from evdev import UInput, ecodes as e

from . import actions


class Output:
    def __init__(self):
        self._keyboard = self._mouse = None

    def open(self):
        """Create both devices up front; compositors need a moment before they accept keys."""
        if self._keyboard is None:
            keys = sorted({code for tag, code in e.ecodes.items() if tag.startswith("KEY_") and isinstance(code, int)
                           and tag not in ("KEY_RESERVED", "KEY_MAX", "KEY_CNT") and 0 < code < 0x100})
            self._keyboard = UInput({e.EV_KEY: keys}, name="LGTECH Virtual Keyboard", bustype=e.BUS_VIRTUAL)
        if self._mouse is None:
            self._mouse = UInput(
                {e.EV_KEY: [actions.key_code(k) for k in actions.POINTER_KEYS],
                 e.EV_REL: [e.REL_X, e.REL_Y, e.REL_WHEEL, e.REL_HWHEEL]},
                name="LGTECH Virtual Mouse", bustype=e.BUS_VIRTUAL)

    def __call__(self, key, pressed):
        device = self._mouse if key.startswith("BTN_") else self._keyboard
        if device is not None:
            device.write(e.EV_KEY, actions.key_code(key), int(pressed))
            device.syn()

    def wheel(self, x, y):
        if self._mouse is not None:
            self._mouse.write(e.EV_REL, e.REL_HWHEEL if x else e.REL_WHEEL, x or y)
            self._mouse.syn()

    def close(self):
        for device in (self._keyboard, self._mouse):
            if device is not None:
                with contextlib.suppress(OSError):
                    device.close()
        self._keyboard = self._mouse = None
