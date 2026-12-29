# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Taking Kernice away: first the PC goes back to its own settings, and then every file of Kernice goes."""
from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import auto
import win
from core import APP, INSTALLED, MAC, ROOT_DIR, STATE, USER, WIN, Ctx, Refused, action, is_admin, journal, ok, run, tool

STAYS = {"drivers", "repair", "remove", "stuck", "pack", "disk"}      # what was repaired, removed or tidied stays: undoing it is a choice of its own
LINKS = ["/usr/local/bin/kernice", "/usr/share/applications/kernice.desktop", "/usr/share/icons/hicolor/scalable/apps/kernice.svg", "/usr/share/polkit-1/actions/net.qhero.kernice.policy"]


def _back():
    j = journal()
    failed = j.undo(ids={r["id"] for r in j.all() if r["group"] not in STAYS})[1]
    for f in (_boxes, _decoys, _icon, _clock, _waiting):
        with contextlib.suppress(Exception):    # one that fails does not keep Kernice in the PC
            f()
    return failed


def _boxes():
    import box
    box.empty(0)


def _decoys():
    import shield
    if not is_admin() or WIN:
        shield._decoys(None, {"on": False})


def _icon():
    import tray
    tray.stop()
    at = tray.place(False)
    if is_admin():
        win.drop(at["at"], at["name"]) if at["kind"] == "reg" else Path(at["at"]).unlink()


def _clock():
    """Nobody is left waiting to turn the PC off."""
    import power
    power.cancel()


def _waiting():
    """What was set aside to go in a month goes now: later nobody would do it."""
    import stuck
    stuck.old(0)


def farewell():
    """Called by whatever removes Kernice (apt, dnf, the uninstaller of Windows), before the files go."""
    if not is_admin():
        auto._set_user(Ctx(lambda e: None), {"on": False})
        return 1 if _back() else 0
    uid = os.environ.get("SUDO_UID") or os.environ.get("PKEXEC_UID") or ""
    with contextlib.suppress(Refused, OSError):
        auto.stop()
    bad = _back()
    if WIN:     # the same person, with permission: their part is here too
        import games
        import memory
        with contextlib.suppress(Refused, OSError):
            games.rescue()
            memory.wake(list(memory.SLEPT))
    elif uid.isdigit() and uid != "0":     # the user's part is done by the user, never by root in their folder
        import pwd
        with contextlib.suppress(KeyError, OSError, subprocess.SubprocessError):
            p = pwd.getpwuid(int(uid))
            env = {"HOME": p.pw_dir, "USER": p.pw_name, "LOGNAME": p.pw_name, "PATH": os.environ["PATH"], "XDG_RUNTIME_DIR": f"/run/user/{uid}", "DBUS_SESSION_BUS_ADDRESS": f"unix:path=/run/user/{uid}/bus"}

            def become():
                os.initgroups(p.pw_name, p.pw_gid)
                os.setgid(p.pw_gid)
                os.setuid(p.pw_uid)
            subprocess.run([sys.executable, "-I", "-B", str(APP / "kernice.py"), "farewell"], env=env, preexec_fn=become, timeout=120, check=False, cwd="/")   # noqa: PLW1509 — there is only one thread here
    return 1 if bad else 0


def how():
    """How this Kernice was installed, to take it away the same way."""
    if ROOT_DIR != INSTALLED:
        return "folder"
    if WIN:
        return "windows"
    if MAC:
        return "mac"
    if tool("dpkg-query") and ok(["dpkg-query", "-W", "kernice"], 15):
        return "deb"
    if tool("rpm") and ok(["rpm", "-q", "kernice"], 15):
        return "rpm"
    return "files"


@action("uninstall", "user", "user")
def _user(ctx, args):
    ctx.say("un.auto")
    auto._set_user(ctx, {"on": False})
    if not args.get("keep"):
        ctx.say("un.back")
        failed = _back()
        if failed:
            raise Refused("err.undo", n=len(failed))    # nothing is taken away while something is not in its place
    return {}


@action("uninstall", "root", "user")
def _root(ctx, args):
    kind = how()
    with contextlib.suppress(OSError):
        auto.stop()
    if not args.get("keep"):
        failed = _back()
        if failed:
            raise Refused("err.undo", n=len(failed))
    ctx.say("un.files")
    if kind == "folder":
        shutil.rmtree(STATE, ignore_errors=True)
        with contextlib.suppress(OSError):
            STATE.parent.rmdir() if STATE.parent == INSTALLED else None      # only if it is empty
    elif kind == "windows":
        exe = next(iter(sorted(ROOT_DIR.glob("unins*.exe"))), None)
        if not exe:
            raise Refused("err.failed", why="unins000.exe")
        # the uninstaller has to wait for both halves of Kernice to close: they live in the folder it deletes
        pids = [str(os.getpid())] + [str(int(args["pid"]))] * isinstance(args.get("pid"), int)
        script = f"Wait-Process -Id {','.join(pids)} -Timeout 90 -ErrorAction SilentlyContinue; Start-Process -FilePath $env:K_EXE -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART'"
        subprocess.Popen([tool("powershell"), "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", script], env=dict(os.environ, K_EXE=str(exe)), creationflags=0x08000000 | 0x00000200, close_fds=True)
    elif kind == "deb":
        code, out = run(["apt-get" if tool("apt-get") else "dpkg", "purge" if tool("apt-get") else "--purge", *(["-y"] if tool("apt-get") else []), "kernice"], 300, env={"DEBIAN_FRONTEND": "noninteractive"})
        if code:
            raise Refused("err.failed", why=out[-200:])
        shutil.rmtree(STATE, ignore_errors=True)
    elif kind == "rpm":
        code, out = run(["rpm", "-e", "kernice"], 300)
        if code:
            raise Refused("err.failed", why=out[-200:])
        shutil.rmtree(STATE, ignore_errors=True)
    else:
        for f in (["/usr/local/bin/kernice"] if MAC else LINKS):
            with contextlib.suppress(OSError):
                if os.path.lexists(f):
                    os.unlink(f)
        for d in ([Path("/Applications/Kernice.app"), INSTALLED.parent] if MAC else [INSTALLED, STATE]):
            shutil.rmtree(d, ignore_errors=True)
        if MAC:
            run(["pkgutil", "--forget", "net.qhero.kernice"], 30)
    return {}


def last_trace():
    """The folder of the user, once everything else is gone."""
    shutil.rmtree(USER, ignore_errors=True)
