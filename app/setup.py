# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Taking Kernice away: first the PC goes back to its own settings, and then every file of Kernice goes."""
from __future__ import annotations

import contextlib
import os
import re
import signal
import subprocess
import sys
from pathlib import Path

import auto
import core
from core import APP, HOME, INSTALLED, LINUX, MAC, ROOT_DIR, STATE, USER, WIN, Ctx, Journal, Refused, action, is_admin, journal, load, no_folders, ok, ps, ps_with, run, save, tool, who
from reach import scrap

if WIN:
    import win

STAYS = {"drivers", "repair", "remove", "stuck", "pack", "device", "debloat"}      # what was repaired, removed or tidied stays: undoing it is a choice of its own
LINKS = ["/usr/local/bin/kernice", "/usr/local/share/applications/kernice.desktop", "/usr/local/share/icons/hicolor/scalable/apps/kernice.svg",
         "/usr/local/share/icons/hicolor/128x128/apps/kernice.png",
         "/usr/share/polkit-1/actions/net.qhero.kernice.policy", "/usr/local/share/polkit-1/actions/net.qhero.kernice.policy"]       # only where there is no package that takes them away
LEAVING = "KERNICE_LEAVING"         # Kernice itself is taking Kernice away: what the package calls at the end has nothing left to do


def _back(keep=False, anyway=False, j=None):
    """Everything as it was. What could not go back, if there is something: then nothing else is touched, unless Kernice leaves anyway."""
    core.leftovers()
    j, failed = j or journal(), []
    if not keep:
        try:
            failed = j.undo(ids={r["id"] for r in j.rows() if r["group"] not in STAYS})[1]
        except Refused as e:        # what was written down cannot be read: it is not «there was nothing»
            failed = [{"key": e.key, "why": e.key, "a": e.args_}]
    for f in (_start, _boxes, _decoys, _icon, _shown, _clock, _waiting) if anyway or not failed else ():
        with contextlib.suppress(Exception):    # one that fails does not keep Kernice in the PC
            f()
    return failed


def _start():
    """What was asked for before the next start is not asked for any more: without Kernice there would be nobody to do it."""
    import offline
    if is_admin():
        offline.forget()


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
    """What was set aside to go in a month goes now, also what is in other disks: later nobody would do it."""
    import remove
    import stuck
    stuck.old(0)
    remove.expire(0)


def farewell(mine=False):
    """Called by whatever removes Kernice (apt, dnf, the uninstaller of Windows), before the files go. `mine`: only what belongs to who runs it."""
    if os.environ.get(LEAVING):
        return 0
    if mine or not is_admin():
        with contextlib.suppress(Refused, OSError):
            auto._set_user(Ctx(lambda e: None), {"on": False})
        bad = _back(anyway=True, j=Journal(USER / "undo.json"))
        if not bad:
            last_trace()
        return 1 if bad else 0
    _unmark()
    kept = load(auto.FILE, {})
    with contextlib.suppress(Refused, OSError):
        auto.stop()
    _close()
    bad = _back(anyway=True)
    if WIN:
        import games
        import memory
        with contextlib.suppress(Refused, OSError):
            games.rescue()
            memory.awake_all()
    _others(kept)
    if WIN and not bad:
        last_trace()
    if WIN:
        _no_tasks()
    elif LINUX:
        _links()
    if bad and STATE.is_dir():      # the notes of what did not go back wait here, in case Kernice comes back
        _stay()
    return 1 if bad else 0


def _unmark():
    """The mark of another time, when something had to stay, says nothing about this one."""
    with contextlib.suppress(OSError):
        (STATE / "keep").unlink()


def _stay():
    """The notes are not deleted with Kernice: whoever removes the files looks at this mark (kernice.iss, build.py)."""
    save(STATE / "keep", "")
    if WIN and ROOT_DIR == INSTALLED:       # its uninstaller is already past the step that looks at the mark
        with contextlib.suppress(OSError):
            os.rename(STATE, ROOT_DIR / "kept")


def _others(kept, but=0):
    """The part of each person who has used Kernice here is done by that person, never by an administrator with what somebody else wrote."""
    if WIN:
        if _sids():
            _as_system()
        return
    for p in _people():
        if p.pw_uid != but:
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                _as(p, os.path.dirname(kept.get("folder", "")) if kept.get("uid") == p.pw_uid else "")


def _people():
    """Who has used Kernice in this Linux or this Mac."""
    import pwd
    asked = os.environ.get("SUDO_UID") or os.environ.get("PKEXEC_UID") or ""
    first, folder = (500, "Library/Application Support/Kernice") if MAC else (1000, ".local/share/kernice")
    rows = {p.pw_uid: p for p in pwd.getpwall() if first <= p.pw_uid < 60000 and os.path.isdir(os.path.join(p.pw_dir, folder))}
    if asked.isdigit() and int(asked) and int(asked) not in rows:       # also who is only known to the network of a company, and is not in the list
        with contextlib.suppress(KeyError):
            rows[int(asked)] = pwd.getpwuid(int(asked))
    return list(rows.values())


