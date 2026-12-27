# Troubleshooting

Start with `lgtech doctor`. For the service log, run `journalctl --user -u lgtech -b`.

**"LGTECH needs permission" or the mouse is not found right after installing.**
Unplug the mouse or its receiver and plug it in again, or log out and in. Access is
given to the person logged in at the screen, so it does not work over SSH.

**DPI jumps for a moment when I press a remapped DPI button.**
In onboard mode the firmware acts first and LGTECH corrects it. The same goes for
lighting: the mouse shows its own DPI colors for up to a few seconds. Turn on
[Full Control](../README.md#full-control) to stop it.

**The pointer stopped working after turning on Full Control.**
Leave the question on screen unanswered: after 15 seconds it turns itself off. If you already
confirmed it, run `systemctl --user stop lgtech`
and then `lgtech recover`, or unplug the mouse for a moment.

**Settings keep changing back.**
Another program is controlling the mouse. Close Solaar and Piper, and run
`systemctl stop ratbagd`.

**My profile does not switch with a game.**
Open the game once, then in **Profiles → Add application** pick it under *recently
used*. For GNOME, see [compatibility](compatibility.md#desktops).

**Text macros type the wrong characters.**
Macros press physical keys and text assumes a US layout. Record the keys instead.

**Assignments do not work on the login screen or in a virtual machine.**
The service runs in your desktop session. A VM that takes over the USB mouse
takes it away from LGTECH.

**Start over.**
Stop the service, move `~/.config/lgtech/settings.json` away, start it again. A damaged
file is kept as `settings.broken.json`.
