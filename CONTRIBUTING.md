# Contributing

The most useful thing you can send is a
[mouse report](https://github.com/Fiddywahkan/lgtech/issues/new?template=mouse.yml)
for a model other than the G502 HERO.

## Set up

There is nothing to build. Install the packages `install.sh` lists, then:

```sh
python3 -m lgtech --demo      # the app with a simulated mouse
tools/try-live.sh             # this checkout on your real mouse; pauses an installed LGTECH
make check                    # all tests; UI tests need xvfb
```

## Where things are

| | |
|---|---|
| `lgtech/models.py` | Known mice: IDs, buttons, lights |
| `lgtech/actions.py` | Everything that can be assigned |
| `lgtech/hidpp.py` | The mouse protocol, see [docs/protocol.md](docs/protocol.md) |
| `lgtech/runtime.py` | Owns the mouse: events in, keys out, DPI and lighting |
| `lgtech/engine.py`, `relay.py`, `output.py` | Macros, pointer pass-through, virtual devices |
| `lgtech/controller.py`, `ipc.py`, `daemon.py` | Settings and the service the window talks to |
| `lgtech/ui/` | The GTK 4 window |
| `tests/fake.py` | Simulated mice of every model, with their firmware habits |

## Add a mouse

Add a line to `lgtech/models.py`, run `tools/udev_rules.py > data/70-lgtech.rules`,
and include the output of `lgtech report`. Draw it in `tools/mouse_art.py` and
place its buttons in `lgtech/ui/stage.py`. Set `status="tested"` only after trying every
button, DPI and lighting on the real mouse.

## Ground rules

- Never write to the mouse's onboard memory.
- Keep it small: standard library, python-evdev, PyGObject and nothing else.
- Add a test for behaviour you change. Say in the pull request what you tried on real hardware.
- Draw artwork yourself. Piper's mouse drawings are GPL and cannot be used here.
- Contributions are under the MIT License.
