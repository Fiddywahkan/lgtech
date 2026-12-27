"""Macros, laid out like G HUB: name it, choose a type, then build a timeline of steps."""
from copy import deepcopy
import time

from .. import actions, profiles
from .widgets import (Gdk, GLib, Gtk, KeyGrabber, box, button, clear, confirm, grab_shortcuts, key_from_event, label,
                      name, panel, scroller, spin)

from gi.repository import Gio  # noqa: E402

TYPES = (("once", "NO REPEAT", "lgtech-once-symbolic", "Plays once each time you press the button."),
         ("while_held", "REPEAT WHILE HOLDING", "lgtech-held-symbolic", "Repeats until you let go of the button."),
         ("toggle", "TOGGLE", "lgtech-toggle-symbolic", "Press to start repeating, press again to stop."),
         ("sequence", "SEQUENCE", "lgtech-sequence-symbolic", "Separate steps for pressing, holding and letting go."))
PARTS = (("steps", "ON PRESS"), ("hold_steps", "WHILE HOLDING"), ("release_steps", "ON RELEASE"))
ADDERS = (("record", "RECORD KEYSTROKES", "lgtech-record-symbolic"), ("text", "TEXT", "lgtech-text-symbolic"),
          ("action", "ACTION", "lgtech-assign-symbolic"), ("launch", "LAUNCH APPLICATION", "lgtech-launch-symbolic"),
          ("system", "SYSTEM", "lgtech-settings-symbolic"), ("delay", "DELAY", "lgtech-clock-symbolic"))
MOUSE = {1: "BTN_LEFT", 2: "BTN_MIDDLE", 3: "BTN_RIGHT", 8: "BTN_SIDE", 9: "BTN_EXTRA"}
MOUSE_ICONS = {"BTN_LEFT": "left", "BTN_RIGHT": "right", "BTN_MIDDLE": "middle"}
COLORS = ("#00B8FC", "#FF1F4B", "#8B3DFF", "#FF7A00", "#FFC502", "#2BD66F")
STANDARD_DELAY = 50


def blank(repeat="once"):
    return {"repeat": repeat, "steps": [], "hold_steps": [], "release_steps": [], "times": 1, "repeat_delay_ms": 50,
            "standard_delay_ms": STANDARD_DELAY, "color": None}


def split(steps):
    """Show every key press as separate down and up steps."""
    out = []
    for step in steps:
        if step["action"] == "tap":
            out += [{"action": "down", "key": step["key"], "delay_ms": step["hold_ms"]},
                    {"action": "up", "key": step["key"], "delay_ms": step["delay_ms"]}]
        else:
            out.append(step)
    return out


def join(steps):
    """The reverse of split(): a down directly followed by its up is one press."""
    out = []
    for step in steps:
        last = out[-1] if out else {}
        if step["action"] == "up" and last.get("action") == "down" and last["key"] == step["key"]:
            out[-1] = {"action": "tap", "key": step["key"], "hold_ms": max(1, last["delay_ms"]),
                       "delay_ms": step["delay_ms"]}
        else:
            out.append(dict(step))
    return out


def press(binding):
    """Steps that press a key or shortcut once."""
    *held, key = binding.split("+")
    return ([{"action": "down", "key": k, "delay_ms": 10} for k in held]
            + [{"action": "tap", "key": key, "hold_ms": 40, "delay_ms": 10}]
            + [{"action": "up", "key": k, "delay_ms": 10} for k in reversed(held)])


class Recorder:
    """Turns raw key transitions into steps with their real timing."""

    def __init__(self):
        self.events = []

    def add(self, key, down, now):
        held = {k for k, d, _ in self.events if d} - {k for k, d, _ in self.events if not d}
        state = {}
        for k, d, _ in self.events:
            state[k] = d
        if state.get(key, False) != down:       # ignores auto-repeat and stray releases
            self.events.append((key, down, now))
        return held

    def steps(self):
        state = {}
        for key, down, _ in self.events:
            state[key] = down
        end = self.events[-1][2] if self.events else 0
        events = self.events + [(k, False, end) for k, d in state.items() if d]
        out, i = [], 0
        ms = lambda a, b: min(60000, max(0, round((b - a) * 1000)))
        while i < len(events):
            key, down, at = events[i]
            if down and i + 1 < len(events) and events[i + 1][:2] == (key, False):
                up = events[i + 1][2]
                gap = ms(up, events[i + 2][2]) if i + 2 < len(events) else 0
                out.append({"action": "tap", "key": key, "hold_ms": max(1, ms(at, up)), "delay_ms": gap})
                i += 2
            else:
                gap = ms(at, events[i + 1][2]) if i + 1 < len(events) else 0
                out.append({"action": "down" if down else "up", "key": key, "delay_ms": gap})
                i += 1
        return out


