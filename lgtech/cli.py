"""Command line entry point."""
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

from . import __version__, discovery


def _running(*command):
    try:
        return subprocess.run(command, capture_output=True, check=False).returncode == 0
    except OSError:
        return False


def doctor():
    """Explain, in order, what is missing. Opens no devices."""
    ok = True

    def line(good, text, fix=""):
        nonlocal ok
        ok &= good
        print(("[ ok ] " if good else "[fail] ") + text + ("" if good or not fix else f"\n       {fix}"))

    mice = discovery.discover()
    line(bool(mice), f"Mouse: {', '.join(m.name for m in mice)}" if mice else "No Logitech gaming mouse found",
         "Plug it in, or check that its receiver is connected and the mouse is switched on.")
    line(Path("/dev/uinput").exists(), "Virtual input is available", "Run: sudo modprobe uinput")
    for mouse in mice[:1]:
        for what, good in discovery.access(mouse).items():
            line(good, f"Permission: {what}", "Install the udev rules, then unplug and replug the mouse.")
    from .ipc import Client, ServiceUnavailable
    try:
        device = Client().sync()["state"]["device"]
        line(True, "Background service is running")
        line(device["connected"], f"Service is using {device['device']}" if device["connected"]
             else f"Service has no mouse. {device.get('problem', '')}")
    except (ServiceUnavailable, ValueError):
        line(False, "Background service is not running", "Run: systemctl --user enable --now lgtech")
    if _running("systemctl", "is-active", "--quiet", "ratbagd"):
        line(False, "ratbagd (Piper) is running and will fight over the mouse", "Run: sudo systemctl stop ratbagd")
    if shutil.which("solaar") and _running("pgrep", "-u", str(os.getuid()), "-f", "solaar"):
        print("[note] Solaar is running. Turn off its settings for this mouse.")
    return 0 if ok else 1


def report():
    """Compatibility report for GitHub issues. Read-only, and holds no serial numbers."""
    from .hidpp import SPY, HidppError, Mouse
    mice = discovery.discover()
    if not mice:
        print("No Logitech gaming mouse found.", file=sys.stderr)
        return 1
    release = {}
    if os.path.exists("/etc/os-release"):
        release = dict(row.rstrip().split("=", 1) for row in open("/etc/os-release", encoding="utf-8") if "=" in row)
    print("```")
    print(f"LGTECH {__version__} · {release.get('PRETTY_NAME', 'Linux').strip(chr(34))} · kernel {platform.release()}"
          f" · {os.environ.get('XDG_CURRENT_DESKTOP', '?')} {os.environ.get('XDG_SESSION_TYPE', '?')}")
    for found in mice:
        print(f"\n{found.name} · 046d:{found.product} · {'receiver' if found.wireless else 'wired'}")
        try:
            mouse = Mouse(found.hidraw, wireless=found.wireless)
        except OSError as exc:
            print(f"cannot open: {exc.strerror}")
            continue
        steps = [("features", lambda: " ".join(f"{f:04X}v{v}" for f, v in mouse.feature_table())),
                 ("mode", mouse.mode), ("dpi", lambda: f"{mouse.dpi()} of {mouse.dpi_range()}"),
                 ("rates", mouse.rates), ("light zones", mouse.zone_count)]
        if mouse.has(SPY):
            steps += [("buttons", mouse.button_count), ("mapping", mouse.mapping)]
        for title, step in steps:
            try:
                print(f"{title}: {step()}")
            except HidppError as exc:
                print(f"{title}: {exc}")
        mouse.close()
    print("```")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="lgtech", description="Buttons, macros, DPI and lighting for Logitech G mice.")
    parser.add_argument("--version", action="version", version=f"LGTECH {__version__}")
    parser.add_argument("--demo", action="store_true", help="open the window with a simulated mouse")
    commands = parser.add_subparsers(dest="command", metavar="command")
    commands.add_parser("daemon", help="run the background service (normally started by systemd)")
    commands.add_parser("doctor", help="check that everything is set up")
    commands.add_parser("report", help="print a compatibility report for a GitHub issue")
    commands.add_parser("status", help="print the current state as JSON")
    commands.add_parser("recover", help="put a mouse left in full control back to normal")
    choose = commands.add_parser("profile", help="list profiles, or switch to one")
    choose.add_argument("name", nargs="?")
    args = parser.parse_args(argv)
    if os.geteuid() == 0:
        print("Run LGTECH as your normal user, not as root.", file=sys.stderr)
        return 2
    if args.command == "doctor":
        return doctor()
    if args.command == "report":
        return report()
    if args.command == "recover":
        from .ipc import Client, ServiceUnavailable
        from .runtime import recover
        try:
            Client().sync()
        except ServiceUnavailable:
            recover()
            return 0
        print("The LGTECH service is using the mouse. Stop it first: systemctl --user stop lgtech", file=sys.stderr)
        return 1
    if args.command in ("status", "profile"):
        from .ipc import Client
        try:
            state = Client().sync()["state"]
            if args.command == "status":
                print(json.dumps(state, indent=2))
            elif args.name is None:
                print("\n".join(("* " if n == state["active"] else "  ") + n for n in state["profiles"]))
            else:
                Client().select_profile(name=args.name)
        except (ConnectionError, ValueError) as exc:
            print(exc, file=sys.stderr)
            return 1
        return 0
    try:
        if args.command == "daemon":
            from .daemon import run
            return run()
        from .ui.app import run
        return run(demo=args.demo)
    except (ImportError, ValueError) as exc:
        print(f"LGTECH is missing a dependency: {exc}\nSee the install section of the README.", file=sys.stderr)
        return 2
