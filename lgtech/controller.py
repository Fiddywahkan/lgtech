"""Application state. The only place profiles, macros and settings are changed."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import tempfile
import threading

from . import __version__, actions, models, profiles
from .runtime import OFFLINE, Runtime, describe

TRIAL_SECONDS = 15


class DemoRuntime:
    """Stands in for the mouse: no devices are opened and nothing is typed."""
    beat = float("inf")

    def __init__(self, notify, status, step_profile, launch):
        self.notify, self.status = notify, status

    def start(self):
        model = models.BY_ID["c08b"]
        self.status(**OFFLINE | {
            "connected": True, "device": model.name, "product": "c08b", "status": "tested", "art": model.art,
            "controls": describe(model.controls), "zones": list(model.zones), "rates": [125, 250, 500, 1000],
            "rate": 1000, "dpi": 1200})

    def send(self, kind, *data):
        if kind == "configure":
            _, profile, _, full = data
            self.status(host_mode=full)
            if profile["tune"]:
                self.status(dpi=profile["dpi"], rate=profile["rate"])
        elif kind == "macro_test":
            self.notify("message", "Demo: macros are not played.")

    def close(self):
        return True


class Controller:
    def __init__(self, demo=False, directory=None, launch=lambda command: None, runtime=None):
        self._lock = threading.RLock()
        # The hardware thread only ever takes this one, so a slow disk cannot stall the pointer.
        self._feed = threading.Lock()
        self._background = ThreadPoolExecutor(1, "lgtech-profile")
        self._temp = tempfile.TemporaryDirectory(prefix="lgtech-demo-") if demo and directory is None else None
        self.store = profiles.Store(directory or (self._temp.name if self._temp else None))
        self.demo = demo
        self.rev = self._seq = 0
        self._events = deque(maxlen=200)
        self._device = dict(OFFLINE, problem="")
        self._focus = ()
        self._recent = deque(maxlen=12)
        self._focus_backend = ""
        self._trial = None
        for note in self.store.notes:
            self.notify("message", note)
        # Full control only survives a restart once the user has confirmed it.
        self.runtime = (runtime or (DemoRuntime if demo else Runtime))(
            self.notify, self._status, self._step_profile, launch)

    def start(self):
        self._configure()
        self.runtime.start()

    def close(self):
        with self._lock:
            if self._trial:
                self._trial.cancel()
                self._trial = None
        self._background.shutdown(cancel_futures=True)
        done = self.runtime.close()
        if self._temp:
            self._temp.cleanup()
        return done

    # -- feedback from the runtime thread
    def notify(self, kind, value):
        with self._feed:
            self._seq += 1
            self._events.append([self._seq, kind, value])

    def _status(self, **values):
        with self._feed:
            if any(self._device.get(k) != v for k, v in values.items()):
                self._device.update(values)
                self.rev += 1

    def _touch(self):
        with self._feed:
            self.rev += 1

    def _step_profile(self, step):
        self._background.submit(self._do_step, step)

    def _do_step(self, step):
        with self._lock:
            names = list(self.store.profiles)
            try:
                self.select_profile(names[(names.index(self.store.active) + step) % len(names)])
            except OSError as exc:
                self.notify("error", f"Could not save: {exc.strerror}")

    # -- reading
    def sync(self, rev=-1, seq=None):
        """State if it changed since ``rev``, plus events after ``seq``."""
        with self._lock:
            with self._feed:
                now, last = self.rev, self._seq
                events = [] if seq is None else [e for e in self._events if e[0] > seq]
            return {"rev": now, "seq": last, "events": events, "state": None if rev == now else self.state()}

    def state(self):
        with self._lock:
            store = self.store
            with self._feed:
                device = deepcopy(self._device)
            return deepcopy({
                "version": __version__, "demo": self.demo, "device": device, "active": store.active,
                "fallback": store.fallback, "profiles": store.profiles, "macros": store.macros,
                "settings": store.settings, "trial": self._trial is not None,
                "app_switching": self._focus_backend, "recent_apps": list(self._recent)})

    # -- writing
    def _configure(self):
        store = self.store
        self.runtime.send("configure", store.active, deepcopy(store.profile), deepcopy(store.macros),
                          store.settings["full_control"] or self._trial is not None)

    def _commit(self, change):
        """Run ``change``; keep it only if everything validates and reaches the disk."""
        with self._lock:
            before = self.store.snapshot()
            try:
                result = change()
                self.store.save()
            except BaseException:
                self.store.restore(before)
                self._configure()       # a cancelled Full Control trial must reach the mouse even so
                self._touch()
                raise
            self._touch()
            self._configure()
            return result

    def _profile(self, title):
        if title not in self.store.profiles:
            raise ValueError("That profile no longer exists.")
        return self.store.profiles[title]

    def bind(self, profile, control, binding, shift=False):
        def change():
            target = self._profile(profile)
            layer = target["shift_bindings" if shift else "bindings"]
            if not isinstance(control, str) or not profiles._CONTROL.fullmatch(control):
                raise ValueError("Unknown mouse button.")
            if binding is None:
                layer.pop(control, None)
            else:
                layer[control] = actions.check(binding, self.store.macros)
            profiles.guard_primary(target["bindings"])
        self._commit(change)

    def reset_bindings(self, profile, shift=False):
        self._commit(lambda: self._profile(profile)["shift_bindings" if shift else "bindings"].clear())

    def set_sensitivity(self, profile, dpi, stages, shift_dpi, rate):
        def change():
            low, high, step = (self._device[k] for k in ("dpi_min", "dpi_max", "dpi_step"))
            snap = lambda v: v if type(v) is not int else max(low, min(high, low + round((v - low) / step) * step))
            target = self._profile(profile)
            speeds = [snap(d) for d in stages] if isinstance(stages, list) else stages
            current = snap(dpi)
            if isinstance(speeds, list) and current not in speeds:
                raise ValueError("The current speed must be one of the DPI speeds.")
            target.update(profiles.clean_profile(target | {
                "tune": True, "dpi": current, "stages": speeds, "shift_dpi": snap(shift_dpi), "rate": rate}))
        self._commit(change)

    def reset_sensitivity(self, profile):
        fresh = profiles.new_profile()
        self._commit(lambda: self._profile(profile).update(
            {k: fresh[k] for k in ("tune", "dpi", "stages", "shift_dpi", "rate")}))

    def set_lighting(self, profile, lighting):
        self._commit(lambda: self._profile(profile).update(lighting=profiles.clean_lighting(lighting)))

    def set_apps(self, profile, apps):
        def change():
            wanted = profiles.clean_apps(apps)
            for title, other in self.store.profiles.items():
                if title != profile:
                    other["apps"] = [a for a in other["apps"] if a not in wanted]
            self._profile(profile)["apps"] = wanted
            # A profile made for one game should not also be the one used everywhere else.
            store = self.store
            general = next((t for t, p in store.profiles.items() if not p["apps"]), None)
            if wanted and store.fallback == profile and general:
                store.fallback = general
        self._commit(change)

    def add_profile(self, name, copy_of=None):
        def change():
            title = profiles.clean_name(name)
            if title in self.store.profiles:
                raise ValueError("A profile with that name already exists.")
            self.store.profiles[title] = profiles.new_profile() if copy_of is None else deepcopy(
                self._profile(copy_of)) | {"apps": []}
            self.store.active = self.store.fallback = title
        self._commit(change)

    def select_profile(self, name):
        def change():
            if not self._profile(name)["apps"]:
                self.store.fallback = name
            self.store.active = name
        self._commit(change)

    def rename_profile(self, name, new_name):
        def change():
            self._profile(name)
            title = profiles.clean_name(new_name)
            if title != name and title in self.store.profiles:
                raise ValueError("A profile with that name already exists.")
            store = self.store
            store.profiles = {title if k == name else k: v for k, v in store.profiles.items()}
            store.active = title if store.active == name else store.active
            store.fallback = title if store.fallback == name else store.fallback
        self._commit(change)

    def delete_profile(self, name):
        def change():
            self._profile(name)
            if len(self.store.profiles) == 1:
                raise ValueError("Keep at least one profile.")
            del self.store.profiles[name]
            first = next(iter(self.store.profiles))
            if self.store.fallback == name:
                self.store.fallback = first
            if self.store.active == name:
                self.store.active = self.store.fallback
        self._commit(change)

    def export_profile(self, name):
        with self._lock:
            self._profile(name)
            return deepcopy(self.store.export_profile(name))

    def import_profile(self, document, allow_commands=False):
        """Returns {"name": ...}, or {"commands": [...]} when the user must approve them first."""
        try:
            return {"name": self._commit(lambda: self.store.import_profile(document, allow_commands is True))}
        except profiles.NeedsApproval as exc:
            return {"commands": exc.commands}

    def save_macro(self, name, macro, old_name=None):
        def change():
            title, spec, store = profiles.clean_name(name), profiles.clean_macro(macro), self.store
            if title != old_name and title in store.macros:
                raise ValueError("A macro with that name already exists.")
            if old_name is None or old_name not in store.macros:
                store.macros[title] = spec
                return
            store.macros = {title if k == old_name else k: spec if k == old_name else v
                            for k, v in store.macros.items()}
            self._rebind("@" + old_name, "@" + title)
        self._commit(change)

    def delete_macro(self, name):
        def change():
            if self.store.macros.pop(name, None) is None:
                raise ValueError("That macro no longer exists.")
            self._rebind("@" + name, None)
        self._commit(change)

    def _rebind(self, old, new):
        for profile in self.store.profiles.values():
            for layer in ("bindings", "shift_bindings"):
                profile[layer] = {c: new if b == old else b for c, b in profile[layer].items() if b != old or new}

    def test_macro(self, macro):
        with self._lock:
            if not self._device["connected"]:
                raise ValueError("Connect your mouse to test macros.")
            self.runtime.send("macro_test", profiles.clean_macro(macro))

    def stop_macros(self):
        self.runtime.send("macro_stop")

    def set_auto_switch(self, enabled):
        self._commit(lambda: self.store.settings.update(auto_switch=enabled is True))
        self.focused(self._focus)

    def dismiss_offer(self):
        """The user does not want to be asked about Full Control again."""
        self._commit(lambda: self.store.settings.update(full_control_offer=False))

    # -- full control, with a safety net in case the pointer stops working
    def set_full_control(self, enabled):
        with self._lock:
            if self._trial:
                self._trial.cancel()
                self._trial = None
            if enabled is True and not self.store.settings["full_control"]:
                self._trial = threading.Timer(TRIAL_SECONDS, self._trial_over)
                self._trial.daemon = True
                self._trial.start()
                self._touch()
                self._configure()
            else:
                self._commit(lambda: self.store.settings.update(full_control=enabled is True))

    def keep_full_control(self):
        with self._lock:
            if self._trial is None:
                raise ValueError("The trial already ended.")
            self._trial.cancel()
            self._trial = None
            self._commit(lambda: self.store.settings.update(full_control=True))

    def _trial_over(self):
        with self._lock:
            if self._trial is not threading.current_thread():
                return
            self._trial = None
            self._touch()
            self._configure()
            self.notify("message", "Full Control was not confirmed, so it was turned off again.")

    # -- per-application profiles
    def focus_backend(self, name):
        with self._lock:
            self._focus_backend = name
            self._touch()

    def focused(self, names):
        """Called with identifiers of the active window (class, desktop file, process)."""
        names = tuple(n.strip().lower() for n in names if n and n.strip())
        with self._lock:
            self._focus = names
            if not names:
                return
            if names[0] not in self._recent:
                self._recent.appendleft(names[0])
                self._touch()
            store = self.store
            if not store.settings["auto_switch"]:
                return
            target = next((t for t, p in store.profiles.items() if set(p["apps"]) & set(names)), store.fallback)
            if target != store.active:
                store.active = target      # not saved: this follows the window, not a user choice
                self._touch()
                self._configure()


METHODS = frozenset((
    "sync", "state", "bind", "reset_bindings", "set_sensitivity", "reset_sensitivity", "set_lighting", "set_apps",
    "add_profile", "select_profile", "rename_profile", "delete_profile", "export_profile", "import_profile",
    "save_macro", "delete_macro", "test_macro", "stop_macros", "set_auto_switch", "set_full_control", "dismiss_offer",
    "keep_full_control"))
