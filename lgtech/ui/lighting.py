"""Lighting: effect, color, speed and brightness per light."""
import colorsys
from copy import deepcopy
import math

from .widgets import GLib, Gdk, Gtk, Later, box, clear, label, name, panel, scroller

EFFECTS = (("fixed", "Fixed"), ("breathing", "Breathing"), ("cycle", "Color Cycle"), ("off", "Off"))
SWATCHES = ("#00B8FC", "#FF0040", "#8F45FF", "#FF7A00", "#00E11C", "#FFFFFF", "#FFD400", "#FF4FC8")


def hex_to_hsv(text):
    return colorsys.rgb_to_hsv(*(int(text[i:i + 2], 16) / 255 for i in (1, 3, 5)))


def hsv_to_hex(h, s, v):
    return "#" + "".join(f"{round(c * 255):02X}" for c in colorsys.hsv_to_rgb(h, s, v))


class Wheel(Gtk.DrawingArea):
    """Hue around the ring, saturation towards the center."""
    SIZE = 260

    def __init__(self, picked):
        super().__init__(content_width=self.SIZE, content_height=self.SIZE, halign=Gtk.Align.CENTER)
        self.picked, self.color = picked, "#00B8FC"
        self._disc = None
        self.set_draw_func(self._draw)
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", lambda _g, x, y: self._pick(x, y))
        drag.connect("drag-update", lambda g, dx, dy: self._pick(g.get_start_point()[1] + dx, g.get_start_point()[2] + dy))
        self.add_controller(drag)
        name(self, "Color wheel. You can also type a color code below.")

    def show(self, color):
        self.color = color
        self.queue_draw()

    def _pick(self, x, y):
        r = self.SIZE / 2
        dx, dy = x - r, y - r
        self.picked(hsv_to_hex(math.atan2(dy, dx) / math.tau % 1, min(1, math.hypot(dx, dy) / (r - 16)), 1))

    def _texture(self):
        size, r = self.SIZE, self.SIZE / 2
        data = bytearray(size * size * 4)
        for y in range(size):
            for x in range(size):
                d = math.hypot(x + .5 - r, y + .5 - r)
                edge = min(1.0, max(0.0, r - 15 - d))
                if edge:
                    rgb = colorsys.hsv_to_rgb(math.atan2(y + .5 - r, x + .5 - r) / math.tau % 1, min(1, d / (r - 16)), 1)
                    at = (y * size + x) * 4
                    data[at:at + 4] = bytes([*(int(c * 255 * edge) for c in rgb[::-1]), int(255 * edge)])
        import cairo
        self._buffer = data
        return cairo.ImageSurface.create_for_data(data, cairo.FORMAT_ARGB32, size, size)

    def _draw(self, _a, cr, _w, _h):
        self._disc = self._disc or self._texture()
        cr.set_source_surface(self._disc, 0, 0)
        cr.paint()
        h, s, _v = hex_to_hsv(self.color)
        r = self.SIZE / 2
        x, y = (r + turn(h * math.tau) * s * (r - 16) for turn in (math.cos, math.sin))
        for width, shade in ((6, 0), (3, 1)):
            cr.set_source_rgb(shade, shade, shade)
            cr.set_line_width(width)
            cr.arc(x, y, 11, 0, 6.3)
            cr.stroke()


