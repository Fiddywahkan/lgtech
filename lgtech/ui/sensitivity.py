"""Sensitivity: DPI speeds, DPI Shift and report rate."""
import math

from .widgets import Gtk, Later, box, button, clear, label, name, panel, scroller, spin

MARKS = (100, 200, 400, 800, 1600, 3200, 6400, 12800, 25600, 51200)
MAX_SPEEDS = 5


class Slider(Gtk.DrawingArea):
    """Logarithmic DPI scale. Click to add, drag to change, drag away to remove."""

    def __init__(self, page):
        super().__init__(hexpand=True, height_request=260)
        self.page = page
        self.held = None        # index into page.speeds, or "shift"
        self.away = False
        self.set_draw_func(self._draw)
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._begin)
        drag.connect("drag-update", self._move)
        drag.connect("drag-end", self._end)
        self.add_controller(drag)
        name(self, "DPI scale. The same speeds can be edited in the list on the left.")

    def _x(self, dpi, width):
        low, high = self.page.low, self.page.high
        return 50 + (width - 100) * math.log(dpi / low) / math.log(high / low)

    def _dpi(self, x):
        low, high = self.page.low, self.page.high
        part = min(1, max(0, (x - 50) / max(1, self.get_width() - 100)))
        return self.page.snap(low * (high / low) ** part)

    def _begin(self, gesture, x, y):
        width, middle = self.get_width(), self.get_height() / 2
        points = [(abs(self._x(d, width) - x), i) for i, d in enumerate(self.page.speeds)]
        near = min(points, default=(99, None))
        self.held, self.away = None, False
        if abs(self._x(self.page.shift, width) - x) < 14 and y > middle:
            self.held = "shift"
        elif near[0] < 14:
            self.held = near[1]
            self.page.choose(self.page.speeds[near[1]])
        elif abs(y - middle) < 40:
            self.held = self.page.add(self._dpi(x))

    def _move(self, gesture, dx, dy):
        if self.held is None:
            return
        ok, x, _y = gesture.get_start_point()
        dpi = self._dpi(x + dx)
        if self.held == "shift":
            self.page.shift = dpi
        elif abs(dx) > 3 or abs(dy) > 3:
            self.away = abs(dy) > 70 and len(self.page.speeds) > 1
            if dpi not in self.page.speeds:
                self.page.replace(self.held, dpi)
        self.queue_draw()

    def _end(self, *_):
        if self.away and isinstance(self.held, int):
            self.page.remove(self.page.speeds[self.held])
        elif self.held is not None:
            self.page.changed()
        self.held, self.away = None, False
        self.queue_draw()

    def _draw(self, _a, cr, width, height):
        middle = height / 2
        cr.select_font_face("sans-serif")

        def text(value, x, y, size, color):
            cr.set_source_rgba(*color)
            cr.set_font_size(size)
            extent = cr.text_extents(str(value))
            cr.move_to(x - extent.width / 2, y)
            cr.show_text(str(value))
            cr.new_path()
        cr.set_line_width(2)
        cr.set_source_rgba(.35, .38, .42, 1)
        cr.move_to(50, middle)
        cr.line_to(width - 50, middle)
        cr.stroke()
        for mark in [self.page.low] + [m for m in MARKS if self.page.low < m < self.page.high] + [self.page.high]:
            x = self._x(mark, width)
            cr.set_source_rgba(.35, .38, .42, 1)
            cr.move_to(x, middle - 5)
            cr.line_to(x, middle + 5)
            cr.stroke()
            text(mark, x, height - 24, 11, (.55, .58, .62, 1))
        x = self._x(self.page.shift, width)
        cr.set_source_rgba(1, .78, .1, 1)
        for px, py in ((x, middle + 14), (x + 8, middle + 22), (x, middle + 30), (x - 8, middle + 22)):
            cr.line_to(px, py)
        cr.fill()
        text(self.page.shift, x, middle + 50, 13, (1, .78, .1, 1))
        for i, dpi in enumerate(self.page.speeds):
            x, current = self._x(dpi, width), dpi == self.page.current
            alpha = .3 if self.away and self.held == i else 1
            color = (0, .72, .99, alpha) if current else (.95, .96, .97, alpha)
            cr.set_source_rgba(*color)
            cr.arc(x, middle, 9 if current else 7, 0, 6.3)
            cr.fill()
            text(dpi, x, middle - (24 if i % 2 == 0 else 44), 15 if current else 13, color)


