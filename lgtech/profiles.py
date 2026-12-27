"""Profiles, macros and settings: validation, storage, import and export."""
import json
import os
from pathlib import Path
import re
import shlex
import tempfile

from . import actions

SCHEMA = 2
MAX_FILE = 1024 * 1024
LIGHT_MODES = ("fixed", "breathing", "cycle", "off")
REPEATS = ("once", "while_held", "toggle", "times", "sequence")
RATES = (125, 250, 500, 1000, 2000, 4000, 8000)
DEFAULT = "Default"
_CONTROL = re.compile(r"[a-z][a-z0-9_]{0,23}")


class NeedsApproval(Exception):
    """An imported profile wants to run programs."""

    def __init__(self, commands):
        super().__init__("This profile contains macros that run programs.")
        self.commands = commands


def clean_name(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 48 or not value.strip().isprintable():
        raise ValueError("Use a name with 1–48 characters.")
    return value.strip()


def bounded(value, low, high, what):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{what} must be between {low} and {high}.")
    return value


def _mapping(value, what):
    if not isinstance(value, dict):
        raise ValueError(f"Invalid {what}.")
    return value


def new_profile():
    return {
        "bindings": {}, "shift_bindings": {}, "apps": [],
        "tune": False, "dpi": 1200, "stages": [400, 800, 1200, 1600, 3200], "shift_dpi": 400, "rate": 1000,
        "lighting": {"enabled": False, "sync": True, "zones": [new_zone(), new_zone()]},
    }


def new_zone():
    return {"mode": "fixed", "color": "#00B8FC", "period_ms": 5000, "brightness": 100}


def clean_zone(zone):
    zone = new_zone() | _mapping(zone, "lighting settings")
    if zone["mode"] not in LIGHT_MODES:
        raise ValueError("Choose a lighting effect.")
    if not isinstance(zone["color"], str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", zone["color"]):
        raise ValueError("Colors look like #00B8FC.")
    return {"mode": zone["mode"], "color": zone["color"].upper(),
            "period_ms": bounded(zone["period_ms"], 1000, 20000, "Effect speed"),
            "brightness": bounded(zone["brightness"], 0, 100, "Brightness")}


def clean_lighting(value):
    value = _mapping(value, "lighting settings")
    zones = value.get("zones", [])
    if not isinstance(zones, list) or len(zones) > 8:
        raise ValueError("Invalid lighting zones.")
    zones = [clean_zone(z) for z in zones]
    while len(zones) < 2:
        zones.append(new_zone())
    return {"enabled": value.get("enabled") is True, "sync": value.get("sync", True) is True, "zones": zones}


def clean_bindings(value, macros=None):
    out = {}
    for control, binding in _mapping(value, "assignments").items():
        if not isinstance(control, str) or not _CONTROL.fullmatch(control):
            raise ValueError("Unknown mouse button in assignments.")
        out[control] = actions.check(binding, macros)
    return out


def guard_primary(bindings):
    """Refuse a layout that leaves no way to click."""
    if bindings.get("left", "BTN_LEFT") != "BTN_LEFT" and "BTN_LEFT" not in [
            b for c, b in bindings.items() if c != "left"]:
        raise ValueError("Assign Primary Click to another button first, so you can still click.")


def clean_apps(value):
    if not isinstance(value, list) or len(value) > 100:
        raise ValueError("Invalid application list.")
    out = []
    for app in value:
        if not isinstance(app, str) or not app.strip() or len(app) > 200 or not app.isprintable():
            raise ValueError("Invalid application name.")
        out.append(app.strip().lower())
    return list(dict.fromkeys(out))


def clean_profile(value, macros=None):
    value = new_profile() | _mapping(value, "profile")
    stages = value["stages"]
    if not isinstance(stages, list) or not 1 <= len(stages) <= 5:
        raise ValueError("Use one to five DPI speeds.")
    if value["rate"] not in RATES or type(value["rate"]) is not int:
        raise ValueError("Invalid report rate.")
    out = {
        "bindings": clean_bindings(value["bindings"], macros),
        "shift_bindings": clean_bindings(value["shift_bindings"], macros),
        "apps": clean_apps(value["apps"]),
        "tune": value["tune"] is True,
        "dpi": bounded(value["dpi"], 50, 50000, "DPI"),
        "stages": sorted({bounded(d, 50, 50000, "DPI speed") for d in stages}),
        "shift_dpi": bounded(value["shift_dpi"], 50, 50000, "DPI Shift speed"),
        "rate": value["rate"],
        "lighting": clean_lighting(value["lighting"]),
    }
    guard_primary(out["bindings"])
    return out


def clean_steps(steps, allow_empty=False):
    if not isinstance(steps, list) or len(steps) > 500 or not (steps or allow_empty):
        raise ValueError("Add 1–500 macro steps.")
    out = []
    for step in steps:
        kind = _mapping(step, "macro step").get("action")
        if kind == "delay":
            out.append({"action": "delay", "ms": bounded(step.get("ms", 100), 1, 60000, "Delay")})
            continue
        row = {"action": kind, "delay_ms": bounded(step.get("delay_ms", 0), 0, 60000, "Delay")}
        if kind in ("tap", "down", "up"):
            actions.key_code(step.get("key"))
            row["key"] = step["key"]
            if kind == "tap":
                row["hold_ms"] = bounded(step.get("hold_ms", 40), 1, 60000, "Hold time")
        elif kind == "text":
            text = step.get("text")
            if not isinstance(text, str) or not 1 <= len(text) <= 1000:
                raise ValueError("Text blocks hold 1–1000 characters.")
            for char in text:
                actions.typed(char)
            row["text"] = text
        elif kind == "launch":
            command = step.get("command")
            if not isinstance(command, str) or not command.strip() or len(command) > 1000 or "\0" in command:
                raise ValueError("Enter a command to run.")
            try:
                if not shlex.split(command):
                    raise ValueError
            except ValueError:
                raise ValueError("That command has unbalanced quotes.") from None
            row["command"] = command.strip()
        else:
            raise ValueError("Invalid macro step.")
        out.append(row)
    return out


def clean_macro(value):
    value = _mapping(value, "macro")
    repeat = value.get("repeat", "once")
    if repeat not in REPEATS:
        raise ValueError("Invalid macro type.")
    standard = value.get("standard_delay_ms")
    color = value.get("color")
    if color is not None and not (isinstance(color, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", color)):
        raise ValueError("Colors look like #00B8FC.")
    out = {
        "color": color,
        "repeat": repeat,
        "steps": clean_steps(value.get("steps", []), allow_empty=repeat == "sequence"),
        "times": bounded(value.get("times", 1), 1, 1000, "Repeat count"),
        "repeat_delay_ms": bounded(value.get("repeat_delay_ms", 50), 0, 60000, "Repeat delay"),
        "standard_delay_ms": None if standard is None else bounded(standard, 0, 60000, "Standard delay"),
    }
    if repeat == "sequence":
        for part in ("hold_steps", "release_steps"):
            out[part] = clean_steps(value.get(part, []), allow_empty=True)
        if not (out["steps"] or out["hold_steps"] or out["release_steps"]):
            raise ValueError("Add at least one step to the sequence.")
    return out


def commands_in(macro):
    return [s["command"] for part in ("steps", "hold_steps", "release_steps")
            for s in macro.get(part, []) if s["action"] == "launch"]


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".lgtech-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def read_json(path):
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise ValueError("That file is over 1 MB.")
    try:
        return json.loads(data)
    except (ValueError, RecursionError):
        raise ValueError("That file is not valid JSON.") from None


def config_dir():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "lgtech"


def unique(title, taken):
    original, n = title, 2
    while title in taken:
        suffix = f" ({n})"
        title = original[:48 - len(suffix)] + suffix
        n += 1
    return title


class Store:
    """The settings file. Mutations are validated by the controller before save()."""

    def __init__(self, directory=None):
        self.dir = Path(directory) if directory else config_dir()
        self.path = self.dir / "settings.json"
        self.notes = []
        self._defaults()
        try:
            self._load(read_json(self.path))
        except FileNotFoundError:
            pass        # first start
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self._defaults()
            backup, n = self.path.with_suffix(".broken.json"), 2
            while backup.exists():
                backup, n = self.path.with_suffix(f".broken-{n}.json"), n + 1
            try:
                os.replace(self.path, backup)
                self.notes.append(f"Settings could not be read ({exc}). They were kept as {backup.name}.")
            except OSError:
                self.notes.append(f"Settings could not be read: {exc}")

    def _defaults(self):
        self.active = self.fallback = DEFAULT
        self.profiles = {DEFAULT: new_profile()}
        self.macros = {}
        self.settings = {"auto_switch": True, "full_control": False, "full_control_offer": True}

    def _load(self, doc):
        doc = _mapping(doc, "settings file")
        if doc.get("schema") != SCHEMA:
            raise ValueError("unknown settings version")
        self.macros = {clean_name(n): clean_macro(m) for n, m in _mapping(doc["macros"], "macros").items()}
        self.profiles = {clean_name(n): clean_profile(p, self.macros)
                         for n, p in _mapping(doc["profiles"], "profiles").items()}
        if doc["active"] not in self.profiles:
            raise ValueError("the active profile is missing")
        self.active = doc["active"]
        self.fallback = doc["fallback"] if doc.get("fallback") in self.profiles else self.active
        given = _mapping(doc.get("settings", {}), "settings")
        for key in self.settings:
            if isinstance(given.get(key), bool):
                self.settings[key] = given[key]

    @property
    def profile(self):
        return self.profiles[self.active]

    def snapshot(self):
        return json.dumps([self.active, self.fallback, self.profiles, self.macros, self.settings])

    def restore(self, snapshot):
        self.active, self.fallback, self.profiles, self.macros, self.settings = json.loads(snapshot)

    def save(self):
        write_json(self.path, {"schema": SCHEMA, "active": self.active, "fallback": self.fallback,
                               "settings": self.settings, "profiles": self.profiles, "macros": self.macros})

    def export_profile(self, title):
        profile = self.profiles[title]
        used = {b[1:] for layer in ("bindings", "shift_bindings") for b in profile[layer].values() if b[0] == "@"}
        return {"format": "lgtech-profile", "version": SCHEMA, "name": title, "profile": profile,
                "macros": {n: self.macros[n] for n in sorted(used)}}

    def import_profile(self, doc, allow_commands=False):
        doc = _mapping(doc, "profile file")
        if doc.get("format") != "lgtech-profile" or doc.get("version") != SCHEMA:
            raise ValueError("That is not an LGTECH profile.")
        library = {clean_name(n): clean_macro(m) for n, m in _mapping(doc.get("macros", {}), "macros").items()}
        profile = clean_profile(doc.get("profile"), library)
        commands = [c for m in library.values() for c in commands_in(m)]
        if commands and not allow_commands:
            raise NeedsApproval(commands)
        renamed = {}
        for name, macro in library.items():
            target = name if self.macros.get(name) == macro else unique(name, self.macros)
            self.macros[target] = macro
            renamed["@" + name] = "@" + target
        for layer in ("bindings", "shift_bindings"):
            profile[layer] = {c: renamed.get(b, b) for c, b in profile[layer].items()}
        profile["apps"] = [a for a in profile["apps"] if not any(a in p["apps"] for p in self.profiles.values())]
        title = unique(clean_name(doc.get("name")), self.profiles)
        self.profiles[title] = profile
        return title
