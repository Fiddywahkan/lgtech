# How LGTECH talks to the mouse

Notes for contributors. *Observed* means seen on a wired G502 HERO (`046d:c08b`).

## Why the extra buttons are invisible

The mouse firmware handles its DPI, sniper and profile buttons itself and never
sends them as USB button presses, so `evtest` shows nothing. HID++, Logitech's
vendor protocol on the `hidraw` interface, offers feature `0x8110`, "mouse button
spy", which streams the raw state of every button.

LGTECH combines two sources:

1. `0x8110` events for every physical button.
2. The ordinary pointer device, grabbed only while a standard button is remapped.
   Its motion is passed on through a virtual copy with the same name and IDs, so
   desktop pointer settings still apply.

Keys and clicks go out through `uinput`.

## Frames

```
short  10 [device] [feature index] [function << 4 | software id] [3 bytes]
long   11 [device] [feature index] [function << 4 | software id] [16 bytes]
error  .. [device] ff [feature index] [function | id] [code]
```

`device` is `ff` for a wired mouse. Behind a LIGHTSPEED receiver the kernel's
`hid-logitech-dj` driver gives each mouse its own hidraw node and fills in the index.
Software ID 0 marks events. Feature indexes differ per mouse and firmware: always
look them up through the root feature `0x0000`.

## Features used

| ID | Use |
|---|---|
| `0x0000` | Look up feature indexes |
| `0x1d4b` | Wireless mouse woke up: settings must be applied again |
| `0x2201`, `0x2202` | Read and set DPI |
| `0x8060`, `0x8061` | Read and set report rate |
| `0x8070` | LED effects, volatile |
| `0x8071` | The same on newer mice, with other function numbers |
| `0x8100` | Read or set onboard/host mode. LGTECH never uses its memory functions |
| `0x8110` | Button spy and temporary button mapping |

### `0x8110`

| Function | |
|---|---|
| 0 | Number of buttons |
| 1, 2 | Start, stop reporting. This is global to the mouse, so one program must own it |
| 3, 4 | Read, write the button mapping; 0 silences a button |

Events carry a 16-bit big-endian mask of all pressed buttons.

### `0x8070` and the firmware's own lighting

| Function | |
|---|---|
| 3 | Set a zone's effect |
| 7, 8 | Read, set who controls the lights (`01` = software) |
| 14 | Read a zone's current effect |

In onboard mode the firmware shows an indicator after DPI and profile activity, then
goes back to its stored lighting a few seconds later. LGTECH takes control again and repaints
at intervals after such activity, and checks functions 7 and 14 every two seconds.

## Onboard and host mode

| | Onboard (default) | Host (Full Control) |
|---|---|---|
| Button spy | Works (observed) | Works, by published reports |
| Firmware DPI/profile actions | Still happen | Off |
| Setting DPI | Works until the firmware changes it (observed) | Works |
| Setting report rate | Refused, "invalid argument" (observed) | Works, by published reports |
| Mapping a button to 0 | Reported to have no effect | Works, by published reports |

Leaving host mode makes the mouse reload its stored profile. LGTECH leaves it on
exit, on suspend, and through `lgtech recover`, which systemd runs even if the
service is killed.

## Sources

Behaviour was checked against [libratbag](https://github.com/libratbag/libratbag),
[Solaar](https://github.com/pwr-Solaar/Solaar), [cvuchener/hidpp](https://github.com/cvuchener/hidpp)
and the Linux kernel's HID++ drivers.
