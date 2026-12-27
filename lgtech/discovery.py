"""Find Logitech HID++ mice through sysfs, wired or behind a LIGHTSPEED receiver."""
from dataclasses import dataclass
import os
from pathlib import Path
import struct

VENDOR = "046D"
LONG_REPORT = b"\x85\x11"     # HID descriptor: Report ID 0x11, the 20-byte HID++ report


@dataclass(frozen=True)
class Found:
    product: str            # "c08b"
    name: str
    hidraw: str
    pointer: str | None     # evdev node that moves the cursor
    wireless: bool
    battery: str | None     # sysfs power_supply directory


def _uevent(path):
    try:
        return dict(line.split("=", 1) for line in path.read_text().splitlines() if "=" in line)
    except (OSError, UnicodeDecodeError):
        return {}


def _usb_device(node):
    for parent in (node, *node.parents):
        if (parent / "idVendor").is_file():
            return parent
    return None


def _paired(node):
    """True for input devices that belong to a mouse behind a receiver."""
    return sum(1 for p in node.parents if "HID_ID" in _uevent(p / "uevent")) > 1


def _is_pointer(event):
    try:
        rel = int((event / "device/capabilities/rel").read_text().split()[-1], 16)
        keys = (event / "device/capabilities/key").read_text().split()
    except (OSError, ValueError, IndexError):
        return False
    # Words are native longs, most significant first; BTN_LEFT is 0x110.
    word, bit = divmod(0x110, struct.calcsize("P") * 8)
    has_left = len(keys) > word and bool(int(keys[-1 - word], 16) >> bit & 1)
    return rel & 3 == 3 and has_left


def discover(sysfs="/sys", devfs="/dev"):
    """All candidate mice. Reads sysfs only; never opens a device."""
    sysfs, devfs = Path(sysfs), Path(devfs)
    events = [(e.resolve(), e.name) for e in sorted((sysfs / "class/input").glob("event*"), key=lambda p: len(p.name))]
    found = []
    for entry in sorted((sysfs / "class/hidraw").glob("hidraw*"), key=lambda p: int(p.name[6:])):
        hid = (entry / "device").resolve()
        info = _uevent(hid / "uevent")
        parts = info.get("HID_ID", "").split(":")
        if len(parts) != 3 or parts[1][-4:].upper() != VENDOR:
            continue
        try:
            if LONG_REPORT not in (hid / "report_descriptor").read_bytes():
                continue
        except OSError:
            continue
        # A paired wireless mouse is a HID child of its receiver's HID device.
        wireless = _uevent(hid.parent / "uevent").get("HID_ID") is not None
        root = hid if wireless else _usb_device(hid)
        pointer = next((name for node, name in events
                        if root and root in node.parents and _paired(node) == wireless
                        and _is_pointer(sysfs / "class/input" / name)), None)
        if pointer is None:
            continue    # a keyboard, a headset, or a receiver's own interface
        battery = next(iter(sorted(hid.glob("power_supply/*"))), None)
        found.append(Found(parts[2][-4:].lower(), info.get("HID_NAME", "").removeprefix("Logitech ").strip(),
                           str(devfs / entry.name), str(devfs / "input" / pointer), wireless,
                           str(battery) if battery else None))
    return sorted(found, key=lambda f: f.wireless)      # a plugged-in cable wins over the receiver


def read_battery(directory):
    """(percent or None, charging) from the kernel's own HID++ battery driver."""
    base = Path(directory)
    try:
        percent = int((base / "capacity").read_text())
    except (OSError, ValueError):
        percent = None
    try:
        charging = (base / "status").read_text().strip() in ("Charging", "Full")
    except OSError:
        charging = False
    return percent, charging


def access(found):
    """Permission check for the setup screen and ``lgtech doctor``."""
    can = lambda path: bool(path) and os.access(path, os.R_OK | os.W_OK)
    return {"hidraw": can(found.hidraw), "pointer": can(found.pointer), "uinput": can("/dev/uinput")}