PROFILES = r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList"


def _sids():
    """Who has used Kernice in this Windows."""
    return [sid for sid in win.subkeys(PROFILES) if re.fullmatch(r"S-1-(?:5-21|12-1)(?:-\d+){4}", sid)
            and os.path.isdir(os.path.join(os.path.expandvars(str(win.get(f"{PROFILES}\\{sid}", "ProfileImagePath", ""))), r"AppData\Local\Kernice"))]


RUN = r"""$a = @{TaskPath='\Kernice\'; TaskName='bye'}
Start-ScheduledTask @a -ErrorAction Stop
$end = (Get-Date).AddSeconds(300)
do { Start-Sleep -Milliseconds 300; $r = (Get-ScheduledTaskInfo @a).LastTaskResult } while (($r -eq 267009 -or $r -eq 267011 -or $r -eq 267045) -and (Get-Date) -lt $end)"""


def _as_system():
    """Entering as somebody who is not here is something Windows only lets its own account do (see person.py): that is who starts each part."""
    f, exe, args = STATE / "bye.xml", Path(sys.executable).with_name("pythonw.exe"), f'-I -B "{APP / "kernice.py"}" farewell others'
    STATE.mkdir(parents=True, exist_ok=True)
    try:
        text = re.sub(r"<Triggers>.*?</Triggers>", "", auto.TASK, flags=re.S)
        f.write_text(text.format(minutes=0, sid="S-1-5-18", how="<RunLevel>HighestAvailable</RunLevel>", exe=auto.escape(str(exe)), args=auto.escape(args)), "utf-16")
        if ok(["schtasks", "/create", "/tn", r"\Kernice\bye", "/xml", f, "/f"], 60):
            ps(RUN, 320)
    finally:
        for word in (["/end"], ["/delete", "/f"]):
            run(["schtasks", word[0], "/tn", r"\Kernice\bye", *word[1:]], 30)
        with contextlib.suppress(OSError):
            f.unlink()


def others():
    """The account of Windows itself, with each person who has used Kernice here."""
    import person
    for sid in _sids():
        with contextlib.suppress(OSError):
            person.run(sid, [Path(sys.executable).with_name("pythonw.exe"), "-I", "-B", APP / "kernice.py", "farewell", "mine"])
    return 0


def _no_tasks():
    """The empty folder that would stay in the list of tasks of Windows."""
    ps("$s = New-Object -ComObject Schedule.Service; $s.Connect(); $s.GetFolder('\\').DeleteFolder('Kernice', 0)", 30)


def _as(p, data=""):
    run_dir = f"/run/user/{p.pw_uid}"
    env = {"HOME": p.pw_dir, "USER": p.pw_name, "LOGNAME": p.pw_name, "PATH": os.environ.get("PATH", "/usr/sbin:/usr/bin:/sbin:/bin"), "XDG_RUNTIME_DIR": run_dir, "DBUS_SESSION_BUS_ADDRESS": f"unix:path={run_dir}/bus"}

    def become():
        os.initgroups(p.pw_name, p.pw_gid)
        os.setgid(p.pw_gid)
        os.setuid(p.pw_uid)
    if data and data != os.path.join(p.pw_dir, ".local/share"):     # somebody who keeps their things elsewhere
        env["XDG_DATA_HOME"] = data
    cmd = [sys.executable, "-I", "-B", str(APP / "kernice.py"), "farewell", "mine"]
    if LINUX and not os.path.exists(f"{run_dir}/bus") and tool("dbus-run-session"):      # somebody without a session open: the settings of their desktop go back all the same
        del env["DBUS_SESSION_BUS_ADDRESS"], env["XDG_RUNTIME_DIR"]
        cmd = [tool("dbus-run-session"), "--", *cmd]
    subprocess.run(cmd, env=env, preexec_fn=become, timeout=120, check=False, cwd="/", stdin=subprocess.DEVNULL, start_new_session=True)   # noqa: PLW1509 — there is only one thread here


CLOSE = """Get-Process python,pythonw -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$env:K_AT\\*" -and $_.Id -ne $env:K_ME } | Stop-Process -Force"""


