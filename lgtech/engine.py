"""Key ownership and macro playback. Pure logic: time and output are injected."""
from . import actions


class Keys:
    """Reference-counts held keys, so two owners holding Ctrl release it only once."""

    def __init__(self, emit):
        self.emit = emit
        self.owners = {}
        self.by_key = {}

    def down(self, owner, key):
        holders = self.by_key.setdefault(key, set())
        if not holders:
            self.emit(key, True)
        holders.add(owner)
        self.owners.setdefault(owner, {})[key] = None

    def up(self, owner, key):
        held = self.owners.get(owner)
        if not held or key not in held:
            return
        del held[key]
        if not held:
            del self.owners[owner]
        holders = self.by_key[key]
        holders.discard(owner)
        if not holders:
            del self.by_key[key]
            self.emit(key, False)

    def release(self, owner):
        for key in reversed(tuple(self.owners.get(owner, {}))):
            self.up(owner, key)

    def reset(self):
        for owner in tuple(self.owners):
            self.release(owner)


def expand(steps, standard_delay=None):
    """Flatten macro steps to ('down'|'up', key) / ('wait', ms) / ('launch', command)."""
    out = []

    def wait(ms):
        if ms > 0:
            out.append(("wait", ms))

    for step in steps:
        kind = step["action"]
        after = step.get("delay_ms", 0) if standard_delay is None else standard_delay
        if kind == "delay":
            wait(step["ms"] if standard_delay is None else standard_delay)
        elif kind == "tap":
            out.append(("down", step["key"]))
            wait(step["hold_ms"] if standard_delay is None else standard_delay)
            out.append(("up", step["key"]))
            wait(after)
        elif kind in ("down", "up"):
            out.append((kind, step["key"]))
            wait(after)
        elif kind == "launch":
            out.append(("launch", step["command"]))
            wait(after)
        elif kind == "text":
            for char in step["text"]:
                key, shift = actions.typed(char)
                if shift:
                    out.append(("down", "KEY_LEFTSHIFT"))
                out.append(("down", key))
                wait(8)
                out.append(("up", key))
                if shift:
                    out.append(("up", "KEY_LEFTSHIFT"))
                wait(8)
            wait(after)
    return out


class _Run:
    __slots__ = ("spec", "mode", "ops", "index", "at", "count", "phase", "held")

    def __init__(self, spec, mode, now):
        self.spec, self.mode, self.at = spec, mode, now
        self.ops = expand(spec["steps"], spec.get("standard_delay_ms"))
        self.index = self.count = 0
        self.phase = "press"
        self.held = True


class Macros:
    """Plays macros, one per trigger button, side by side."""

    def __init__(self, keys, launch=lambda command: None):
        self.keys, self.launch = keys, launch
        self.runs = {}

    def _owner(self, trigger):
        return ("macro", trigger)

    def press(self, trigger, spec, now, once=False):
        running = self.runs.get(trigger)
        if running is not None:
            self.stop(trigger)
            if running.mode == "toggle":
                return
        self.runs[trigger] = _Run(spec, "once" if once else spec["repeat"], now)
        self.tick(now)

    def release(self, trigger, now):
        run = self.runs.get(trigger)
        if run is None:
            return
        run.held = False
        if run.mode == "while_held":
            self.stop(trigger)
        elif run.mode == "sequence" and run.phase == "hold":
            self._phase(trigger, run, "release", now)
            self.tick(now)

    def stop(self, trigger):
        self.runs.pop(trigger, None)
        self.keys.release(self._owner(trigger))

    def stop_all(self):
        for trigger in tuple(self.runs):
            self.stop(trigger)

    def next_due(self):
        return min((run.at for run in self.runs.values()), default=None)

    def _phase(self, trigger, run, phase, now):
        self.keys.release(self._owner(trigger))
        run.phase, run.index, run.at = phase, 0, now
        run.ops = expand(run.spec[f"{phase}_steps"], run.spec.get("standard_delay_ms"))

    def tick(self, now):
        for trigger, run in tuple(self.runs.items()):
            if self.runs.get(trigger) is run:
                self._advance(trigger, run, now)

    def _advance(self, trigger, run, now):
        owner = self._owner(trigger)
        # Bounded, so even a zero-delay endless macro cannot starve mouse input.
        for _ in range(256):
            if now < run.at:
                return
            if run.index < len(run.ops):
                kind, value = run.ops[run.index]
                run.index += 1
                if kind == "wait":
                    run.at = now + value / 1000
                elif kind == "down":
                    self.keys.down(owner, value)
                elif kind == "up":
                    self.keys.up(owner, value)
                else:
                    self.launch(value)
                continue
            # End of a pass: never carry a held key into the next one.
            self.keys.release(owner)
            run.count += 1
            if run.mode == "sequence":
                if run.phase == "press":
                    self._phase(trigger, run, "hold" if run.held else "release", now)
                    continue
                if run.phase == "release":
                    self.stop(trigger)
                    return
                if not run.ops:
                    run.at = float("inf")   # nothing to repeat; wait for release
                    return
            elif run.mode == "once" or (run.mode == "times" and run.count >= run.spec["times"]):
                self.stop(trigger)
                return
            run.index = 0
            run.at = now + max(10, run.spec.get("repeat_delay_ms", 0)) / 1000
            return
