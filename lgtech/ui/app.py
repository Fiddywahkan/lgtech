"""Application window: header, navigation, banners and the link to the service."""
import os
from pathlib import Path
import sys

from .. import APP_ID, NAME
from ..controller import TRIAL_SECONDS, Controller
from ..ipc import Client, ServiceUnavailable
from ..profiles import config_dir
from .widgets import Gdk, GLib, Gtk, WindowButtons, box, button, clear, label, name

from .assign import Assignments
from .library import Library
from .lighting import Lighting
from .macros import Macros
from .sensitivity import Sensitivity
from .settings import Settings, systemctl

from gi.repository import Gio  # noqa: E402

PAGES = (("assignments", "lgtech-assign-symbolic", Assignments), ("sensitivity", "lgtech-dpi-symbolic", Sensitivity),
         ("lighting", "lgtech-light-symbolic", Lighting), ("macros", "lgtech-macro-symbolic", Macros),
         ("profiles", "lgtech-profiles-symbolic", Library), ("settings", "lgtech-settings-symbolic", Settings))


class Window(Gtk.ApplicationWindow):
    def __init__(self, app, api, demo):
        super().__init__(application=app, title="LGTECH", default_width=1240, default_height=800, css_classes=["lgtech"])
        self.set_icon_name(APP_ID)
        self.api, self.demo = api, demo
        self.state, self.rev, self.seq = None, -1, None
        self.online = None
        self.pages, self.nav = {}, {}
        self._toast_timer = 0
        self._trial_end = None
        self._header()
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=120, vexpand=True, hhomogeneous=False,
                               hexpand=True)
        self.rail = box(vertical=True, spacing=4, css=["rail"])
        self.banner_text = label("", hexpand=True, wrap=True)
        self.banner_text.set_max_width_chars(120)
        self.banner_actions = box()
        self.banner = Gtk.Revealer(child=box(self.banner_text, self.banner_actions, css=["banner"], spacing=16))
        self._banner_key = None
        self.toast_label = label("", "toast", wrap=True)
        self.toast_label.set_max_width_chars(70)
        self.toaster = Gtk.Revealer(child=self.toast_label, halign=Gtk.Align.CENTER, valign=Gtk.Align.END,
                                    transition_type=Gtk.RevealerTransitionType.CROSSFADE, can_target=False)
        overlay = Gtk.Overlay(child=self.stack)
        overlay.add_overlay(self.toaster)
        self.body = box(self.rail, overlay, spacing=0, vexpand=True)
        self.offline = self._offline_page()
        self.root = Gtk.Stack()
        self.root.add_named(box(self.banner, self.body, vertical=True, spacing=0), "main")
        self.root.add_named(self.offline, "offline")
        self.set_child(self.root)
        self.connect("close-request", self._closing)
        self._tick()
        self._timer = GLib.timeout_add(100, self._tick)

    def _header(self):
        bar = Gtk.HeaderBar(show_title_buttons=False)
        bar.pack_start(WindowButtons(self, "left"))
        bar.pack_end(WindowButtons(self, "right"))
        self.profile_label = label("", ellipsize=3, max_width_chars=28)
        self.profile_menu = Gtk.Popover()
        self.profile_menu.connect("show", lambda _p: self._fill_profiles())
        self.profile_button = Gtk.MenuButton(child=box(label("PROFILE", "dim", "small"), self.profile_label,
                                                       Gtk.Image(icon_name="pan-down-symbolic")),
                                             popover=self.profile_menu, css_classes=["profile-button"])
        bar.pack_start(label(NAME, "brand", margin_start=8, margin_end=14))
        bar.pack_start(self.profile_button)
        self.dot = label("●", "dot")
        self.device_label = label("", "heading")
        self.battery = label("", "dim", "small")
        self.untested = label("NOT TESTED YET", "badge", "grey", visible=False, valign=Gtk.Align.CENTER,
                              tooltip_text="Set up from other owners’ published data. Nobody has told us how it goes yet.")
        bar.set_title_widget(box(self.dot, self.device_label, self.battery, self.untested))
        if self.demo:
            bar.pack_end(label("DEMO", "badge", margin_end=8, valign=Gtk.Align.CENTER))
        self.set_titlebar(bar)

    def _offline_page(self):
        self.offline_text = label("Your assignments only work while it runs.", "dim", xalign=0.5)
        return box(label("The LGTECH service is not running", "heading", xalign=0.5), self.offline_text,
                   button("Start it now and at every login", self._start_service, "primary", halign=Gtk.Align.CENTER),
                   vertical=True, spacing=16, valign=Gtk.Align.CENTER)

    def _first_start(self):
        """Run in the background from the first launch on; Settings can turn that off."""
        mark = config_dir() / "started"
        if self.demo or os.environ.get("LGTECH_DEV") or mark.exists():
            return
        try:
            mark.parent.mkdir(parents=True, exist_ok=True)
            mark.touch()
        except OSError:
            return
        self._start_service()

    def _start_service(self):
        answer = systemctl("enable", "--now", "lgtech")
        if answer is None or answer.returncode:
            self.offline_text.set_label("It could not be started. Run “lgtech doctor” in a terminal to see why.")
        elif "settings" in self.pages:
            self.pages["settings"].refresh_login()

    # -- state
    @property
    def profile(self):
        return self.state["profiles"][self.state["active"]]

    def do(self, method, done=None, **params):
        """Call the service. Shows errors itself; returns the result (or True) on success."""
        try:
            result = getattr(self.api, method)(**params)
        except (ServiceUnavailable, ValueError, OSError) as exc:
            self.toast(str(exc), error=True)
            self.refresh()
            return False
        if done:
            self.toast(done)
        self._tick()
        return True if result is None else result

    def refresh(self):
        """Redraw from the last known state, undoing an edit that was refused."""
        if self.state:
            for page in self.pages.values():
                page.update(self.state)

    def _tick(self):
        try:
            self._sync()
        except (ServiceUnavailable, ValueError):
            if self.online is not False:
                self.online = False
                self.rev, self.seq = -1, None
                self.root.set_visible_child_name("offline")
                self._first_start()
        return True

    def _sync(self):
        news = self.api.sync(rev=self.rev, seq=self.seq)
        self.rev, self.seq = news["rev"], news["seq"]
        if news["state"]:
            self.state = news["state"]
            if not self.pages:
                self._build_pages()
            if not self.online:
                self.online = True
                self.root.set_visible_child_name("main")
            self._show()
        for _seq, kind, value in news["events"]:
            if kind == "button":
                if self.stack.get_visible_child_name() == "assignments" and self.is_active():
                    self.pages["assignments"].pressed(*value)
                elif not value[1]:
                    self.pages["assignments"].stage.flash(value[0], False)
            elif kind in ("message", "error"):
                self.toast(value, error=kind == "error")
        if self._trial_end:
            left = max(0, round((self._trial_end - GLib.get_monotonic_time()) / 1e6))
            self.banner_text.set_label(
                f"Full Control is on. Move and click to check that your mouse works. Turning off in {left} s unless you keep it.")

    def _build_pages(self):
        group = None
        for key, icon, kind in PAGES:
            page = self.pages[key] = kind(self)
            self.stack.add_named(page, key)
            toggle = Gtk.ToggleButton(group=group, child=box(
                Gtk.Image(icon_name=icon, pixel_size=20), Gtk.Label(label=kind.title), vertical=True, spacing=5))
            group = group or toggle
            name(toggle, kind.title)
            toggle.connect("toggled", lambda b, k=key: b.get_active() and self.stack.set_visible_child_name(k))
            self.nav[key] = toggle
            if key == "settings":
                self.rail.append(box(vexpand=True))
            self.rail.append(toggle)
        self.nav["assignments"].set_active(True)

    def show_page(self, key):
        self.nav[key].set_active(True)
        return self.pages[key]

    def _show(self):
        state, device = self.state, self.state["device"]
        self.profile_label.set_label(state["active"])
        self.device_label.set_label(device["device"] or "No mouse")
        (self.dot.add_css_class if device["connected"] else self.dot.remove_css_class)("on")
        self.battery.set_label("" if device["battery"] is None else
                               f"{device['battery']} %{' · charging' if device['charging'] else ''}")
        self.untested.set_visible(device["connected"] and device["status"] != "tested")
        self._banner_for(state)
        for page in self.pages.values():
            page.update(state)

    def _banner_for(self, state):
        device = state["device"]
        self._trial_end, trial = self._trial_end if state["trial"] else None, state["trial"]
        if trial and self._trial_end is None:
            self._trial_end = GLib.get_monotonic_time() + TRIAL_SECONDS * 1_000_000
        problem = device.get("problem", "")
        offer = device["connected"] and device["spy"] and not device["host_mode"] and not self._offered(state)
        key = "trial" if trial else problem or ("absent" if not device["connected"] else "offer" if offer else "")
        if key == self._banner_key:
            return
        self._banner_key = key
        clear(self.banner_actions)
        if trial:
            keep = button("Keep Full Control", lambda: self.do("keep_full_control"), "primary")
            self.banner_actions.append(button("Turn off", lambda: self.do("set_full_control", enabled=False)))
            self.banner_actions.append(keep)
            GLib.idle_add(lambda: keep.grab_focus() and False)      # so Enter works if the pointer does not
        elif problem:
            self.banner_text.set_label(problem)
        elif key == "absent":
            self.banner_text.set_label("No Logitech gaming mouse found. Plug it in or switch it on; your settings are kept.")
        elif key == "offer":
            self.banner_text.set_label("Your mouse still runs its own DPI and profile functions when you press those buttons. "
                                       "Full Control turns them off, so only your assignments happen.")
            self.banner_actions.append(button("No thanks", lambda: self.do("dismiss_offer", done="You can still turn it on in Settings.")))
            self.banner_actions.append(button("Turn on Full Control", lambda: self.do("set_full_control", enabled=True), "primary"))
        (self.banner.get_child().add_css_class if problem and not trial
         else self.banner.get_child().remove_css_class)("error")
        self.banner.set_reveal_child(bool(key))

    def _offered(self, state):
        """Offer Full Control only once it would help: a built-in function sits under an assignment."""
        built_in = {c["id"] for c in state["device"]["controls"] if c["firmware"]} | set(state["device"]["quiet"])
        return not state["settings"]["full_control_offer"] or not any(c in built_in for p in (self.profile,)
                                         for layer in ("bindings", "shift_bindings") for c in p[layer])

    def _fill_profiles(self):
        rows = box(vertical=True, spacing=2)
        for title in self.state["profiles"]:
            row = button(title, lambda t=title: (self.profile_menu.popdown(), self.do("select_profile", name=t)), "flat")
            row.get_child().set_xalign(0)
            if title == self.state["active"]:
                row.set_child(box(label(title, hexpand=True), Gtk.Image(icon_name="object-select-symbolic")))
            rows.append(row)
        rows.append(Gtk.Separator())
        rows.append(button("Manage profiles", lambda: (self.profile_menu.popdown(), self.show_page("profiles")), "flat"))
        self.profile_menu.set_child(rows)

    def toast(self, text, error=False):
        self.toast_label.set_label(text)
        (self.toast_label.add_css_class if error else self.toast_label.remove_css_class)("error")
        self.toaster.set_reveal_child(True)
        if self._toast_timer:
            GLib.source_remove(self._toast_timer)

        def hide():
            self._toast_timer = 0
            self.toaster.set_reveal_child(False)
            return False
        self._toast_timer = GLib.timeout_add(6000 if error else 3500, hide)

    def _closing(self, *_):
        def quit_now():
            for key in ("sensitivity", "lighting"):
                if key in self.pages:
                    self.pages[key].save.flush()
            GLib.source_remove(self._timer)
            self.destroy()
        if "macros" in self.pages:
            self.pages["macros"].leave(quit_now)
        else:
            quit_now()
        return True


class App(Gtk.Application):
    def __init__(self, demo=False, api=None):
        super().__init__(application_id=APP_ID + (".demo" if demo else ""),
                         flags=Gio.ApplicationFlags.NON_UNIQUE if demo else Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.demo, self.api, self.window = demo, api, None

    def do_activate(self):
        if self.window is None:
            provider = Gtk.CssProvider()
            provider.load_from_path(str(Path(__file__).with_name("style.css")))
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
                                                      Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).add_search_path(
                str(Path(__file__).resolve().parent.parent / "assets" / "icons"))
            Gtk.Settings.get_default().props.gtk_application_prefer_dark_theme = True
            if self.api is None:
                self.api = Controller(demo=True) if self.demo else Client()
                if self.demo:
                    self.api.start()
            self.window = Window(self, self.api, self.demo)
            self.window.connect("destroy", lambda _w: setattr(self, "window", None))
        self.window.present()


def run(demo=False):
    if not Gtk.init_check():
        print("LGTECH could not open a window. Run it from your desktop session.", file=sys.stderr)
        return 2
    app = App(demo)
    try:
        return app.run([])
    finally:
        if app.api:
            app.api.close()
