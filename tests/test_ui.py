"""Drives the real widgets in demo mode. Run under a display, e.g. xvfb-run."""
import os
import time
import unittest
from unittest import mock
import warnings

warnings.filterwarnings("ignore", category=DeprecationWarning, module="gi")

try:
    from lgtech.ui.widgets import Gtk
    DISPLAY = Gtk.init_check()
except (ImportError, ValueError):
    DISPLAY = False


@unittest.skipUnless(DISPLAY, "needs a display")
class WindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from lgtech.controller import Controller
        from lgtech.ui.app import App
        cls.api = Controller(demo=True)
        cls.api.start()
        cls.app = App(True, cls.api)
        cls.app.register()
        cls.app.activate()
        cls.win = cls.app.window
        cls.spin(0.4)

    @classmethod
    def tearDownClass(cls):
        cls.win.destroy()
        cls.api.close()

    @staticmethod
    def spin(seconds=0.05):
        from gi.repository import GLib
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if not GLib.MainContext.default().iteration(False):
                time.sleep(0.002)

    @property
    def profile(self):
        state = self.api.state()
        return state["profiles"][state["active"]]

    def toast(self):
        return self.win.toast_label.get_label()

    def test_assign_by_click_search_and_drop(self):
        page = self.win.show_page("assignments")
        page.show_tab("keys")
        page.control = None
        page.assign("KEY_A")
        self.assertIn("Select a button", self.toast())
        page.stage.callouts["dpi_up"].emit("clicked")
        page.search.set_text("volume u")
        page._pick_first()
        self.assertEqual(self.profile["bindings"]["dpi_up"], "KEY_VOLUMEUP")
        self.assertEqual(page.stage.callouts["dpi_up"].title.get_label(), "Volume Up")
        page._dropped("back", "KEY_F")
        page.search.set_text("ctrl+shift+k")                 # typed: not in the list, offered on top
        page._searched()
        self.assertEqual(page.list.get_first_child().binding, "KEY_LEFTCTRL+KEY_LEFTSHIFT+KEY_K")
        page._dropped("back", page.list.get_first_child().binding)
        self.assertEqual(self.profile["bindings"]["back"], "KEY_LEFTCTRL+KEY_LEFTSHIFT+KEY_K")
        page.search.set_text("")
        page._searched()
        self.assertIsNone(page.typed)
        page.stage.callouts["back"].emit("clicked")
        page.reset.emit("clicked")
        self.assertNotIn("back", self.profile["bindings"])
        page.show_layer(True)
        page._dropped("back", "KEY_B")
        self.assertEqual(self.profile["shift_bindings"], {"back": "KEY_B"})
        page.show_layer(False)
        page._dropped("left", "KEY_B")
        self.assertIn("Primary Click", self.toast())
        self.assertNotIn("left", self.profile["bindings"])

    def test_exact_match_comes_first(self):
        page = self.win.show_page("assignments")
        page.search.set_text("f5")
        page._filter()
        first = page.list.get_first_child()
        self.assertEqual(first.binding, "KEY_F5")
        page.search.set_text("")

    def test_pressing_a_mouse_button_selects_it(self):
        page = self.win.show_page("assignments")
        page.pressed("profile", True)
        self.assertEqual(page.control, "profile")
        page.pressed("right", True)
        self.assertEqual(page.control, "profile")
        page.pressed("right", False)
        page.pressed("profile", False)

    def test_sensitivity(self):
        page = self.win.show_page("sensitivity")
        page._restore()
        page.remove(3200)
        self.assertEqual(page.speeds, [400, 800, 1200, 1600])
        page.add(6400)
        page.replace(4, 1000)                               # cannot pass its neighbour
        self.assertEqual(page.speeds[-1], 1650)
        page.shift_field.set_value(200)
        page.save.flush()
        saved = self.profile
        self.assertEqual((saved["dpi"], saved["stages"], saved["shift_dpi"]), (1650, [400, 800, 1200, 1600, 1650], 200))
        page.add(5000)
        self.assertIn("up to 5", self.toast())
        for low in (400, 800, 1200, 1600, 1650):
            page.remove(low)
        self.assertEqual(len(page.speeds), 1)
        page.save.flush()

    def test_sensitivity_typing(self):
        page = self.win.show_page("sensitivity")
        page._restore()
        self.spin()
        row = page.rows.get_first_child()
        field = row.get_first_child().get_next_sibling()
        field.set_value(1400)                               # overtakes two neighbours
        page.save.flush()
        self.spin()
        self.assertEqual(self.profile["stages"], [800, 1200, 1400, 1600, 3200])

    def test_stepping_a_speed_past_its_neighbour(self):
        page = self.win.show_page("sensitivity")
        page._restore()
        self.spin()
        field = page.rows.get_first_child().field           # 400, next is 800
        for value in range(450, 1000, 50):
            field.set_value(value)
        page.save.flush()
        self.spin()
        self.assertEqual(self.profile["stages"], [800, 950, 1200, 1600, 3200])
        self.assertEqual([r.dpi for r in (page.rows.get_first_child(),)], [800])

    def test_lighting(self):
        page = self.win.show_page("lighting")
        page.enabled.set_active(True)
        page.sync.set_active(False)
        page._choose_zone(1)
        page._picked("#112233")
        page.effect.set_selected(1)
        page.speed.set_value(9)
        page.save.flush()
        light = self.profile["lighting"]
        self.assertEqual(light["zones"][1], {"mode": "breathing", "color": "#112233", "period_ms": 9000, "brightness": 100})
        self.assertNotEqual(light["zones"][0]["color"], "#112233")
        page.code.set_text("nope")
        page._typed()
        self.assertEqual(page.code.get_text(), "#112233")

    def new_macro(self, title, kind="once"):
        page = self.win.show_page("macros")
        page._close()
        page.create()
        self.assertEqual(page.stack.get_visible_child_name(), "choose")
        page.new_name.set_text(title)
        page.tiles[kind].emit("clicked")
        self.assertEqual(page.stack.get_visible_child_name(), "editor")
        return page

    def test_macro_recording_and_editing(self):
        page = self.new_macro("Combo")
        self.assertFalse(page.save_button.get_sensitive())
        page._open_adder("steps")
        page._adder("record", "steps")
        for code, down in ((30, True), (30, True), (30, False), (48, True)):
            page._key(code + 8, down)
            self.spin(0.02)
        page._capture("BTN_LEFT", True)
        page._capture("BTN_LEFT", False)
        page.stop_button.emit("clicked")
        steps = page.draft["steps"]
        self.assertEqual([(s["action"], s["key"]) for s in steps],
                         [("tap", "KEY_A"), ("down", "KEY_B"), ("tap", "BTN_LEFT"), ("up", "KEY_B")])
        self.assertGreater(steps[0]["hold_ms"], 15)
        page._add({"action": "text", "text": "é", "delay_ms": 0})
        page.save()                                         # refused: not on the US layout
        self.assertNotIn("Combo", self.api.state()["macros"])
        page._remove(4)
        page._set_color("#2BD66F")
        page.save()
        saved = self.api.state()["macros"]["Combo"]
        self.assertEqual((saved["standard_delay_ms"], saved["color"], len(saved["steps"])), (50, "#2BD66F", 4))
        self.assertEqual(self.win.pages["assignments"].tab, "macros")
        page = self.win.show_page("macros")
        page.open("Combo")
        self.assertFalse(page._dirty())
        page.title_entry.set_text("Combo 2")
        page.kinds["sequence"].set_active(True)
        page._adder("delay", "hold_steps")
        self.assertTrue(page._dirty())
        page.save()
        self.assertEqual(self.api.state()["macros"]["Combo 2"]["hold_steps"], [{"action": "delay", "ms": 50}])
        self.assertNotIn("Combo", self.api.state()["macros"])
        page.open("Combo 2")
        self.win.do("delete_macro", name="Combo 2")
        self.assertIsNone(page.draft)

    def test_macro_steps_reorder_and_split(self):
        page = self.new_macro("Order")
        for key in ("KEY_A", "KEY_B", "KEY_C"):
            page._add({"action": "tap", "key": key, "hold_ms": 40, "delay_ms": 10})
        keys = lambda: [s["key"][-1] + s["action"][0] for s in page.draft["steps"]]
        page._drop("step steps 0", "steps", 3)
        self.spin()
        self.assertEqual(keys(), ["Bt", "Ct", "At"])
        page._drop("step steps 2", "steps", 0)
        self.spin()
        self.assertEqual(keys(), ["At", "Bt", "Ct"])
        for bad in ("KEY_A", "step steps 9", "step times 0", "step steps x"):
            self.assertFalse(page._drop(bad, "steps", 0))
        before = page._payload()
        page._set_detailed(True)
        self.assertEqual(keys(), ["Ad", "Au", "Bd", "Bu", "Cd", "Cu"])
        self.assertEqual(page._payload(), before)           # only another view of the same macro
        page._set_detailed(False)
        self.assertEqual(page._payload(), before)
        page.standard.set_active(False)
        page.times.set_value(3)
        self.assertEqual((page.draft["standard_delay_ms"], page.draft["repeat"]), (None, "times"))
        page._close()

    @mock.patch("lgtech.ui.macros.programs", lambda: [("Firefox", "firefox", "firefox")])
    def test_macro_step_popovers_open_and_edit(self):
        from lgtech.ui.macros import ADDERS
        page = self.new_macro("Steps")
        page._add({"action": "launch", "command": "true", "delay_ms": 0}, {"action": "text", "text": "gg", "delay_ms": 0},
                  {"action": "tap", "key": "KEY_A", "hold_ms": 40, "delay_ms": 10}, {"action": "delay", "ms": 5})
        for i in range(4):
            chip = [c for c in page.flows[0].children()][i]
            chip.popup()
            self.spin(0.05)
            self.assertEqual(page.chosen, ("steps", i))
            chip.popdown()
            self.spin(0.05)
        page._change(page.draft["steps"][1], "text", "wp")
        for kind, *_ in ADDERS[2:5]:
            page._open_adder("steps")
            page._adder(kind, "steps")
            self.spin(0.05)
            row = page.picker.rows.get_row_at_index(1)
            page.picker.rows.emit("row-activated", row)
            self.spin(0.05)
        self.api.save_macro("Steps", page._payload())
        self.assertEqual(self.api.state()["macros"]["Steps"]["steps"][1]["text"], "wp")
        self.win.do("delete_macro", name="Steps")
        page._close()

    def test_deleting_a_macro_while_recording(self):
        page = self.win.show_page("macros")
        self.win.do("save_macro", name="Gone", macro={"steps": [{"action": "tap", "key": "KEY_A"}]})
        page.open("Gone")
        page._record()
        page._capture("KEY_B", True)
        self.win.do("delete_macro", name="Gone")
        self.assertIsNone(page.recorder)
        page = self.new_macro("Long")
        page._record()
        for n in range(950):
            page._capture("KEY_A", n % 2 == 0)
        self.assertIsNone(page.recorder)
        self.assertIn("Recording stopped", self.toast())
        self.assertEqual(len(page.draft["steps"]), 450)
        page._close()

    def test_window_buttons_follow_the_desktop(self):
        from lgtech.ui.widgets import WindowButtons
        layout = WindowButtons.layout
        self.assertEqual(layout("icon:minimize,maximize,close"), [[], ["minimize", "maximize", "close"]])
        self.assertEqual(layout("close,minimize:"), [["close", "minimize"], []])
        self.assertEqual(layout("appmenu:"), [[], ["minimize", "maximize", "close"]])     # never without a way out
        buttons = WindowButtons(self.win, "right")
        buttons.settings.props.gtk_decoration_layout = ":minimize,maximize,close"
        self.spin()
        count, child = 0, buttons.get_first_child()
        while child:
            count, child = count + 1, child.get_next_sibling()
        self.assertEqual(count, 3)

    def test_full_control_offer(self):
        page = self.win.show_page("assignments")
        page._dropped("dpi_up", "KEY_F")
        self.win._sync()
        self.spin()
        self.assertTrue(self.win.banner.get_reveal_child())
        self.assertIn("Full Control", self.win.banner_text.get_label())
        self.win.do("dismiss_offer")
        self.spin()
        self.assertFalse(self.win.banner.get_reveal_child())

    def test_showing_the_report_rate_saves_nothing(self):
        page = self.win.show_page("sensitivity")
        page._restore()
        self.spin()
        self.api._status(rate=500, rates=[500, 1000], host_mode=False)
        self.spin(0.6)
        self.assertEqual((self.profile["tune"], self.profile["rate"]), (False, 1000))
        self.api._status(rate=1000, rates=[125, 250, 500, 1000])

    def test_profiles(self):
        self.win.show_page("profiles")
        self.assertTrue(self.win.do("add_profile", name="Game"))
        self.assertFalse(self.win.do("add_profile", name="Game"))
        self.assertIn("already exists", self.toast())
        self.win.do("set_apps", profile="Game", apps=["Firefox"])
        self.win._fill_profiles()
        document = self.win.do("export_profile", name="Game")
        self.win.pages["profiles"].load(document)
        self.assertIn("Game (2)", self.api.state()["profiles"])
        for title in ("Game (2)", "Game"):
            self.win.do("delete_profile", name=title)
        self.assertEqual(self.profile, self.api.state()["profiles"]["Default"])

    def test_full_control_trial_banner(self):
        page = self.win.show_page("settings")
        page.full.set_active(True)
        self.spin()
        self.assertTrue(self.win.banner.get_reveal_child())
        self.assertIn("Turning off in", self.win.banner_text.get_label())
        self.win.do("keep_full_control")
        self.spin()
        self.assertFalse(self.win.banner.get_reveal_child())
        self.assertTrue(self.api.state()["settings"]["full_control"])
        page.full.set_active(False)
        self.assertFalse(self.api.state()["settings"]["full_control"])

    def test_every_model_draws(self):
        from lgtech import models
        from lgtech.runtime import describe
        from lgtech.ui.stage import ART, ASSETS
        page = self.win.show_page("assignments")
        for model in models.MODELS:
            self.assertEqual(set(ART[model.art]) - {c.id for c in model.controls}, set(), model.name)
            unseen = {c.id for c in model.controls} - set(ART[model.art])
            self.assertLessEqual(unseen, {"dpi_cycle"} if model.art == "gpro-wireless" else set(), model.name)
            self.assertTrue((ASSETS / f"{model.art}.svg").is_file(), model.name)
            self.api._status(device=model.name, art=model.art, controls=describe(model.controls), status=model.status)
            self.win._sync()
            self.assertEqual(len(page.stage.callouts), len(model.controls), model.name)
        self.spin()
        self.api._status(connected=False, controls=[], problem="LGTECH needs permission.")
        self.spin(0.2)
        self.assertEqual(self.win.banner_text.get_label(), "LGTECH needs permission.")
        self.api.runtime.start()
        self.api._status(problem="")
        self.win._sync()


