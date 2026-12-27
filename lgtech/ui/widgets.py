"""Small building blocks shared by the pages."""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from evdev import ecodes  # noqa: E402

from .. import actions  # noqa: E402

MODIFIERS = ["KEY_LEFTCTRL", "KEY_RIGHTCTRL", "KEY_LEFTSHIFT", "KEY_RIGHTSHIFT", "KEY_LEFTALT", "KEY_RIGHTALT",
             "KEY_LEFTMETA", "KEY_RIGHTMETA"]


def box(*children, vertical=False, spacing=8, css=(), **props):
    widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,
                     spacing=spacing, css_classes=list(css), **props)
    for child in children:
        widget.append(child)
    return widget


def label(text="", *css, wrap=False, xalign=0.0, **props):
    widget = Gtk.Label(label=text, xalign=xalign, css_classes=list(css), **props)
    if wrap:
        widget.set_wrap(True)
        widget.set_max_width_chars(36)
        widget.set_natural_wrap_mode(Gtk.NaturalWrapMode.NONE)
    return widget


def button(text, clicked, *css, icon=None, tip=None, **props):
    widget = Gtk.Button(css_classes=list(css), **props)
    if icon and text:
        widget.set_child(box(Gtk.Image(icon_name=icon), Gtk.Label(label=text), halign=Gtk.Align.CENTER))
    elif icon:
        widget.set_icon_name(icon)
    else:
        widget.set_label(text)
    if tip:
        widget.set_tooltip_text(tip)
        name(widget, tip)
    widget.connect("clicked", lambda _b: clicked())
    return widget


def name(widget, text):
    """Name a widget for screen readers."""
    widget.update_property([Gtk.AccessibleProperty.LABEL], [text])


def clear(container):
    while (child := container.get_first_child()) is not None:
        container.remove(child)


class WindowButtons(Gtk.Box):
    """Minimize, maximize and close, with our own icons.

    Desktop themes restyle GTK's built-in ones, and some of them end up
    invisible on a dark window. Follows the desktop's choice of side and order.
    """

    def __init__(self, window, side):
        super().__init__(spacing=2, css_classes=["window-buttons"], valign=Gtk.Align.CENTER)
        self.window, self.side = window, side
        self.settings = Gtk.Settings.get_default()
        self._watch = self.settings.connect("notify::gtk-decoration-layout", lambda *_: self.fill())
        window.connect("notify::maximized", lambda *_: self.fill())
        window.connect("destroy", lambda _w: self._watch and self.settings.disconnect(self._watch))
        self.fill()

    @staticmethod
    def layout(text):
        """(left, right) button names from GTK's "a,b:c,d" setting; close is always somewhere."""
        left, _, right = (text or "").partition(":")
        sides = [[b for b in part.split(",") if b in ("minimize", "maximize", "close")] for part in (left, right)]
        if "close" not in sides[0] + sides[1]:
            sides = [[], ["minimize", "maximize", "close"]]
        return sides

    def fill(self):
        clear(self)
        big = self.window.is_maximized()
        actions_ = {"minimize": ("Minimize", self.window.minimize),
                    "maximize": ("Restore", self.window.unmaximize) if big else ("Maximize", self.window.maximize),
                    "close": ("Close", self.window.close)}
        for key in self.layout(self.settings.props.gtk_decoration_layout)[self.side == "right"]:
            tip, act = actions_[key]
            icon = "restore" if key == "maximize" and big else key
            self.append(button("", act, "window-button", key, icon=f"lgtech-{icon}-symbolic", tip=tip, focusable=False))


def scroller(child, **props):
    return Gtk.ScrolledWindow(child=child, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, **props)


def spin(low, high, step, value, changed, width=7, tip=None):
    widget = Gtk.SpinButton.new_with_range(low, high, step)
    widget.set_value(value)
    widget.set_width_chars(width)
    widget.set_numeric(True)
    if tip:
        widget.set_tooltip_text(tip)
        name(widget, tip)
    # Scrolling a page must not change the number under the pointer.
    for controller in list(widget.observe_controllers()):
        if isinstance(controller, Gtk.EventControllerScroll):
            widget.remove_controller(controller)
    widget.connect("value-changed", lambda w: changed(w.get_value_as_int()))
    return widget


