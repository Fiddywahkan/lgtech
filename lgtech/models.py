"""Known mice: which product ids they use, where each button is, and what we know about them.

``bit`` is the button's number in HID++ 0x8110. It differs between families, so
it comes from owners' reports, never from a guess about a similar mouse:

  tested      a maintainer uses this mouse with LGTECH
  confirmed   owners published this mouse's feature list, so the features LGTECH uses are there
  expected    same family and layout, but no published feature list yet

docs/compatibility.md lists the source for each row.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Control:
    id: str
    label: str
    detail: str
    bit: int
    visible: bool           # reaches the desktop as an ordinary click or scroll
    native: str             # what it does when nothing is assigned


def _c(*row):
    return Control(*row)


LEFT = _c("left", "Primary Click", "G1", 0, True, "BTN_LEFT")
RIGHT = _c("right", "Secondary Click", "G2", 1, True, "BTN_RIGHT")
MIDDLE = _c("middle", "Middle Click", "G3", 2, True, "BTN_MIDDLE")
BACK = _c("back", "Back", "G4", 3, True, "BTN_SIDE")
FORWARD = _c("forward", "Forward", "G5", 4, True, "BTN_EXTRA")
CLICKS = (LEFT, RIGHT, MIDDLE)
FIVE = CLICKS + (BACK, FORWARD)
SIX = FIVE + (_c("dpi_cycle", "DPI Cycle", "G6", 5, False, "DPI_CYCLE"),)


def _g502(forward, shift, down, up, profile, right, left):
    return CLICKS + (
        BACK,
        _c("forward", "Forward", "G5", forward, True, "BTN_EXTRA"),
        _c("dpi_shift", "DPI Shift", "G6 · Sniper", shift, False, "DPI_SHIFT"),
        _c("dpi_down", "DPI Down", "G7", down, False, "DPI_DOWN"),
        _c("dpi_up", "DPI Up", "G8", up, False, "DPI_UP"),
        _c("profile", "Profile Cycle", "G9", profile, False, "PROFILE_NEXT"),
        _c("tilt_right", "Wheel Tilt Right", "Tilt right", right, True, "WHEEL_RIGHT"),
        _c("tilt_left", "Wheel Tilt Left", "Tilt left", left, True, "WHEEL_LEFT"))


G502 = _g502(4, 5, 6, 7, 8, 9, 10)
G502X = _g502(5, 4, 10, 9, 8, 7, 6)         # same buttons, numbered differently
G402 = FIVE + (
    _c("dpi_shift", "DPI Shift", "G6 · Sniper", 5, False, "DPI_SHIFT"),
    _c("dpi_down", "DPI Down", "G7", 6, False, "DPI_DOWN"),
    _c("dpi_up", "DPI Up", "G8", 7, False, "DPI_UP"))
G604 = CLICKS + (
    _c("g4", "Thumb Button G4", "Lower row, rear", 3, False, "DPI_SHIFT"),
    _c("back", "Back", "G5 · Lower row, middle", 4, True, "BTN_SIDE"),
    _c("forward", "Forward", "G6 · Lower row, front", 5, True, "BTN_EXTRA"),
    _c("g7", "Thumb Button G7", "Upper row, rear", 6, False, "KEY_3"),
    _c("g8", "Thumb Button G8", "Upper row, middle", 7, False, "KEY_2"),
    _c("g9", "Thumb Button G9", "Upper row, front", 8, False, "KEY_1"),
    _c("dpi_down", "DPI Down", "G11", 9, False, "DPI_DOWN"),
    _c("dpi_up", "DPI Up", "G10", 10, False, "DPI_UP"),
    _c("tilt_left", "Wheel Tilt Left", "Tilt left", 11, True, "WHEEL_LEFT"),
    _c("tilt_right", "Wheel Tilt Right", "Tilt right", 12, True, "WHEEL_RIGHT"))
_RIGHT_SIDE = (
    _c("right_back", "Right Side Back", "G6", 5, True, "BTN_SIDE"),
    _c("right_forward", "Right Side Forward", "G7", 6, True, "BTN_EXTRA"))
G903 = FIVE + _RIGHT_SIDE + (
    _c("dpi_down", "DPI Down", "G8", 7, False, "DPI_DOWN"),
    _c("dpi_up", "DPI Up", "G9", 8, False, "DPI_UP"),
    _c("tilt_left", "Wheel Tilt Left", "Tilt left", 9, True, "WHEEL_LEFT"),
    _c("tilt_right", "Wheel Tilt Right", "Tilt right", 10, True, "WHEEL_RIGHT"))
GPRO_WIRELESS = (LEFT, RIGHT, MIDDLE, BACK, FORWARD,
                 _c("dpi_cycle", "DPI Cycle", "Underneath", 5, False, "DPI_CYCLE"),
                 _c("right_back", "Right Side Back", "G6", 6, True, "BTN_SIDE"),
                 _c("right_forward", "Right Side Forward", "G7", 7, True, "BTN_EXTRA"))


def _extra(bit):
    return Control(f"button{bit + 1}", f"Button {bit + 1}", f"G{bit + 1}", bit, False, "DISABLED")


@dataclass(frozen=True)
class Model:
    name: str
    ids: tuple = ()
    controls: tuple = SIX
    art: str = "g203"
    status: str = "expected"
    zones: tuple = ("Primary", "Logo")

    def fit(self, count):
        """Controls for a mouse that reports ``count`` buttons."""
        known = tuple(c for c in self.controls if c.bit < count)
        if self.status != "unknown":
            return known        # some count one more than they have (a G903 says 12)
        used = {c.bit for c in known}
        return known + tuple(_extra(b) for b in range(min(count, 16)) if b not in used)


_DPI_LOGO = ("DPI Indicators", "Logo")
MODELS = (
    Model("G502 HERO", ("c08b",), G502, "g502", "tested", _DPI_LOGO),
    Model("G502 LIGHTSPEED", ("407f", "c08d"), G502, "g502-wireless", "confirmed", _DPI_LOGO),
    Model("G502 Proteus Core", ("c07d",), G502, "g502", "confirmed", ()),
    Model("G502 Proteus Spectrum", ("c332",), G502, "g502", "confirmed", _DPI_LOGO),
    Model("G502 X", ("c099",), G502X, "g502x", "confirmed", ()),
    Model("G502 X LIGHTSPEED", ("c098", "409f"), G502X, "g502x", "confirmed", ()),
    Model("G502 X PLUS", ("c095", "4099"), G502X, "g502x", "confirmed", ("Light Strip",)),
    Model("G102 / G203", ("c084", "c092", "c09d"), art="g203"),
    Model("G302 Daedalus Prime", ("c07f",), art="g302"),
    Model("G303 Daedalus Apex", ("c080",), art="g302"),
    Model("G303 Shroud Edition", ("c097",), art="g303-shroud", zones=()),
    Model("G304 / G305", ("4074",), art="g305", status="confirmed", zones=()),
    Model("G402 Hyperion Fury", ("c07e",), G402, "g402"),
    Model("G403", ("c083", "c08f"), art="g403"),
    Model("G403 Wireless", ("c082", "405d"), art="g703"),
    Model("G603", ("406c",), art="g603", zones=()),
    Model("G604", ("4085",), G604, "g604", "confirmed", ()),
    Model("G703", ("c087", "4070", "c090", "4086"), art="g703", status="confirmed"),
    Model("G705", ("c096", "409d"), art="g705", zones=("Light Strip",)),
    Model("G900 Chaos Spectrum", ("c081", "4053"), G903, "g900"),
    Model("G903", ("c086", "4067", "c091", "4087"), G903, "g903", "confirmed"),
    Model("G Pro", ("c085", "c08c"), art="g203"),
    Model("G Pro Wireless", ("c088", "4079"), GPRO_WIRELESS, "gpro-wireless", "confirmed"),
    Model("G Pro X Superlight", ("c094", "4093"), FIVE, "superlight", "confirmed", ()),
    Model("G Pro X 2 Superlight", ("40a9", "c09b"), FIVE, "superlight", "confirmed", ()),
    Model("Pro X 2 Superstrike", ("40bd", "c0a8"), FIVE, "superlight", "confirmed", ()),
)
BY_ID = {pid: model for model in MODELS for pid in model.ids}


def lookup(product_id, name=""):
    return BY_ID.get(product_id.lower()) or Model(name or f"Logitech mouse {product_id}", status="unknown")
