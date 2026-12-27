"""Profiles: one card each, with the applications that activate it."""
import json

from .. import profiles
from .widgets import (Gtk, ask_text, box, button, clear, confirm, dialog, label, name, scroller)

from gi.repository import Gio, GLib  # noqa: E402


def installed_apps():
    """[(name, identifier, icon)] of visible applications."""
    out = {}
    for app in Gio.AppInfo.get_all():
        if app.should_show() and app.get_id():
            identifier = (getattr(app, "get_startup_wm_class", lambda: None)() or app.get_id().removesuffix(".desktop"))
            out[app.get_name()] = (app.get_name(), identifier.lower(), app.get_icon())
    return sorted(out.values(), key=lambda a: a[0].lower())


class Library(Gtk.Box):
    title = "Profiles"

    def __init__(self, win):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=16, css_classes=["page"])
        self.win = win
        self._shown = None
        self.auto = Gtk.Switch(valign=Gtk.Align.CENTER)
        name(self.auto, "Switch profiles with the active application")
        self.auto.connect("notify::active", lambda *_: self.auto.get_active() != win.state["settings"]["auto_switch"]
                          and win.do("set_auto_switch", enabled=self.auto.get_active()))
        self.auto_note = label("", "dim", "small", wrap=True)
        self.auto_note.set_max_width_chars(90)
        self.cards = box(vertical=True, spacing=10)
        self.append(box(label("Profiles", "panel-title", hexpand=True),
                        button("Import", self._import, icon="document-open-symbolic"),
                        button("New profile", self._new, "primary", icon="list-add-symbolic")))
        self.append(box(box(label("Switch profiles with the active application"), self.auto_note, vertical=True,
                            spacing=2, hexpand=True), self.auto, css=["card"]))
        self.append(scroller(self.cards))

    def update(self, state):
        self.auto.set_active(state["settings"]["auto_switch"])
        self.auto_note.set_label(
            f"Working on {state['app_switching']}. Applications without a profile use “{state['fallback']}”."
            if state["app_switching"] else
            "Not available on this desktop. On GNOME, install the “Focused Window D-Bus” extension.")
        shown = (state["active"], state["fallback"], [(n, p["apps"]) for n, p in state["profiles"].items()])
        if shown == self._shown:
            return
        self._shown = shown
        clear(self.cards)
        for title, profile in state["profiles"].items():
            self.cards.append(self._card(title, profile, title == state["active"], len(state["profiles"])))

    def _card(self, title, profile, active, count):
        head = box(label(title, "heading", ellipsize=3))
        if active:
            head.append(label("ACTIVE", "badge", "blue", valign=Gtk.Align.CENTER))
        head.append(label("", hexpand=True))
        if not active:
            head.append(button("Use", lambda: self.win.do("select_profile", name=title)))
        for icon, tip, action in (
                ("document-edit-symbolic", "Rename", lambda: self._rename(title)),
                ("edit-copy-symbolic", "Duplicate", lambda: self.win.do(
                    "add_profile", name=profiles.unique(title, self.win.state["profiles"]), copy_of=title)),
                ("document-save-as-symbolic", "Export", lambda: self._export(title))):
            head.append(button("", action, "flat", icon=icon, tip=tip))
        head.append(button("", lambda: confirm(
            self.win, f"Delete “{title}”?", "Its assignments, sensitivity and lighting are removed. Macros are kept.",
            "Delete", lambda: self.win.do("delete_profile", name=title)), "flat", icon="user-trash-symbolic",
            tip="Delete", sensitive=count > 1))
        apps = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=6, column_spacing=6, halign=Gtk.Align.START,
                           row_spacing=6, homogeneous=False)
        for app in profile["apps"]:
            apps.append(box(label(app, "small", ellipsize=3, max_width_chars=26), button(
                "", lambda a=app: self._set_apps(title, [x for x in profile["apps"] if x != a]), icon="window-close-symbolic",
                tip=f"Remove {app}"), css=["chip"], spacing=4))
        apps.append(button("Add application", lambda: self._pick_app(title, profile["apps"]), "flat",
                           icon="list-add-symbolic"))
        return box(head, apps, vertical=True, css=["card"] + (["active"] if active else []))

    def _set_apps(self, title, apps):
        return self.win.do("set_apps", profile=title, apps=apps)

    def _new(self):
        ask_text(self.win, "New profile", profiles.unique("New profile", self.win.state["profiles"]), "Create",
                 lambda text: self.win.do("add_profile", name=text))

    def _rename(self, title):
        ask_text(self.win, "Rename profile", title, "Rename",
                 lambda text: self.win.do("rename_profile", name=title, new_name=text))

    def _pick_app(self, title, apps):
        search = Gtk.SearchEntry(placeholder_text="Search, or type a window class or process name")
        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)

        def pick(identifier):
            if self._set_apps(title, [*apps, identifier]):
                window.close()

        def add(text, note, icon, identifier):
            image = Gtk.Image.new_from_gicon(icon) if icon else Gtk.Image(icon_name="application-x-executable-symbolic")
            image.set_pixel_size(24)
            row = Gtk.ListBoxRow(css_classes=["pick"], child=box(
                image, label(text, hexpand=True, ellipsize=3), label(note, "dim", "small", ellipsize=3)))
            row.words, row.identifier = f"{text} {identifier}".lower(), identifier
            rows.append(row)
        for recent in self.win.state["recent_apps"]:
            add(recent, "recently used", None, recent)
        for text, identifier, icon in installed_apps():
            add(text, "", icon, identifier)
        rows.set_filter_func(lambda r: search.get_text().strip().lower() in r.words)
        rows.connect("row-activated", lambda _l, r: pick(r.identifier))
        search.connect("search-changed", lambda _e: rows.invalidate_filter())
        search.connect("activate", lambda e: e.get_text().strip() and pick(e.get_text()))
        window = dialog(self.win, "Add application", box(
            label(f"Use “{title}” while this application is active", "heading"),
            label("Games started from Steam appear under recently used once you have opened them.", "dim", "small"),
            search, scroller(rows, height_request=380, width_request=460), vertical=True),
            button("Cancel", lambda: window.close()), focus=search)

    # -- files
    def _export(self, title):
        document = self.win.do("export_profile", name=title)
        if not document:
            return
        chooser = Gtk.FileDialog(title="Export profile", initial_name=f"{title.replace('/', '-')}.lgtech.json")

        def saved(_d, result):
            try:
                profiles.write_json(chooser.save_finish(result).get_path(), document)
                self.win.toast("Profile exported.")
            except GLib.Error:
                pass        # cancelled
            except OSError as exc:
                self.win.toast(f"Could not export: {exc.strerror}", error=True)
        chooser.save(self.win, None, saved)

    def _import(self):
        chooser = Gtk.FileDialog(title="Import profile")

        def opened(_d, result):
            try:
                self.load(profiles.read_json(chooser.open_finish(result).get_path()))
            except GLib.Error:
                pass
            except (OSError, ValueError) as exc:
                self.win.toast(str(exc), error=True)
        chooser.open(self.win, None, opened)

    def load(self, document):
        answer = self.win.do("import_profile", document=document)
        if not answer:
            return
        if commands := answer.get("commands"):
            listing = "\n".join(commands[:12]) + ("\n…" if len(commands) > 12 else "")
            confirm(self.win, "This profile can run programs", "Its macros start these commands. Only continue if you "
                    f"trust where the file came from.\n\n{listing}", "Import anyway",
                    lambda: self.win.do("import_profile", document=document, allow_commands=True, done="Profile imported."))
        else:
            self.win.toast(f"Imported “{answer['name']}”.")
