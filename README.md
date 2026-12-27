# LGTECH

A G HUB-style app for Logitech gaming mice on Linux. Remap every button, record
macros, set DPI and lighting, and switch profiles per game.

[![Check](https://github.com/Fiddywahkan/lgtech/actions/workflows/check.yml/badge.svg)](https://github.com/Fiddywahkan/lgtech/actions/workflows/check.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

![Assigning actions to a G502 HERO](docs/images/assignments.png)

Linux never sees the DPI, sniper and profile buttons on these mice, because the
mouse handles them internally. Regular remapping tools can't touch them. LGTECH
reads them over HID++, Logitech's own protocol, so they work like any other button.

## Features

- Drag keys, shortcuts, media controls or macros onto any button
- G-Shift: hold one button to give the others a second function
- Macros with recording, repeat, toggle and press/hold/release sequences
- Up to five DPI speeds, plus a sniper speed while you hold a button
- Lighting per zone: fixed, breathing, color cycle or off
- Profiles that follow the active application
- Nothing is written to the mouse's onboard memory
- No account, no telemetry, no network access

| Macros | Lighting |
|---|---|
| ![Macro editor](docs/images/macros.png) | ![Lighting](docs/images/lighting.png) |

## Install

Requires Python 3.10+, GTK 4.12+ and systemd (Fedora 40+, Ubuntu 24.04+, Debian 13+, Arch).

```sh
git clone https://github.com/Fiddywahkan/lgtech.git
cd lgtech
./install.sh
```

The script installs missing packages if you let it, then starts the background
service. Open **LGTECH** from your application menu. To update, `git pull` and
run it again; `./install.sh --uninstall` removes it.

To look around without a mouse: `python3 -m lgtech --demo`.

## Supported mice

| | |
|---|---|
| Tested | G502 HERO |
| Should work | G502 (Proteus Core, Proteus Spectrum, LIGHTSPEED, X, X LIGHTSPEED, X PLUS), G102/G203, G302, G303, G303 Shroud, G304/G305, G402, G403, G603, G604, G703, G705, G900, G903, G Pro, G Pro Wireless, Pro X Superlight, Pro X 2 Superlight, Pro X 2 Superstrike |
| Not supported | G600 and older, MX and office mice |

I only own the G502 HERO. The rest are set up from protocol data published by
other owners, or from the closest sibling. If you have one, a quick
[mouse report](https://github.com/Fiddywahkan/lgtech/issues/new?template=mouse.yml)
helps a lot, even if everything works. Details per model are in
[docs/compatibility.md](docs/compatibility.md).

## Full Control

Out of the box the mouse still reacts to its own DPI and profile buttons, and
LGTECH corrects it right after. You may see the DPI or lighting flicker. Turn on
**Settings → Full Control** and the mouse leaves everything to LGTECH, the way it
does with G HUB. This also unlocks the report rate setting.

If you don't confirm within 15 seconds that the mouse still works, it switches back.

## Troubleshooting

Run `lgtech doctor` first. It checks permissions, the mouse and the service, and
tells you what to fix. More in [docs/troubleshooting.md](docs/troubleshooting.md).

Don't run LGTECH alongside Piper (`ratbagd`) or Solaar rules for the same mouse.
If you want settings stored on the mouse itself, use
[Piper](https://github.com/libratbag/piper) instead. For office mice and keyboards,
use [Solaar](https://github.com/pwr-Solaar/Solaar).

## Contributing

Bug reports, ideas and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md)
for the code layout and [docs/protocol.md](docs/protocol.md) for how the mouse talks.

## License

[MIT](LICENSE). Not affiliated with Logitech. LGTECH started out as LLMS, Linux
Logitech Mouse Software.
