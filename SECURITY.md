# Security

Please report vulnerabilities privately through
[GitHub security advisories](https://github.com/Fiddywahkan/lgtech/security/advisories/new),
not in a public issue. Expect a first answer within about two weeks. Only the latest release gets fixes.

## What LGTECH defends

- The service runs as the desktop user without root, and cannot open network sockets.
- Its control socket is in `$XDG_RUNTIME_DIR`, is private to you, and checks the
  user ID of every caller.
- Settings and imported files are validated. Programs in macros start without a
  shell, and importing a profile that starts programs asks first.
- udev access is limited to listed mouse models and the active local user.

## What it cannot

Programs already running as you can control LGTECH and, through `uinput`, send
input to your desktop, which is inherent to remapping on Linux. A profile you approve can run its commands as you.
