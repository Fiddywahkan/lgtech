import functools
import os
import pathlib
import tempfile
import time
import unittest
from unittest import mock

from lgtech import controller as c, models, runtime
from lgtech.runtime import Runtime

from .fake import FIRMWARE_LIGHT, FOUND, INDICATOR, FakeMouse, FakeOutput, FakeRelay, until


class HardwareTest(unittest.TestCase):
    """Controller + runtime against the simulated mouse, through real HID++ frames."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        env = mock.patch.dict(os.environ, XDG_RUNTIME_DIR=self.dir.name)
        env.start()
        self.addCleanup(env.stop)
        self.mouse, self.out, self.launched = FakeMouse(), FakeOutput(), []
        self.found = [FOUND]
        self.app = self.start()

    def start(self):
        make = functools.partial(Runtime, find=lambda: self.found, open_mouse=lambda *a, **k: self.mouse.open(*a, **k),
                                 open_relay=FakeRelay, output=self.out)
        app = c.Controller(directory=self.dir.name, launch=self.launched.append, runtime=make)
        app.start()
        self.addCleanup(app.close)
        until(lambda: app.state()["device"]["connected"], what="connection")
        return app

    def settle(self):
        """Wait for the hardware thread to work through everything sent so far."""
        runtime = self.app.runtime
        until(lambda: runtime._messages.empty())
        time.sleep(0.02)

    def bind(self, control, binding, shift=False):
        self.app.bind("Default", control, binding, shift)
        self.settle()

    def full_control(self):
        self.app.set_full_control(True)
        self.app.keep_full_control()
        until(lambda: self.app.state()["device"]["host_mode"], what="host mode")
        self.settle()

    def tap(self, control, wait=0.02):
        self.mouse.press(control)
        time.sleep(wait)
        self.mouse.release(control)
        time.sleep(wait)

    def test_nothing_is_written_until_something_is_assigned(self):
        writes = [(f, n) for f, n, _ in self.mouse.log if (f, n) in
                  ((0x2201, 3), (0x8060, 2), (0x8070, 3), (0x8070, 8), (0x8100, 1), (0x8100, 3))]
        self.assertEqual(writes, [])
        self.assertIsNone(self.app.runtime.relay)

    def test_firmware_button_becomes_a_key_and_dpi_stays_put(self):
        self.bind("dpi_up", "KEY_LEFTCTRL+KEY_C")
        self.mouse.press("dpi_up")
        until(lambda: self.out.log == ["+LEFTCTRL", "+C"])
        until(lambda: self.mouse.dpi == 1200, what="DPI correction")
        self.mouse.release("dpi_up")
        until(lambda: self.out.log[2:] == ["-C", "-LEFTCTRL"])

    def test_sniper_release_is_corrected_too(self):
        self.app.set_sensitivity("Default", 1600, [800, 1600], 400, 1000)
        self.bind("dpi_shift", "KEY_G")
        self.tap("dpi_shift", 0.06)
        self.assertEqual(self.mouse.dpi, 1600)

    def test_profile_button_keeps_the_onboard_slot(self):
        self.bind("profile", "KEY_N")
        self.tap("profile")
        until(lambda: self.mouse.slot == 1 and self.mouse.dpi == 1200, what="slot restore")
        self.assertEqual(self.out.log, ["+N", "-N"])

    def test_unassigned_firmware_button_is_left_alone(self):
        self.mouse.press("dpi_up")
        until(lambda: self.app.state()["device"]["dpi"] == 2400, what="DPI readout")
        self.assertEqual(self.out.log, [])

    def test_ordinary_button_is_blocked_only_while_assigned(self):
        self.bind("right", "KEY_F")
        self.assertEqual(FakeRelay.last.blocked, {"right"})
        self.tap("right")
        self.assertEqual(self.out.log, ["+F", "-F"])
        self.bind("right", None)
        until(lambda: FakeRelay.last.closed)
        self.tap("right")
        self.assertEqual(self.out.log, ["+F", "-F"])

    def test_g_shift_layer_and_fallthrough(self):
        self.bind("dpi_shift", "G_SHIFT")
        self.bind("back", "KEY_A")
        self.bind("back", "KEY_B", shift=True)
        self.bind("right", "KEY_X", shift=True)
        self.tap("back")
        self.tap("right")               # only assigned on the shift layer: still a click
        self.mouse.press("dpi_shift")
        self.tap("back")
        self.tap("right")
        self.mouse.release("dpi_shift")
        self.tap("back")
        self.assertEqual(self.out.log, ["+A", "-A", "+RIGHT", "-RIGHT", "+B", "-B", "+X", "-X", "+A", "-A"])

    def test_layer_change_mid_press_releases_the_original_key(self):
        self.bind("dpi_shift", "G_SHIFT")
        self.bind("back", "KEY_A")
        self.bind("back", "KEY_B", shift=True)
        self.mouse.press("back")
        self.mouse.press("dpi_shift")
        self.mouse.release("back")
        until(lambda: self.out.log == ["+A", "-A"])

    def test_reassigning_while_held_releases_keys(self):
        self.bind("dpi_up", "KEY_A")
        self.mouse.press("dpi_up")
        until(lambda: self.out.held)
        self.bind("dpi_up", "KEY_B")
        until(lambda: not self.out.held)
        self.mouse.release("dpi_up")
        self.settle()
        self.assertEqual(self.out.log, ["+A", "-A"])

    def test_dpi_functions(self):
        self.app.set_sensitivity("Default", 800, [400, 800, 1600], 200, 1000)
        for control, binding in (("forward", "DPI_UP"), ("back", "DPI_CYCLE"), ("middle", "DPI_SHIFT")):
            self.bind(control, binding)
        until(lambda: self.mouse.dpi == 800)
        seen = []
        for _ in range(2):
            self.tap("forward")
            seen.append(self.mouse.dpi)
        self.tap("back")
        seen.append(self.mouse.dpi)
        self.mouse.press("middle")
        until(lambda: self.mouse.dpi == 200)
        self.mouse.release("middle")
        until(lambda: self.mouse.dpi == 400)
        self.assertEqual(seen, [1600, 1600, 400])

    def test_full_control_matches_g_hub(self):
        self.app.set_sensitivity("Default", 1600, [800, 1600, 3200], 400, 500)
        self.bind("right", "KEY_F")
        self.full_control()
        until(lambda: self.mouse.rate == 2, what="report rate")
        self.assertEqual(self.mouse.map, [1, 0, 3, 4, 5, 0, 0, 0, 0, 10, 11])
        self.assertTrue(FakeRelay.last.closed)
        self.tap("right")
        self.assertEqual(self.out.log, ["+F", "-F"])
        self.tap("dpi_up")              # unassigned: LGTECH provides the usual function
        self.assertEqual(self.mouse.dpi, 3200)
        self.app.set_full_control(False)
        until(lambda: self.mouse.mode == 1 and self.app.state()["device"]["connected"], what="onboard mode")
        self.assertFalse(runtime.host_marker().exists())

    def test_full_control_trial_reverts_by_itself(self):
        with mock.patch.object(c, "TRIAL_SECONDS", 0.3):
            self.app.set_full_control(True)
            until(lambda: self.mouse.mode == 2)
        until(lambda: self.mouse.mode == 1 and not self.app.state()["trial"], what="revert")
        self.assertFalse(self.app.state()["settings"]["full_control"])

    def test_close_restores_everything(self):
        self.app.set_sensitivity("Default", 3200, [3200], 400, 500)
        self.app.set_lighting("Default", {"enabled": True, "sync": True, "zones": [{"color": "#FF0000"}]})
        self.bind("dpi_up", "KEY_A")
        self.full_control()
        self.mouse.press("dpi_up")
        until(lambda: self.out.held == {"A"} or self.out.held == {"KEY_A"})
        self.app.close()
        self.assertEqual((self.mouse.mode, self.mouse.dpi, self.mouse.rate, self.mouse.led_control, self.mouse.spying),
                         (1, 1200, 1, 0, False))
        self.assertEqual(self.mouse.map, list(range(1, 12)))
        self.assertFalse(self.out.held)

    def test_crash_in_full_control_is_recovered(self):
        mouse = FakeMouse()     # its own, as the running app would take replies meant for recover()
        mouse.mode = 2
        runtime.host_marker().touch()
        with mock.patch.object(runtime.discovery, "discover", lambda: [FOUND]), \
                mock.patch.object(runtime, "Mouse", mouse.open):
            runtime.recover()
        self.assertEqual(mouse.mode, 1)
        self.assertFalse(runtime.host_marker().exists())

    def test_lighting_zones(self):
        self.app.set_lighting("Default", {"enabled": True, "sync": False, "zones": [
            {"mode": "off"}, {"mode": "fixed", "color": "#FF8000", "brightness": 50}]})
        until(lambda: len(self.mouse.leds) == 2)
        self.assertEqual(self.mouse.leds[0][0], 0)
        self.assertEqual(self.mouse.leds[1][:5], bytes((1, 127, 64, 0, 2)))
        self.bind("back", "LIGHTS_TOGGLE")
        self.tap("back")
        until(lambda: self.mouse.leds[1][0] == 0)
        self.app.set_lighting("Default", {"enabled": False})
        self.tap("back")
        until(lambda: self.mouse.led_control == 0)

    def light(self, **zone):
        self.app.set_lighting("Default", {"enabled": True, "sync": True, "zones": [zone]})
        effect = {"fixed": 1, "cycle": 3}.get(zone["mode"])     # any other: just not one of these
        def shown():
            first = {v[0] for v in self.mouse.leds.values()}
            return len(first) == 1 and (first == {effect} if effect else not first & {1, 3, *FIRMWARE_LIGHT})
        until(shown, what=f"{zone['mode']} lights")
        self.settle()
        return dict(self.mouse.leds)

    def painted(self):
        """Wait until the firmware has painted over the lights, and then painted once more."""
        time.sleep(INDICATOR + 0.1)

    def test_firmware_buttons_do_not_change_the_lighting(self):
        with mock.patch.object(runtime, "REPAINT", ((0.02, True), (0.1, False), (INDICATOR + 0.05, True))), \
                mock.patch.object(runtime, "LIGHT_CHECK", 60):
            for mode in ("fixed", "breathing", "cycle"):
                ours = self.light(mode=mode, color="#FF0000")
                for binding in ("KEY_G", None):         # assigned, and left to the firmware
                    self.bind("dpi_shift", binding)
                    self.bind("profile", binding)
                    for control in ("dpi_shift", "profile", "dpi_up"):
                        self.tap(control)
                        self.painted()
                        until(lambda: self.mouse.leds == ours and self.mouse.led_control == 1,
                              what=f"lighting after {control} in {mode}")

    def test_lights_are_repaired_whenever_the_firmware_takes_them(self):
        with mock.patch.object(runtime, "LIGHT_CHECK", 0.05):
            ours = self.light(mode="cycle")
            self.settle()
            self.mouse.leds, self.mouse.led_control = {0: FIRMWARE_LIGHT, 1: FIRMWARE_LIGHT}, 0
            until(lambda: self.mouse.leds == ours and self.mouse.led_control == 1, timeout=9, what="repair")

    def test_failed_lighting_is_tried_again(self):
        real = self.mouse._answer
        self.mouse._answer = lambda f, n, a: (_ for _ in ()).throw(ValueError(8)) if (f, n) == (0x8070, 3) else real(f, n, a)
        self.app.set_lighting("Default", {"enabled": True, "sync": True, "zones": [{"color": "#00FF00"}]})
        until(lambda: any("Lighting was not changed" in str(e) for e in self.app.sync(seq=0)["events"]))
        self.mouse._answer = real
        until(lambda: self.mouse.leds.get(1, b"")[1:4] == b"\0\xff\0", timeout=5, what="retry")

    def test_every_model(self):
        """Each mouse in the table: its own diagram, and every button works in both modes."""
        self.app.close()
        for model in models.MODELS:
            with self.subTest(model.name), tempfile.TemporaryDirectory() as directory:
                self._model(model, directory)

    def _model(self, model, directory):
        mouse = self.mouse = FakeMouse.of(model)
        out = self.out = FakeOutput()
        self.dir.name, keep = directory, self.dir.name
        self.found = [mouse.found()]
        try:
            app = self.app = self.start()
        finally:
            self.dir.name = keep
        device = app.state()["device"]
        self.assertEqual((device["device"], device["art"], device["status"]), (model.name, model.art, model.status))
        self.assertEqual([x["id"] for x in device["controls"]], [x.id for x in model.controls])
        self.assertEqual(device["zones"], list(model.zones))
        keys = [f"KEY_{k}" for k in "ABDEFGHIJKMNOP"]
        for control, key in zip(model.controls, keys):
            app.bind("Default", control.id, key) if control.id != "left" else None
        app.set_sensitivity("Default", 1600, [800, 1600], 400, 500)
        if model.zones:
            app.set_lighting("Default", {"enabled": True, "sync": True, "zones": [{"mode": "breathing", "color": "#010203"}]})
            until(lambda: len(mouse.leds) == len(model.zones), what="lights")
        for full in (False, True):
            if full:
                self.full_control()
                self.assertEqual(500, app.state()["device"]["rate"])
            self.settle()
            if not full:
                self.assertEqual(FakeRelay.last.blocked, {x.id for x in model.controls if x.visible and x.id != "left"})
            for control, key in zip(model.controls, keys):
                if control.id == "left":
                    continue
                out.log.clear()
                self.tap(control.id, 0.008)
                name = key.removeprefix("KEY_")
                until(lambda: out.log == ["+" + name, "-" + name], what=f"{control.id} (full control: {full}), got {out.log}")
            until(lambda: mouse.dpi == 1600, what="steady DPI")
        app.close()
        self.assertEqual((mouse.mode, mouse.led_control, mouse.map), (1, 0, list(range(1, mouse.count + 1))))
        self.assertFalse(out.held)

    def test_buttons_that_send_the_same_click(self):
        """An ambidextrous mouse: assigning one side must not change what the other side does."""
        self.app.close()
        self.mouse, self.out = FakeMouse.of(models.lookup("4079")), FakeOutput()
        self.found = [self.mouse.found()]
        self.app = self.start()
        self.bind("right_back", "KEY_A")
        self.assertEqual(FakeRelay.last.blocked, {"back", "right_back"})
        self.tap("right_back")
        self.tap("back")
        self.assertEqual(self.out.log, ["+A", "-A", "+SIDE", "-SIDE"])

    def test_a_mouse_without_button_reports_still_remaps_its_clicks(self):
        self.app.close()
        model = models.lookup("c092")
        self.mouse, self.out = FakeMouse([0, 1, 0x2201, 0x8060, 0x8100], model=model), FakeOutput()
        self.found = [self.mouse.found()]
        self.app = self.start()
        device = self.app.state()["device"]
        self.assertFalse(device["spy"])
        self.assertEqual([x["id"] for x in device["controls"]], ["left", "right", "middle", "back", "forward"])
        self.bind("back", "KEY_A")
        FakeRelay.last.pressed = [("back", True), ("back", False)]
        self.settle()
        until(lambda: self.out.log == ["+A", "-A"])
        self.app.set_full_control(True)
        self.app.keep_full_control()
        self.settle()
        self.assertEqual(self.mouse.mode, 1)        # would lose the DPI button for nothing

    def test_replug_reconnects_and_reapplies(self):
        self.bind("dpi_up", "KEY_A")
        self.mouse.press("dpi_up")
        until(lambda: self.out.held)
        old, self.mouse = self.mouse, FakeMouse()
        self.found = []
        old.unplug()
        until(lambda: not self.app.state()["device"]["connected"], what="disconnect")
        self.assertFalse(self.out.held)
        self.found = [FOUND]
        until(lambda: self.app.state()["device"]["connected"], timeout=6, what="reconnect")
        self.tap("dpi_up")
        self.assertEqual(self.out.log[-2:], ["+A", "-A"])

    def test_unsupported_and_silent_mice_give_a_reason(self):
        for mouse, words in ((FakeMouse([0, 1, 0x8110]), "no HID++ feature"), (FakeMouse(silent=True), "did not answer")):
            self.app.close()
            self.mouse = mouse
            make = functools.partial(Runtime, find=lambda: [FOUND], open_mouse=mouse.open, output=self.out)
            app = c.Controller(directory=self.dir.name, runtime=make)
            app.start()
            self.addCleanup(app.close)
            until(lambda: words in app.state()["device"].get("problem", ""), what=words)

    def test_macros_from_buttons(self):
        step = lambda key, **k: {"action": "tap", "key": key, "hold_ms": 5, "delay_ms": 5, **k}
        self.app.save_macro("Hold", {"repeat": "while_held", "steps": [step("KEY_Q")], "repeat_delay_ms": 10})
        self.app.save_macro("Seq", {"repeat": "sequence", "steps": [step("KEY_1")], "hold_steps": [],
                                    "release_steps": [step("KEY_3")]})
        self.app.save_macro("Run", {"repeat": "once", "steps": [{"action": "launch", "command": "true"}]})
        self.bind("dpi_up", "@Hold")
        self.bind("dpi_down", "@Seq")
        self.bind("back", "@Run")
        self.tap("dpi_up", 0.12)
        self.assertGreater(self.out.log.count("+Q"), 2)
        self.assertFalse(self.out.held)
        self.out.log.clear()
        self.tap("dpi_down", 0.05)
        self.assertEqual(self.out.log, ["+1", "-1", "+3", "-3"])
        self.tap("back")
        self.assertEqual(self.launched, ["true"])

    def test_profile_button_cycles_profiles(self):
        self.app.add_profile("Game")
        self.app.select_profile("Default")
        self.bind("back", "PROFILE_NEXT")
        self.tap("back")
        until(lambda: self.app.state()["active"] == "Game")


if __name__ == "__main__":
    unittest.main()