class Flow(Gtk.Widget):
    """Children side by side, wrapping onto new lines. Call clear() before letting go of one."""
    __gtype_name__ = "LgTechFlow"
    GAP = 8

    def __init__(self):
        super().__init__(hexpand=True)

    def clear(self):
        while (child := self.get_first_child()) is not None:
            child.unparent()

    def append(self, child):
        child.set_parent(self)

    def children(self):
        child = self.get_first_child()
        while child is not None:
            if child.get_visible():
                yield child
            child = child.get_next_sibling()

    def _arrange(self, width):
        rows, x = [[]], 0
        for child in self.children():
            wide = child.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
            tall = child.measure(Gtk.Orientation.VERTICAL, wide)[1]
            if rows[-1] and x + wide > width:
                rows.append([])
                x = 0
            rows[-1].append((child, x, wide, tall))
            x += wide + self.GAP
        return rows

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, orientation, for_size):
        sizes = [c.measure(Gtk.Orientation.HORIZONTAL, -1) for c in self.children()]
        if orientation == Gtk.Orientation.HORIZONTAL:
            low = max((s[0] for s in sizes), default=0)
            return low, max(low, sum(s[1] + self.GAP for s in sizes)), -1, -1
        rows = self._arrange(for_size if for_size > 0 else 600)
        tall = sum(max((t for *_, t in row), default=0) + self.GAP for row in rows)
        return tall, tall, -1, -1

    def do_size_allocate(self, width, _height, _baseline):
        y = 0
        for row in self._arrange(width):
            line = max((t for *_, t in row), default=0)
            for child, x, wide, tall in row:
                area = Gdk.Rectangle()
                area.x, area.y, area.width, area.height = x, y + (line - tall) // 2, wide, tall
                child.size_allocate(area, -1)
            y += line + self.GAP


class KeyPicker(Gtk.MenuButton):
    """Choose a key by pressing it or by searching a list."""

    def __init__(self, key, picked):
        super().__init__(label=actions.key_label(key), tooltip_text="Choose a key")
        self._picked = picked
        self._built = False
        self.pop = Gtk.Popover()
        self.pop.connect("show", lambda _p: self._build())
        self.set_popover(self.pop)

    def _build(self):
        if self._built:
            return
        self._built = True
        search = Gtk.SearchEntry(placeholder_text="Search keys")
        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        choices = [(t, k) for k, t in actions.POINTER_KEYS.items()] + [
            (t, k) for _, t, k in actions.catalog()["keys"]] + [
            (t, k) for _, t, k in actions.ACTIONS if "+" not in k]
        for title, key in choices:
            row = Gtk.ListBoxRow(child=label(title), css_classes=["pick"])
            row.key, row.text = key, title.lower()
            rows.append(row)
        rows.set_filter_func(lambda r: search.get_text().strip().lower() in r.text)
        search.connect("search-changed", lambda _e: rows.invalidate_filter())
        rows.connect("row-activated", lambda _l, r: self._choose(r.key))
        self.pop.set_child(box(KeyGrabber("Press the key", self._choose, single=True), search,
                               scroller(rows, height_request=260, width_request=230), vertical=True))

    def _choose(self, key):
        self.set_label(actions.key_label(key))
        self.pop.popdown()
        self._picked(key)


class Pick(Gtk.Popover):
    """A searchable list; picking a row calls back with its value."""

    def __init__(self, parent, items, picked):
        super().__init__()
        self.set_parent(parent)
        self.connect("closed", lambda _p: GLib.idle_add(self.unparent))
        search = Gtk.SearchEntry(placeholder_text="Search")
        self.rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        for title, note, value in items:
            row = Gtk.ListBoxRow(css_classes=["pick"], child=box(label(title, hexpand=True, ellipsize=3),
                                                                 label(note, "dim", "small", ellipsize=3)))
            row.value, row.text = value, f"{title} {note}".lower()
            self.rows.append(row)
        self.rows.set_filter_func(lambda r: search.get_text().strip().lower() in r.text)
        search.connect("search-changed", lambda _e: self.rows.invalidate_filter())
        self.rows.connect("row-activated", lambda _l, r: (self.popdown(), picked(r.value)))
        self.set_child(box(search, scroller(self.rows, height_request=300, width_request=320), vertical=True))


