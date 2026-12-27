"""Reports the active window, so profiles can follow applications.

KDE Plasma, Hyprland, Sway and X11 desktops work out of the box. GNOME on
Wayland does not let applications see the active window; there the "Focused
Window D-Bus" shell extension is used if it is installed.
"""
import contextlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time

from gi.repository import Gio, GLib

from . import APP_ID

_KWIN = """
function report(w) {
    if (w) callDBus("%s", "/focus", "io.github.fiddywahkan.lgtech.Focus", "Focused",
                    String(w.resourceClass || ""), String(w.desktopFileName || ""), String(w.pid || 0));
}
(workspace.windowActivated || workspace.clientActivated).connect(report);
report(workspace.activeWindow || workspace.activeClient);
"""
_XML = """<node><interface name="io.github.fiddywahkan.lgtech.Focus"><method name="Focused">
<arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/>
</method></interface></node>"""
_GNOME = ("org.gnome.Shell", "/org/gnome/shell/extensions/FocusedWindow", "org.gnome.shell.extensions.FocusedWindow")


def process_name(pid):
    try:
        return Path(f"/proc/{int(pid)}/comm").read_text().strip()
    except (OSError, ValueError):
        return ""


def session_env():
    """The desktop may export DISPLAY and friends only after this service has started."""
    found = dict(os.environ)
    with contextlib.suppress(OSError, subprocess.TimeoutExpired):
        text = subprocess.run(["systemctl", "--user", "show-environment"], capture_output=True, text=True,
                              timeout=3, check=False).stdout
        for name in ("DISPLAY", "XAUTHORITY", "XDG_SESSION_TYPE"):
            if match := re.search(rf"^{name}=([\w./:@+-]+)$", text, re.M):
                found[name] = match[1]
    return found


class Watcher:
    """Needs a running GLib main loop. Calls back with (class, desktop file, process)."""

    def __init__(self, focused, backend):
        self._focused, self._backend = focused, backend
        self._stop = threading.Event()
        self._child = None
        self._script = None
        try:
            self._bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        except GLib.Error:
            self._bus = None
        if self._bus:
            # Watching the name also covers a compositor restart.
            Gio.bus_watch_name_on_connection(self._bus, "org.kde.KWin", Gio.BusNameWatcherFlags.NONE,
                                             lambda *_: self._kwin(), None)
        threading.Thread(target=self._poll, name="lgtech-focus", daemon=True).start()

    def _report(self, *names):
        # Our own window must not pull the user off the profile being edited.
        if APP_ID not in (n.lower() for n in names):
            self._focused(names)

    def close(self):
        self._stop.set()
        if self._child:
            self._child.terminate()
        if self._script and self._bus:
            with contextlib.suppress(GLib.Error):
                self._kwin_call("/Scripting", "org.kde.kwin.Scripting", "unloadScript", GLib.Variant("(s)", ("lgtech",)))

    # -- KDE Plasma
    def _kwin_call(self, path, interface, method, args=None):
        return self._bus.call_sync("org.kde.KWin", path, interface, method, args, None, 0, 3000, None)

    def _kwin(self):
        try:
            if self._script is None:
                node = Gio.DBusNodeInfo.new_for_xml(_XML)
                self._bus.register_object("/focus", node.interfaces[0], self._on_kwin, None, None)
            scripting = "org.kde.kwin.Scripting"
            self._kwin_call("/Scripting", scripting, "unloadScript", GLib.Variant("(s)", ("lgtech",)))
            with tempfile.NamedTemporaryFile("w", suffix=".js", dir=os.environ.get("XDG_RUNTIME_DIR")) as file:
                file.write(_KWIN % self._bus.get_unique_name())
                file.flush()
                self._script = self._kwin_call("/Scripting", scripting, "loadScript",
                                               GLib.Variant("(ss)", (file.name, "lgtech"))).unpack()[0]
                for path in (f"/Scripting/Script{self._script}", f"/{self._script}"):     # Plasma 6, Plasma 5
                    with contextlib.suppress(GLib.Error):
                        self._kwin_call(path, "org.kde.kwin.Script", "run")
                        self._backend("KDE Plasma")
                        break
        except GLib.Error as exc:
            print(f"lgtech: window tracking is unavailable: {exc.message}", flush=True)

    def _on_kwin(self, _bus, _sender, _path, _interface, _method, params, invocation):
        window_class, desktop, pid = params.unpack()
        invocation.return_value(None)
        self._report(window_class, desktop, process_name(pid))

    # -- everything else runs in one thread and retries
    def _poll(self):
        runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or "/nonexistent")
        while not self._stop.is_set():
            try:
                if self._script is not None:
                    return
                newest = lambda pattern: max(runtime.glob(pattern), key=lambda p: p.stat().st_mtime, default=None)
                if path := newest("hypr/*/.socket2.sock"):
                    self._hyprland(path)
                elif (path := newest("sway-ipc.*.sock")) and shutil.which("swaymsg"):
                    self._sway(path)
                elif self._gnome():
                    pass
                elif shutil.which("xprop") and (env := session_env()).get("XDG_SESSION_TYPE") == "x11":
                    self._x11(env)
            except (OSError, ValueError, GLib.Error):
                pass
            self._stop.wait(5)

    def _hyprland(self, path):
        with socket.socket(socket.AF_UNIX) as sock:
            sock.connect(str(path))
            self._backend("Hyprland")
            for line in sock.makefile("r", errors="replace"):
                if line.startswith("activewindow>>"):
                    self._report(line[14:].split(",")[0])

    def _lines(self, *command, env=None):
        self._child = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                       errors="replace", env=env and os.environ | env)
        try:
            yield from self._child.stdout
        finally:
            self._child.terminate()
            self._child.wait()

    def _sway(self, path):
        self._backend("Sway")
        for line in self._lines("swaymsg", "-t", "subscribe", "-m", '["window"]', env={"SWAYSOCK": str(path)}):
            event = json.loads(line)
            if event.get("change") == "focus":
                node = event["container"]
                self._report(node.get("app_id") or (node.get("window_properties") or {}).get("class") or "",
                             process_name(node.get("pid")))

    def _x11(self, env):
        self._backend("X11")
        for line in self._lines("xprop", "-root", "-spy", "_NET_ACTIVE_WINDOW", env=env):
            window = re.search(r"0x[0-9a-f]+", line)
            if window and int(window[0], 16):
                info = subprocess.run(["xprop", "-id", window[0], "WM_CLASS", "_NET_WM_PID"], capture_output=True,
                                      text=True, errors="replace", timeout=3, env=env).stdout
                names = re.findall(r'"([^"]*)"', info)
                pid = re.search(r"_NET_WM_PID.*= (\d+)", info)
                self._report(*reversed(names), process_name(pid[1]) if pid else "")

    def _gnome(self):
        if self._bus is None:
            return False
        last = None
        while not self._stop.is_set():
            try:
                reply = self._bus.call_sync(*_GNOME, "Get", None, None, Gio.DBusCallFlags.NO_AUTO_START, 1000, None)
                window = json.loads(reply.unpack()[0])
            except (GLib.Error, ValueError):
                return last is not None
            if last is None:
                self._backend("GNOME")
            names = (window.get("wm_class") or "", process_name(window.get("pid")))
            if names != last:
                last = names
                self._report(*names)
            time.sleep(0.7)
        return True
