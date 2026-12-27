#!/usr/bin/env bash
# Install, update or remove LGTECH.
#
#   ./install.sh                 install or update for this computer (asks for sudo)
#   ./install.sh --uninstall     remove it; your settings are kept
#   ./install.sh --stage DIR     copy files under DIR with prefix /usr (for packagers)
set -euo pipefail
cd -- "$(dirname -- "$(readlink -f -- "$0")")"

ID=io.github.fiddywahkan.lgtech
PYTHON=/usr/bin/python3
say() { printf '%s\n' "$*"; }
die() { printf 'install.sh: %s\n' "$*" >&2; exit 1; }

# copy ROOT PREFIX UDEV_DIR
copy() {
    local root=$1 prefix=$2 udev=$3 lib="$1$2/share/lgtech" bin="$2/bin/lgtech" file
    rm -rf -- "$lib/lgtech"
    find lgtech -type f ! -name '*.pyc' -print0 | while IFS= read -r -d '' file; do
        install -Dm644 -- "$file" "$lib/$file"
    done
    install -d -- "$root$prefix/bin"
    printf '%s\n' '#!/bin/sh' \
        "exec $PYTHON -I -c 'import sys; sys.path.insert(0, \"$prefix/share/lgtech\"); from lgtech.cli import main; sys.exit(main())' \"\$@\"" \
        > "$root$bin"
    chmod 755 "$root$bin"
    install -d -- "$root$prefix/lib/systemd/user" "$root$prefix/share/applications"
    sed "s|@BIN@|$bin|" data/lgtech.service.in > "$root$prefix/lib/systemd/user/lgtech.service"
    sed "s|@BIN@|$bin|" data/$ID.desktop.in > "$root$prefix/share/applications/$ID.desktop"
    chmod 644 "$root$prefix/lib/systemd/user/lgtech.service" "$root$prefix/share/applications/$ID.desktop"
    install -Dm644 data/$ID.metainfo.xml "$root$prefix/share/metainfo/$ID.metainfo.xml"
    install -Dm644 lgtech/assets/icons/hicolor/scalable/apps/$ID.svg "$root$prefix/share/icons/hicolor/scalable/apps/$ID.svg"
    install -Dm644 data/70-lgtech.rules "$root$udev/70-lgtech.rules"
    install -Dm644 LICENSE "$root$prefix/share/licenses/lgtech/LICENSE"
}

reload_udev() {
    # Not fatal: containers and image builds have no running udev.
    if ! { udevadm control --reload &&
        udevadm trigger --subsystem-match=hidraw --subsystem-match=input --subsystem-match=misc --action=change; } 2>/dev/null; then
        say "Could not reload udev. Restart the computer before using LGTECH."
    fi
}

dependencies() {
    if $PYTHON -c 'import sys, gi, evdev, cairo
assert sys.version_info >= (3, 10)
gi.require_version("Gtk", "4.0"); gi.require_version("GdkPixbuf", "2.0"); gi.require_foreign("cairo")
from gi.repository import Gtk, GdkPixbuf
assert (Gtk.get_major_version(), Gtk.get_minor_version()) >= (4, 12)
assert any("svg" in f.get_name() for f in GdkPixbuf.Pixbuf.get_formats())' 2>/dev/null; then return; fi
    local command
    if command -v dnf >/dev/null; then command="sudo dnf install python3-gobject python3-cairo python3-evdev gtk4 librsvg2"
    elif command -v apt-get >/dev/null; then command="sudo apt-get install python3-gi python3-gi-cairo python3-evdev gir1.2-gtk-4.0 librsvg2-common"
    elif command -v pacman >/dev/null; then command="sudo pacman -S --needed python-gobject python-cairo python-evdev gtk4 librsvg"
    elif command -v zypper >/dev/null; then command="sudo zypper install python3-gobject python3-gobject-cairo python3-evdev typelib-1_0-Gtk-4_0 gdk-pixbuf-loader-rsvg"
    else die "Install Python 3.10+, PyGObject, pycairo, python-evdev, GTK 4.12+ and librsvg, then run this again."; fi
    say "LGTECH needs a few packages:" "    $command"
    read -rp "Install them now? [Y/n] " answer
    [[ ${answer:-y} == [Yy]* ]] || die "Cancelled."
    $command
}

case "${1:-}" in
--stage)
    [[ -n "${2:-}" ]] || die "--stage needs a directory"
    copy "$(realpath -m -- "$2")" /usr /usr/lib/udev/rules.d
    ;;
--root-install)     # internal: the part that runs under sudo
    copy "" /usr/local /etc/udev/rules.d
    reload_udev
    gtk-update-icon-cache -qtf /usr/local/share/icons/hicolor 2>/dev/null || true
    ;;
--root-uninstall)
    rm -rf /usr/local/share/lgtech /usr/local/share/licenses/lgtech
    rm -f /usr/local/bin/lgtech /usr/local/lib/systemd/user/lgtech.service /etc/udev/rules.d/70-lgtech.rules \
        /usr/local/share/applications/$ID.desktop /usr/local/share/metainfo/$ID.metainfo.xml \
        /usr/local/share/icons/hicolor/scalable/apps/$ID.svg
    reload_udev
    ;;
--uninstall)
    [[ $EUID -ne 0 ]] || die "Run this as your normal user; it asks for sudo itself."
    systemctl --user disable --now lgtech.service 2>/dev/null || true
    sudo ./install.sh --root-uninstall
    systemctl --user daemon-reload
    say "LGTECH was removed. Your settings are still in ${XDG_CONFIG_HOME:-$HOME/.config}/lgtech."
    ;;
"")
    [[ $EUID -ne 0 ]] || die "Run this as your normal user; it asks for sudo itself."
    dependencies
    sudo ./install.sh --root-install
    systemctl --user daemon-reload
    systemctl --user enable lgtech.service
    systemctl --user restart lgtech.service
    say "" "LGTECH is installed. Open it from your application menu, or run: lgtech" ""
    sleep 2
    lgtech doctor || true
    ;;
*)
    die "Unknown option: $1"
    ;;
esac