def panel(title, *children):
    """The left-hand settings column."""
    inner = box(label(title, "panel-title"), *children, vertical=True, spacing=14, css=["panel"])
    inner.set_size_request(330, -1)
    inner.set_hexpand(False)
    return inner


def dialog(parent, title, child, *buttons, focus=None):
    window = Gtk.Window(transient_for=parent, modal=True, title=title, resizable=False, css_classes=["lgtech", "dialog"])
    actions_row = box(halign=Gtk.Align.END, spacing=10)
    for item in buttons:
        actions_row.append(item)
    window.set_child(box(child, actions_row, vertical=True, spacing=18, css=["dialog-body"]))
    keys = Gtk.EventControllerKey()
    keys.connect("key-pressed", lambda _c, key, *_: key == Gdk.KEY_Escape and (window.close() or True))
    window.add_controller(keys)
    window.present()
    if focus:
        focus.grab_focus()
    return window


def ask_text(parent, title, value, action, done):
    entry = Gtk.Entry(text=value, max_length=48, activates_default=True, width_chars=30)
    name(entry, title)

    def accept():
        if entry.get_text().strip() and done(entry.get_text()):
            window.close()
    ok = button(action, accept, "primary")
    window = dialog(parent, title, box(label(title, "heading"), entry, vertical=True),
                    button("Cancel", lambda: window.close()), ok, focus=entry)
    window.set_default_widget(ok)


def confirm(parent, title, text, action, done):
    def accept():
        window.close()
        done()
    window = dialog(parent, title, box(label(title, "heading"), label(text, "dim", wrap=True), vertical=True),
                    button("Cancel", lambda: window.close()), button(action, accept, "danger"))


def key_from_event(keycode):
    """evdev key name for a GDK hardware keycode (evdev + 8 on both Wayland and X11)."""
    names = ecodes.KEY.get(keycode - 8)
    for candidate in [names] if isinstance(names, str) else names or ():
        try:
            actions.key_code(candidate)
            return candidate
        except ValueError:
            continue
    return None


class KeyGrabber(Gtk.Button):
    """A button that, once clicked, turns the next key or shortcut into a binding."""

    def __init__(self, text, captured, single=False):
        super().__init__(label=text, css_classes=["grabber"])
        self._text, self._captured, self._single = text, captured, single
        self._held = []
        self._armed = False
        self.connect("clicked", lambda _b: self.arm(not self._armed))
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._pressed)
        keys.connect("key-released", self._released)
        self.add_controller(keys)
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", lambda _c: self.arm(False))
        self.add_controller(focus)

    def arm(self, on):
        self._armed, self._held = on, []
        self.set_label("Press a key or shortcut…" if on else self._text)
        (self.add_css_class if on else self.remove_css_class)("armed")
        grab_shortcuts(self, on)
        if on:
            self.grab_focus()

    def _pressed(self, _c, _key, keycode, _state):
        if not self._armed:
            return False
        key = key_from_event(keycode)
        if key and key not in self._held:
            self._held.append(key)
            if self._single or key not in MODIFIERS:
                self._finish()
            else:
                self.set_label(actions.label("+".join(self._held)) + " + …")
        return True

    def _released(self, *_):
        if self._armed and self._held:
            self._finish()

    def _finish(self):
        binding = "+".join(self._held[-actions.MAX_CHORD:])
        self.arm(False)
        self._captured(binding)


def grab_shortcuts(widget, on):
    """Ask the compositor to send us keys such as Super and Alt+Tab while capturing."""
    native = widget.get_native()
    surface = native.get_surface() if native else None
    if isinstance(surface, Gdk.Toplevel):
        surface.inhibit_system_shortcuts(None) if on else surface.restore_system_shortcuts()


class Later:
    """Runs only the last call made within a short window; used for autosave."""

    def __init__(self, action, delay=350):
        self._action, self._delay, self._source = action, delay, 0

    @property
    def pending(self):
        return bool(self._source)

    def __call__(self):
        self.cancel()
        self._source = GLib.timeout_add(self._delay, self._fire)

    def cancel(self):
        if self._source:
            GLib.source_remove(self._source)
            self._source = 0

    def flush(self):
        if self._source:
            self.cancel()
            self._action()

    def _fire(self):
        self._source = 0
        self._action()
        return False
