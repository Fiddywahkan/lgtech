"""The background service: keeps assignments working with the window closed."""
import os
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time

from gi.repository import GLib

from . import runtime
from .controller import Controller
from .focus import Watcher
from .ipc import Server


def launch(command):
    """Run a macro's program without a shell, outside this service's lifetime."""
    argv = shlex.split(command)
    if shutil.which("systemd-run"):
        argv = ["systemd-run", "--user", "--collect", "--quiet", "--", *argv]

    def run():
        try:
            subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           start_new_session=True, check=False)
        except OSError as exc:
            print(f"lgtech: could not run {argv[0]!r}: {exc.strerror}", file=sys.stderr, flush=True)
    threading.Thread(target=run, daemon=True).start()


def _systemd(message):
    address = os.environ.get("NOTIFY_SOCKET")
    if address:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.connect("\0" + address[1:] if address[0] == "@" else address)
            sock.send(message.encode())


def run():
    controller = Controller(launch=launch)
    try:
        server = Server(controller)
    except RuntimeError as exc:
        print(f"lgtech: {exc}", file=sys.stderr)
        return 1
    runtime.recover()       # only once we know no other copy is using the mouse
    loop = GLib.MainLoop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        GLib.unix_signal_add(GLib.PRIORITY_HIGH, sig, loop.quit)
    controller.start()
    watcher = Watcher(controller.focused, controller.focus_backend)
    _systemd("READY=1")
    seen = {"seq": 0}

    def tick():
        # If the hardware thread hangs, stop feeding systemd so it restarts us
        # and the kernel hands the real mouse back.
        if time.monotonic() - controller.runtime.beat < 6:
            _systemd("WATCHDOG=1")
        news = controller.sync(controller.rev, seen["seq"])
        for seq, kind, value in news["events"]:
            if kind in ("error", "message"):
                print(f"lgtech: {value}", flush=True)
        seen["seq"] = news["seq"]
        return True
    GLib.timeout_add_seconds(3, tick)
    try:
        loop.run()
    finally:
        watcher.close()
        server.close()
        clean = controller.close()
    return 0 if clean else 1
