#!/usr/bin/env python3
# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The door of Kernice: the window, the terminal, the administrator's part and the automatic look all come in through here."""
import os
import sys

if sys.version_info < (3, 8):   # noqa: UP036 — this is where it is said
    sys.exit("Kernice needs Python 3.8 or newer.")
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))   # with -I Python does not look here by itself
for _name in ("stdout", "stderr"):
    if getattr(sys, _name) is None:      # pythonw.exe has no terminal
        setattr(sys, _name, open(os.devnull, "w", encoding="utf-8"))   # noqa: SIM115
    elif hasattr(getattr(sys, _name), "reconfigure"):
        getattr(sys, _name).reconfigure(encoding="utf-8", errors="replace")


def as_the_user():
    """«sudo kernice» works for who wrote it, not for root: the administrator's part is asked for when it is needed."""
    uid = os.environ.get("SUDO_UID", "")
    if os.name == "nt" or os.geteuid() or not uid.isdigit() or uid == "0":
        return
    import pwd
    p = pwd.getpwuid(int(uid))
    os.initgroups(p.pw_name, p.pw_gid)
    os.setgid(p.pw_gid)
    os.setuid(p.pw_uid)
    os.environ.update(HOME=p.pw_dir, USER=p.pw_name, LOGNAME=p.pw_name)
    for k in ("SUDO_UID", "SUDO_GID", "SUDO_USER", "SUDO_COMMAND", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
        os.environ.pop(k, None)
    if os.path.isdir(f"/run/user/{uid}"):
        os.environ["XDG_RUNTIME_DIR"] = f"/run/user/{uid}"
        os.environ.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{uid}/bus")


def main(argv):
    first = argv[0] if argv else ""
    if first == "root":
        import core
        return core.root_main(*argv[1:5]) if len(argv) == 5 else 2
    if first == "tick":
        import auto
        auto.tick()
        return 0
    if first == "offline":       # before the desktop is there: what was left for the next start
        import offline
        return offline.main()
    if first == "tray" and argv[1:2] not in (["on"], ["off"]):          # the icon next to the clock, which loads nothing of the rest
        import tray
        return tray.main(argv[1:])
    if first == "ready":       # the package of another version has just been put
        import tweaks
        tweaks.renewed()
        return 0
    if first == "farewell":
        import setup
        return setup.others() if argv[1:2] == ["others"] else setup.farewell(argv[1:2] == ["mine"])
    as_the_user()
    import cli
    return cli.main(argv)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
    except BrokenPipeError:       # «kernice apps | head»
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        sys.exit(0)