@unittest.skipUnless(DISPLAY and os.environ.get("XDG_RUNTIME_DIR"), "needs a display")
class OfflineTest(unittest.TestCase):
    def test_offline_then_service_appears(self):
        import tempfile
        from lgtech import ipc
        from lgtech.controller import Controller
        from lgtech.ui.app import Window
        with tempfile.TemporaryDirectory() as directory:
            client = ipc.Client(directory + "/s")
            win = Window(None, client, False)
            WindowTest.spin(0.2)
            self.assertEqual(win.root.get_visible_child_name(), "offline")
            controller = Controller(demo=True, directory=directory)
            controller.start()
            server = ipc.Server(controller, directory + "/s")
            WindowTest.spin(0.4)
            self.assertEqual(win.root.get_visible_child_name(), "main")
            win._closing()
            server.close()
            controller.close()

    def test_start_at_login_and_first_launch(self):
        """With a stand-in for systemctl: on from the first launch, and the switch really switches."""
        import tempfile
        from types import SimpleNamespace
        from lgtech import ipc
        from lgtech.controller import Controller
        from lgtech.ui import app, settings
        calls, enabled = [], [False]

        def systemctl(*args):
            calls.append(args)
            if args[0] in ("enable", "disable"):
                enabled[0] = args[0] == "enable"
            return SimpleNamespace(returncode=0 if args[0] != "is-enabled" or enabled[0] else 1)

        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, XDG_CONFIG_HOME=directory), \
                mock.patch.object(app, "systemctl", systemctl), mock.patch.object(settings, "systemctl", systemctl):
            os.environ.pop("LGTECH_DEV", None)
            win = app.Window(None, ipc.Client(directory + "/s"), False)
            WindowTest.spin(0.2)
            self.assertEqual(calls, [("enable", "--now", "lgtech")])
            controller = Controller(demo=True, directory=directory)
            controller.start()
            server = ipc.Server(controller, directory + "/s")
            WindowTest.spin(0.5)
            switch = win.show_page("settings").login
            self.assertTrue(switch.get_sensitive() and switch.get_active())
            switch.set_active(False)
            self.assertFalse(enabled[0])
            switch.set_active(True)
            self.assertTrue(enabled[0])
            win._closing()
            calls.clear()
            again = app.Window(None, ipc.Client(directory + "/other"), False)      # turned off stays off
            WindowTest.spin(0.2)
            self.assertEqual(calls, [])
            again._closing()
            server.close()
            controller.close()


if __name__ == "__main__":
    unittest.main()