def programs():
    """(name, command, command) of every installed application."""
    out = {}
    for app in Gio.AppInfo.get_all():
        command = " ".join(w for w in (app.get_commandline() or "").split() if not w.startswith("%"))
        if app.should_show() and command:
            out[app.get_display_name()] = command
    return [(title, command.split()[0].rsplit("/", 1)[-1], command) for title, command in sorted(out.items(), key=lambda i: i[0].lower())]


class Macros(Gtk.Box):
    title = "Macros"

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.name = None            # saved name of the macro being edited; None for a new one
        self.draft, self.clean, self.part = None, None, "steps"
        self.flows = []
        self.connect("unrealize", lambda _w: self._clear_steps())
        self.chosen = None          # (part, index) of the highlighted step
        self.adding = None          # the part whose "+" menu is open
        self.library = None
        self.recorder = None
        self.detailed = False
        self._loading = False
        self.search = Gtk.SearchEntry(placeholder_text="Search for a macro")
        self.search.connect("search-changed", lambda _e: self.list.invalidate_filter())
        self.list = Gtk.ListBox(css_classes=["library"])
        self.list.set_filter_func(lambda r: self.search.get_text().strip().lower() in r.name.lower())
        self.list.connect("row-activated", lambda _l, row: self.leave(lambda: self.open(row.name)))
        self.list.set_placeholder(label("No macros yet.", "dim", margin_top=12))
        self.append(panel("Macros", self.search, button("CREATE NEW MACRO", self.create), scroller(self.list)))
        self.stack = Gtk.Stack(hexpand=True, hhomogeneous=False, vhomogeneous=False)
        self.stack.add_named(box(label("Record keys, type text or start a program with one button.", "heading", xalign=0.5),
                                 label("Create a macro, then drag it onto your mouse in Assignments.", "dim", xalign=0.5),
                                 vertical=True, valign=Gtk.Align.CENTER, hexpand=True), "empty")
        self.stack.add_named(self._build_chooser(), "choose")
        self.stack.add_named(self._build_editor(), "editor")
        self.append(self.stack)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._shortcut)
        self.add_controller(keys)
        self._show()

    # -- building the page
    def _build_chooser(self):
        self.new_name = Gtk.Entry(max_length=48, placeholder_text="Name This Macro", css_classes=["macro-name"], width_chars=26)
        name(self.new_name, "Name this macro")
        tiles = box(spacing=34, halign=Gtk.Align.CENTER)
        self.tiles = {}
        for key, title, icon, note in TYPES:
            tile = Gtk.Button(css_classes=["tile"], child=Gtk.Image(icon_name=icon, pixel_size=30), tooltip_text=note,
                              halign=Gtk.Align.CENTER)
            name(tile, f"{title.capitalize()}: {note}")
            tile.connect("clicked", lambda _b, k=key: self._begin(k))
            self.tiles[key] = tile
            words, more = label(title, "tile-title", xalign=0.5, wrap=True), label(note, "dim", "small", xalign=0.5, wrap=True)
            for text in (words, more):
                text.set_max_width_chars(18)
                text.set_justify(Gtk.Justification.CENTER)
            tiles.append(box(tile, words, more, vertical=True, spacing=12, width_request=140))
        return box(self._closer(), box(self.new_name, halign=Gtk.Align.CENTER),
                   label("SELECT A TYPE OF MACRO YOU WANT TO CREATE", "stage-title", xalign=0.5), tiles,
                   vertical=True, spacing=40, css=["page"])

    def _closer(self):
        return button("", lambda: self.leave(self._close), "flat", icon="lgtech-close-symbolic", tip="Close",
                      halign=Gtk.Align.CENTER)

    def _build_editor(self):
        self.title_entry = Gtk.Entry(max_length=48, placeholder_text="Name This Macro", css_classes=["macro-name"], hexpand=True)
        name(self.title_entry, "Macro name")
        self.title_entry.connect("changed", lambda _e: self._touched())
        self.kinds = {}
        kinds, group = box(label("Macro type", "dim"), spacing=6), None
        for key, title, icon, note in TYPES:
            toggle = Gtk.ToggleButton(css_classes=["kind"], icon_name=icon, group=group, tooltip_text=f"{title.capitalize()}. {note}")
            name(toggle, title.capitalize())
            group = group or toggle
            toggle.connect("toggled", lambda b, k=key: b.get_active() and self._set_kind(k))
            self.kinds[key] = toggle
            kinds.append(toggle)
        self.options = Gtk.Popover(child=self._build_options(), halign=Gtk.Align.END)
        options = Gtk.MenuButton(label="MACRO OPTIONS", popover=self.options, css_classes=["options"], valign=Gtk.Align.CENTER)
        self.sections = box(vertical=True, spacing=26)
        self.pad = Gtk.Button(css_classes=["grabber", "armed"], label="")
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", lambda _c, _k, code, _s: self._key(code, True))
        keys.connect("key-released", lambda _c, _k, code, _s: self._key(code, False))
        self.pad.add_controller(keys)
        clicks = Gtk.GestureClick(button=0, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        clicks.connect("pressed", lambda g, *_: self._mouse(g, True))
        clicks.connect("released", lambda g, *_: self._mouse(g, False))
        self.pad.add_controller(clicks)
        self.stop_button = button("STOP RECORDING", self._stop_recording, "recording", icon="lgtech-record-symbolic")
        self.save_button = button("SAVE", self.save, "primary", width_request=170)
        self.test_button = button("TEST", self._test, tip="Plays once after 2 seconds, into whichever window has focus", width_request=90)
        foot = box(self.test_button, self.save_button, halign=Gtk.Align.CENTER, spacing=10)
        return box(self._closer(), self.title_entry, box(kinds, label("", hexpand=True), options),
                   scroller(self.sections, margin_top=24), foot, vertical=True, spacing=12, css=["page"])

    def _build_options(self):
        self.standard = Gtk.CheckButton(label="USE STANDARD DELAYS", hexpand=True)
        self.standard.connect("toggled", lambda _b: self._set_standard())
        self.standard_ms = spin(5, 60000, 5, STANDARD_DELAY, lambda _v: self._set_standard(), 5, "Standard delay in ms")
        self.standard_note = label("", "dim", "small", wrap=True)
        self.updown = Gtk.CheckButton(label="SHOW KEY DOWN / KEY UP")
        self.updown.connect("toggled", lambda b: self._set_detailed(b.get_active()))
        self.times = spin(1, 1000, 1, 1, self._set_times, 5, "How many times to play")
        self.gap = spin(0, 60000, 10, 50, lambda v: self._set("repeat_delay_ms", v), 5, "Delay between repeats, in ms")
        self.times_box = box(label("PLAY THIS MANY TIMES", hexpand=True), self.times)
        self.gap_box = box(label("DELAY BETWEEN REPEATS (ms)", hexpand=True), self.gap)
        self.colors = box(spacing=4)
        for color in (*COLORS, None):
            chip = Gtk.Button(css_classes=["swatch"], tooltip_text=color or "No color")
            name(chip, f"Macro color {color or 'none'}")
            dot = Gtk.DrawingArea(content_width=20, content_height=20)
            dot.set_draw_func(self._draw_color, color)
            chip.set_child(dot)
            chip.connect("clicked", lambda _b, c=color: self._set_color(c))
            self.colors.append(chip)
        self.delete_button = button("DELETE THIS MACRO", self._delete, "flat", icon="user-trash-symbolic")
        return box(box(self.standard, self.standard_ms), self.standard_note, self.updown, self.times_box, self.gap_box,
                   Gtk.Separator(), label("MACRO COLOR", "group"), self.colors, Gtk.Separator(), self.delete_button,
                   vertical=True, spacing=10, css=["options-body"], width_request=300)

    def _draw_color(self, _area, cr, w, h, color):
        rgb = [int((color or "#59606A")[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        cr.set_source_rgb(*rgb)
        cr.arc(w / 2, h / 2, 8, 0, 6.3)
        cr.fill() if color else cr.stroke()
        if self.draft and self.draft["color"] == color:
            cr.set_source_rgb(1, 1, 1)
            cr.set_line_width(2)
            cr.arc(w / 2, h / 2, 9, 0, 6.3)
            cr.stroke()

    # -- editing the draft
    def _touched(self):
        if not self._loading:
            self._buttons()

    def _set(self, key, value):
        if not self._loading and self.draft:
            self.draft[key] = value
            self._buttons()

    def _set_kind(self, kind):
        if not self._loading:
            self._stop_recording()
            self.draft["repeat"] = "times" if kind == "once" and self.draft["times"] > 1 else kind
            self.part, self.adding, self.chosen = "steps", None, None
            self._show()

    def _set_times(self, times):
        if not self._loading:
            self.draft.update(times=times, repeat="times" if times > 1 else "once")
            self._buttons()

    def _set_standard(self):
        if not self._loading:
            self._set("standard_delay_ms", self.standard_ms.get_value_as_int() if self.standard.get_active() else None)
            self._show_options()
            self._show_steps()

    def _set_detailed(self, on):
        if not self._loading and on != self.detailed:
            self._stop_recording()
            self.detailed, self.chosen = on, None
            self._reshape()
            self._show_steps()

    def _reshape(self):
        for part, _ in PARTS:
            steps = join(self.draft[part])
            self.draft[part] = split(steps) if self.detailed else steps

    def _set_color(self, color):
        self._set("color", color)
        child = self.colors.get_first_child()
        while child is not None:
            child.get_child().queue_draw()
            child = child.get_next_sibling()

    def _add(self, *steps, part=None):
        self._stop_recording()
        self.part = part or self.part
        self.adding = None
        self.draft[self.part] += split(steps) if self.detailed else steps
        self.chosen = (self.part, len(self.draft[self.part]) - 1)
        self._show_steps()
        self._buttons()

    def _change(self, step, key, value):
        step[key] = value
        self._buttons()

    def _move(self, part, index, to_part, to):
        """Move a step in front of another one (or to the end)."""
        step = self.draft[part].pop(index)
        if part == to_part and to > index:
            to -= 1
        self.draft[to_part].insert(to, step)
        self.chosen = (to_part, to)
        self._show_steps()
        self._buttons()

    def _remove(self, index, part=None):
        part = part or self.part
        del self.draft[part][index]
        left = len(self.draft[part])
        self.chosen = (part, min(index, left - 1)) if left else None
        self._show_steps()
        self._buttons()

    def _shortcut(self, _c, key, _code, _state):
        if key in (Gdk.KEY_Delete, Gdk.KEY_BackSpace) and self.chosen and self.draft and not self.recorder \
                and not isinstance(self.win.get_focus(), (Gtk.Text, Gtk.Entry)):
            self._remove(self.chosen[1], self.chosen[0])
            return True
        return False

    def _payload(self):
        draft = deepcopy(self.draft)
        for part, _ in PARTS:
            draft[part] = join(draft[part])
        if draft["repeat"] != "sequence":
            del draft["hold_steps"], draft["release_steps"]
        return draft

    def _dirty(self):
        return self.draft is not None and (self._payload(), self.title_entry.get_text().strip()) != self.clean

    def leave(self, then):
        """Run ``then``, first asking if there are unsaved changes."""
        self._stop_recording()
        if self._dirty() and (self.name or any(self.draft[p] for p, _ in PARTS)):
            confirm(self.win, "Discard changes?", "This macro has changes that are not saved.", "Discard", then)
        else:
            then()

    def _close(self):
        self.draft = self.name = None
        self._show()

    def create(self):
        def go():
            self._close()
            self.new_name.set_text("")
            self.stack.set_visible_child_name("choose")
            self.new_name.grab_focus()
        self.leave(go)

    def _begin(self, kind):
        self.name = None
        taken = self.win.state["macros"]
        title = self.new_name.get_text().strip() or "New macro"
        self._load(profiles.unique(title, taken), blank(kind))

    def open(self, title):
        self.name = title
        self._load(title, blank() | {"standard_delay_ms": None} | deepcopy(self.win.state["macros"][title]))

    def _load(self, title, draft):
        self.draft, self.part, self.chosen, self.adding = draft, "steps", None, None
        self._loading = True
        self.title_entry.set_text(title)
        self._loading = False
        self._reshape()
        self.clean = (self._payload(), title)
        self._show()

    def save(self):
        self._stop_recording()
        title = self.title_entry.get_text().strip()
        if self.win.do("save_macro", name=title, macro=self._payload(), old_name=self.name,
                       done="Macro saved. Drag it onto a mouse button."):
            self._close()
            self.win.show_page("assignments").show_tab("macros")

    def _test(self):
        self._stop_recording()
        self.win.do("test_macro", macro=self._payload(), done="Playing in 2 seconds. Focus the window to test it in.")

    def _delete(self):
        self.options.popdown()
        used = [t for t, p in self.win.state["profiles"].items()
                if "@" + self.name in [*p["bindings"].values(), *p["shift_bindings"].values()]]
        text = f"It is assigned in: {', '.join(used)}." if used else "It is not assigned to any button."

        def go():
            self._stop_recording()
            title, self.name, self.draft = self.name, None, None
            self.win.do("delete_macro", name=title)
            self._show()
        confirm(self.win, f"Delete “{self.name}”?", text, "Delete", go)

    # -- recording
    def _record(self, part="steps"):
        self._stop_recording()
        self.part, self.adding, self.chosen = part, None, None
        self.recorder = Recorder()
        grab_shortcuts(self, True)
        self._show_steps()
        GLib.idle_add(lambda: self.recorder and self.pad.grab_focus() and False)

    def _stop_recording(self):
        recorder, self.recorder = self.recorder, None
        if recorder:
            grab_shortcuts(self, False)
            steps = recorder.steps()
            self.draft[self.part] += split(steps) if self.detailed else steps
            self._show_steps()
            self._buttons()

    def _capture(self, key, down):
        if self.recorder is None or key is None:
            return False
        self.recorder.add(key, down, time.monotonic())
        if len(self.recorder.events) >= 900:
            self._stop_recording()
            self.win.toast("Recording stopped: a macro holds up to 500 steps.")
        else:
            self._show_pad()
        return True

    def _show_pad(self):
        recent = [key for key, down, _ in self.recorder.events if down][-8:]
        self.pad.set_label("  ".join(actions.key_label(k) for k in recent) or
                           "Press keys now. Click here to record mouse buttons.")

    def _key(self, code, down):
        return self._capture(key_from_event(code), down) or self.recorder is not None

    def _mouse(self, gesture, down):
        if self._capture(MOUSE.get(gesture.get_current_button()), down):
            self.pad.grab_focus()
            if not down:
                gesture.set_state(Gtk.EventSequenceState.CLAIMED)

    # -- display
    def _show(self):
        for row in self._rows():
            if row.name == self.name:
                self.list.select_row(row)
        if self.name is None:
            self.list.unselect_all()
        self.stack.set_visible_child_name("editor" if self.draft else "empty")
        if self.draft is None:
            return
        self._loading = True
        self.kinds["once" if self.draft["repeat"] == "times" else self.draft["repeat"]].set_active(True)
        self._loading = False
        self._show_options()
        self._show_steps()
        self._buttons()

    def _show_options(self):
        self._loading = True
        draft, standard = self.draft, self.draft["standard_delay_ms"]
        self.standard.set_active(standard is not None)
        if standard is not None:
            self.standard_ms.set_value(standard)
        self.standard_ms.set_sensitive(standard is not None)
        self.standard_note.set_label("Every step waits the same time." if standard is not None else
                                     "Every step keeps its own delay. Click a delay to change it.")
        self.updown.set_active(self.detailed)
        self.times.set_value(draft["times"])
        self.gap.set_value(draft["repeat_delay_ms"])
        self.times_box.set_visible(draft["repeat"] in ("once", "times"))
        self.gap_box.set_visible(draft["repeat"] != "once")
        self.delete_button.set_visible(self.name is not None)
        self._loading = False
        self._set_color(draft["color"])

    def _rows(self):
        out, i = [], 0
        while (row := self.list.get_row_at_index(i)) is not None:
            out.append(row)
            i += 1
        return out

    def _buttons(self):
        ready = any(self.draft[p] for p, _ in PARTS if p == "steps" or self.draft["repeat"] == "sequence")
        named = bool(self.title_entry.get_text().strip())
        self.save_button.set_sensitive(ready and named and (self._dirty() or self.name is None))
        self.test_button.set_sensitive(ready)

    def _clear_steps(self):
        for widget in (self.pad, self.stop_button):
            if widget.get_parent():
                widget.get_parent().remove(widget)
        for flow in self.flows:
            flow.clear()
        self.flows = []
        clear(self.sections)

    def _show_steps(self):
        self._clear_steps()
        if self.draft is None:
            return
        for part, title in PARTS if self.draft["repeat"] == "sequence" else PARTS[:1]:
            section = box(vertical=True, spacing=12)
            if self.draft["repeat"] == "sequence":
                section.append(label(title, "group"))
            flow = Flow()
            self.flows.append(flow)
            steps = self.draft[part]
            for i, step in enumerate(steps):
                flow.append(self._chip(part, i, step))
                if self.draft["standard_delay_ms"] is None and step["action"] != "delay":
                    flow.append(self._gap(step))
            section.append(flow)
            if self.recorder and self.part == part:
                section.append(box(self.pad, self.stop_button))
                self._show_pad()
            else:
                self._plus(part, flow, section, bool(steps))
            self.sections.append(section)

    def _plus(self, part, flow, section, started):
        if self.adding == part:
            menu = box(vertical=True, spacing=6)
            for kind, title, icon in ADDERS:
                item = button(title, lambda k=kind: self._adder(k, part), "adder", kind, icon=icon, halign=Gtk.Align.START)
                menu.append(item)
                item.kind = kind
            section.append(box(button("", lambda: self._open_adder(None), "plus", icon="lgtech-close-symbolic", tip="Cancel",
                                      valign=Gtk.Align.START), menu, spacing=14))
            self.menu = menu
            return
        plus = button("", lambda: self._open_adder(part), "plus", icon="lgtech-plus-symbolic", tip="Add a step")
        tail = box(plus, spacing=12)
        if not started:
            tail.append(button("START NOW", lambda: self._open_adder(part), "flat"))
        target = Gtk.DropTarget.new(str, Gdk.DragAction.MOVE)
        target.connect("drop", lambda _t, value, _x, _y: self._drop(value, part, len(self.draft[part])))
        tail.add_controller(target)
        flow.append(tail)

    def _open_adder(self, part):
        self.adding = part
        self._show_steps()

    def _adder(self, kind, part):
        if kind == "record":
            self._record(part)
        elif kind == "text":
            self._add({"action": "text", "text": "Hello", "delay_ms": 0}, part=part)
        elif kind == "delay":
            self._add({"action": "delay", "ms": STANDARD_DELAY}, part=part)
        else:
            shortcut = lambda b: " + ".join(actions.key_label(k) for k in b.split("+"))
            catalog = actions.catalog()
            if kind == "launch":
                items = [("Type a command…", "", "")] + programs()
            elif kind == "action":
                items = [(t, shortcut(b) if t != shortcut(b) else g, b) for tab in ("commands", "keys") for g, t, b in catalog[tab]]
            else:
                items = [(t, g, b) for g, t, b in catalog["actions"]] + [(t, "Mouse", k) for k, t in actions.POINTER_KEYS.items()]
            row = self.menu.get_first_child()
            while row.kind != kind:
                row = row.get_next_sibling()
            picked = (lambda c: self._add({"action": "launch", "command": c, "delay_ms": 0}, part=part)) if kind == "launch" \
                else (lambda b: self._add(*press(b), part=part))
            self.picker = Pick(row, items, picked)
            self.picker.popup()

    def _face(self, step):
        """(kind for its color, icon or None, text) shown on a step."""
        kind = step["action"]
        if kind in ("tap", "down", "up"):
            if step["key"].startswith("BTN_"):
                return "mouse", f"lgtech-mouse-{MOUSE_ICONS.get(step['key'], 'side')}-symbolic", ""
            return "key", None, actions.key_label(step["key"])
        if kind == "text":
            text = step["text"].replace("\n", " ")
            return "text", "lgtech-text-symbolic", text[:24] + ("…" if len(text) > 24 else "") or "…"
        if kind == "launch":
            return "launch", "lgtech-launch-symbolic", (step["command"].split() or ["Choose a program"])[0].rsplit("/", 1)[-1][:24]
        return "delay", "lgtech-clock-symbolic", f"{step['ms']} ms"

    def _chip(self, part, index, step):
        kind, icon, text = self._face(step)
        chip = Gtk.MenuButton(css_classes=["step-chip", kind], always_show_arrow=False)
        face = box(spacing=6, halign=Gtk.Align.CENTER)
        if icon:
            face.append(Gtk.Image(icon_name=icon, pixel_size=22 if kind == "mouse" else 14))
        if text:
            face.append(Gtk.Label(label=text))
        arrow = {"down": "▼", "up": "▲"}.get(step["action"])
        if arrow:
            face.append(label(arrow, "small"))
        chip.set_child(face)
        verb = {"tap": "Press ", "down": "Hold down ", "up": "Let go of "}.get(step["action"], "")
        spoken = f"{verb}{actions.key_label(step['key']) if 'key' in step else text}"
        chip.set_tooltip_text(spoken)
        name(chip, f"Step {index + 1}: {spoken}")
        if self.chosen == (part, index):
            chip.add_css_class("chosen")
        pop = Gtk.Popover()
        pop.connect("show", lambda _p: self._open_step(chip, pop, part, index, step))
        pop.connect("closed", lambda _p: GLib.idle_add(self._show_steps) and None)
        chip.set_popover(pop)
        drag = Gtk.DragSource(actions=Gdk.DragAction.MOVE)
        drag.connect("prepare", lambda *_: Gdk.ContentProvider.new_for_value(f"step {part} {index}"))
        drag.connect("drag-begin", lambda _s, d: Gtk.DragIcon.get_for_drag(d).set_child(label(spoken, "drag-chip")))
        chip.add_controller(drag)
        target = Gtk.DropTarget.new(str, Gdk.DragAction.MOVE)
        target.connect("drop", lambda _t, value, _x, _y: self._drop(value, part, index))
        chip.add_controller(target)
        return chip

    def _drop(self, value, part, index):
        word, *place = value.split(" ")
        if word != "step" or len(place) != 2 or place[0] not in dict(PARTS) or not place[1].isdigit() \
                or int(place[1]) >= len(self.draft[place[0]]):
            return False
        # Not during the drop itself: that would destroy the widget being dragged.
        GLib.idle_add(lambda: self._move(place[0], int(place[1]), part, index) and False)
        return True

    def _gap(self, step):
        pop = Gtk.Popover()
        pop.connect("show", lambda _p: pop.set_child(self._number(step, "delay_ms", 0, "Wait before the next step")))
        pop.connect("closed", lambda _p: GLib.idle_add(self._show_steps) and None)
        gap = Gtk.MenuButton(label=f"{step['delay_ms']} ms", css_classes=["gap"], popover=pop, tooltip_text="Change this delay")
        return gap

    def _number(self, step, key, low, text):
        return box(label(text, hexpand=True), spin(low, 60000, 5, step[key], lambda v: self._change(step, key, v), 6, f"{text}, ms"),
                   label("ms", "dim"))

    def _open_step(self, chip, pop, part, index, step):
        self.chosen = (part, index)
        chip.add_css_class("chosen")
        kind, rows = step["action"], []
        if "key" in step:
            rows.append(box(label("Key", hexpand=True), KeyPicker(step["key"], lambda key: self._change(step, "key", key))))
            if kind == "tap" and self.draft["standard_delay_ms"] is None:
                rows.append(self._number(step, "hold_ms", 1, "Held for"))
        elif kind == "delay":
            rows.append(self._number(step, "ms", 1, "Wait"))
        else:
            field, hint = ("text", "Text to type (US keyboard layout)") if kind == "text" else (
                "command", "Program to run, e.g. firefox")
            entry = Gtk.Entry(text=step[field], placeholder_text=hint, width_chars=34)
            name(entry, hint)
            entry.connect("changed", lambda e: self._change(step, field, e.get_text()))
            entry.connect("activate", lambda _e: pop.popdown())
            rows += [label(hint, "dim", "small"), entry]
        rows.append(button("Remove", lambda: (pop.popdown(), self._remove(index, part)), "flat", icon="user-trash-symbolic"))
        pop.set_child(box(*rows, vertical=True, spacing=10, css=["options-body"]))

    def update(self, state):
        if state["macros"] == self.library:
            return
        self.library = state["macros"]
        self.list.remove_all()
        icons = {k: icon for k, _, icon, _ in TYPES} | {"times": "lgtech-once-symbolic"}
        for title, macro in self.library.items():
            badge = Gtk.Image(icon_name=icons[macro["repeat"]], pixel_size=14)
            color = (macro.get("color") or "#59606A")[1:]
            dot = Gtk.DrawingArea(content_width=10, content_height=10, valign=Gtk.Align.CENTER)
            dot.set_draw_func(lambda _a, cr, w, h, c: (cr.set_source_rgb(*(int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))),
                                                       cr.arc(w / 2, h / 2, 5, 0, 6.3), cr.fill()), color)
            row = Gtk.ListBoxRow(css_classes=["pick"], child=box(dot, label(title, ellipsize=3, hexpand=True), badge, spacing=10))
            row.name = title
            self.list.append(row)
            if title == self.name:
                self.list.select_row(row)
        if self.name and self.name not in self.library:
            self._stop_recording()
            self._close()
