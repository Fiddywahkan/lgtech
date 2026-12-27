"""Settings: control mode, startup, device details and help."""
import contextlib
import io
import os
import subprocess
import threading

from .. import NAME, __version__
from .widgets import GLib, Gtk, box, button, label, name, scroller

ISSUES = "https://github.com/Fiddywahkan/lgtech/issues"


def systemctl(*args):
    try:
        return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None


class Settings(Gtk.Box):
    title = "Settings"

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.full = Gtk.Switch(valign=Gtk.Align.CENTER)
        name(self.full, "Full Control")
        self.full.connect("notify::active", lambda *_: self._set_full())
        self.login = Gtk.Switch(valign=Gtk.Align.CENTER)
        name(self.login, "Start at login")
        self._loading = True
        self.login.connect("notify::active", lambda *_: self._set_login())
        self.device = label("", wrap=True, selectable=True)
        self.device.set_max_width_chars(80)
        text = lambda words: label(words, "dim", wrap=True)
        self.login_card = self._card("Start at login", self.login,
                                     "On by default. Your assignments only work while LGTECH runs in the background.")
        content = box(
            label("Settings", "panel-title"),
            self._card("Full Control", self.full,
                       "Turns off the mouse's own DPI, profile and lighting functions, so only your settings apply. "
                       "Also needed to change the report rate."),
            self.login_card,
            box(label("Mouse", "heading"), self.device, vertical=True, css=["card"]),
            box(label("Help", "heading"),
                text("Reports from untested mice are very welcome. The compatibility report lists your mouse’s "
                     "features and holds no serial number."),
                box(button("Copy compatibility report", self._report, sensitive=not win.demo), Gtk.LinkButton(uri=ISSUES, label="Report a problem")),
                vertical=True, css=["card"]),
            label(f"{NAME} {__version__} · MIT License · Not affiliated with Logitech", "dim", "small"),
            vertical=True, spacing=14, css=["page"])
        content.set_size_request(640, -1)
        content.set_halign(Gtk.Align.START)
        self.append(scroller(content, hexpand=True))
        self._loading = False
        self.refresh_login()

    def _card(self, title, switch, text):
        words = label(text, "dim", wrap=True)
        words.set_max_width_chars(70)
        if switch is self.login:
            self.login_note = words
        return box(box(label(title, "heading"), words, vertical=True, spacing=4, hexpand=True), switch, css=["card"],
                   spacing=20)

    def refresh_login(self):
        if self.win.demo or os.environ.get("LGTECH_DEV"):
            self._loading = True
            self.login.set_active(True)
            self._loading = False
            self.login.set_sensitive(False)
            self.login_note.set_label("On by default once LGTECH is installed. This is a test run, so it cannot be changed here.")
            return
        answer = systemctl("is-enabled", "lgtech")
        self._loading = True
        self.login.set_active(bool(answer and answer.returncode == 0))
        self._loading = False

    def _set_login(self):
        if self._loading:
            return
        answer = systemctl("enable" if self.login.get_active() else "disable", "lgtech")
        if answer is None or answer.returncode:
            self.win.toast("Could not change this. Is the LGTECH service installed?", error=True)
            self.refresh_login()

    def _set_full(self):
        state = self.win.state
        if self.full.get_active() != (state["settings"]["full_control"] or state["trial"]):
            self.win.do("set_full_control", enabled=self.full.get_active())

    def _report(self):
        def work():
            from ..cli import report
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                report()
            GLib.idle_add(done, out.getvalue())

        def done(text):
            self.win.get_clipboard().set(text)
            self.win.toast("Report copied. Paste it into a GitHub issue." if text else "No mouse found.")
        threading.Thread(target=work, daemon=True).start()

    def update(self, state):
        device = state["device"]
        self.full.set_active(state["settings"]["full_control"] or state["trial"])
        if not device["connected"]:
            self.device.set_label("No mouse connected.")
            return
        lines = [f"{device['device']} · 046d:{device['product']} · {'wireless' if device['wireless'] else 'wired'}",
                 f"{len(device['controls'])} buttons · {device['dpi_min']}–{device['dpi_max']} DPI"
                 + (f" · up to {max(device['rates'])} Hz" if device["rates"] else ""),
                 "Mode: full control" if device["host_mode"] else "Mode: onboard"]
        if not device["spy"]:
            lines.append("This mouse does not report its extra buttons, so only ordinary clicks can be assigned.")
        note = {"confirmed": "Owners have published this model’s features, but it has not been tried with LGTECH yet.",
                "expected": "This model should work like its siblings, but nobody has confirmed it yet.",
                "unknown": "LGTECH does not know this model. The diagram is a stand-in."}.get(device["status"])
        if note:
            lines.append(note + " Please tell us how it goes.")
        self.device.set_label("\n".join(lines))
