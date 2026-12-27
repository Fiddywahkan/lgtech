"""Everything a mouse button can be assigned to.

A binding is a short string, so profiles stay readable JSON:

    KEY_F                   one key
    KEY_LEFTCTRL+KEY_C      a shortcut (held for as long as the button is)
    BTN_RIGHT               a mouse button
    @Name                   a macro from the library
    DPI_UP, G_SHIFT, ...    an LGTECH function (see SPECIAL)

No binding at all means the button keeps its normal function.
"""
import re

from evdev import ecodes

MAX_CHORD = 5

SPECIAL = {
    "DPI_UP": "DPI Up",
    "DPI_DOWN": "DPI Down",
    "DPI_CYCLE": "DPI Cycle",
    "DPI_SHIFT": "DPI Shift (hold)",
    "DPI_DEFAULT": "DPI Default",
    "G_SHIFT": "G-Shift (hold)",
    "PROFILE_NEXT": "Next Profile",
    "PROFILE_PREV": "Previous Profile",
    "LIGHTS_TOGGLE": "Lighting On / Off",
    "WHEEL_UP": "Scroll Up",
    "WHEEL_DOWN": "Scroll Down",
    "WHEEL_LEFT": "Scroll Left",
    "WHEEL_RIGHT": "Scroll Right",
    "DISABLED": "Disabled",
}
WHEELS = {"WHEEL_UP": (0, 1), "WHEEL_DOWN": (0, -1), "WHEEL_LEFT": (-1, 0), "WHEEL_RIGHT": (1, 0)}

POINTER_KEYS = {
    "BTN_LEFT": "Primary Click",
    "BTN_RIGHT": "Secondary Click",
    "BTN_MIDDLE": "Middle Click",
    "BTN_SIDE": "Back",
    "BTN_EXTRA": "Forward",
    "BTN_FORWARD": "Mouse Button 6",
    "BTN_BACK": "Mouse Button 7",
    "BTN_TASK": "Mouse Button 8",
}

# (group, title, binding)
COMMANDS = [
    ("Editing", "Copy", "KEY_LEFTCTRL+KEY_C"),
    ("Editing", "Paste", "KEY_LEFTCTRL+KEY_V"),
    ("Editing", "Cut", "KEY_LEFTCTRL+KEY_X"),
    ("Editing", "Undo", "KEY_LEFTCTRL+KEY_Z"),
    ("Editing", "Redo", "KEY_LEFTCTRL+KEY_LEFTSHIFT+KEY_Z"),
    ("Editing", "Select All", "KEY_LEFTCTRL+KEY_A"),
    ("Editing", "Find", "KEY_LEFTCTRL+KEY_F"),
    ("Editing", "Save", "KEY_LEFTCTRL+KEY_S"),
    ("Editing", "Print", "KEY_LEFTCTRL+KEY_P"),
    ("Browser", "New Tab", "KEY_LEFTCTRL+KEY_T"),
    ("Browser", "Close Tab", "KEY_LEFTCTRL+KEY_W"),
    ("Browser", "Reopen Closed Tab", "KEY_LEFTCTRL+KEY_LEFTSHIFT+KEY_T"),
    ("Browser", "Next Tab", "KEY_LEFTCTRL+KEY_TAB"),
    ("Browser", "Previous Tab", "KEY_LEFTCTRL+KEY_LEFTSHIFT+KEY_TAB"),
    ("Browser", "Refresh", "KEY_F5"),
    ("Browser", "Full Screen", "KEY_F11"),
    ("Browser", "Zoom In", "KEY_LEFTCTRL+KEY_EQUAL"),
    ("Browser", "Zoom Out", "KEY_LEFTCTRL+KEY_MINUS"),
    ("Windows", "Switch Window", "KEY_LEFTALT+KEY_TAB"),
    ("Windows", "Close Window", "KEY_LEFTALT+KEY_F4"),
    ("Windows", "Application Menu", "KEY_LEFTMETA"),
]
ACTIONS = [
    ("Media", "Play / Pause", "KEY_PLAYPAUSE"),
    ("Media", "Next Track", "KEY_NEXTSONG"),
    ("Media", "Previous Track", "KEY_PREVIOUSSONG"),
    ("Media", "Stop", "KEY_STOPCD"),
    ("Media", "Volume Up", "KEY_VOLUMEUP"),
    ("Media", "Volume Down", "KEY_VOLUMEDOWN"),
    ("Media", "Mute", "KEY_MUTE"),
    ("Media", "Mute Microphone", "KEY_MICMUTE"),
    ("Desktop", "Screenshot", "KEY_SYSRQ"),
    ("Desktop", "Lock Screen", "KEY_LEFTMETA+KEY_L"),
    ("Desktop", "Calculator", "KEY_CALC"),
    ("Desktop", "File Manager", "KEY_FILE"),
    ("Desktop", "Web Browser", "KEY_WWW"),
    ("Desktop", "Mail", "KEY_MAIL"),
    ("Desktop", "Brightness Up", "KEY_BRIGHTNESSUP"),
    ("Desktop", "Brightness Down", "KEY_BRIGHTNESSDOWN"),
]
SYSTEM = (
    [("Mouse", title, code) for code, title in POINTER_KEYS.items()]
    + [("Mouse", SPECIAL[k], k) for k in WHEELS]
    + [("Sensitivity", SPECIAL[k], k) for k in ("DPI_UP", "DPI_DOWN", "DPI_CYCLE", "DPI_SHIFT", "DPI_DEFAULT")]
    + [("LGTECH", SPECIAL[k], k) for k in ("G_SHIFT", "PROFILE_NEXT", "PROFILE_PREV", "LIGHTS_TOGGLE", "DISABLED")]
)