class Lighting(Gtk.Box):
    title = "Lighting"

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.light, self.zone, self.profile = None, 0, None
        self._names = None
        self._loading = False
        self.save = Later(self._save, 120)
        self.enabled = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.enabled.connect("notify::active", lambda *_: self._edit(enabled=self.enabled.get_active()))
        name(self.enabled, "Control lighting with LGTECH")
        self.sync = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.sync.connect("notify::active", lambda *_: self._edit(sync=self.sync.get_active()))
        name(self.sync, "Same effect on all lights")
        self.zones = box(spacing=0, css=["segments"], halign=Gtk.Align.START)
        self.effect = Gtk.DropDown.new_from_strings([t for _, t in EFFECTS])
        name(self.effect, "Effect")
        self.effect.connect("notify::selected", lambda *_: self._edit_zone(mode=EFFECTS[self.effect.get_selected()][0]))
        self.speed = self._scale(1, 20, "Effect speed", lambda v: self._edit_zone(period_ms=int(v) * 1000), "{:.0f} s")
        self.bright = self._scale(0, 100, "Brightness", lambda v: self._edit_zone(brightness=int(v)), "{:.0f} %")
        self.speed_box = box(label("RATE", "group"), self.speed, vertical=True)
        self.bright_box = box(label("BRIGHTNESS", "group"), self.bright, vertical=True)
        self.sync_box = box(label("Same on all lights", hexpand=True), self.sync)
        self.options = box(self.sync_box, self.zones, label("EFFECT", "group"), self.effect, self.speed_box,
                           self.bright_box, vertical=True, spacing=14)
        self.absent = label("This mouse has no lights LGTECH can control yet.", "dim", wrap=True)
        side = panel("Lighting", box(label("Control lighting with LGTECH", hexpand=True), self.enabled),
                     label("When off, the mouse uses the lighting stored on it.", "dim", "small", wrap=True),
                     self.absent, self.options)
        self.wheel = Wheel(self._picked)
        self.code = Gtk.Entry(max_length=7, width_chars=9, halign=Gtk.Align.CENTER, tooltip_text="Color code")
        name(self.code, "Color code")
        self.code.connect("activate", lambda _e: self._typed())
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", lambda _c: self._typed())
        self.code.add_controller(focus)
        swatches = box(spacing=10, halign=Gtk.Align.CENTER)
        for color in SWATCHES:
            chip = Gtk.Button(css_classes=["swatch"], tooltip_text=color)
            name(chip, f"Color {color}")
            dot = Gtk.DrawingArea(content_width=26, content_height=26)
            dot.set_draw_func(lambda _a, cr, w, h, c=color: (
                cr.set_source_rgb(*(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))), cr.arc(w / 2, h / 2, 12, 0, 6.3), cr.fill()))
            chip.set_child(dot)
            chip.connect("clicked", lambda _b, c=color: self._picked(c))
            swatches.append(chip)
        self.colors = box(label("COLOR", "stage-title", xalign=0.5), self.wheel, self.code, swatches, vertical=True,
                          spacing=22, valign=Gtk.Align.CENTER, hexpand=True, css=["stage-pad"])
        self.no_color = label("", "dim", xalign=0.5, hexpand=True)
        self.append(scroller(side, propagate_natural_width=True))
        self.append(self.colors)
        self.append(self.no_color)

    def _scale(self, low, high, title, changed, form):
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, low, high, 1)
        scale.set_draw_value(True)
        scale.set_value_pos(Gtk.PositionType.RIGHT)
        scale.set_format_value_func(lambda _s, v: form.format(v))
        scale.connect("value-changed", lambda s: changed(s.get_value()))
        name(scale, title)
        return scale

    def _edit(self, **values):
        if not self._loading and self.light:
            self.light.update(values)
            self._show()
            self.save()

    def _edit_zone(self, **values):
        if not self._loading and self.light:
            self.light["zones"][0 if self.light["sync"] else self.zone].update(values)
            self._show()
            self.save()

    def _picked(self, color):
        self._edit_zone(color=color)

    def _typed(self):
        text = "#" + self.code.get_text().strip().lstrip("#").upper()
        current = self.light["zones"][0 if self.light["sync"] else self.zone]["color"]
        if len(text) == 7 and all(c in "0123456789ABCDEF" for c in text[1:]):
            if text != current:
                self._picked(text)
        else:
            self.code.set_text(current)

    def _save(self):
        self.win.do("set_lighting", profile=self.profile, lighting=self.light)

    def _choose_zone(self, zone):
        self.zone = zone
        self._show()

    def _show(self):
        self._loading = True
        light, present = self.light, bool(self._names)
        zone = light["zones"][0 if light["sync"] else self.zone]
        on = light["enabled"] and present
        self.enabled.set_active(light["enabled"])
        self.enabled.set_sensitive(present)
        self.sync.set_active(light["sync"])
        self.absent.set_visible(not present and self.win.state["device"]["connected"])
        self.options.set_visible(on)
        self.sync_box.set_visible(len(self._names or ()) > 1)
        self.zones.set_visible(not light["sync"])
        self.effect.set_selected([m for m, _ in EFFECTS].index(zone["mode"]))
        self.speed.set_value(zone["period_ms"] / 1000)
        self.bright.set_value(zone["brightness"])
        self.speed_box.set_visible(zone["mode"] in ("breathing", "cycle"))
        self.bright_box.set_visible(zone["mode"] != "off")
        colored = on and zone["mode"] in ("fixed", "breathing")
        self.colors.set_visible(colored)
        self.no_color.set_visible(not colored)
        self.no_color.set_label("Turn on lighting control to choose an effect." if present and not on else
                                "This effect uses every color." if on and zone["mode"] == "cycle" else
                                "Lights are off." if on else "")
        self.wheel.show(zone["color"])
        if not self.code.has_focus() or self.code.get_text().lstrip("#").upper() != zone["color"][1:]:
            self.code.set_text(zone["color"])
        self._loading = False

    def update(self, state):
        if state["device"]["zones"] != self._names:
            self._names = state["device"]["zones"]
            self.zone = 0
            clear(self.zones)
            group = None
            for i, title in enumerate(self._names):
                toggle = Gtk.ToggleButton(label=title.upper(), css_classes=["segment"], group=group, active=i == 0)
                group = group or toggle
                toggle.connect("toggled", lambda b, z=i: b.get_active() and self._choose_zone(z))
                self.zones.append(toggle)
        if not self.save.pending:
            self.profile = state["active"]
            self.light = deepcopy(self.win.profile["lighting"])
            while len(self.light["zones"]) < len(self._names):
                self.light["zones"].append(deepcopy(self.light["zones"][0]))
        self._show()
