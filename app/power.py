# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Turning the PC off, restarting it, putting it to sleep or locking it: now, at a time, after a while, when a program is closed, when
nobody is there or when the downloads end.

Who waits is a small process of the user (later.py). It gives a minute's notice that can be cancelled, and what is programmed is lost if
the user logs out or the PC restarts. Nothing is closed by force: if a program says it has something half done, the PC stays on and that
is told. A program that says nothing loses what was not saved, as when turning off by hand: that is what the notice is for.

Limits: only what the system lets this user do without a password; in a Mac, the first time, the system asks for permission."""
import contextlib
import os
import re
import secrets
import subprocess
import sys
import threading
import time

import later
import memory
from core import APP, LINUX, MAC, SYS32, USER, WIN, Refused, action, language, load, lock, ok, run, save, text, tool, who

WHAT = ("off", "restart", "sleep", "hibernate", "lock")
STATE = USER / "power.json"
CODE = f"import sys; sys.path.insert(0, {str(APP)!r}); import later; sys.exit(later.main(sys.argv[1:]))"
LOGIN, NOTES = "org.freedesktop.login1", "org.freedesktop.Notifications"
_can = {}


# ----------------------------------------------------------------------------------------------------------------------- doing it now
def _login(member, sig="", args=(), timeout=20):
    """An order to who turns Linux on and off (systemd-logind or elogind)."""
    import bus
    b = bus.Bus("system")
    try:
        return b.call(member, sig, args, LOGIN, "/org/freedesktop/login1", LOGIN + ".Manager", timeout)
    finally:
        b.sock.close()


def can():
    """What this PC admits: {"what": [off, restart, sleep, hibernate, lock], "when": [at, in, closes, net_quiet, idle]}."""
    if not _can:
        if WIN:
            import ctypes
            lib, caps = ctypes.WinDLL("powrprof"), (ctypes.c_ubyte * 256)()
            for f in (lib.IsPwrSuspendAllowed, lib.IsPwrHibernateAllowed):
                f.restype = ctypes.c_ubyte
            lib.GetPwrCapabilities.argtypes = [ctypes.c_void_p]
            _can["modern"] = bool(lib.GetPwrCapabilities(caps) and caps[20])      # it sleeps by turning the screen off, like a phone
            what = ["off", "restart", *["sleep"] * bool(lib.IsPwrSuspendAllowed() or _can["modern"]), *["hibernate"] * bool(lib.IsPwrHibernateAllowed()), "lock"]
        elif MAC:
            what = ["off", "restart", "sleep", "lock"]
        else:
            what = []
            for w, name in (("off", "PowerOff"), ("restart", "Reboot"), ("sleep", "Suspend"), ("hibernate", "Hibernate")):
                with contextlib.suppress(OSError):
                    if _login("Can" + name, timeout=5) == ["yes"]:      # «challenge» wants a password, and there may be nobody to type it
                        what.append(w)
            if what:
                what.append("lock")
        _can.update(what=what, when=["at", "in", "closes", "net_quiet", *["idle"] * bool(later.still())])
    return {k: list(_can[k]) for k in ("what", "when")}


def held():
    """The program that asks for the PC not to be turned off, because it is in the middle of something, or None."""
    if not LINUX:
        return None      # Windows and Mac ask them by themselves
    import bus
    with contextlib.suppress(OSError, LookupError, TypeError, ValueError):
        for what, whose, _why, mode, _uid, _pid in _login("ListInhibitors", timeout=5)[0]:
            if mode == "block" and "shutdown" in what.split(":"):
                return whose
    with contextlib.suppress(OSError, LookupError, TypeError):
        desk, b = "org.gnome.SessionManager", bus.Bus()
        for path in b.call("GetInhibitors", "", (), desk, "/org/gnome/SessionManager", desk, 3)[0]:
            ask = lambda member, path=path: b.call(member, "", (), desk, path, desk + ".Inhibitor", 3)[0]
            with contextlib.suppress(OSError):
                if ask("GetFlags") & 1:
                    return ask("GetAppId") or "?"
    return None


def now(what):
    """Does it at once, without a notice. Raises Refused if it could not be."""
    if what not in WHAT or what not in can()["what"]:
        raise Refused("pw.cannot")
    if what in ("off", "restart") and (name := held()):
        raise Refused("pw.held", name=str(name)[:80])
    why = (_windows if WIN else _mac if MAC else _linux)(what)
    if why is not None:
        raise Refused("err.failed", why=" ".join(why.split())[-200:])


def _linux(what):
    try:
        if what != "lock":
            _login({"off": "PowerOff", "restart": "Reboot", "sleep": "Suspend", "hibernate": "Hibernate"}[what], "b", [False], 60)
            return None
        mine = os.environ.get("XDG_SESSION_ID") or "auto"
        _login("LockSession", "s", [mine])
    except OSError as e:
        return f"{e.args[-1]}"
    time.sleep(2)      # not every desktop listens to that one: if it does not say it is locked, it is asked directly
    if "LockedHint=yes" not in run(["loginctl", "show-session", mine, "-p", "LockedHint"], 5)[1] and tool("xdg-screensaver"):
        ok(["xdg-screensaver", "lock"], 15)
    return None


def _windows(what):
    if what in ("off", "restart"):      # with a time different from 0, Windows would close everything by force
        code, out = run(["shutdown", "/s" if what == "off" else "/r", "/t", "0"], 60)
        return (out or str(code)) if code else None
    import ctypes
    from ctypes import wintypes as w
    user, lib = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("powrprof", use_last_error=True)
    if what == "lock":
        good = user.LockWorkStation()
    elif what == "sleep" and _can.get("modern"):
        user.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        good = user.PostMessageW(0xFFFF, 0x112, 0xF170, 2)
    else:
        lib.SetSuspendState.argtypes, lib.SetSuspendState.restype = [ctypes.c_ubyte] * 3, ctypes.c_ubyte
        good = lib.SetSuspendState(what == "hibernate", 0, 0)
    return None if good else str(ctypes.FormatError(ctypes.get_last_error()))


def _mac(what):
    if what in ("off", "restart"):
        code, out = run(["osascript", "-e", f'tell application "System Events" to {"shut down" if what == "off" else "restart"}'], 90)
    elif what == "sleep":
        code, out = run(["pmset", "sleepnow"], 30)
    else:
        try:
            import ctypes
            ctypes.CDLL("/System/Library/PrivateFrameworks/login.framework/Versions/Current/login").SACLockScreenImmediate()
            return None
        except (OSError, AttributeError):
            code, out = run(["pmset", "displaysleepnow"], 30)
    return (out or str(code)) if code else None


# ------------------------------------------------------------------------------------------------------------------------ programming it
def pids(name):
    """The processes of a program: those of this user or, if there are none, those of anybody."""
    want, rows = re.sub(r"\.exe$", "", name.strip().lower()), [p for p in memory.processes() if p["pid"] != os.getpid() and p.get("state") not in ("Z", "X")]
    rows = [p for p in rows if want in (p["name"].lower(), memory.app_name(p).lower())]
    if WIN:
        import win
        uid = win.session()
    else:
        uid = who()[0]
    return [p["pid"] for p in rows if p["uid"] == uid] or [p["pid"] for p in rows]


def _count(x, least, most):
    if isinstance(x, bool) or not re.fullmatch(r"\d{1,10}", str(x), re.ASCII) or not least <= int(x) <= most:
        raise Refused("pw.when")
    return int(x)


def _when(when):
    """(kind, value, processes), once it is known to make sense in this PC."""
    if not isinstance(when, dict) or len(when) != 1:
        raise Refused("pw.when")
    (kind, x), = when.items()
    if kind == "at":
        if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", str(x), re.ASCII):
            raise Refused("pw.when")
        return kind, str(x).zfill(5), []
    if kind == "in":
        return kind, _count(x, 1, 1440), []
    if kind in ("idle", "net_quiet"):
        if kind not in can()["when"]:
            raise Refused("pw.noidle")
        return kind, _count(x, 2, 1440), []
    if kind == "closes" and isinstance(x, (str, int)) and str(x).strip():
        x = str(x).strip()[:200]
        found = [_count(x, 2, 1 << 32)] if re.fullmatch(r"\d+", x, re.ASCII) else pids(x)
        if not later.watch(found):
            raise Refused("pw.closed")
        return kind, x, found
    raise Refused("pw.when")


@action("power", "user")
def power(_ctx, args):
    """{what, when}: leaves it programmed, instead of what there was. Gives the same as state()."""
    what, (kind, value, found) = args.get("what"), _when(args.get("when"))
    if what not in WHAT or what not in can()["what"]:
        raise Refused("pw.cannot")
    if MAC and what in ("off", "restart") and not ok(["osascript", "-e", 'tell application "System Events" to get name'], 120):
        raise Refused("pw.allow")      # it is asked now, while there is somebody to say yes
    with lock("power"):
        USER.mkdir(parents=True, exist_ok=True)      # an administrator's lock lives in another folder
        token, begun = str(secrets.randbelow(1 << 30) + 1), later.awake()
        go = _start([str(USER), token, what, kind, "" if kind == "closes" and value.isdigit() else str(value), *map(str, found)])
        try:
            save(STATE, {"token": token, "what": what, "when": {kind: value}, "since": time.time(), "awake": begun, "last": None})
            go.write(b"go\n")
        except OSError:
            raise Refused("pw.notalive") from None
        finally:
            with contextlib.suppress(OSError):
                go.close()      # if it was not told to go, it ends here
    out = state()
    if not out["on"]:
        raise Refused("pw.notalive")
    return out


def _start(args):
    """Starts who waits, and only comes back when it says it is ready: gives where to tell it to go on."""
    exe, kw = sys.executable, {"start_new_session": True, "cwd": "/"}
    if WIN:
        quiet = os.path.join(os.path.dirname(exe), "pythonw.exe")
        exe, kw = quiet if os.path.isfile(quiet) else exe, {"creationflags": 0x08000000 | 0x200 | 0x01000000, "cwd": str(SYS32)}      # without a window, and apart from who starts it
    cmd = [exe, "-I", "-S", "-B", "-c", CODE, *args]
    kw.update(stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
    p = None
    for apart in (0, 0x01000000) if WIN else (0,):      # if it is not let go, the process itself looks at whether that is a problem
        with contextlib.suppress(OSError):
            p = p or subprocess.Popen(cmd, **{**kw, **({"creationflags": kw["creationflags"] & ~apart} if WIN else {})})
    if not p:
        raise Refused("pw.notalive")
    said = []
    t = threading.Thread(target=lambda: said.append(p.stdout.read(6)), daemon=True)
    t.start()
    t.join(20)
    if not said or said[0][:5] != b"ready":
        p.stdin.close()
        raise Refused("pw.notalive")
    p.stdout.close()
    return p.stdin


@action("power_cancel", "user")
def power_cancel(_ctx, _args):
    """Nothing is programmed any more. {"cancelled": whether there was something}"""
    was = state()["on"]
    cancel()
    return {"cancelled": was}


def state():
    """{"on": bool, "what", "when", "left": seconds or None if it depends on what happens, "last": True in the last minute}.
    If the last one could not be done, {"on": False, "failed": {"key", "a", "t"}}."""
    s, out = load(STATE, {}), {"on": False}
    if s.get("failed"):
        return {**out, "failed": s["failed"]}
    if not s.get("token") or not _alive(s["token"]):
        return out
    (kind, value), = s["when"].items()
    left = s["last"] - later.awake() if s.get("last") else later.due(value, s["since"]) - time.time() if kind == "at" else s["awake"] + value * later.MINUTE - later.awake() if kind == "in" else None
    return {"on": True, "what": s["what"], "when": s["when"], "left": None if left is None else max(0, round(left)), "last": bool(s.get("last"))}


def _alive(token):
    """Whether who waits is still there: it holds a byte of a file as long as it lives."""
    try:
        fd = later.hold(USER / "power.run", int(token))
    except (OSError, ValueError):
        return False
    if fd is not None:
        os.close(fd)
    return fd is None


# -------------------------------------------------------------------------------------------------------- what who waits asks for, at the end
def _mine(token):
    return load(STATE, {}).get("token") == token


def mark(token, last):
    """The last minute has begun (when it ends), or it is not the last any more (None)."""
    with contextlib.suppress(OSError, Refused), lock("power", 5):
        if _mine(token):
            save(STATE, {**load(STATE, {}), "last": last})


def cancel(token=None):
    with lock("power"), contextlib.suppress(FileNotFoundError):
        if token is None or _mine(token):
            STATE.unlink()


def finish(token, what):
    """The moment has come: it is done, unless it was cancelled just now. Without `what`, it went by while the PC was asleep."""
    with lock("power"):
        if not _mine(token):
            return
        STATE.unlink()
    try:
        if not what:
            raise Refused("pw.missed")
        now(what)
    except Refused as e:
        with contextlib.suppress(OSError, Refused), lock("power", 5):
            if not STATE.exists():
                save(STATE, {"failed": {"key": e.key, "a": e.args_, "t": int(time.time())}})
        import auto
        auto.notify(e.key, language(), **e.args_)


def warn(what):
    """The minute's notice, with a way to cancel. Gives (wait, close): wait(seconds) says whether it was cancelled."""
    lang = language()
    words, close = text(f"pw.soon.{what}", lang), lambda: None
    try:
        got = _warn_windows(words) if WIN else _warn_mac(words, text("pw.cancel", lang)) if MAC else _warn_linux(words, text("pw.cancel", lang), text("pw.open", lang))
        if got:
            return got
    except Exception:  # noqa: S110 — with a notice or without it, it was asked for; the window of Kernice also tells it
        pass
    import auto
    auto.notify(f"pw.soon.{what}", lang)
    return lambda s: time.sleep(max(0, s)), close