_LABELS = {
    "LEFTCTRL": "Ctrl", "RIGHTCTRL": "Right Ctrl", "LEFTALT": "Alt", "RIGHTALT": "Right Alt",
    "LEFTSHIFT": "Shift", "RIGHTSHIFT": "Right Shift", "LEFTMETA": "Super", "RIGHTMETA": "Right Super",
    "ESC": "Escape", "MINUS": "-", "EQUAL": "=", "LEFTBRACE": "[", "RIGHTBRACE": "]", "BACKSLASH": "\\",
    "SEMICOLON": ";", "APOSTROPHE": "'", "GRAVE": "`", "COMMA": ",", "DOT": ".", "SLASH": "/",
    "CAPSLOCK": "Caps Lock", "NUMLOCK": "Num Lock", "SCROLLLOCK": "Scroll Lock", "SYSRQ": "Print Screen",
    "PAGEUP": "Page Up", "PAGEDOWN": "Page Down", "COMPOSE": "Menu", "102ND": "ISO Key (<>)",
    "KPASTERISK": "Num *", "KPPLUS": "Num +", "KPMINUS": "Num -", "KPSLASH": "Num /", "KPDOT": "Num .",
    "KPENTER": "Num Enter", "PLAYPAUSE": "Play / Pause", "NEXTSONG": "Next Track",
    "PREVIOUSSONG": "Previous Track", "STOPCD": "Stop", "VOLUMEUP": "Volume Up",
    "VOLUMEDOWN": "Volume Down", "MICMUTE": "Mute Microphone", "CALC": "Calculator", "FILE": "File Manager",
    "WWW": "Web Browser", "BRIGHTNESSUP": "Brightness Up", "BRIGHTNESSDOWN": "Brightness Down",
}
_KEY_ORDER = (
    list("ABCDEFGHIJKLMNOPQRSTUVWXYZ") + list("1234567890")
    + ["ENTER", "ESC", "BACKSPACE", "TAB", "SPACE", "CAPSLOCK",
       "LEFTSHIFT", "RIGHTSHIFT", "LEFTCTRL", "RIGHTCTRL", "LEFTALT", "RIGHTALT", "LEFTMETA", "RIGHTMETA", "COMPOSE",
       "UP", "DOWN", "LEFT", "RIGHT", "INSERT", "DELETE", "HOME", "END", "PAGEUP", "PAGEDOWN",
       "MINUS", "EQUAL", "LEFTBRACE", "RIGHTBRACE", "BACKSLASH", "SEMICOLON", "APOSTROPHE", "GRAVE",
       "COMMA", "DOT", "SLASH", "102ND"]
    + [f"F{n}" for n in range(1, 25)]
    + ["SYSRQ", "SCROLLLOCK", "PAUSE", "NUMLOCK"] + [f"KP{n}" for n in range(10)]
    + ["KPSLASH", "KPASTERISK", "KPMINUS", "KPPLUS", "KPDOT", "KPENTER"]
)
_NAME = re.compile(r"(?:KEY|BTN)_[A-Z0-9_]+")


def key_code(name):
    """Return the evdev code of an assignable key or mouse button, or raise ValueError."""
    if isinstance(name, str) and _NAME.fullmatch(name):
        if name.startswith("BTN_") and name not in POINTER_KEYS:
            raise ValueError("Choose a standard mouse button.")
        code = ecodes.ecodes.get(name)
        # Codes above 0xFF exist but desktops do not deliver them as keys.
        if isinstance(code, int) and (0 < code < 0x100 or name in POINTER_KEYS):
            return code
    raise ValueError(f"Unknown key: {name}")


