"""The mouse diagram: artwork, leader lines and one callout per button."""
from pathlib import Path

from .widgets import Gdk, GLib, Gtk, box, label, name

import gi  # noqa: E402

gi.require_version("Graphene", "1.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, Graphene  # noqa: E402

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "mice"
ART_W, ART_H = 400, 620
# control -> (side, x, y) in artwork coordinates (tools/mouse_art.py)
_CLICKS = {"left": ("L", 158, 110), "right": ("R", 286, 110)}
_G502 = _CLICKS | {
    "dpi_up": ("L", 108, 130), "dpi_down": ("L", 106, 212), "dpi_shift": ("L", 75, 220), "forward": ("L", 84, 272),
    "back": ("L", 99, 376), "middle": ("R", 226, 134), "tilt_right": ("R", 271, 158), "tilt_left": ("L", 181, 158),
    "profile": ("R", 229, 284)}
_SIX = {"left": ("L", 128, 120), "forward": ("L", 67, 236), "back": ("L", 70, 350), "right": ("R", 284, 120),
        "middle": ("R", 207, 128), "dpi_cycle": ("R", 207, 240)}
_G203 = _SIX | {"forward": ("L", 51, 248), "back": ("L", 49, 338), "middle": ("R", 204, 120), "dpi_cycle": ("R", 204, 228)}
_SUPERLIGHT = {"left": ("L", 134, 130), "forward": ("L", 69, 240), "back": ("L", 71, 326), "right": ("R", 268, 130),
               "middle": ("R", 200, 136)}
_G302 = _SIX | {"forward": ("L", 48, 246), "back": ("L", 41, 340), "middle": ("R", 204, 138), "dpi_cycle": ("R", 204, 268)}
_G903 = {"left": ("L", 112, 130), "tilt_left": ("L", 156, 140), "dpi_down": ("L", 185, 258), "forward": ("L", 69, 286),
         "back": ("L", 74, 372), "right": ("R", 288, 130), "tilt_right": ("R", 244, 140), "middle": ("R", 200, 136),
         "dpi_up": ("R", 215, 258), "right_forward": ("R", 331, 286), "right_back": ("R", 326, 372)}
ART = {
    "g502": _G502, "g502-wireless": _G502,
    "g502x": _G502 | {"dpi_up": ("L", 108, 116), "dpi_down": ("L", 94, 208), "dpi_shift": ("L", 55, 280),
                      "forward": ("L", 80, 306), "back": ("L", 102, 384), "tilt_right": ("R", 270, 162),
                      "tilt_left": ("L", 180, 162), "profile": ("R", 227, 288)},
    "g604": {"left": ("L", 158, 110), "dpi_up": ("L", 102, 142), "dpi_down": ("L", 99, 188), "g9": ("L", 82, 254),
             "forward": ("L", 67, 266), "g8": ("L", 89, 320), "back": ("L", 75, 326), "g7": ("L", 98, 384),
             "g4": ("L", 84, 390), "right": ("R", 304, 110), "middle": ("R", 228, 134), "tilt_right": ("R", 272, 160),
             "tilt_left": ("R", 185, 161)},
    "g402": {"left": ("L", 146, 120), "dpi_up": ("L", 101, 134), "dpi_down": ("L", 92, 200), "forward": ("L", 75, 276),
             "dpi_shift": ("L", 62, 346), "back": ("L", 86, 364), "right": ("R", 288, 120), "middle": ("R", 215, 150)},
    "g900": _G903, "g903": _G903,
    "gpro-wireless": _SUPERLIGHT | {"right_forward": ("R", 331, 240), "right_back": ("R", 329, 326)},
    "superlight": _SUPERLIGHT,
    "g403": _SIX, "g703": _SIX, "g603": _SIX, "g203": _G203, "g305": _G203, "g302": _G302, "g303-shroud": _G302,
    "g705": _SIX | {"left": ("L", 124, 140), "forward": ("L", 43, 264), "back": ("L", 43, 340), "right": ("R", 296, 140),
                    "middle": ("R", 210, 146), "dpi_cycle": ("R", 209, 226)},
}
CALLOUT_W, CALLOUT_H = 190, 50


def _color(text):
    rgba = Gdk.RGBA()
    rgba.parse(text)
    return rgba


WHITE, BLUE, GREY = _color("#f2f4f6"), _color("#00b8fc"), _color("#59606a")


class Callout(Gtk.Button):
    def __init__(self, control, side):
        super().__init__(css_classes=["callout"])
        self.control, self.side = control, side
        align = 1.0 if side == "L" else 0.0
        self.title = label("", "callout-title", xalign=align, ellipsize=3)
        self.sub = label("", "callout-sub", xalign=align, ellipsize=3)
        self.set_child(box(self.title, self.sub, vertical=True, spacing=0, valign=Gtk.Align.END))

    def show(self, control, assigned):
        self.title.set_label(assigned or control["label"])
        self.sub.set_label(f"{control['detail']} · {control['label']}" if assigned else control["detail"])
        (self.add_css_class if assigned else self.remove_css_class)("assigned")
        text = f"{control['label']}, {control['detail']}: {assigned or 'default function'}"
        self.set_tooltip_text(text)
        name(self, text)


class Stage(Gtk.Widget):
    """Emits through callbacks: selected(control) and dropped(control, binding)."""
    __gtype_name__ = "LgTechStage"

    def __init__(self, selected, dropped):
        super().__init__(hexpand=True, vexpand=True, overflow=Gtk.Overflow.HIDDEN)
        self._selected, self._dropped = selected, dropped
        self.callouts, self.spots, self.chosen = {}, {}, None
        self._art = self._texture = self._target = None
        self._scale, self._origin = 1.0, (0, 0)
        click = Gtk.GestureClick()
        click.connect("pressed", self._clicked)
        self.add_controller(click)
        self.add_controller(self._drop_target(self._nearest))
        self.connect("destroy", lambda _w: self._drop_children())

    def _drop_children(self):
        for callout in self.callouts.values():
            callout.unparent()
        self.callouts = {}

    def _drop_target(self, find):
        target = Gtk.DropTarget.new(str, Gdk.DragAction.COPY)

        def motion(_t, x, y):
            self._highlight(find(x, y))
            return Gdk.DragAction.COPY if self._target else 0

        def drop(_t, value, x, y):
            control = find(x, y)
            self._highlight(None)
            if control:
                self._dropped(control, value)
            return bool(control)
        target.connect("enter", motion)
        target.connect("motion", motion)
        target.connect("leave", lambda _t: self._highlight(None))
        target.connect("drop", drop)
        return target

    def _highlight(self, control):
        if control != self._target:
            for key in (self._target, control):
                if key in self.callouts:
                    (self.callouts[key].add_css_class if key == control
                     else self.callouts[key].remove_css_class)("target")
            self._target = control
            self.queue_draw()

    def set_mouse(self, art, controls):
        spots = ART[art]
        if art == self._art and {c["id"] for c in controls} == set(self.callouts):
            return
        self._art, self._texture = art, None
        self._drop_children()
        self.spots = {c["id"]: spots.get(c["id"], ("R", None, None)) for c in controls}
        # Top to bottom, so leader lines do not cross; buttons that cannot be seen from above come last.
        order = sorted(self.spots, key=lambda c: self.spots[c][2] or ART_H)
        for control in order:
            callout = Callout(control, self.spots[control][0])
            callout.connect("clicked", lambda _b, c=control: self._selected(c))
            callout.add_controller(self._drop_target(lambda _x, _y, c=control: c))
            callout.set_parent(self)
            self.callouts[control] = callout
        self.queue_resize()

    def select(self, control):
        self.chosen = control
        for key, callout in self.callouts.items():
            (callout.add_css_class if key == control else callout.remove_css_class)("selected")
        self.queue_draw()

    def flash(self, control, down):
        if control in self.callouts:
            (self.callouts[control].add_css_class if down else self.callouts[control].remove_css_class)("pressed")

    def _point(self, control):
        _, x, y = self.spots[control]
        return None if x is None else (self._origin[0] + x * self._scale, self._origin[1] + y * self._scale)

    def _nearest(self, x, y):
        best, limit = None, 34
        for control in self.spots:
            if point := self._point(control):
                distance = ((point[0] - x) ** 2 + (point[1] - y) ** 2) ** 0.5
                if distance < limit:
                    best, limit = control, distance
        return best

    def _clicked(self, _g, _n, x, y):
        if control := self._nearest(x, y):
            self._selected(control)

    # -- layout and drawing
    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_measure(self, orientation, _for_size):
        size = 640 if orientation == Gtk.Orientation.HORIZONTAL else 470
        for callout in self.callouts.values():
            callout.measure(orientation, -1)
        return size, size, -1, -1

    def do_size_allocate(self, width, height, _baseline):
        room = max(180, width - 2 * (CALLOUT_W + 14))
        self._scale = min(room / ART_W, (height - 24) / ART_H)
        self._origin = ((width - ART_W * self._scale) / 2, (height - ART_H * self._scale) / 2)
        spread = min(width / 2 - 14, ART_W * self._scale / 2 + 90 + CALLOUT_W)
        for side in "LR":
            column = [c for c in self.callouts.values() if c.side == side]
            if not column:
                continue
            gap = min(82, (height - 20) / len(column))
            top = max(6, self._origin[1] + ART_H * self._scale * 0.40 - gap * len(column) / 2)
            for i, callout in enumerate(column):
                area = Gdk.Rectangle()
                area.width, area.height = CALLOUT_W, int(min(CALLOUT_H, gap))
                area.x = int(width / 2 - spread) if side == "L" else int(width / 2 + spread - CALLOUT_W)
                area.y = int(top + i * gap)
                callout.place = area
                callout.size_allocate(area, -1)

    def do_snapshot(self, snapshot):
        width = int(ART_W * self._scale)
        height = int(ART_H * self._scale)
        factor = self.get_scale_factor()
        if self._texture is None or self._texture.get_height() != height * factor:
            if self._art and height > 0:
                pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_size(str(ASSETS / f"{self._art}.svg"), width * factor,
                                                                height * factor)
                self._texture = Gdk.MemoryTexture.new(
                    pixbuf.get_width(), pixbuf.get_height(),
                    Gdk.MemoryFormat.R8G8B8A8 if pixbuf.get_has_alpha() else Gdk.MemoryFormat.R8G8B8,
                    GLib.Bytes.new(pixbuf.get_pixels()), pixbuf.get_rowstride())
        if self._texture:
            snapshot.append_texture(self._texture, Graphene.Rect().init(*self._origin, width, height))
        area = Graphene.Rect().init(0, 0, self.get_width(), self.get_height())
        cr = snapshot.append_cairo(area)
        for control, callout in self.callouts.items():
            hot = control in (self.chosen, self._target)
            color = BLUE if hot or callout.has_css_class("assigned") else GREY
            place = callout.place
            y = place.y + place.height - 0.5
            cr.set_source_rgba(color.red, color.green, color.blue, 1)
            cr.set_line_width(1.6 if hot else 1)
            cr.move_to(place.x, y)
            cr.line_to(place.x + place.width, y)
            if point := self._point(control):
                near = place.x + place.width if callout.side == "L" else place.x
                step = 16 if callout.side == "L" else -16
                cr.move_to(near, y)
                cr.line_to(near + step, y)
                cr.line_to(*point)
            cr.stroke()
        for control in self.callouts:
            if not (point := self._point(control)):
                continue
            hot = control in (self.chosen, self._target)
            fill = BLUE if hot else WHITE
            cr.set_source_rgba(0, 0, 0, 0.65)
            cr.arc(*point, 9 if hot else 7, 0, 6.3)
            cr.fill()
            cr.set_source_rgba(fill.red, fill.green, fill.blue, 1)
            cr.arc(*point, 6 if hot else 4.5, 0, 6.3)
            cr.fill()
        for callout in self.callouts.values():
            self.snapshot_child(callout, snapshot)
