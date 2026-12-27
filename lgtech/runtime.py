"""The hardware thread: owns the mouse, the virtual devices and all timing.

Two ways to keep the firmware from acting on a button that has been remapped:

Onboard mode (default). The mouse stays exactly as it is. Every press arrives
over HID++ 0x8110. Ordinary clicks are hidden by the relay; for DPI and profile
buttons the firmware still acts, so its change is reversed straight away.

Full control (host mode, what G HUB does). The onboard profile engine is off,
silenced buttons do nothing on their own, and report rate becomes adjustable.
"""
import contextlib
import os
from pathlib import Path
import queue
import select
import threading
import time

from . import discovery, models
from .actions import WHEELS
from .engine import Keys, Macros
from .hidpp import MODE_HOST, MODE_ONBOARD, SPY, DeviceError, HidppError, Mouse, Unsupported
from .output import Output
from .relay import BLOCKABLE, Relay

OFFLINE = {"connected": False, "device": "", "product": "", "wireless": False, "status": "", "battery": None,
           "charging": False, "controls": [], "art": "g203", "zones": [], "rates": [], "rate": None, "dpi": None,
           "dpi_min": 100, "dpi_max": 25600, "dpi_step": 50, "host_mode": False, "spy": True, "quiet": []}
# After its own DPI or profile function the firmware shows an indicator for about 3 s, then repaints
# from its stored profile. Our lighting is put back at each of these delays; animated effects only at
# the ones marked True, because every repaint restarts them.
REPAINT = ((0.10, True), (0.60, False), (1.80, False), (3.40, True), (6.00, False))
LIGHT_CHECK = 2.0       # seconds between checks that the lights still show what was set


def host_marker():
    base = os.environ.get("XDG_RUNTIME_DIR")
    return Path(base) / "lgtech-host-mode" if base else None


def recover():
    """Return a mouse to onboard mode if a previous run died while in full control."""
    marker = host_marker()
    if not marker or not marker.exists():
        return
    done = []
    for found in discovery.discover():
        try:
            mouse = Mouse(found.hidraw, wireless=found.wireless)
            try:
                done.append(mouse.mode() != MODE_HOST or mouse.set_mode(MODE_ONBOARD) != MODE_HOST)
            finally:
                mouse.close()
        except (OSError, HidppError):
            done.append(False)      # asleep or unplugged: the next start tries again
    if done and all(done):
        marker.unlink(missing_ok=True)


