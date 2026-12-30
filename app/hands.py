# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""A PC without a mouse or without a keyboard: the keyboard on the screen, the pointer moved with the numeric keypad, sticky keys (one
key after the other instead of all at once) and a big pointer. It only turns on what the system already has, and what there was before is
written down so that it can go back.

Limits: a Mac, and KDE for some things, do not let a program change it, so their settings are opened at the right place; in the smaller
desktops of Linux the pointer and the sticky keys last until the user logs out; it is each system that draws its keyboard."""
import contextlib
import os
import re
import signal
import subprocess
import time
from pathlib import Path

from core import MAC, WIN, WINDIR, Refused, action, journal, ok, run, set_file, tool, undoes, who, wish

WHAT = ("keyboard", "mouse", "sticky", "big")
GROUP, BIG, NORMAL = "hands", 48, 24      # the size of a pointer: from where it is big, and the usual one


def state():
    """For each thing of WHAT: {"can": "switch", "panel" (the settings of the system are opened), "install" or None, "on": True, False or
    None if it is not known, "name": the program that is missing, "lasts": whether it goes on after logging out}."""
    return {w: {k: v for k, v in _way(w).items() if k not in ("put", "panel")} for w in WHAT}


def help():  # noqa: A001 — it is what it is
    """The keys of the texts with the shortcuts of this system, the most useful first."""
    if WIN:
        return ["hd.win.login", "hd.win.keyboard", "hd.win.mouse", "hd.win.sticky", "hd.win.settings", "hd.pad", "hd.keys"]
    return ["hd.mac.login", "hd.mac.menu", "hd.mac.pad"] if MAC else ["hd.linux.login", "hd.pad", "hd.keys"]


@action("hands", "user")
def hands(ctx, args):
    """{what: keyboard|mouse|sticky|big, on: bool} → {"on": bool, or None if it is the user who does it in what was opened, "key": what has to be told or None}."""
    what, on = args.get("what"), args.get("on")
    if what not in WHAT or not isinstance(on, bool):
        raise Refused("err.unknown")
    way, key = _way(what), f"hd.{what}"
    if way["can"] == "panel":
        if not _start(way["panel"]):
            raise Refused("hd.failed")
        return {"on": None, "key": "hd.panel"}
    if way["can"] == "install":
        if on:
            raise Refused("hd.install", name=way["name"])
        return {"on": False, "key": None}
    if way["can"] != "switch":
        raise Refused("err.unknown")
    if way["on"] != on:
        journal().undo(GROUP, key)      # first, what Kernice did: it may be enough
        way = _settled(ctx, what, on, 2 if what == "keyboard" and not on else 0)
    if way["on"] != on:
        with contextlib.suppress(OSError):
            way["put"](on)
            way = _settled(ctx, what, on, 8)
        if way["on"] != on:
            if on:
                journal().undo(GROUP, key)
            raise Refused("hd.close" if WIN and what == "keyboard" and not on else "hd.failed")
    return {"on": on, "key": "hd.session" if on and not way.get("lasts", True) else None}


def _settled(ctx, what, on, seconds):
    """How it is once it is as it is wanted, or after a while."""
    end = time.monotonic() + seconds
    while (way := _way(what))["on"] != on and time.monotonic() < end and not ctx.stop.is_set():
        time.sleep(0.25)
    return way


def _way(what):
    return (_windows if WIN else _mac if MAC else _linux)(what)


def _start(cmd):
    """A program that goes on by itself."""
    try:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=not WIN, cwd=str(who()[2]))
        return True
    except OSError:
        return False


def _note(what, how, old):
    journal().add(f"hd.{what}", "hands", {"at": f"{how} {what}", "how": how, "what": what, "old": old}, GROUP)


@undoes("hands")
def _back(d):
    if d["how"] == "program":
        _stop(d["old"])
    elif d["how"] == "xkb":
        _xkb(d["what"], d["old"])
    elif d["how"] == "system":
        _system(d["what"], d["old"])
    elif d["how"] == "pointer":
        _pointer()


def _running(name):
    import memory
    mine = who()[0]
    if WIN:
        import win
        mine = win.session()
    return [p["pid"] for p in memory.processes() if p["name"].lower() == name and p["uid"] == mine and p.get("state") not in ("Z", "X")]


# ------------------------------------------------------------------------------------------------------------------------------- Linux
def _linux(what):
    desk = set(os.environ.get("XDG_CURRENT_DESKTOP", "").lower().replace("x-", "").split(":"))
    x11 = bool(os.environ.get("DISPLAY")) and not os.environ.get("WAYLAND_DISPLAY") and os.environ.get("XDG_SESSION_TYPE") != "wayland"
    name = next((d for d in ("cinnamon", "mate") if d in desk), "gnome" if desk & {"gnome", "unity", "budgie", "pantheon", "phosh"} else None)
    if name and not (what == "keyboard" and desk & {"mate", "unity", "budgie", "pantheon"}) and tool("gsettings"):
        way = _desktop(what, name)
        if way:
            return way
    if "xfce" in desk and what != "keyboard" and tool("xfconf-query"):
        return _xfce(what)
    if what == "keyboard":
        return _keyboard("kde" in desk, x11)
    if x11 and what != "big":
        on = _xkb(what)
        if on is not None:
            return {"can": "switch", "on": on, "lasts": False, "put": lambda on: (_note(what, "xkb", not on), _xkb(what, on))}
    if "kde" in desk:
        return _kde({"big": "kcm_cursortheme"}.get(what, "kcm_access"))
    return {"can": None, "on": None}


def _kde(page):
    exe = tool("systemsettings") or tool("systemsettings5")
    return {"can": "panel", "on": None, "panel": [exe, page]} if exe else {"can": None, "on": None}


def _desktop(what, name):
    """GNOME, Cinnamon, MATE and those made from them."""
    keys = "org.mate.accessibility-keyboard" if name == "mate" else f"org.{name}.desktop.a11y.keyboard"
    rows = {"keyboard": [(("org.cinnamon.keyboard", "activation-mode"), "'accessible'", None)] * (name == "cinnamon") + [((f"org.{name}.desktop.a11y.applications", "screen-keyboard-enabled"), "true", "false")],
            "mouse": [((keys, "mousekeys-enable"), "true", "false")], "sticky": [((keys, "stickykeys-enable"), "true", "false")],
            "big": [(("org.mate.peripherals-mouse" if name == "mate" else f"org.{name}.desktop.interface", "cursor-size"), None, str(NORMAL))]}[what]

    def get(place):
        code, out = run(["gsettings", "get", *place], 10)
        return None if code else out.strip()
    way = _settings(what, get, lambda place, value: wish(*place, value), [r for r in rows if r is rows[-1] or get(r[0]) is not None])
    if way["on"] is None:
        return None
    if what == "keyboard" and name == "cinnamon":
        put = way["put"]

        def show(on):
            put(on)
            if on:      # it is seen now; afterwards, each time there is something to write in
                import bus
                with contextlib.suppress(OSError):
                    bus.Bus().call("ToggleKeyboard", "", (), "org.Cinnamon", "/org/Cinnamon", "org.Cinnamon", 5)
        way["put"] = show
    return way


def _xfce(what):
    place = {"mouse": ("accessibility", "/MouseKeys"), "sticky": ("accessibility", "/StickyKeys"), "big": ("xsettings", "/Gtk/CursorThemeSize")}[what]
    order = lambda p: ["xfconf-query", "-c", p[0], "-p", p[1]]

    def get(p):
        code, out = run(order(p), 10)
        return None if code else out.strip()
    kind = "int" if what == "big" else "bool"
    way = _settings(what, get, lambda p, value: [*order(p), "-r"] if value is None else [*order(p), "-n", "-t", kind, "-s", value], [(place, "true", "false") if kind == "bool" else (place, None, str(NORMAL))])
    way["on"] = bool(way["on"])      # what was never touched is not written anywhere
    return way


def _settings(what, get, order, rows):
    """A switch made of settings of the desktop: (place, value when on, value when off)… The last one is the one that tells."""
    now = get(rows[-1][0])
    size = int(now) if re.fullmatch(r"\d{1,4}", now or "") else NORMAL

    def put(on):
        for place, yes, no in rows:
            was, value = get(place), (yes or str(min(128, max(BIG, size * 2)))) if on else no
            if value and was != value:
                journal().add(f"hd.{what}", "cmd", {"at": " ".join(place), "back": order(place, was), "may_fail": True}, GROUP)
                ok(order(place, value), 10)
    return {"can": "switch", "on": None if now is None else size >= BIG if what == "big" else now == "true", "put": put}


def _keyboard(kde, x11):
    """Desktops without a keyboard of their own: a program draws it, and it is opened again at each start."""
    if kde and not x11:
        return _kde("kcm_virtualkeyboard") if any(map(tool, ("maliit-keyboard", "plasma-keyboard"))) else {"can": "install", "on": False, "name": "maliit-keyboard"}
    names = ("onboard", "florence") if x11 else ("squeekboard", "wvkbd-mobintl")
    name = next(filter(tool, names), None)
    if not name:
        return {"can": "install", "on": False, "name": names[0]}

    def put(on):
        if not on:
            return _stop(name)
        _note("keyboard", "program", name)
        set_file("hd.keyboard", Path(os.environ.get("XDG_CONFIG_HOME") or who()[2] / ".config") / "autostart" / "kernice-keyboard.desktop", f"[Desktop Entry]\nType=Application\nName=Kernice\nExec={name}\n", GROUP)
        _start([tool(name)])
        if name == "squeekboard":      # it is hidden until it is told
            import bus
            time.sleep(1)
            with contextlib.suppress(OSError):
                bus.Bus().call("SetVisible", "b", [True], "sm.puri.OSK0", "/sm/puri/OSK0", "sm.puri.OSK0", 5)
    return {"can": "switch", "on": bool(_running(name)), "put": put}


def _xkb(what, on=None):
    """The accessibility of the X server itself, that any desktop has. Without `on` it only looks. None if it is not there."""
    import ctypes
    P, U = ctypes.c_void_p, ctypes.c_uint

    class Controls(ctypes.Structure):
        _fields_ = [("groups", ctypes.c_ubyte * 3), ("internal", ctypes.c_ushort * 2), ("ignored", ctypes.c_ushort * 2), ("enabled", U)]

    class Desc(ctypes.Structure):
        _fields_ = [("screen", P), ("flags", ctypes.c_ushort), ("device", ctypes.c_ushort), ("least", ctypes.c_ubyte), ("most", ctypes.c_ubyte), ("controls", ctypes.POINTER(Controls))]
    try:
        x = ctypes.CDLL("libX11.so.6")
        x.XOpenDisplay.restype, x.XOpenDisplay.argtypes = P, [ctypes.c_char_p]
        x.XCloseDisplay.argtypes, x.XSync.argtypes = [P], [P, ctypes.c_int]
        x.XkbQueryExtension.argtypes = [P] * 6
        x.XkbGetMap.restype, x.XkbGetMap.argtypes = ctypes.POINTER(Desc), [P, U, U]
        x.XkbGetControls.argtypes = [P, ctypes.c_ulong, ctypes.POINTER(Desc)]
        x.XkbChangeEnabledControls.argtypes = [P, U, U, U]
        x.XkbFreeKeyboard.argtypes = [ctypes.POINTER(Desc), U, ctypes.c_int]
        screen = x.XOpenDisplay(None)
    except (OSError, AttributeError):
        return None
    if not screen:
        return None
    try:
        if not x.XkbQueryExtension(screen, None, None, None, None, None):
            return None
        bit = {"sticky": 8, "mouse": 16}[what]
        if on is not None:      # 32: the pointer goes faster while the key is held down
            x.XkbChangeEnabledControls(screen, 0x100, bit | 32 * (what == "mouse" and on), (bit | 32 * (what == "mouse")) if on else 0)
            x.XSync(screen, 0)
        desc = x.XkbGetMap(screen, 0, 0x100)
        if not desc:
            return None
        try:
            return None if x.XkbGetControls(screen, 1 << 31, desc) or not desc[0].controls else bool(desc[0].controls[0].enabled & bit)
        finally:
            x.XkbFreeKeyboard(desc, 0x7F, 1)
    finally:
        x.XCloseDisplay(screen)


# --------------------------------------------------------------------------------------------------------------------------------- mac
def _mac(what):
    """macOS only lets the user change it. What it has can be read, except the keyboard."""
    page = {"keyboard": "Keyboard", "mouse": "Mouse", "sticky": "Keyboard", "big": "Seeing_Display"}[what]
    name, on = {"mouse": "mouseDriver", "sticky": "stickyKey", "big": "mouseDriverCursorSize"}.get(what), None
    if name:
        code, out = run(["defaults", "read", "com.apple.universalaccess", name], 10)
        with contextlib.suppress(ValueError):
            on = None if code else float(out) >= 1.5 if what == "big" else out.strip() == "1"
    return {"can": "panel", "on": on, "panel": ["/usr/bin/open", f"x-apple.systempreferences:com.apple.preference.universalaccess?{page}"]}


# ----------------------------------------------------------------------------------------------------------------------------- Windows
STARTS = r"HKCU\Software\Microsoft\Windows NT\CurrentVersion\Accessibility"      # «Configuration» there: what opens when signing in
CURSORS = r"HKCU\Control Panel\Cursors"
FILES = {"Arrow": "arrow.cur", "Help": "helpsel.cur", "AppStarting": "working.ani", "Wait": "busy.ani", "NWPen": "pen.cur", "No": "unavail.cur", "SizeNS": "ns.cur", "SizeWE": "ew.cur",
         "SizeNWSE": "nwse.cur", "SizeNESW": "nesw.cur", "SizeAll": "move.cur", "UpArrow": "up.cur", "Hand": "link.cur"}
SYSTEM = {"mouse": (0x36, 0x37, 7), "sticky": (0x3A, 0x3B, 2)}      # SPI_GET…, SPI_SET… and how many numbers MOUSEKEYS and STICKYKEYS have


def _user32():
    import ctypes
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.SystemParametersInfoW.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
    return user


def _windows(what):
    if what == "keyboard":
        return {"can": "switch", "on": bool(_running("osk")), "put": _osk}
    if what == "big":
        import win
        return {"can": "switch", "on": "_xl." in str(win.get(CURSORS, "Arrow", "")).lower() or (_base() or 0) >= BIG, "put": _pointers}
    try:
        old = _system(what)
    except OSError:      # without a desktop
        return {"can": None, "on": None}
    return {"can": "switch", "on": bool(old[1] & 1), "put": lambda on: (_note(what, "system", old), _system(what, _flags(what, old, on, _user32().GetKeyState(0x90) & 1)))}


def _flags(what, old, on, locked):
    """The numbers to give to Windows. The keypad has to move the pointer as it is now, with «Num Lock» on or off (0x80: only with it off. Its guide says
    the opposite; seen in Windows 11 and 10, without 0x80 it is with it on, which is what its Settings say for the 62 it comes with)."""
    flags = old[1] & 0xFFFF
    flags = flags | 1 | 2 | 0x20 * (what == "mouse") if on else flags & ~1
    if what == "mouse" and on:
        flags = flags & ~0x80 if locked else flags | 0x80
    return [old[0], flags, *old[2:]]


def _system(what, new=None):
    """Reads (or puts, for good) the structure of Windows, as a list of numbers."""
    import ctypes
    get, put, n = SYSTEM[what]
    a, call = (ctypes.c_uint32 * n)(4 * n), _user32().SystemParametersInfoW
    if new:
        a[1:] = [x & 0xFFFF if i == 0 else x for i, x in enumerate(new[1:n])]      # the high part is how the keys are at this moment
    if not call(put if new else get, 4 * n, a, 3 if new else 0):
        raise ctypes.WinError(ctypes.get_last_error())
    return list(a)


def _base():
    """The size of the pointer chosen in the Settings of Windows, or None if it never was."""
    import win
    size = win.get(CURSORS, "CursorBaseSize")
    return size if isinstance(size, int) and 32 <= size <= 256 else None


def _pointer():
    """Windows looks again at which pointers it has to draw."""
    user, size = _user32(), _base()
    if size:
        user.SystemParametersInfoW(0x2029, 0, size, 1)      # an old Windows does not know it, and nothing happens
    user.SystemParametersInfoW(0x57, 0, None, 3)


def _pointers(on):
    """The big pointers that Windows brings."""
    import win
    _note("big", "pointer", None)      # written first, so that it is the last one to go back
    if not on and (_base() or 32) != 32:
        win.set_reg("hd.big", CURSORS, "CursorBaseSize", 32, group=GROUP)
    for name, file in FILES.items():
        file = f"aero_{file.replace('.', '_xl.')}" if on else f"aero_{file}"
        if (WINDIR / "Cursors" / file).is_file():
            win.set_reg("hd.big", CURSORS, name, rf"%SystemRoot%\cursors\{file}", 2, GROUP)
    _pointer()


def _osk(on):
    """The keyboard of Windows, now and each time the user signs in."""
    import win
    old = [x for x in str(win.get(STARTS, "Configuration", "") or "").split(",") if x.strip()]
    new = [x for x in old if x.strip().lower() != "osk"] + ["osk"] * on
    if on:
        _note("keyboard", "program", "osk")
    if new != old:
        win.set_reg("hd.keyboard", STARTS, "Configuration", ",".join(new), 1, GROUP)
    if not on:
        return _stop("osk")
    real = WINDIR / "Sysnative" / "osk.exe"      # from a program of 32 bits, the good one is there
    os.startfile(real if real.is_file() else WINDIR / "System32" / "osk.exe")  # noqa: S606 — of Windows, by its whole path


def _stop(name):
    if WIN:
        from ctypes import wintypes as w
        user = _user32()
        user.FindWindowW.restype, user.FindWindowW.argtypes, user.PostMessageW.argtypes = w.HWND, [w.LPCWSTR, w.LPCWSTR], [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        h = user.FindWindowW("OSKMainClass", None)
        if h and user.PostMessageW(h, 0x112, 0xF060, 0):
            return
    for pid in _running(name):
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGTERM)
