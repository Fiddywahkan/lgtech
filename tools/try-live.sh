#!/usr/bin/env bash
# Run this checkout on your real mouse without installing it.
# An installed LGTECH service is paused meanwhile, and started again afterwards.
set -euo pipefail
cd -- "$(dirname -- "$(readlink -f -- "$0")")/.."
export LGTECH_DEV=1 PYTHONDONTWRITEBYTECODE=1
restore=0 daemon=''
finish() {
    trap - EXIT INT TERM HUP
    if [[ -n $daemon ]]; then kill "$daemon" 2>/dev/null || true; wait "$daemon" 2>/dev/null || true; fi
    /usr/bin/python3 -m lgtech recover || true
    if (( restore )); then systemctl --user start lgtech; fi
}
trap finish EXIT
trap 'exit 130' INT TERM HUP
if systemctl --user is-active --quiet lgtech; then restore=1; systemctl --user stop lgtech; fi
/usr/bin/python3 -m lgtech daemon & daemon=$!
sleep 1
/usr/bin/python3 -m lgtech