def _slept():
    """Seconds this computer has spent suspended since boot."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()


def describe(controls):
    return [{"id": c.id, "label": c.label, "detail": c.detail, "firmware": not c.visible, "native": c.native}
            for c in controls]


class Runtime:
    def __init__(self, notify, status, step_profile, launch, *,
                 find=discovery.discover, open_mouse=Mouse, open_relay=Relay, output=None):
        self.notify, self.status, self.step_profile = notify, status, step_profile
        self._find, self._open_mouse, self._open_relay = find, open_mouse, open_relay
        self.out = output if output is not None else Output()
        self.keys = Keys(self.out)
        self.macros = Macros(self.keys, launch)
        self.title = self.profile = self.library = None
        self.full_control = False
        self._retry, self._turn = 0.0, 0
        self.mouse = self.relay = self.found = None
        self.beat = time.monotonic()
        self._messages = queue.SimpleQueue()
        self._wake_r, self._wake_w = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
        self._stop = threading.Event()
        self._reset()
        self._thread = threading.Thread(target=self._run, name="lgtech-hardware", daemon=True)

    def _reset(self):
        self.controls = ()
        self.spy = True
        self.by_bit = {}
        self.native = {}
        self.host = self.took_host = False
        self.mask = 0
        self.pressed = {}           # control -> binding latched at press time
        self.shifting = set()       # controls holding G-Shift
        self.sniping = set()        # controls holding DPI Shift
        self.scrolling = {}         # control -> (binding, next repeat)
        self.silenced = set()       # controls whose normal function LGTECH must provide
        self.dpi = self.applied = self.rate = self.slot = None
        self.original = {}
        self.dark = False
        self.blocked = frozenset()
        self.lighting = None        # what the lights are known to show; None if nothing of ours
        self.zones = self.light_faults = 0
        self.timers = {}

    # -- called from other threads
    def start(self):
        self._thread.start()

    def send(self, kind, *data):
        self._messages.put((kind, data))
        with contextlib.suppress(OSError):
            os.write(self._wake_w, b"x")

    def close(self):
        self._stop.set()
        self.send("wake")
        if self._thread.is_alive():
            self._thread.join(timeout=8)
        return not self._thread.is_alive()

    # -- connection
    def _attach(self, found):
        denied = [name for name, ok in discovery.access(found).items() if not ok] if self._find is discovery.discover \
            else []
        if denied:
            raise PermissionError("LGTECH needs permission to use this mouse. Install the udev rules, then replug it.")
        self.found = found
        mouse = self.mouse = self._open_mouse(found.hidraw, wireless=found.wireless)
        model = models.lookup(found.product, found.name)
        self.spy = mouse.has(SPY)
        if self.spy:
            self.controls = model.fit(mouse.button_count())
        else:       # no button reports: ordinary buttons can still be caught on their way to the desktop
            self.controls = tuple(c for c in model.controls if c.visible)
        self.by_bit = {c.bit: c.id for c in self.controls}
        self.native = {c.id: c.native for c in self.controls}
        self._choose_mode(mouse)
        self.original = {"mapping": mouse.mapping() if self.spy else [], "dpi": mouse.dpi(), "rate": None}
        self.dpi = self.original["dpi"]
        low, high, step = mouse.dpi_range()
        rates = []
        with contextlib.suppress(HidppError):
            rates = mouse.rates()
            self.rate = self.original["rate"] = mouse.rate() if rates else None
        if not self.host:
            with contextlib.suppress(HidppError):
                self.slot = mouse.slot()
        if model.zones:         # some lightless mice list a zone that only drives a battery light
            with contextlib.suppress(HidppError):
                self.zones = mouse.zone_count()
        names = [*model.zones, *(f"Light {i + 1}" for i in range(8))][:self.zones]
        self.out.open()
        if self.spy:
            mouse.start_spy()
            masks = mouse.masks()
            self.mask = masks[-1] if masks else 0
        self._apply()
        self.status(connected=True, device=model.name, product=found.product, wireless=found.wireless,
                    status=model.status, spy=self.spy, controls=describe(self.controls), art=model.art, zones=names, rates=rates,
                    rate=self.rate, dpi=self.dpi, dpi_min=low, dpi_max=high, dpi_step=step, host_mode=self.host,
                    problem="")
        self._read_battery()

    def _choose_mode(self, mouse):
        mode, marker = mouse.mode(), host_marker()
        ours = bool(marker and marker.exists())
        if self.full_control and mode == MODE_ONBOARD and self.spy:
            if marker:
                marker.touch()      # before the switch, so a crash in between is recoverable
            mode = mouse.set_mode(MODE_HOST)
            self.took_host = True
        elif mode == MODE_HOST and ours:
            self.took_host = True
            if not self.full_control:
                mode = self._leave_host(mouse)
        self.host = mode == MODE_HOST

    def _leave_host(self, mouse):
        mode = mouse.set_mode(MODE_ONBOARD)
        self.took_host = False
        if marker := host_marker():
            marker.unlink(missing_ok=True)
        return mode

    def _detach(self, restore=True):
        # Give the real pointer back before anything that could be slow.
        self._close_relay()
        with contextlib.suppress(OSError):
            self.macros.stop_all()
            self.keys.reset()
        mouse, self.mouse = self.mouse, None
        if mouse is not None:
            if restore and self.original:
                undo = [mouse.release_leds, mouse.stop_spy]
                if self.spy:
                    undo.append(lambda: mouse.set_mapping(self.original["mapping"]))
                if self.host and self.original["rate"] and self.rate != self.original["rate"]:
                    undo.append(lambda: mouse.set_rate(self.original["rate"]))
                if self.took_host:
                    undo.append(lambda: self._leave_host(mouse))
                elif self.dpi != self.original["dpi"]:
                    undo.append(lambda: mouse.set_dpi(self.original["dpi"]))
                for step in undo:
                    try:
                        step()
                    except HidppError as exc:
                        if str(exc) == "Mouse disconnected.":
                            break
            elif self.took_host and restore:
                with contextlib.suppress(HidppError):
                    self._leave_host(mouse)
            mouse.close()
        self.found = None
        self._reset()

    def _close_relay(self):
        relay, self.relay = self.relay, None
        if relay is not None:
            relay.close()

    # -- applying a profile
    def _release_everything(self):
        self.macros.stop_all()
        self.keys.reset()
        self.scrolling.clear()
        self.shifting.clear()
        if self.sniping:
            self.sniping.clear()
            self._push_dpi()
        # Buttons still held keep a harmless latch, so their release does nothing.
        self.pressed = {control: "DISABLED" for control in self.pressed}

    def _apply(self):
        profile = self.profile
        bound = {c for layer in ("bindings", "shift_bindings") for c in profile[layer] if c in self.native}
        self._silence(bound)
        if profile["tune"]:
            if self.applied != (self.title, profile["dpi"]):
                self.applied = (self.title, profile["dpi"])
                self.dpi = profile["dpi"]
                self._attempt("DPI", self._push_dpi, True)
            if self.host and profile["rate"] != self.rate:
                self._attempt("Report rate", self._push_rate, profile["rate"])
        self._paint()

    def _attempt(self, what, action, *args):
        try:
            action(*args)
        except HidppError as exc:
            self.notify("error", f"{what} was not changed. {exc}")

    def _silence(self, bound):
        firmware = {c.id for c in self.controls if not c.visible}
        if self.host:
            self.silenced = bound | firmware
        else:       # two buttons that send the same click can only be hidden together
            sent = {self.native[c] for c in bound - firmware}
            self.silenced = bound | {c for c in self.native if c not in firmware and self.native[c] in sent}
        if self.spy:
            self._map_buttons(self.silenced if self.host else bound & firmware)
        self.blocked = frozenset() if self.host else frozenset(self.silenced & BLOCKABLE)
        if not self.blocked:
            self._close_relay()
        elif self.relay is None:
            self.relay = self._open_relay(self.found.pointer)
        if self.relay is not None:
            self.relay.block(self.blocked)
            self.relay.engage()

    def _map_buttons(self, off):
        mapping = [0 if self.by_bit.get(bit) in off else (code or bit + 1)
                   for bit, code in enumerate(self.original["mapping"])]
        try:
            got = self.mouse.set_mapping(mapping)
        except DeviceError:         # a G502 X refuses this outside host mode
            got = self.original["mapping"]
        if self.host and got != mapping:
            raise HidppError("The mouse did not accept the button map. Turn off Full Control in Settings.")
        # In onboard mode the firmware may ignore this map, which _correct() covers. A button its stored
        # profile leaves empty can stay silent there; the window offers Full Control for those.
        self.status(quiet=[] if self.host else sorted(
            self.by_bit[bit] for bit, (was, now) in enumerate(zip(self.original["mapping"], got))
            if not was and not now and bit in self.by_bit and self.by_bit[bit] not in off))

    def _push_dpi(self, wait=False):
        target = self.profile["shift_dpi"] if self.sniping else self.dpi
        got = self.mouse.set_dpi(target, wait=wait)
        self.status(dpi=got)
        self._disturbed()

    def _push_rate(self, hz):
        self.rate = self.mouse.set_rate(hz)
        self.status(rate=self.rate)

    def _disturbed(self):
        """The firmware may paint its DPI or profile indicator over our lighting now."""
        if not self.host and self.zones and self.profile["lighting"]["enabled"]:
            now = time.monotonic()
            for i, (delay, _always) in enumerate(REPAINT):
                self.timers[f"light{i}"] = now + delay

    def _paint(self, force=False):
        """Show the profile's lighting, trying again later if the mouse does not take it."""
        try:
            self._push_lighting(force)
            self.light_faults = 0
        except HidppError as exc:
            self.lighting = None
            self.light_faults += 1
            if self.light_faults == 1:
                self.notify("error", f"Lighting was not changed. {exc}")
            if not isinstance(exc, Unsupported):
                self.timers["light_retry"] = time.monotonic() + min(30, 2 ** self.light_faults)
        if self.lighting:
            self.timers.setdefault("light_check", time.monotonic() + LIGHT_CHECK)

    def _push_lighting(self, force=False):
        light, zones = self.profile["lighting"], self.zones
        wanted = None
        if zones and (light["enabled"] or self.dark):
            wanted = [light["zones"][0 if light["sync"] or i >= len(light["zones"]) else i] for i in range(zones)]
            if self.dark:
                wanted = [zone | {"mode": "off"} for zone in wanted]
        if wanted == self.lighting and not force:
            return
        if wanted is None:
            self.mouse.release_leds()
        else:
            if force:
                self.mouse.claim_leds(again=True)
            for i, zone in enumerate(wanted):
                self.mouse.set_zone(i, **zone)
        self.lighting = wanted      # only now: a write that failed must be tried again

    # -- buttons
    def _on_mask(self, mask, now):
        changed, self.mask = mask ^ self.mask, mask
        for bit, control in self.by_bit.items():
            if changed >> bit & 1:
                down = bool(mask >> bit & 1)
                self.notify("button", [control, down])
                (self._press if down else self._release)(control, now)
                self._correct(control, down, now)

    def _binding(self, control):
        if self.shifting and control in self.profile["shift_bindings"]:
            return self.profile["shift_bindings"][control]
        return self.profile["bindings"].get(control) or (self.native[control] if control in self.silenced else None)

    def _press(self, control, now):
        binding = self._binding(control)
        if control in self.blocked and not (self.relay and self.relay.active):
            binding = None      # the desktop still has the real button; do not act twice
        self.pressed[control] = binding
        if not binding or binding == "DISABLED":
            return
        if binding.startswith("@"):
            if spec := self.library.get(binding[1:]):
                self.macros.press(control, spec, now)
        elif binding in WHEELS:
            self.out.wheel(*WHEELS[binding])
            self.scrolling[control] = (binding, now + 0.35)
        elif binding == "G_SHIFT":
            self.shifting.add(control)
        elif binding == "DPI_SHIFT":
            self.sniping.add(control)
            self._push_dpi()
        elif binding.startswith("DPI_"):
            self._step_dpi(binding)
        elif binding in ("PROFILE_NEXT", "PROFILE_PREV"):
            self.step_profile(1 if binding == "PROFILE_NEXT" else -1)
        elif binding == "LIGHTS_TOGGLE":
            self.dark = not self.dark
            self._paint()
        else:
            for key in binding.split("+"):
                self.keys.down(control, key)

    def _release(self, control, now):
        binding = self.pressed.pop(control, None)
        self.scrolling.pop(control, None)
        self.shifting.discard(control)
        if control in self.sniping:
            self.sniping.discard(control)
            self._push_dpi()
        if binding and binding.startswith("@"):
            self.macros.release(control, now)
        else:
            self.keys.release(control)

    def _step_dpi(self, binding):
        stages, low = self.profile["stages"], self.dpi
        up = next((d for d in stages if d > low), None)
        if binding == "DPI_UP":
            target = up or stages[-1]
        elif binding == "DPI_DOWN":
            target = next((d for d in reversed(stages) if d < low), stages[0])
        elif binding == "DPI_CYCLE":
            target = up or stages[0]
        else:
            target = self.profile["dpi"]
        self.dpi = target
        self._push_dpi()

    def _correct(self, control, down, now):
        """Onboard mode: undo, or follow, what the firmware just did by itself."""
        native = self.native[control]
        if self.host or not (native.startswith("DPI_") or native == "PROFILE_NEXT"):
            return
        self._disturbed()
        if control not in self.silenced:
            self.timers["follow"] = now + 0.15
            return
        self._push_dpi()
        self.timers["pin"] = now + 0.04     # again, in case the firmware acted after its report
        if native == "PROFILE_NEXT" and down:
            self.timers["slot"] = now + 0.03

    def _timer(self, name):
        if name == "follow":            # the firmware's own DPI or profile button was used
            with contextlib.suppress(HidppError):
                self.slot = self.mouse.slot()
            self.dpi = self.mouse.dpi()
            self.status(dpi=self.dpi)
        elif name == "pin":
            self._push_dpi()
        elif name == "slot" and self.slot is not None:
            if self.mouse.slot() != self.slot:
                self.mouse.set_slot(self.slot)
                self._push_dpi(True)
        elif name == "light_retry":
            self._paint()
        elif name == "light_check":
            if self.lighting:
                self.timers[name] = time.monotonic() + LIGHT_CHECK
                with contextlib.suppress(HidppError):       # a busy or sleeping mouse is checked next time
                    if self.mouse.leds_intact() is False:
                        self._paint(force=True)
        elif name.startswith("light"):
            moving = self.lighting and any(z["mode"] in ("cycle", "breathing") for z in self.lighting)
            if self.lighting and (REPAINT[int(name[5:])][1] or not moving):
                self._paint(force=True)
        elif name == "battery":
            self._read_battery()

    def _read_battery(self):
        if self.found and self.found.battery:
            percent, charging = discovery.read_battery(self.found.battery)
            self.status(battery=percent, charging=charging)
            self.timers["battery"] = time.monotonic() + 60

    # -- loop
    def _handle(self, kind, data):
        if kind == "configure":
            self.title, self.profile, self.library, self.full_control = data
            if self.mouse is None:
                return
            if self.host == self.took_host and self.took_host != self.full_control:
                self._detach()
                self._retry = 0.0   # re-attach at once, in the other mode
                return
            self._release_everything()
            self._apply()
        elif kind == "macro_test" and self.mouse is not None:
            self.macros.press("test", data[0], time.monotonic() + 2, once=True)
        elif kind == "macro_stop":
            self.macros.stop_all()

    def _connected(self, now):
        if self.relay is not None:
            self.relay.pump()
            if not self.relay.active and self.relay.engage():
                self.relay.block(self.blocked)
            for control, down in self.relay.hits():
                if not self.spy:        # otherwise the mouse itself reports every button
                    self.notify("button", [control, down])
                    (self._press if down else self._release)(control, now)
        for mask in self.mouse.masks():
            self._on_mask(mask, now)
        if self.mouse.woke:
            self._detach(restore=False)
            self._retry = 0.0
            return
        self.macros.tick(now)
        for control, (binding, due) in tuple(self.scrolling.items()):
            if now >= due:
                self.out.wheel(*WHEELS[binding])
                self.scrolling[control] = (binding, now + 0.08)
        for name in tuple(self.timers):         # one timer may re-arm another
            if now >= self.timers[name]:
                del self.timers[name]
                self._timer(name)

    def _wait(self):
        now = time.monotonic()
        due = [now + 1.0]
        fds = [self._wake_r]
        if self.mouse is not None:
            fds.append(self.mouse.fileno())
            due += self.timers.values()
            due += [at for _, at in self.scrolling.values()]
            if self.macros.runs:
                due.append(self.macros.next_due())
            if self.relay is not None:
                fds.append(self.relay.fileno())
                if not self.relay.active:
                    due.append(now + 0.05)
        else:
            due.append(self._retry)
        ready = select.select(fds, [], [], max(0.0, min(due) - now))[0]
        if self._wake_r in ready:
            with contextlib.suppress(BlockingIOError):
                os.read(self._wake_r, 4096)

    def _run(self):
        problem, slept = None, _slept()
        try:
            while not self._stop.is_set():
                self.beat = now = time.monotonic()
                try:
                    while not self._messages.empty():
                        self._handle(*self._messages.get())
                    if _slept() > slept + 1:
                        # USB keeps the device node over suspend, but the mouse forgets its state.
                        slept = _slept()
                        self._detach(restore=False)
                        self._retry = 0.0
                    if self.mouse is not None:
                        self._connected(now)
                    elif self.profile is not None and now >= self._retry:
                        found = self._find()
                        if found:
                            self._turn += 1         # with several mice, a silent one must not block the rest
                            self._attach(found[(self._turn - 1) % len(found)])
                            self._turn = 0
                            problem = None
                        else:
                            self.status(**OFFLINE, problem="")
                            problem = None
                        self._retry = now + 1.5
                    self._wait()
                except (OSError, RuntimeError, ValueError) as exc:
                    gone = self.found is not None and not os.path.exists(self.found.hidraw)
                    self._detach(restore=not gone)
                    text = "" if gone else str(exc) or type(exc).__name__
                    self.status(**OFFLINE, problem=text)
                    if text and text != problem:
                        self.notify("error", text)
                    problem = text
                    self._retry = time.monotonic() + (0.5 if gone else 3)
        finally:
            self._detach()
            self.out.close()
