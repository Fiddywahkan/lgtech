"""Assignments: pick or drag an action onto a mouse button."""
from .. import actions
from .stage import Stage
from .widgets import Gdk, Gtk, box, button, label, panel, scroller

TABS = ("commands", "keys", "actions", "macros", "system")


class Row(Gtk.ListBoxRow):
    def __init__(self, tab, group, title, binding, note=""):
        super().__init__(css_classes=["action-row"])
        self.tab, self.group, self.title, self.binding = tab, group, title, binding
        self.words = f"{title} {note} {group}".lower()
        self.set_child(box(label(title, hexpand=True, ellipsize=3), label(note, "dim", "small")))
        drag = Gtk.DragSource(actions=Gdk.DragAction.COPY)
        drag.connect("prepare", lambda *_: Gdk.ContentProvider.new_for_value(binding))
        drag.connect("drag-begin", self._drag_icon)
        self.add_controller(drag)

    def _drag_icon(self, _source, drag):
        Gtk.DragIcon.get_for_drag(drag).set_child(label(self.title, "drag-chip"))


def rank(row, query):
    title = row.title.lower()
    if row.tab == "shortcut":
        return -1
    return 0 if title == query else 1 if title.startswith(query) else 2 if " " + query in " " + title else 3


class Assignments(Gtk.Box):
    title = "Assignments"

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.tab, self.shift, self.control = "keys", False, None
        self._macros = None
        self.search = Gtk.SearchEntry(placeholder_text="Search, or type a shortcut: ctrl+k")
        self.search.connect("search-changed", lambda _e: self._searched())
        self.search.connect("activate", lambda _e: self._pick_first())
        self.tabs = {t: Gtk.ToggleButton(label=t.upper(), css_classes=["tab"]) for t in TABS}
        bar = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=3, min_children_per_line=3,
                          css_classes=["tabs"], homogeneous=True)
        for tab, toggle in self.tabs.items():
            toggle.connect("clicked", lambda _b, t=tab: self.show_tab(t))
            bar.append(toggle)
            toggle.get_parent().set_focusable(False)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["actions"],
                                activate_on_single_click=True)
        self.list.set_filter_func(self._visible)
        self.list.set_sort_func(self._order)
        self.list.set_header_func(self._header)
        self.list.set_placeholder(label("Nothing found.", "dim", xalign=0.5, margin_top=30))
        self.list.connect("row-activated", lambda _l, row: self.assign(row.binding))
        self.rows = []
        for tab, items in actions.catalog().items():
            for group, title, binding in items:
                note = "" if tab == "system" or title == actions.key_label(binding) else " + ".join(
                    actions.key_label(k) for k in binding.split("+"))
                self._add(Row(tab, group, title, binding, note))
        self.typed = None           # a row for the shortcut being typed in the search box
        self.new_macro = button("Create new macro", lambda: win.show_page("macros").create(), icon="list-add-symbolic")
        side = panel("Assignments", bar, label("Drag an action onto a button. Or select a button,\nthen click an action.", "dim", "small"),
                     self.search, self.new_macro, scroller(self.list))

        self.stage = Stage(self.select, self._dropped)
        self.detail = label("", "detail", xalign=0.5, ellipsize=3)
        self.reset = button("Restore default", lambda: self._bind(self.control, None), "flat")
        self.layers = [Gtk.ToggleButton(label=t, css_classes=["segment"]) for t in ("DEFAULT", "G-SHIFT")]
        for i, toggle in enumerate(self.layers):
            toggle.connect("clicked", lambda _b, s=bool(i): self.show_layer(s))
        switch = box(*self.layers, spacing=0, css=["segments"], halign=Gtk.Align.CENTER)
        self.shift_hint = label("", "dim", "small", xalign=0.5)
        bottom = box(box(self.detail, self.reset, halign=Gtk.Align.CENTER, spacing=12, height_request=38), switch, self.shift_hint,
                     vertical=True, spacing=10, css=["stage-bar"])
        self.append(side)
        self.append(box(self.stage, bottom, vertical=True, spacing=0, hexpand=True, css=["stage"]))
        self.show_tab("commands")

    def _add(self, row):
        self.rows.append(row)
        self.list.append(row)

    # -- the list
    def _query(self):
        return self.search.get_text().strip().lower()

    def _visible(self, row):
        query = self._query()
        return row is self.typed or query in row.words if query else row.tab == self.tab

    def _order(self, a, b):
        query = self._query()
        first, second = (rank(a, query), self.rows.index(a)), (rank(b, query), self.rows.index(b))
        return (first > second) - (first < second) if query else (first[1] > second[1]) - (first[1] < second[1])

    def _header(self, row, before):
        group = row.tab.title() if self._query() else row.group
        last = before and (before.tab.title() if self._query() else before.group)
        row.set_header(label(group, "group") if group != last else None)

    def _searched(self):
        """Offer what was typed as a shortcut, if it is one: it can then be dragged or clicked like any other."""
        binding = actions.typed_shortcut(self._query())
        if self.typed and self.typed.binding != binding:
            self.rows.remove(self.typed)
            self.list.remove(self.typed)
            self.typed = None
        if binding and not self.typed:
            self.typed = Row("shortcut", "Shortcut", " + ".join(actions.key_label(k) for k in binding.split("+")), binding)
            self._add(self.typed)
        self._filter()

    def _filter(self):
        self.list.invalidate_sort()
        self.list.invalidate_filter()
        self.list.invalidate_headers()
        self.new_macro.set_visible(self.tab == "macros" and not self._query())
        for tab, toggle in self.tabs.items():
            toggle.set_active(tab == self.tab and not self._query())

    def _pick_first(self):
        shown = [r for r in self.rows if self._visible(r)]
        if self._query() and shown:
            self.assign(min(shown, key=lambda r: (rank(r, self._query()), self.rows.index(r))).binding)

    def show_tab(self, tab):
        self.tab = tab
        self.search.set_text("")
        self._searched()

    def _edit(self, title):
        page = self.win.show_page("macros")
        page.leave(lambda: page.open(title))

    # -- the mouse
    def show_layer(self, shift):
        self.shift = shift
        self.update(self.win.state)

    def select(self, control):
        self.control = control
        self.stage.select(control)
        self._describe()

    def assign(self, binding):
        if self.control is None:
            self.win.toast("Select a button on the mouse first, or drag the action onto it.")
        else:
            self._bind(self.control, binding)

    def _dropped(self, control, binding):
        self.select(control)
        self._bind(control, binding)

    def _bind(self, control, binding):
        self.win.do("bind", profile=self.win.state["active"], control=control, binding=binding, shift=self.shift)

    def _layer(self):
        return self.win.profile["shift_bindings" if self.shift else "bindings"]

    def _describe(self):
        info = next((c for c in self.win.state["device"]["controls"] if c["id"] == self.control), None)
        binding = self._layer().get(self.control)
        self.reset.set_visible(bool(info and binding))
        if info is None:
            self.detail.set_label("Select a button, or press one of the extra buttons on your mouse.")
            return
        fallback = "same as Default" if self.shift else "default function"
        self.detail.set_label(f"{info['label']}  →  {actions.label(binding) or fallback}")

    def update(self, state):
        device = state["device"]
        self.stage.set_mouse(device["art"], device["controls"])
        if self.control not in self.stage.callouts:
            self.control = None
        for i, toggle in enumerate(self.layers):
            toggle.set_active(self.shift == bool(i))
        layer = self._layer()
        for control in device["controls"]:
            self.stage.callouts[control["id"]].show(control, actions.label(layer.get(control["id"])))
        self.stage.select(self.control)
        self._describe()
        has_shift = "G_SHIFT" in self.win.profile["bindings"].values()
        self.shift_hint.set_label("" if not self.shift else "These apply while you hold your G-Shift button." if has_shift
                                  else "Assign “G-Shift (hold)” from System to a button to use this layer.")
        if state["macros"] != self._macros:
            self._macros = state["macros"]
            for row in [r for r in self.rows if r.tab == "macros"]:
                self.rows.remove(row)
                self.list.remove(row)
            for title in self._macros:
                row = Row("macros", "Macros", title, "@" + title)
                row.get_child().append(button("", lambda t=title: self._edit(t), "flat", "row-edit", icon="lgtech-edit-symbolic",
                                              tip=f"Edit {title}"))
                self._add(row)
            self._filter()

    def pressed(self, control, down):
        self.stage.flash(control, down)
        info = next((c for c in self.win.state["device"]["controls"] if c["id"] == control), None)
        if down and info and info["firmware"]:
            self.select(control)