def _close():
    """Its window and what waits in the background close: Windows does not delete the files of something that is open."""
    if WIN:
        run([tool("powershell"), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", ps_with(CLOSE)], 60, env={"K_AT": str(ROOT_DIR / "python"), "K_ME": str(os.getpid())})
        return
    mine = {os.getpid(), os.getppid()}
    for d in Path("/proc").glob("[0-9]*"):
        with contextlib.suppress(OSError, ValueError):
            words = (d / "cmdline").read_bytes().split(b"\0")
            if int(d.name) not in mine and not {b"root", b"tick"} & set(words) and b"python" in os.path.basename(words[0]) and any(str(APP).encode() in w for w in words[1:]):
                os.kill(int(d.name), signal.SIGTERM)


def _noted(name):
    """What install.sh wrote down: `came`, the packages this system did not have; `made`, the folders."""
    with contextlib.suppress(OSError):
        return (INSTALLED / name).read_text("utf-8").splitlines()
    return []


def _empty(made):
    for d in sorted(made, reverse=True):
        with contextlib.suppress(OSError):
            os.rmdir(d)         # only if there is nothing in it


def _gone(folder):
    with contextlib.suppress(OSError, Refused):
        scrap(folder)


def how():
    """How this Kernice was installed, to take it away the same way."""
    if ROOT_DIR != INSTALLED:
        return "folder"
    if WIN:
        return "windows"
    if MAC:
        return "mac"
    if tool("dpkg-query") and run(["dpkg-query", "-W", "-f", "${db:Status-Abbrev}", "kernice"], 15)[1].startswith("ii"):       # it also remembers the ones that were removed
        return "deb"
    if tool("rpm") and ok(["rpm", "-q", "kernice"], 15):
        return "rpm"
    return "files"


@action("uninstall", "user", "user")
def _user(ctx, args):
    ctx.say("un.auto")
    auto._set_user(ctx, {"on": False})
    ctx.say("un.back")
    anyway = args.get("anyway") is True
    failed = _back(args.get("keep") is True, anyway)
    if failed and not anyway:
        raise Refused("err.undo", n=len(failed))    # nothing is taken away while something is not in its place, unless they say so
    return {}


@action("uninstall", "root", "user")
def _root(ctx, args):
    kind, keep, anyway = how(), args.get("keep") is True, args.get("anyway") is True         # with `keep`, what sets the changes at each start stays too, and the notes to undo them
    _unmark()
    kept = load(auto.FILE, {})
    with contextlib.suppress(Refused, OSError):
        auto.stop()
    failed = _back(keep, anyway)
    if failed and not anyway:
        raise Refused("err.undo", n=len(failed))
    if not keep and kind != "folder":
        _others(kept, who()[0])
    keep = keep or bool(failed)     # what did not go back needs its notes, if Kernice is here again one day
    if keep and STATE.is_dir():
        save(STATE / "keep", "")        # as in _stay
    ctx.say("un.files")
    if kind == "folder":
        if not keep:
            _gone(STATE)
        with contextlib.suppress(OSError):
            STATE.parent.rmdir() if STATE.parent == INSTALLED else None      # only if it is empty
    elif kind == "windows":
        exe = next(iter(sorted(ROOT_DIR.glob("unins*.exe"))), None)
        if not exe:
            raise Refused("err.failed", why="unins000.exe")
        _no_tasks()
        # the uninstaller has to wait for both halves of Kernice to close: they live in the folder it deletes
        pids = [str(os.getpid())] + [str(int(args["pid"]))] * isinstance(args.get("pid"), int)
        script = f"Wait-Process -Id {','.join(pids)} -Timeout 90 -ErrorAction SilentlyContinue; {CLOSE}; Start-Process -FilePath $env:K_EXE -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART'"
        subprocess.Popen([tool("powershell"), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-Command", ps_with(script)], env=dict(os.environ, K_EXE=str(exe), K_AT=str(ROOT_DIR / "python"), K_ME="0", **{LEAVING: "1"}), creationflags=0x08000000 | 0x00000200, close_fds=True)
    elif kind in ("deb", "rpm"):
        came, made = [n for n in _noted("came") if not re.match(r"(lib)?python3", n)], _noted("made")
        import parcels                              # now: in a moment its file is not there
        word = "remove" if keep else "purge"
        code, out = run(["rpm", "-e", "kernice"] if kind == "rpm" else ["apt-get", word, "-y", "kernice"] if tool("apt-get") else ["dpkg", f"--{word}", "kernice"], 300,
                        env={"DEBIAN_FRONTEND": "noninteractive", LEAVING: "keep" if keep else "1"})
        if code:
            raise Refused("err.failed", why=out[-200:])
        if not keep:
            _gone(STATE)
        with contextlib.suppress(OSError):
            parcels.take({"new": came})
        _links()
        _empty(made)
    else:
        _links()
        _empty(_noted("made"))
        for d in ([Path("/Applications/Kernice.app"), INSTALLED if keep else INSTALLED.parent] if MAC else [INSTALLED, *([] if keep else [STATE])]):
            _gone(d)
        if MAC:
            run(["pkgutil", "--forget", "net.qhero.kernice"], 30)
    return {}


def _links():
    """What install.sh puts outside the folder of Kernice. Also if there is a package now: it does not know what was there before it."""
    for f in LINKS[:1] if MAC else [f for f in LINKS if f.startswith("/usr/local/") or how() == "files"]:
        with contextlib.suppress(OSError):
            if os.path.lexists(f):
                os.unlink(f)


def last_trace():
    """The folder of the user, once everything else is gone. False if there are still notes in it of something that did not go back."""
    try:
        if any(r["group"] not in STAYS for r in Journal(USER / "undo.json").rows()):
            return False
    except Refused:
        return False
    _gone(USER)
    if LINUX and HOME in USER.parents:      # a PC nobody had used yet did not even have these
        no_folders(USER.parent, HOME / USER.relative_to(HOME).parts[0])
    return True
