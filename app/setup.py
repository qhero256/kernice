# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Taking Kernice away: first the PC goes back to its own settings, and then every file of Kernice goes."""
from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path

import auto
from core import APP, HOME, INSTALLED, LINUX, MAC, ROOT_DIR, STATE, USER, WIN, Ctx, Refused, action, is_admin, journal, no_folders, ok, run, tool

if WIN:
    import win

STAYS = {"drivers", "repair", "remove", "stuck", "pack", "disk"}      # what was repaired, removed or tidied stays: undoing it is a choice of its own
LINKS = ["/usr/local/bin/kernice", "/usr/local/share/applications/kernice.desktop", "/usr/local/share/icons/hicolor/scalable/apps/kernice.svg",
         "/usr/share/polkit-1/actions/net.qhero.kernice.policy", "/usr/local/share/polkit-1/actions/net.qhero.kernice.policy"]       # only where there is no package that takes them away
LEAVING = "KERNICE_LEAVING"         # Kernice itself is taking Kernice away: what the package calls at the end has nothing left to do


def _back(keep=False, anyway=False):
    """Everything as it was. What could not go back, if there is something: then nothing else is touched, unless Kernice leaves anyway."""
    j = journal()
    failed = [] if keep else j.undo(ids={r["id"] for r in j.all() if r["group"] not in STAYS})[1]
    for f in (_boxes, _decoys, _icon, _shown, _clock, _waiting) if anyway or not failed else ():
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


def _shown():
    """Windows keeps a picture of every icon there has been next to the clock, with its last words."""
    key = r"HKCU\Control Panel\NotifyIconSettings"
    for n in win.subkeys(key) if WIN else ():
        if r"\Kernice\python" in str(win.get(f"{key}\\{n}", "ExecutablePath", "")):
            win.drop_tree(f"{key}\\{n}")
    if WIN:
        win.drop_tree(r"HKCU\Software\Microsoft\Windows\CurrentVersion\Start\TileProperties\W~Qhero.Kernice")
        win.drop(r"HKCU\Software\Microsoft\Windows\CurrentVersion\Search\JumplistData", "Qhero.Kernice")
        for n in ("StartupTNotiKernice", "Kernice"):
            win.drop(r"HKCU\Software\Microsoft\Windows\CurrentVersion\RunNotification", n)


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
    if os.environ.get(LEAVING):
        return 0
    if not is_admin():
        auto._set_user(Ctx(lambda e: None), {"on": False})
        bad = _back(anyway=True)
        if not bad:
            last_trace()
        return 1 if bad else 0
    with contextlib.suppress(Refused, OSError):
        auto.stop()
    _close()
    bad = _back(anyway=True)
    if WIN:     # the same person, with permission: their part is here too
        import games
        import memory
        with contextlib.suppress(Refused, OSError):
            games.rescue()
            memory.wake(list(memory.SLEPT))
        if not bad:
            last_trace()
    elif not MAC:
        for p in _people():     # the user's part is done by the user, never by root in their folder
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                _as(p)
    return 1 if bad else 0


def _people():
    """Who has used Kernice in this Linux."""
    import pwd
    asked = os.environ.get("SUDO_UID") or os.environ.get("PKEXEC_UID") or ""
    return [p for p in pwd.getpwall() if p.pw_uid and (str(p.pw_uid) == asked or 1000 <= p.pw_uid < 60000 and os.path.isdir(os.path.join(p.pw_dir, ".local/share/kernice")))]


def _as(p):
    run_dir = f"/run/user/{p.pw_uid}"
    env = {"HOME": p.pw_dir, "USER": p.pw_name, "LOGNAME": p.pw_name, "PATH": os.environ.get("PATH", "/usr/sbin:/usr/bin:/sbin:/bin"), "XDG_RUNTIME_DIR": run_dir, "DBUS_SESSION_BUS_ADDRESS": f"unix:path={run_dir}/bus"}

    def become():
        os.initgroups(p.pw_name, p.pw_gid)
        os.setgid(p.pw_gid)
        os.setuid(p.pw_uid)
    subprocess.run([sys.executable, "-I", "-B", str(APP / "kernice.py"), "farewell"], env=env, preexec_fn=become, timeout=120, check=False, cwd="/")   # noqa: PLW1509 — there is only one thread here


CLOSE = """Get-Process python,pythonw -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$env:K_AT\\*" -and $_.Id -ne $env:K_ME } | Stop-Process -Force"""


def _close():
    """Its window and what waits in the background close: Windows does not delete the files of something that is open."""
    if WIN:
        run([tool("powershell"), "-NoProfile", "-NonInteractive", "-Command", CLOSE], 60, env={"K_AT": str(ROOT_DIR / "python"), "K_ME": str(os.getpid())})
        return
    mine = {os.getpid(), os.getppid()}
    for d in Path("/proc").glob("[0-9]*"):
        with contextlib.suppress(OSError, ValueError):
            words = (d / "cmdline").read_bytes().split(b"\0")
            if int(d.name) not in mine and not {b"root", b"tick"} & set(words) and b"python" in os.path.basename(words[0]) and any(str(APP).encode() in w for w in words[1:]):
                os.kill(int(d.name), signal.SIGTERM)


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
    ctx.say("un.back")
    failed = _back(args.get("keep") is True)
    if failed:
        raise Refused("err.undo", n=len(failed))    # nothing is taken away while something is not in its place
    return {}


@action("uninstall", "root", "user")
def _root(ctx, args):
    kind = how()
    with contextlib.suppress(OSError):
        auto.stop()
    failed = _back(args.get("keep") is True)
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
        script = f"Wait-Process -Id {','.join(pids)} -Timeout 90 -ErrorAction SilentlyContinue; {CLOSE}; Start-Process -FilePath $env:K_EXE -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART'"
        subprocess.Popen([tool("powershell"), "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", script], env=dict(os.environ, K_EXE=str(exe), K_AT=str(ROOT_DIR / "python"), K_ME="0", **{LEAVING: "1"}), creationflags=0x08000000 | 0x00000200, close_fds=True)
    elif kind == "deb":
        code, out = run(["apt-get" if tool("apt-get") else "dpkg", "purge" if tool("apt-get") else "--purge", *(["-y"] if tool("apt-get") else []), "kernice"], 300, env={"DEBIAN_FRONTEND": "noninteractive", LEAVING: "1"})
        if code:
            raise Refused("err.failed", why=out[-200:])
        shutil.rmtree(STATE, ignore_errors=True)
    elif kind == "rpm":
        code, out = run(["rpm", "-e", "kernice"], 300, env={LEAVING: "1"})
        if code:
            raise Refused("err.failed", why=out[-200:])
        shutil.rmtree(STATE, ignore_errors=True)
    else:
        for f in LINKS[:1] if MAC else LINKS:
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
    if LINUX and HOME in USER.parents:      # a PC nobody had used yet did not even have these
        no_folders(USER.parent, HOME / USER.relative_to(HOME).parts[0])