class Sensitivity(Gtk.Box):
    title = "Sensitivity"

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.low, self.high, self.step = 100, 25600, 50
        self.speeds, self.current, self.shift, self.rate = [1200], 1200, 400, 1000
        self._rates = None
        self.save = Later(self._save)
        self.rows = box(vertical=True, spacing=6)
        self.add_button = button("Add speed", self._add_next, icon="list-add-symbolic")
        self.shift_row = box()
        self.rate_box = box(spacing=0, css=["segments"], halign=Gtk.Align.START)
        self.rate_note = label("", "dim", "small", wrap=True)
        self.full = button("Turn on Full Control", lambda: win.show_page("settings"), "flat", halign=Gtk.Align.START)
        side = panel(
            "Sensitivity (DPI)",
            label("DPI is how far the pointer moves. Switch between these speeds with your DPI buttons.", "dim", wrap=True),
            label("DPI SPEEDS", "group"), self.rows, self.add_button,
            label("DPI SHIFT SPEED", "group", "yellow"), self.shift_row,
            label("REPORT RATE (PER SECOND)", "group"), self.rate_box, self.rate_note, self.full,
            button("Restore default settings", self._restore, margin_top=8))
        self.slider = Slider(self)
        self.live = label("", "big-number", xalign=0.5)
        right = box(label("DPI SPEEDS", "stage-title", xalign=0.5), self.live,
                    label("Click the line to add a speed. Drag a speed to change it, or drag it away to remove it.\n"
                          "The yellow marker is used while you hold a DPI Shift button.", "dim", xalign=0.5,
                          justify=Gtk.Justification.CENTER),
                    self.slider, vertical=True, spacing=14, valign=Gtk.Align.CENTER, hexpand=True, css=["stage-pad"])
        self.append(scroller(side, propagate_natural_width=True))
        self.append(right)

    def snap(self, value):
        return int(max(self.low, min(self.high, self.low + round((value - self.low) / self.step) * self.step)))

    # -- edits, each followed by an autosave
    def changed(self):
        self._show()
        self.save()

    def choose(self, dpi):
        self.current = dpi
        self.changed()

    def add(self, dpi):
        if len(self.speeds) >= MAX_SPEEDS:
            self.win.toast(f"You can have up to {MAX_SPEEDS} speeds.")
            return None
        if dpi in self.speeds:
            return None
        self.speeds = sorted([*self.speeds, dpi])
        self.current = dpi
        self.changed()
        return self.speeds.index(dpi)

    def _add_next(self):
        dpi = self.snap(self.speeds[-1] * 2)
        while dpi in self.speeds and dpi > self.low:
            dpi = self.snap(dpi - max(self.step, 100))
        self.add(dpi)

    def replace(self, index, dpi):
        """Change one speed, keeping order and never letting two merge."""
        old = self.speeds[index]
        lower = self.speeds[index - 1] + self.step if index else self.low
        upper = self.speeds[index + 1] - self.step if index + 1 < len(self.speeds) else self.high
        self.speeds[index] = max(lower, min(upper, dpi))
        if self.current == old:
            self.current = self.speeds[index]

    def remove(self, dpi):
        if len(self.speeds) > 1:
            self.speeds.remove(dpi)
            if self.current == dpi:
                self.current = min(self.speeds, key=lambda d: abs(d - dpi))
            self.changed()

    def _restore(self):
        self.save.cancel()
        self.win.do("reset_sensitivity", profile=self.win.state["active"])

    def _save(self):
        self.win.do("set_sensitivity", profile=self.profile, dpi=self.current, stages=self.speeds,
                    shift_dpi=self.shift, rate=self.rate)

    # -- display
    def _show(self):
        self.slider.queue_draw()
        # A field can also show a rejected duplicate; put the real value back once it is left.
        stale = [r for r in _children(self.rows) if r.field.get_value_as_int() != r.dpi
                 and not r.field.get_state_flags() & Gtk.StateFlags.FOCUS_WITHIN]
        if stale or [r.dpi for r in _children(self.rows)] != self.speeds:
            clear(self.rows)
            group = None
            for i, dpi in enumerate(self.speeds):
                pick = Gtk.CheckButton(group=group, tooltip_text="Use this speed")
                name(pick, f"Use {dpi} DPI")
                group = group or pick
                row = box(pick)
                field = spin(self.low, self.high, self.step, dpi, lambda v, r=row: self._typed(r, v), tip="DPI speed")
                row.append(field)
                row.append(button("", lambda r=row: self.remove(r.dpi), "flat", icon="user-trash-symbolic",
                                  tip="Remove this speed", sensitive=len(self.speeds) > 1))
                row.dpi, row.pick, row.field = dpi, pick, field
                pick.connect("toggled", lambda b, r=row: b.get_active() and r.dpi != self.current and self.choose(r.dpi))
                self.rows.append(row)
        for row in _children(self.rows):
            if row.dpi == self.current:
                row.pick.set_active(True)
        self.add_button.set_sensitive(len(self.speeds) < MAX_SPEEDS)
        if self.shift_field.get_value_as_int() != self.shift:
            self.shift_field.set_value(self.shift)

    def _typed(self, row, value):
        value = self.snap(value)
        if value == row.dpi or value in self.speeds:
            return
        index = self.speeds.index(row.dpi)      # rows may be out of order until the next redraw
        if self.current == row.dpi:
            self.current = value
        self.speeds[index] = row.dpi = value
        self.slider.queue_draw()
        self.save()
        if self.speeds != sorted(self.speeds):
            self.speeds.sort()

    def _set_shift(self, value):
        value = self.snap(value)
        if value != self.shift:
            self.shift = value
            self.slider.queue_draw()
            self.save()

    def _set_rate(self, rate):
        # Without Full Control the buttons only show the mouse's own rate.
        if rate != self.rate and self.win.state["device"]["host_mode"]:
            self.rate = rate
            self.save()

    def update(self, state):
        device, profile = state["device"], self.win.profile
        self.live.set_label(f"{device['dpi']} DPI now" if device["dpi"] else "")
        if self.save.pending or self.slider.held is not None:
            return
        limits = (device["dpi_min"], device["dpi_max"], device["dpi_step"])
        if limits != (self.low, self.high, self.step) or self.shift_row.get_first_child() is None:
            self.low, self.high, self.step = limits
            clear(self.rows)
            clear(self.shift_row)
            self.shift_field = spin(self.low, self.high, self.step, self.shift, self._set_shift, tip="DPI Shift speed")
            self.shift_row.append(self.shift_field)
        self.profile = state["active"]
        self.speeds, self.shift, self.rate = list(profile["stages"]), profile["shift_dpi"], profile["rate"]
        self.current = profile["dpi"]
        if self.current not in self.speeds:
            self.speeds = sorted({*self.speeds[:MAX_SPEEDS - 1], self.current})
        usable = device["host_mode"]
        if (device["rates"], usable) != self._rates:
            self._rates = (device["rates"], usable)
            clear(self.rate_box)
            group = None
            for rate in device["rates"]:
                toggle = Gtk.ToggleButton(label=str(rate), css_classes=["segment"], group=group, sensitive=usable)
                toggle.rate = rate
                group = group or toggle
                toggle.connect("toggled", lambda b: b.get_active() and self._set_rate(b.rate))
                self.rate_box.append(toggle)
        live = self.rate if usable and profile["tune"] else device["rate"]
        for toggle in _children(self.rate_box):
            if toggle.rate == live:
                if usable:
                    self.rate = live
                toggle.set_active(True)
        self.rate_note.set_label("" if usable or not device["rates"] else
                                 "The mouse only lets software change this in Full Control mode.")
        self.full.set_visible(not usable and bool(device["rates"]))
        self._show()


def _children(container):
    out, child = [], container.get_first_child()
    while child is not None:
        out.append(child)
        child = child.get_next_sibling()
    return out
