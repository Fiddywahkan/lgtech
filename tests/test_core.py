import copy
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from lgtech import actions, discovery, hidpp, ipc, models, profiles
from lgtech.controller import Controller
from lgtech.engine import Keys, Macros, expand
from lgtech.relay import BLOCKABLE, Filter
from evdev import ecodes as e

from .fake import FakeMouse


def tap(key, hold=10, delay=0):
    return {"action": "tap", "key": key, "hold_ms": hold, "delay_ms": delay}


class Player:
    def __init__(self):
        self.log, self.now, self.ran = [], 0.0, []
        self.keys = Keys(lambda k, d: self.log.append((round(self.now, 3), ("+" if d else "-") + k[4:])))
        self.macros = Macros(self.keys, self.ran.append)

    def run(self, seconds):
        end = self.now + seconds
        while self.now < end:
            self.now += 0.001
            self.macros.tick(self.now)

    def names(self):
        return "".join(n for _, n in self.log)


class EngineTest(unittest.TestCase):
    def macro(self, **values):
        return profiles.clean_macro({"steps": [tap("KEY_A")], **values})

    def test_timing(self):
        p = Player()
        p.macros.press("x", self.macro(steps=[tap("KEY_A", 20, 30), tap("KEY_B", 10)]), 0)
        p.run(0.2)
        self.assertEqual([n for _, n in p.log], ["+A", "-A", "+B", "-B"])
        for (got, _), want in zip(p.log, (0, 0.02, 0.05, 0.06)):
            self.assertAlmostEqual(got, want, delta=0.002)

    def test_standard_delay_replaces_every_gap(self):
        self.assertEqual(expand([tap("KEY_A", 5, 99), {"action": "delay", "ms": 400}], 50),
                         [("down", "KEY_A"), ("wait", 50), ("up", "KEY_A"), ("wait", 50), ("wait", 50)])

    def test_repeat_modes(self):
        p = Player()
        p.macros.press("x", self.macro(repeat="times", times=3), 0)
        p.run(1)
        self.assertEqual(p.names(), "+A-A" * 3)
        self.assertFalse(p.macros.runs)
        p.log.clear()
        p.macros.press("x", self.macro(repeat="toggle"), p.now)
        p.macros.release("x", p.now)
        p.run(0.3)
        self.assertGreater(len(p.log), 4)
        p.macros.press("x", self.macro(repeat="toggle"), p.now)
        size = len(p.log)
        p.run(0.3)
        self.assertLessEqual(len(p.log), size + 1)
        self.assertFalse(p.keys.owners)

    def test_stop_mid_hold_releases(self):
        p = Player()
        p.macros.press("x", self.macro(repeat="while_held", steps=[{"action": "down", "key": "KEY_A"},
                                                                   {"action": "delay", "ms": 500}]), 0)
        p.run(0.1)
        p.macros.release("x", p.now)
        self.assertEqual(p.names(), "+A-A")

    def test_unreleased_down_never_leaks(self):
        p = Player()
        p.macros.press("x", self.macro(steps=[{"action": "down", "key": "KEY_LEFTCTRL"}]), 0)
        p.run(0.05)
        self.assertEqual(p.names(), "+LEFTCTRL-LEFTCTRL")

    def test_sequence(self):
        p = Player()
        spec = self.macro(repeat="sequence", steps=[tap("KEY_1")], hold_steps=[tap("KEY_2")],
                          release_steps=[tap("KEY_3")], repeat_delay_ms=20)
        p.macros.press("x", spec, 0)
        p.run(0.2)
        p.macros.release("x", p.now)
        p.run(0.2)
        self.assertRegex(p.names(), r"^\+1-1(\+2-2){3,}(\+2-2)?\+3-3$")
        self.assertFalse(p.macros.runs)

    def test_two_macros_share_a_modifier(self):
        p = Player()
        hold = lambda ms: self.macro(steps=[tap("KEY_LEFTCTRL", ms)])
        p.macros.press("x", hold(50), 0)
        p.macros.press("y", hold(100), 0)
        p.run(0.2)
        self.assertEqual([n for _, n in p.log], ["+LEFTCTRL", "-LEFTCTRL"])
        self.assertAlmostEqual(p.log[1][0], 0.1, delta=0.003)

    def test_endless_zero_delay_macro_yields(self):
        p = Player()
        p.macros.press("x", self.macro(repeat="toggle", repeat_delay_ms=0,
                                       steps=[{"action": "down", "key": "KEY_A"}, {"action": "up", "key": "KEY_A"}]), 0)
        self.assertLess(len(p.log), 600)

    def test_text(self):
        ops = [o for o in expand([{"action": "text", "text": "aB!", "delay_ms": 0}]) if o[0] != "wait"]
        self.assertEqual("".join(("+" if k == "down" else "-") + v[4:] for k, v in ops),
                         "+A-A+LEFTSHIFT+B-B-LEFTSHIFT+LEFTSHIFT+1-1-LEFTSHIFT")
        for char in map(chr, range(32, 127)):
            actions.key_code(actions.typed(char)[0])


class ProfileTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)

    def app(self):
        return Controller(demo=True, directory=self.dir)

    def test_every_catalog_entry_is_valid(self):
        for rows in actions.catalog().values():
            for _, title, binding in rows:
                self.assertTrue(title and actions.label(binding))
                self.assertEqual(actions.check(binding), binding)

    def test_bad_bindings(self):
        for bad in ("", "KEY_NOPE", "@Missing", "KEY_A+", "KEY_A+DPI_UP", "BTN_TOUCH", None, 5,
                    "KEY_A+KEY_B+KEY_C+KEY_D+KEY_E+KEY_F"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                actions.check(bad, {})

    def test_primary_click_cannot_be_lost(self):
        app = self.app()
        with self.assertRaises(ValueError):
            app.bind("Default", "left", "KEY_A")
        app.bind("Default", "right", "BTN_LEFT")
        app.bind("Default", "left", "BTN_RIGHT")
        with self.assertRaises(ValueError):
            app.bind("Default", "right", None)
        self.assertEqual(app.state()["profiles"]["Default"]["bindings"], {"left": "BTN_RIGHT", "right": "BTN_LEFT"})

    def test_failed_save_rolls_back(self):
        app = self.app()
        with mock.patch.object(profiles, "write_json", side_effect=OSError(28, "No space left")):
            with self.assertRaises(OSError):
                app.bind("Default", "back", "KEY_A")
        self.assertEqual(app.state()["profiles"]["Default"]["bindings"], {})

    def test_round_trip_and_mode(self):
        app = self.app()
        app.save_macro("M", {"steps": [tap("KEY_A")]})
        app.bind("Default", "back", "@M")
        app.set_apps("Default", ["Firefox"])
        self.assertEqual(self.app().state()["profiles"], app.state()["profiles"])
        self.assertEqual(stat.S_IMODE((self.dir / "settings.json").stat().st_mode), 0o600)

    def test_broken_file_is_kept(self):
        texts = ("{", "[]", '{"schema": 99}', '{"schema":2,"profiles":{},"macros":{},"active":"x"}', "[" * 5000)
        for n, text in enumerate(texts, 1):
            (self.dir / "settings.json").write_text(text)
            app = self.app()
            self.assertIn("Default", app.state()["profiles"])
            kept = "settings.broken.json" if n == 1 else f"settings.broken-{n}.json"     # never overwritten
            self.assertEqual((self.dir / kept).read_text(), text)

    def test_macro_rename_and_delete_follow_bindings(self):
        app = self.app()
        app.save_macro("A", {"steps": [tap("KEY_A")]})
        app.bind("Default", "back", "@A")
        app.bind("Default", "back", "@A", shift=True)
        app.save_macro("B", {"steps": [tap("KEY_B")]}, old_name="A")
        profile = app.state()["profiles"]["Default"]
        self.assertEqual((profile["bindings"], profile["shift_bindings"]), ({"back": "@B"},) * 2)
        app.delete_macro("B")
        self.assertEqual(app.state()["profiles"]["Default"]["bindings"], {})

    def test_import_asks_before_accepting_programs(self):
        app = self.app()
        app.save_macro("M", {"steps": [{"action": "launch", "command": "touch /tmp/x"}]})
        app.bind("Default", "back", "@M")
        doc = app.export_profile("Default")
        doc["macros"]["M"]["steps"][0]["command"] = "evil"
        before = app.state()
        self.assertEqual(app.import_profile(copy.deepcopy(doc)), {"commands": ["evil"]})
        self.assertEqual(app.state()["macros"], before["macros"])
        self.assertEqual(app.import_profile(doc, allow_commands=True), {"name": "Default (2)"})
        self.assertEqual(app.state()["profiles"]["Default (2)"]["bindings"], {"back": "@M (2)"})
        self.assertEqual(app.state()["macros"]["M"], before["macros"]["M"])
        for bad in ({}, [], {"format": "lgtech-profile", "version": 2, "name": "x", "profile": {"bindings": {"back": "@no"}}}):
            with self.assertRaises(ValueError):
                app.import_profile(bad)

    def test_profiles_follow_applications(self):
        app = self.app()
        app.add_profile("Game")
        app.set_apps("Game", ["Steam_App_1"])
        app.select_profile("Default")
        app.focused(["steam_app_1", ""])
        self.assertEqual(app.state()["active"], "Game")
        app.focused(["konsole"])
        self.assertEqual(app.state()["active"], "Default")
        app.set_auto_switch(False)
        app.focused(["steam_app_1"])
        self.assertEqual(app.state()["active"], "Default")
        app.set_auto_switch(True)
        self.assertEqual(app.state()["active"], "Game")
        app.delete_profile("Game")
        self.assertEqual(app.state()["active"], "Default")
        with self.assertRaises(ValueError):
            app.delete_profile("Default")

    def test_dpi_snaps_to_hardware_steps(self):
        app = self.app()
        app.set_sensitivity("Default", 1010, [390, 1010, 99999], 1, 1000)
        profile = app.state()["profiles"]["Default"]
        self.assertEqual((profile["dpi"], profile["stages"], profile["shift_dpi"]), (1000, [400, 1000, 25600], 100))


class HidppTest(unittest.TestCase):
    def test_dpi_lists(self):
        words = lambda *v: b"".join(x.to_bytes(2, "big") for x in v)
        self.assertEqual(hidpp.parse_dpi_list(words(100, 0xE032, 25600, 0)), (100, 25600, 50))
        self.assertEqual(hidpp.parse_dpi_list(words(400, 800, 1600, 0)), (400, 1600, 400))
        self.assertEqual(hidpp.parse_dpi_list(words(100, 0xE001, 200, 0xE005, 32000, 0)), (100, 32000, 1))

    def test_foreign_traffic_is_ignored(self):
        fake = FakeMouse()
        mouse = fake.open()
        self.addCleanup(mouse.close)
        mouse.start_spy()
        fake.device.send(bytes((1, 0, 4, 0, 0, 0, 0, 0)))                                  # keyboard report
        fake.device.send(bytes((0x11, 0xFF, 5, 0x21)).ljust(20, b"\x07"))                  # another program's reply
        fake.press("back")
        self.assertEqual(mouse.dpi(), 1200)
        self.assertEqual(mouse.masks(), [8])                                               # event seen mid-request
        mouse.set_dpi(800, wait=False)
        self.assertEqual(mouse.dpi(), 800)

    def test_receiver_index(self):
        fake = FakeMouse()
        send = fake.device.send
        fake.device = mock.Mock(wraps=fake.device, send=lambda d: send(bytes((d[0], 3)) + d[2:]))
        mouse = fake.open(wireless=True)
        self.addCleanup(mouse.close)
        self.assertEqual(mouse.dpi(), 1200)

    def test_errors_are_reported(self):
        mouse = FakeMouse().open()
        self.addCleanup(mouse.close)
        with self.assertRaisesRegex(hidpp.DeviceError, "invalid argument"):
            mouse.set_rate(500)                 # onboard mode refuses this
        with self.assertRaises(hidpp.Unsupported):
            mouse.call(0x1234, 0)


class RelayFilterTest(unittest.TestCase):
    def test_only_blocked_events_are_dropped(self):
        f = Filter()
        f.block({"right", "tilt_left"})
        self.assertFalse(f.passes(e.EV_KEY, e.BTN_RIGHT, 1))
        self.assertFalse(f.passes(e.EV_KEY, e.BTN_RIGHT, 0))
        self.assertTrue(f.passes(e.EV_KEY, e.BTN_LEFT, 1))
        self.assertTrue(f.passes(e.EV_KEY, e.BTN_LEFT, 0))
        self.assertTrue(f.passes(e.EV_REL, e.REL_X, -3))
        self.assertTrue(f.passes(e.EV_REL, e.REL_WHEEL_HI_RES, 120))
        self.assertFalse(f.passes(e.EV_REL, e.REL_HWHEEL, -1))
        self.assertFalse(f.passes(e.EV_REL, e.REL_HWHEEL_HI_RES, -120))
        self.assertTrue(f.passes(e.EV_REL, e.REL_HWHEEL, 1))

    def test_blocking_a_held_button_releases_it_once(self):
        f = Filter()
        f.passes(e.EV_KEY, e.BTN_RIGHT, 1)
        self.assertEqual(f.block({"right"}), {e.BTN_RIGHT})
        self.assertFalse(f.passes(e.EV_KEY, e.BTN_RIGHT, 0))

    def test_all_os_buttons_can_be_blocked(self):
        self.assertEqual(BLOCKABLE, {c.id for m in models.MODELS for c in m.controls if c.visible})


class IpcTest(unittest.TestCase):
    def test_client_server(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "s"
            server = ipc.Server(Controller(demo=True, directory=directory), path)
            client = ipc.Client(path)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            first = client.sync()
            client.bind(profile="Default", control="back", binding="KEY_A")
            self.assertIsNone(client.sync(rev=client.sync()["rev"])["state"])
            self.assertGreater(client.sync()["rev"], first["rev"])
            with self.assertRaisesRegex(ValueError, "Unknown key"):
                client.bind(profile="Default", control="back", binding="KEY_NOPE")
            for method, params in (("close", {}), ("_commit", {"change": 1}), ("bind", {"nope": 1})):
                with self.assertRaises(ValueError):
                    client.call(method, **params)
            with self.assertRaisesRegex(RuntimeError, "already running"):
                ipc.Server(None, path)
            client._stream.write(b"garbage\n")
            client._stream.flush()
            self.assertIn("error", json.loads(client._stream.readline()))
            server.close()
            client.close()
            with self.assertRaises(ipc.ServiceUnavailable):
                client.sync()


class DiscoveryTest(unittest.TestCase):
    """A fake sysfs with a wired mouse, a receiver-paired mouse and a keyboard."""

    def node(self, path, **files):
        path.mkdir(parents=True, exist_ok=True)
        for name, data in files.items():
            target = path / name.replace("__", "/")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data if isinstance(data, bytes) else data.encode())
        return path

    def test_discover(self):
        with tempfile.TemporaryDirectory() as directory:
            sysfs = Path(directory)
            for kind in ("hidraw", "input"):
                (sysfs / "class" / kind).mkdir(parents=True)
            hidpp_descriptor = b"\x06\x00\xff\x85\x11\x75\x08"

            def hid(parent, name, pid, raw=None, descriptor=b"", event=None, rel="1943", key="1f0000 0 0 0 0"):
                node = self.node(parent / name, report_descriptor=descriptor,
                                 uevent=f"HID_ID=0003:0000046D:0000{pid}\nHID_NAME=Logitech Test {pid}\n")
                if raw is not None:
                    self.node(node / f"hidraw/hidraw{raw}")
                    (node / f"hidraw/hidraw{raw}/device").symlink_to(node)
                    (sysfs / f"class/hidraw/hidraw{raw}").symlink_to(node / f"hidraw/hidraw{raw}")
                if event is not None:
                    place = self.node(node / f"input/input{event}", capabilities__rel=rel, capabilities__key=key)
                    self.node(place / f"event{event}")
                    (place / f"event{event}/device").symlink_to(place)
                    (sysfs / f"class/input/event{event}").symlink_to(place / f"event{event}")
                return node

            wired = self.node(sysfs / "devices/usb1/1-1", idVendor="046d", idProduct="c08b")
            hid(wired / "1-1:1.0", "A", "C08B", 0, event=2)
            hid(wired / "1-1:1.1", "B", "C08B", 1, hidpp_descriptor, event=3, rel="0", key="ff")
            dongle = self.node(sysfs / "devices/usb1/1-2", idVendor="046d", idProduct="c539")
            receiver = hid(dongle / "1-2:1.2", "C", "C539", 10, hidpp_descriptor)
            paired = hid(receiver, "D", "407F", 11, hidpp_descriptor, event=12)
            self.node(paired / "power_supply/hidpp_battery_0", capacity="73\n", status="Charging\n")
            keyboard = self.node(sysfs / "devices/usb1/1-3", idVendor="046d", idProduct="c33f")
            hid(keyboard / "1-3:1.1", "E", "C33F", 12, hidpp_descriptor, event=20, rel="0", key="ffff")
            found = discovery.discover(sysfs, "/dev")
            by_product = {f.product: f for f in found}
            self.assertEqual(by_product["c08b"].hidraw, "/dev/hidraw1")
            self.assertEqual(by_product["c08b"].pointer, "/dev/input/event2")
            self.assertFalse(by_product["c08b"].wireless)
            self.assertTrue(by_product["407f"].wireless)
            self.assertEqual(by_product["407f"].pointer, "/dev/input/event12")
            self.assertEqual(discovery.read_battery(by_product["407f"].battery), (73, True))
            self.assertNotIn("c33f", by_product)
            self.assertNotIn("c539", by_product)

    def test_a_game_profile_is_not_the_general_one(self):
        from lgtech.controller import Controller
        controller = Controller(demo=True)
        self.addCleanup(controller.close)
        controller.start()
        controller.add_profile("Game")
        controller.set_apps("Game", ["game"])
        self.assertEqual(controller.state()["fallback"], "Default")
        controller.focused(("game",))
        self.assertEqual(controller.state()["active"], "Game")
        controller.focused(("browser",))
        self.assertEqual(controller.state()["active"], "Default")

    def test_relay_takeover_and_overflow(self):
        from unittest import mock
        from evdev import ecodes as e
        from lgtech.relay import Filter, Relay
        event = lambda kind, code, value=0: mock.Mock(type=kind, code=code, value=value)
        relay = Relay.__new__(Relay)
        relay.filter, relay.active, relay._dropped = Filter(), False, False
        relay._in, relay._out = mock.Mock(), mock.Mock()
        relay._in.active_keys.side_effect = [[], [e.BTN_LEFT]]      # pressed between check and grab
        relay._in.read.return_value = [event(e.EV_KEY, e.BTN_LEFT, 1)]
        self.assertFalse(relay.engage())
        relay._in.ungrab.assert_called_once()
        relay._in.active_keys.side_effect = [[], []]
        self.assertTrue(relay.engage())
        relay._out.write.assert_not_called()
        relay.filter.block({"back"})
        relay.filter.down = {e.BTN_RIGHT}
        relay._in.active_keys.side_effect = None
        relay._in.active_keys.return_value = [e.BTN_LEFT, e.BTN_SIDE]
        relay._in.read.return_value = [event(e.EV_SYN, e.SYN_DROPPED), event(e.EV_KEY, e.BTN_MIDDLE, 1),
                                       event(e.EV_SYN, e.SYN_REPORT)]
        relay.pump()
        self.assertEqual({c.args for c in relay._out.write.call_args_list},
                         {(e.EV_KEY, e.BTN_RIGHT, 0), (e.EV_KEY, e.BTN_LEFT, 1)})
        self.assertEqual(relay.filter.down, {e.BTN_LEFT})

    def test_failed_saves_are_safe(self):
        from unittest import mock
        from lgtech.controller import Controller, DemoRuntime
        controller = Controller(demo=True)
        self.addCleanup(controller.close)
        controller.start()
        full = PermissionError(13, "Permission denied")
        for finish in (lambda: controller.set_full_control(False), controller.keep_full_control):
            controller.set_full_control(True)
            self.assertTrue(controller.state()["device"]["host_mode"])
            with mock.patch.object(controller.store, "save", side_effect=full), self.assertRaises(OSError):
                finish()
            state = controller.state()
            self.assertFalse(state["trial"] or state["settings"]["full_control"] or state["device"]["host_mode"])
        document = controller.export_profile("Default")
        with mock.patch.object(controller.store, "save", side_effect=full), self.assertRaises(PermissionError):
            controller.import_profile(document)

    def test_damaged_files_never_stop_the_service(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "config.json").write_text('{"macros": ["x"], "buttons": [1], "dpi": "fast"}')
            self.assertEqual(list(profiles.Store(root).profiles), ["Default"])
            for text in ("{", "[]", '{"schema": 99}'):
                (root / "settings.json").write_text(text)
                profiles.Store(root)
            kept = sorted(p.read_text() for p in root.glob("*.broken*"))
            self.assertEqual(kept, sorted(("{", "[]", '{"schema": 99}')))

    def test_recover_keeps_its_marker_until_the_mouse_answers(self):
        from unittest import mock
        from lgtech import runtime
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, XDG_RUNTIME_DIR=directory), \
                mock.patch.object(runtime.discovery, "discover", return_value=[mock.Mock(hidraw="x", wireless=True)]), \
                mock.patch.object(runtime, "Mouse") as mouse:
            marker = runtime.host_marker()
            marker.touch()
            mouse.return_value.mode.side_effect = runtime.HidppError("asleep")
            runtime.recover()
            self.assertTrue(marker.exists())
            mouse.return_value.mode.side_effect = None
            mouse.return_value.mode.return_value = runtime.MODE_HOST
            mouse.return_value.set_mode.return_value = runtime.MODE_ONBOARD
            runtime.recover()
            mouse.return_value.set_mode.assert_called_once_with(runtime.MODE_ONBOARD)
            self.assertFalse(marker.exists())

    def test_udev_rules_match_the_model_table(self):
        root = Path(__file__).resolve().parent.parent
        shown = subprocess.run([sys.executable, root / "tools/udev_rules.py"], capture_output=True, text=True, check=True)
        self.assertEqual((root / "data/70-lgtech.rules").read_text(), shown.stdout)

    def test_models(self):
        self.assertEqual(len({i for m in models.MODELS for i in m.ids}), sum(len(m.ids) for m in models.MODELS))
        self.assertEqual([m.name for m in models.MODELS if m.status == "tested"], ["G502 HERO"])
        self.assertEqual([c.bit for c in models.lookup("ffff", "New").fit(8)], [0, 1, 2, 3, 4, 5, 6, 7])
        self.assertEqual(len(models.lookup("c094").fit(5)), 5)


if __name__ == "__main__":
    unittest.main()