def key_label(name):
    if name in POINTER_KEYS:
        return POINTER_KEYS[name]
    word = name.removeprefix("KEY_").removeprefix("BTN_")
    if word in _LABELS:
        return _LABELS[word]
    if re.fullmatch(r"KP\d", word):
        return "Num " + word[2:]
    return word.replace("_", " ").title()


_TITLES = {binding: title for _, title, binding in COMMANDS + ACTIONS}


def label(binding):
    """Human name for a binding, for showing on the mouse diagram."""
    if not binding:
        return ""
    if binding.startswith("@"):
        return binding[1:]
    if binding in SPECIAL:
        return SPECIAL[binding]
    if binding in _TITLES:
        return _TITLES[binding]
    return " + ".join(key_label(k) for k in binding.split("+"))


_WORDS = {
    "ctrl": "LEFTCTRL", "control": "LEFTCTRL", "strg": "LEFTCTRL", "alt": "LEFTALT", "option": "LEFTALT",
    "shift": "LEFTSHIFT", "super": "LEFTMETA", "win": "LEFTMETA", "windows": "LEFTMETA", "meta": "LEFTMETA",
    "cmd": "LEFTMETA", "altgr": "RIGHTALT", "return": "ENTER", "del": "DELETE", "ins": "INSERT", "pgup": "PAGEUP",
    "pgdn": "PAGEDOWN", "prtsc": "SYSRQ", "print": "SYSRQ", "spacebar": "SPACE", "plus": "EQUAL",
}


def typed_shortcut(text):
    """The binding for something like "ctrl+shift+k" typed into the search box, or None."""
    words = [w.strip().lower() for w in text.split("+")]
    if len(words) < 2 or not all(words):
        return None
    labels = {v.lower().replace(" ", ""): k for k, v in _LABELS.items()}
    keys = []
    for word in words:
        word = word.replace(" ", "")
        keys.append("KEY_" + (_WORDS.get(word) or labels.get(word) or word.upper()))
    try:
        return check("+".join(keys))
    except ValueError:
        return None


def check(binding, macros=None):
    """Validate a binding and return its canonical form."""
    if not isinstance(binding, str) or not binding or len(binding) > 200:
        raise ValueError("Invalid assignment.")
    if binding.startswith("@"):
        if macros is not None and binding[1:] not in macros:
            raise ValueError("Macro not found.")
        return binding
    if binding in SPECIAL:
        return binding
    keys = list(dict.fromkeys(binding.split("+")))
    if len(keys) > MAX_CHORD:
        raise ValueError(f"Use up to {MAX_CHORD} keys in a shortcut.")
    for key in keys:
        key_code(key)
    return "+".join(keys)


def catalog():
    """Assignment lists for the picker, keyed by tab. Macros are added by the UI."""
    keys = [("Keys", key_label("KEY_" + k), "KEY_" + k) for k in _KEY_ORDER if "KEY_" + k in ecodes.ecodes]
    return {"commands": list(COMMANDS), "keys": keys, "actions": list(ACTIONS), "system": list(SYSTEM)}


# US-layout typing, used by macro "text" steps.
_PLAIN = {
    " ": "SPACE", "\n": "ENTER", "\t": "TAB", "-": "MINUS", "=": "EQUAL", "[": "LEFTBRACE", "]": "RIGHTBRACE",
    "\\": "BACKSLASH", ";": "SEMICOLON", "'": "APOSTROPHE", "`": "GRAVE", ",": "COMMA", ".": "DOT", "/": "SLASH",
}
_SHIFTED = dict(zip("!@#$%^&*()", "1234567890")) | {
    "_": "MINUS", "+": "EQUAL", "{": "LEFTBRACE", "}": "RIGHTBRACE", "|": "BACKSLASH", ":": "SEMICOLON",
    '"': "APOSTROPHE", "~": "GRAVE", "<": "COMMA", ">": "DOT", "?": "SLASH",
}


def typed(char):
    """(key, needs_shift) for one character, or ValueError if a US keyboard cannot type it."""
    if char.isascii() and char.isalnum():
        return "KEY_" + char.upper(), char.isupper()
    if char in _PLAIN:
        return "KEY_" + _PLAIN[char], False
    if char in _SHIFTED:
        return "KEY_" + _SHIFTED[char], True
    raise ValueError(f"Text blocks can only type US-keyboard characters, not {char!r}.")