def _warn_linux(words, button, other):
    import bus
    b, said = bus.Bus(), {}
    ask = lambda member, sig="", args=(): b.call(member, sig, args, NOTES, "/org/freedesktop/Notifications", NOTES)
    b.listen(NOTES, "ActionInvoked", lambda n, name: said.update({n: name}))
    buttons = "actions" in ask("GetCapabilities")[0]
    n = ask("Notify", "susssasa{sv}i", ["Kernice", 0, "kernice", "Kernice", words if buttons else f"{words} {other}", ["cancel", button] if buttons else [], {"urgency": ("y", 2)}, 70000])[0]

    def wait(seconds):
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0 and said.get(n) != "cancel":
            try:
                b.pump(left)
            except ConnectionError:
                time.sleep(left)
        return said.get(n) == "cancel"

    def close():
        with contextlib.suppress(OSError):
            ask("CloseNotification", "u", [n])
            b.sock.close()
    return wait, close


def _warn_windows(words):
    """A small window of the system itself with «OK» and «Cancel»; «OK» only takes it away."""
    import ctypes
    from ctypes import wintypes as w
    user, said = ctypes.WinDLL("user32"), []
    box = user.MessageBoxTimeoutW
    box.argtypes, box.restype = [w.HWND, w.LPCWSTR, w.LPCWSTR, w.UINT, w.WORD, w.DWORD], ctypes.c_int
    title = f"Kernice {os.getpid()}"
    t = threading.Thread(target=lambda: said.append(box(None, words, title, 0x40000 | 0x30 | 1, 0, 70000)), daemon=True)
    t.start()

    def wait(seconds):
        if said:
            time.sleep(max(0, seconds))
        else:
            t.join(max(0, seconds))
        return said == [2]

    def close():
        user.FindWindowW.restype, user.FindWindowW.argtypes = w.HWND, [w.LPCWSTR, w.LPCWSTR]
        user.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        h = None if said else user.FindWindowW("#32770", title)
        if h:
            user.PostMessageW(h, 0x10, 0, 0)
    return wait, close


def _warn_mac(words, button):
    script = ('on run a', 'try', 'display dialog (item 1 of a) with title "Kernice" buttons {item 2 of a, "OK"} default button 2 cancel button 1 with icon caution giving up after 70', 'on error number -128', 'return "stop"', 'end try', 'end run')
    p = subprocess.Popen(["/usr/bin/osascript", *(x for row in script for x in ("-e", row)), words, button], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    said = []

    def wait(seconds):
        end = time.monotonic() + seconds
        with contextlib.suppress(subprocess.TimeoutExpired):
            p.wait(max(0, seconds))
            said.append(p.stdout.read())      # what it wrote, the first time; then nothing
        if b"stop\n" not in said:
            time.sleep(max(0, end - time.monotonic()))
        return b"stop\n" in said

    def close():
        if p.poll() is None:
            p.kill()
    return wait, close
