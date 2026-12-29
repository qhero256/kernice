# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The icon next to the clock: memory and temperature at a glance, and the four orders used every day.

It is the only part of Kernice that is always in memory, so this process loads nothing of the rest and sleeps until something is touched
(once a minute it looks at how much memory is in use, to change its colour). What weighs is done by another process that is born when the
menu opens, says what there is and goes: «tray.py look» and «tray.py do …».

Limits: in Linux it needs a panel that shows this kind of icon (KDE, Cinnamon, MATE, XFCE, LXQt, Ubuntu; plain GNOME, with its
extension); where there is none, it goes away by itself in a minute. In a Mac there is no temperature and the colour changes when the
menu opens."""
import os
import struct
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)      # with -I Python does not look here by itself
WIN, MAC = os.name == "nt", sys.platform == "darwin"
NAME = "net.qhero.Kernice.Tray"
TEXTS = ("tray.mem", "tray.open", "tray.boost", "tray.free", "tray.auto", "tray.back", "tray.quit")
OPEN, BOOST, FREE, AUTO, BACK, QUIT = 3, 5, 6, 7, 9, 10      # the number of each line of the menu
BLUE, GREY, AMBER, RED = (34, 128, 196), (112, 120, 132), (214, 138, 20), (205, 52, 52)
FRESH, EVERY, TRIES = 5, 60, 40      # seconds that what the menu says is good for, how often the memory is looked at, and how many times the panel is asked for a place
S = {"used": 0, "total": 0, "colour": BLUE, "busy": False, "opened": -9.0, "looked": -99.0}      # what is known; the rest comes from «look»


# ----------------------------------------------------------------------------------------------------------- the process that comes and goes
def look():
    """What the menu says, as «name=value» ended in zeros."""
    import core
    import memory
    import sensors
    out, lang = memory.usage(), core.language()
    say = lambda **rows: os.write(1, "".join(f"{k}={v}\0" for k, v in rows.items()).encode("utf-8", "surrogateescape"))
    notes = [core.STATE / "undo.json", core.USER / "undo.json", core.STATE / "auto.json", core.USER / "auto.json"]
    done = any(r.get("group") == "boost" and r.get("kind") != "none" for f in notes[:2] for r in core.load(f, []))
    say(used=out["used"], total=out["total"], boost=int(done), auto=int(bool(core.load(notes[2], {}).get("on"))), can=int(core.ROOT_DIR == core.INSTALLED),
        rtl=int(lang == "ar"), notes="\n".join(map(str, notes)), **{k: core.text(k, lang) for k in TEXTS})
    sensors._nv["t"] = time.monotonic()      # asking an NVIDIA card wakes it up: not for this
    say(heat=sensors.warmest() or "")


def do(what, on=""):
    """An order of the menu. It says how it went with a notice of the system."""
    import auto
    import core
    lang, ctx, on = core.language(), core.Ctx(lambda e: None), on == "on"
    try:
        if what == "free":
            note = "au.squeezed", {"size": core.human(core.perform("squeeze", {}, ctx).get("freed") or 0)}
        elif what == "auto":
            core.perform("auto", auto.turn(on), ctx)
            note = "cli.auto.on" if on else "cli.auto.off", {}
        elif what == "boost":
            import optimize  # noqa: F401
            core.perform("resume" if on else "pause", {}, ctx)
            note = "tray.on" if on else "tray.off", {}
        else:
            return 2
    except core.Refused as e:
        if e.key == "err.nothing":      # nothing was paused: what to do is chosen in the window
            _start(window())
        if e.key in ("err.nothing", "err.denied"):      # who says no already knows it
            return 1
        note = e.key, {k: core.human(v) if k in ("size", "free", "need", "have", "best") and isinstance(v, (int, float)) else v for k, v in e.args_.items()}
    except Exception as e:
        note = "err.failed", {"why": str(e)[:160]}
    auto.notify(note[0], lang, **note[1])
    return 0


def window(*page):
    return [sys.executable, "-I", "-B", os.path.join(HERE, "kernice.py"), "open", *page]


def light(python, app):
    """The order that starts the icon. Loaded as a module, Python uses what the installer left compiled: half the memory than reading it as a program."""
    return [str(python), "-I", "-S", "-B", "-c", f"import sys; sys.path.insert(0, {str(app)!r}); import tray; sys.exit(tray.main())"]


def helper(*args):
    return [sys.executable, "-I", "-B", os.path.join(HERE, "tray.py"), *args]


def _start(cmd, listen=False, **env):
    """Starts a program on its own. In Linux and Mac gives (its number, where what it says can be read); in Windows, the program."""
    env = {**os.environ, **env}
    if WIN:
        import subprocess
        return subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE if listen else subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
    null = os.open(os.devnull, os.O_RDWR)
    out, into = os.pipe() if listen else (None, null)
    try:
        return os.posix_spawn(cmd[0], cmd, env, file_actions=[(os.POSIX_SPAWN_DUP2, null, 0), (os.POSIX_SPAWN_DUP2, into, 1), (os.POSIX_SPAWN_DUP2, null, 2)], setpgroup=0), out
    except OSError:
        if listen:
            os.close(out)
        raise
    finally:
        for fd in {null, into}:
            os.close(fd)


# ------------------------------------------------------------------------------------------------------------ what is known and how it is said
def learn(raw):
    """Takes what «look» said. True if it said something."""
    rows = dict(r.split("=", 1) for r in raw.decode("utf-8", "surrogateescape").split("\0") if "=" in r)
    for k, v in rows.items():
        S[k] = int(v) if v.isascii() and v.isdigit() else v
    if rows:
        S.setdefault("heat", "")
        S["looked"], S["stamp"] = time.monotonic(), stamp()
    return bool(rows)


def stamp():
    """When what Kernice wrote down was last changed: if it moves, somebody used the window."""
    out = []
    for f in str(S.get("notes", "")).split("\n"):
        try:
            out.append(os.stat(f).st_mtime_ns)
        except OSError:
            out.append(0)
    return out


def measure():
    """Memory in use, without the help of anybody. True if the colour has changed."""
    if WIN:
        import ctypes
        m = (ctypes.c_ulonglong * 8)(64)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            S["total"], S["used"] = m[1], m[1] - m[2]
    elif not MAC:
        with open("/proc/meminfo", "rb", 0) as f:
            m = {k: int(v.split()[0]) << 10 for k, _, v in (r.partition(b":") for r in f.read(256).splitlines()[:3])}
        S["total"], S["used"] = m[b"MemTotal"], m[b"MemTotal"] - m.get(b"MemAvailable", m[b"MemFree"])
    n, was = percent(), S["colour"]
    S["colour"] = RED if n >= 92 - 3 * (was == RED) else AMBER if n >= 80 - 3 * (was in (AMBER, RED)) else BLUE if S.get("boost", 1) else GREY      # a margin, so that it does not blink
    return S["colour"] != was


def percent():
    return round(S["used"] * 100 / S["total"]) if S["total"] else 0


def title():
    return str(S.get("tray.mem", "")).replace("{n}", str(percent())) + (f" · {S['heat']} °C" if S.get("heat") else "")


def rows():
    """The menu: (number, text or None if it is a line between two groups, marked or None if it cannot be, can be chosen)"""
    free = not S["busy"]
    return [(1, title(), None, False), (2, None, None, False), (OPEN, S.get("tray.open"), None, True), (4, None, None, False), (BOOST, S.get("tray.boost"), bool(S.get("boost")), free), (FREE, S.get("tray.free"), None, free),
            (AUTO, S.get("tray.auto"), bool(S.get("auto")), free and bool(S.get("can"))), (8, None, None, False), (BACK, S.get("tray.back"), None, True), (QUIT, S.get("tray.quit"), None, True)]


def order(n):
    """The program that does what was chosen, or None if there is nothing to do."""
    if n in (OPEN, BACK):
        now = time.monotonic()
        if now - S["opened"] < 3:      # two clicks are one
            return None
        S["opened"] = now
        return window(*(["back"] if n == BACK else []))
    if n in (BOOST, FREE, AUTO) and not S["busy"]:
        return helper("do", *(["free"] if n == FREE else ["boost", "off" if S.get("boost") else "on"] if n == BOOST else ["auto", "off" if S.get("auto") else "on"]))
    return None


def draw(n, colour):
    """The icon, n×n: a disc with the K of Kernice. Red, green, blue and how solid each dot is."""
    out = bytearray()
    for y in range(n):
        for x in range(n):
            a, b, near = (x + 0.5) / n, (y + 0.5) / n, 1.0
            for x1, y1, x2, y2 in ((0.36, 0.28, 0.36, 0.72), (0.42, 0.52, 0.66, 0.29), (0.47, 0.47, 0.67, 0.71)):
                dx, dy = x2 - x1, y2 - y1
                t = max(0.0, min(1.0, ((a - x1) * dx + (b - y1) * dy) / (dx * dx + dy * dy)))
                near = min(near, ((a - x1 - t * dx) ** 2 + (b - y1 - t * dy) ** 2) ** 0.5)
            ink = max(0.0, min(1.0, (0.062 - near) * n + 0.5))
            solid = max(0.0, min(1.0, (0.485 - ((a - 0.5) ** 2 + (b - 0.5) ** 2) ** 0.5) * n + 0.5))
            out += bytes([round(c + (255 - c) * ink) for c in colour] + [round(255 * solid)])
    return bytes(out)


# ----------------------------------------------------------------------------------------------------------------------------------- Linux
SNI, MENU, WATCHER = "org.kde.StatusNotifierItem", "com.canonical.dbusmenu", "org.kde.StatusNotifierWatcher"


def pixmap(n):
    """The icon as the panels want it: how solid goes first."""
    raw = draw(n, S["colour"])
    return n, n, b"".join(raw[i + 3:i + 4] + raw[i:i + 3] for i in range(0, len(raw), 4))


def props(row):
    n, words, mark, can = row
    if words is None:
        return {"type": ("s", "separator")}
    out = {"label": ("s", str(words).replace("_", "__")), "enabled": ("b", can)}      # a single «_» underlines the next letter
    return out if mark is None else {**out, "toggle-type": ("s", "checkmark"), "toggle-state": ("i", int(mark))}


def _linux():
    import select

    import bus
    try:
        b = bus.Bus()
        if b.call("RequestName", "su", [NAME, 4]) != [1]:
            return 0      # there is one already
    except OSError:
        return 0          # no session where an icon could be
    kids, told, drawn, more = {}, {}, {}, {"panel": False, "there": False, "token": "", "tries": 0, "next": 0.0, "end": False, "asks": False}

    def start(cmd, kind=""):
        env = {"XDG_ACTIVATION_TOKEN": more["token"], "DESKTOP_STARTUP_ID": more["token"]} if more["token"] else {}
        more["token"] = ""
        try:
            pid, fd = _start(cmd, bool(kind), **env)
        except OSError:
            return False
        if kind:
            kids[fd] = (pid, kind, time.monotonic(), bytearray())
        return True

    def refresh():
        """The menu is about to be seen: memory now, and the rest as soon as it is known."""
        measure()
        if time.monotonic() - S["looked"] > FRESH and not any(k[1] == "look" for k in kids.values()):
            start(helper("look"), "look")
        tell()

    def tell():
        """Says only what has changed."""
        new = []
        for r in rows():
            p = props(r)
            if told.get(r[0], p) != p:
                new.append((r[0], p))
            told[r[0]] = p
        if new and more["there"]:
            b.emit("/MenuBar", MENU, "ItemsPropertiesUpdated", "a(ia{sv})a(ias)", [new, []])

    def paint():
        if S["colour"] not in drawn:
            drawn.clear()
            drawn[S["colour"]] = [pixmap(24), pixmap(48)]
            if more["there"]:
                b.emit("/StatusNotifierItem", SNI, "NewIcon")
        return drawn[S["colour"]]

    def choose(n):
        if n == QUIT:
            more["end"] = True
        elif cmd := order(n):
            if start(cmd, "do" if n in (BOOST, FREE, AUTO) else "") and n in (BOOST, FREE, AUTO):
                S["busy"] = True
            tell()

    def event(n, kind, _data=None, _when=0):
        if kind == "clicked":
            choose(n)
        elif kind == "opened" and n == 0:
            refresh()

    def about(n):
        more["asks"] = True
        if n == 0:
            refresh()
        return [False]

    def some(names, p):
        return {k: v for k, v in p.items() if not names or k in names}

    def layout(parent, deep, names):
        if parent and parent not in told:
            raise ValueError("no such line")
        kids_ = [] if parent or not deep else [("(ia{sv}av)", (r[0], some(names, props(r)), [])) for r in rows()]
        return [1, (parent, some(names, props(next(r for r in rows() if r[0] == parent)) if parent else {"children-display": ("s", "submenu")}), kids_)]

    def one(n, name):
        return [next((props(r)[name] for r in rows() if r[0] == n and name in props(r)), ("s", ""))]

    def attend(name, _old, new):
        if name == WATCHER:      # the panel came, went or started again
            more.update(panel=bool(new), there=False, tries=0, next=0.0)

    pix = "a(iiay)"
    b.export("/StatusNotifierItem", SNI, {
        "Activate": ("ii", "", lambda x, y: choose(OPEN)), "SecondaryActivate": ("ii", "", lambda x, y: choose(OPEN)), "ContextMenu": ("ii", "", lambda x, y: None), "Scroll": ("is", "", lambda n, way: None),
        "ProvideXdgActivationToken": ("s", "", lambda s: more.update(token=s[:200]))},
        {"Category": ("s", "SystemServices"), "Id": ("s", "kernice"), "Title": ("s", "Kernice"), "Status": ("s", "Active"), "WindowId": ("i", 0), "IconThemePath": ("s", ""), "IconName": ("s", ""), "IconPixmap": (pix, paint),
         "OverlayIconName": ("s", ""), "OverlayIconPixmap": (pix, []), "AttentionIconName": ("s", ""), "AttentionIconPixmap": (pix, []), "AttentionMovieName": ("s", ""),
         "ToolTip": (f"(s{pix}ss)", lambda: ("", [], "Kernice", title())), "ItemIsMenu": ("b", False), "Menu": ("o", "/MenuBar")},
        {"NewTitle": "", "NewIcon": "", "NewToolTip": "", "NewStatus": "s"})
    b.export("/MenuBar", MENU, {
        "GetLayout": ("iias", "u(ia{sv}av)", layout), "GetGroupProperties": ("aias", "a(ia{sv})", lambda ids, names: [[(r[0], some(names, props(r))) for r in rows() if not ids or r[0] in ids]]), "GetProperty": ("is", "v", one),
        "Event": ("isvu", "", event), "EventGroup": ("a(isvu)", "ai", lambda all_: [[event(*e) for e in all_] and []]), "AboutToShow": ("i", "b", about), "AboutToShowGroup": ("ai", "aiai", lambda ids: [[about(n) for n in ids] and [], []])},
        {"Version": ("u", 3), "TextDirection": ("s", lambda: "rtl" if S.get("rtl") else "ltr"), "Status": ("s", "normal"), "IconThemePath": ("as", [])},
        {"ItemsPropertiesUpdated": "a(ia{sv})a(ias)", "LayoutUpdated": "ui", "ItemActivationRequested": "iu"})
    b.export("/", NAME, {"Quit": ("", "", lambda: more.update(end=True))})
    own = f"{SNI}-{os.getpid()}-1"
    b.call("RequestName", "su", [own, 4])
    b.listen(bus.DBUS, "NameOwnerChanged", attend, bus.DBUS, arg0=WATCHER)
    begun = tick = time.monotonic()
    more["panel"] = b.call("NameHasOwner", "s", [WATCHER])[0]
    seen = said = None
    while not more["end"]:
        now = time.monotonic()
        if more["panel"] and not more["there"] and more["tries"] < TRIES and more["next"] <= now:
            more["tries"] += 1
            more["next"] = now + 3
            if "tray.mem" in S:
                measure()
                more["there"] = True      # before asking: what the panel says meanwhile counts more
                try:
                    b.call("RegisterStatusNotifierItem", "s", [own], WATCHER, "/StatusNotifierWatcher", WATCHER)
                    seen = True
                    tell()
                except bus.BusError:
                    more["there"] = False
            elif not any(k[1] == "look" for k in kids.values()):      # nothing is shown before knowing what to say, and in which language
                start(helper("look"), "look")
        if now >= tick:
            tick = now + EVERY
            for fd, (pid, kind, since, _) in list(kids.items()):
                if kind == "look" and now - since > 45:      # it got stuck: there will be another
                    try:
                        if not os.waitpid(pid, os.WNOHANG)[0]:      # still not collected: the number is its own
                            os.kill(pid, 9)
                    except OSError:
                        pass
                    os.close(fd)
                    del kids[fd]
            if not os.path.exists(os.path.join(HERE, "kernice.py")):
                break      # Kernice was taken away: so is its icon
            if more["there"]:
                if measure():
                    paint()
                if S.get("stamp") != stamp():
                    refresh()
                if not more["asks"]:      # this panel does not say when it opens the menu
                    tell()
                if said != percent():
                    said = percent()
                    b.emit("/StatusNotifierItem", SNI, "NewToolTip")
        if more["end"]:      # it was asked while the bus was answering something else
            break
        trying = more["panel"] and not more["there"] and more["tries"] < TRIES
        if not seen and not trying and now - begun > 60:
            break
        ready = select.select([b.sock, *kids], [], [], max(0.0, min(tick, more["next"] if trying else tick, tick if seen else max(begun + 60.5, now + 1)) - time.monotonic()))[0]
        if b.sock in ready:
            b.pump(0)
        for fd in ready:
            if fd in kids:
                kind, got, data = kids[fd][1], kids[fd][3], os.read(fd, 65536)
                got += data
                if not data:
                    os.close(fd)
                    del kids[fd]
                    if kind == "do":
                        S["busy"], S["looked"] = False, -99.0
                        refresh()
                    elif learn(got):
                        more["next"] = 0.0
                        measure()
                        paint()
                        tell()
        try:
            while os.waitpid(-1, os.WNOHANG)[0]:      # those that have ended do not stay as ghosts
                pass
        except ChildProcessError:
            pass
    b.sock.close()
    return 0


# --------------------------------------------------------------------------------------------------------------------------------- Windows
def _api():
    """What is used of Windows, with the type of every value: the same code serves 32 and 64 bits."""
    import ctypes
    from ctypes import wintypes as w

    class Api:
        Proc = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

        class Class(ctypes.Structure):
            _fields_ = [("style", w.UINT), ("proc", ctypes.c_void_p), ("more", ctypes.c_int), ("extra", ctypes.c_int), ("inst", w.HINSTANCE), ("icon", w.HICON), ("cursor", w.HANDLE), ("back", w.HBRUSH), ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]

        class Icon(ctypes.Structure):
            _fields_ = [("size", w.DWORD), ("hwnd", w.HWND), ("id", w.UINT), ("flags", w.UINT), ("message", w.UINT), ("icon", w.HICON), ("tip", w.WCHAR * 128), ("state", w.DWORD), ("mask", w.DWORD), ("info", w.WCHAR * 256),
                        ("version", w.UINT), ("title", w.WCHAR * 64), ("how", w.DWORD), ("guid", ctypes.c_ubyte * 16), ("balloon", w.HICON)]
    Api.ctypes = ctypes      # out of the class: inside, the name would look for itself
    user, kernel, shell = (ctypes.WinDLL(n, use_last_error=True) for n in ("user32", "kernel32", "shell32"))
    P = ctypes.c_void_p
    for dll, name, gives, *takes in (
            (user, "RegisterClassW", w.WORD, P), (user, "CreateWindowExW", w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *[ctypes.c_int] * 4, w.HWND, w.HMENU, w.HINSTANCE, P), (user, "DestroyWindow", w.BOOL, w.HWND),
            (user, "DefWindowProcW", ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM), (user, "GetMessageW", ctypes.c_int, P, w.HWND, w.UINT, w.UINT), (user, "DispatchMessageW", ctypes.c_ssize_t, P),
            (user, "PostQuitMessage", None, ctypes.c_int), (user, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM), (user, "RegisterWindowMessageW", w.UINT, w.LPCWSTR), (user, "SetTimer", P, w.HWND, P, w.UINT, P),
            (user, "KillTimer", w.BOOL, w.HWND, P), (user, "FindWindowW", w.HWND, w.LPCWSTR, w.LPCWSTR), (user, "SetForegroundWindow", w.BOOL, w.HWND), (user, "AllowSetForegroundWindow", w.BOOL, w.DWORD), (user, "GetSystemMetrics", ctypes.c_int, ctypes.c_int),
            (user, "CreatePopupMenu", w.HMENU), (user, "AppendMenuW", w.BOOL, w.HMENU, w.UINT, P, w.LPCWSTR), (user, "DestroyMenu", w.BOOL, w.HMENU), (user, "TrackPopupMenuEx", ctypes.c_int, w.HMENU, w.UINT, ctypes.c_int, ctypes.c_int, w.HWND, P),
            (user, "CreateIconFromResourceEx", w.HICON, ctypes.c_char_p, w.DWORD, w.BOOL, w.DWORD, ctypes.c_int, ctypes.c_int, w.UINT), (user, "DestroyIcon", w.BOOL, w.HICON), (shell, "Shell_NotifyIconW", w.BOOL, w.DWORD, P),
            (kernel, "GetModuleHandleW", w.HMODULE, w.LPCWSTR), (kernel, "CreateMutexW", w.HANDLE, P, w.BOOL, w.LPCWSTR), (kernel, "GetCurrentProcess", w.HANDLE), (kernel, "SetProcessWorkingSetSize", w.BOOL, w.HANDLE, ctypes.c_size_t, ctypes.c_size_t)):
        f = getattr(dll, name)
        f.restype, f.argtypes = gives, takes
        setattr(Api, name, staticmethod(f))

    def aware():
        """The icon and the menu, sharp on any screen: each Windows has its own way to ask for it."""
        for dll, name, value in (("user32", "SetProcessDpiAwarenessContext", P(-4)), ("shcore", "SetProcessDpiAwareness", 2), ("user32", "SetProcessDPIAware", None)):
            try:
                f = getattr(ctypes.WinDLL(dll), name)
                f(value) if value is not None else f()
                return
            except (OSError, AttributeError):
                continue
    Api.aware = staticmethod(aware)
    return Api


def ico(n):
    """The icon as Windows keeps them: from the bottom up, blue first, and an empty mask."""
    raw = draw(n, S["colour"])
    lines = [b"".join(raw[i + 2:i + 3] + raw[i + 1:i + 2] + raw[i:i + 1] + raw[i + 3:i + 4] for i in range(y * n * 4, (y + 1) * n * 4, 4)) for y in range(n)]
    return struct.pack("<IiiHHIIiiII", 40, n, n * 2, 1, 32, 0, 0, 0, 0, 0, 0) + b"".join(reversed(lines)) + bytes((n + 31) // 32 * 4 * n)


def _windows():
    import threading
    a = _api()
    ctypes = a.ctypes
    keep = a.CreateMutexW(None, False, "Local\\" + NAME)      # it lives as long as this does
    if not keep or ctypes.get_last_error() == 183:
        return 0
    a.aware()
    again, inst = a.RegisterWindowMessageW("TaskbarCreated"), a.GetModuleHandleW(None)
    more = {"icon": None, "colour": None, "look": None, "tries": 0, "on": False}

    def note(what):
        size = a.GetSystemMetrics(49) or 16      # the one of the small icons at this scale
        old = None
        if (S["colour"], size) != more["colour"]:
            data = ico(size)
            old, more["icon"], more["colour"] = more["icon"], a.CreateIconFromResourceEx(data, len(data), True, 0x30000, size, size, 0), (S["colour"], size)
        d = a.Icon(size=ctypes.sizeof(a.Icon), hwnd=hwnd, id=1, flags=1 | 2 | 4 | 0x80, message=0x8001, icon=more["icon"], tip=title()[:127])
        d.version = 4 if what == 4 else 0
        good = a.Shell_NotifyIconW(what, ctypes.byref(d))
        if old:
            a.DestroyIcon(old)
        return good

    def show():
        """Puts the icon; when the session starts the bar may still not be there, and it is tried again."""
        if "tray.mem" not in S:
            return
        more["on"] = bool(note(1) or note(0) or note(1))
        more["tries"] += 1
        if more["on"]:
            note(4)
            a.KillTimer(hwnd, 2)
        elif more["tries"] < 30:
            a.SetTimer(hwnd, 2, 2000, None)

    def ask(cmd, kind):
        def wait():
            try:
                p = _start(cmd, kind == "look")
                got = p.communicate(timeout=60 if kind == "look" else None)[0] or b""
            except Exception:      # it took too long, or it could not be started: there will be another
                got = b""
                if kind == "look" and "p" in locals():
                    p.kill()
            if kind == "look":
                learn(got)
            else:
                S["busy"], S["looked"] = False, -99.0
            a.PostMessageW(hwnd, 0x8002, kind != "look", 0)
        t = threading.Thread(target=wait, daemon=True)
        t.start()
        return t

    def refresh():
        t = more["look"]
        if time.monotonic() - S["looked"] > FRESH and not (t and t.is_alive()):
            more["look"] = ask(helper("look"), "look")

    def choose(n):
        if n == QUIT:
            a.DestroyWindow(hwnd)
        elif cmd := order(n):
            if n in (OPEN, BACK):
                a.AllowSetForegroundWindow(0xFFFFFFFF)      # what was asked for with a click may come to the front
                try:
                    _start(cmd)
                except OSError:
                    pass
            else:
                S["busy"] = True
                ask(cmd, "do")

    def menu(x, y):
        refresh()
        if more["look"]:
            more["look"].join(0.4)      # it is nearly always there already: it started when the mouse came
        measure()
        m = a.CreatePopupMenu()
        for n, words, mark, can in rows():
            a.AppendMenuW(m, 0x800 if words is None else (0 if can else 1) | (8 if mark else 0), n, None if words is None else str(words).replace("&", "&&"))
        a.SetForegroundWindow(hwnd)      # without this it does not close when clicking somewhere else
        n = a.TrackPopupMenuEx(m, 0x182 | (8 if a.GetSystemMetrics(40) else 0) | (0x8000 if S.get("rtl") else 0), x, y, hwnd, None)
        a.PostMessageW(hwnd, 0, 0, 0)
        a.DestroyMenu(m)
        choose(n)

    def proc(h, m, wp, lp):
        if m == 0x8001:
            what = lp & 0xFFFF
            if what == 0x7B:
                menu(ctypes.c_short(wp & 0xFFFF).value, ctypes.c_short(wp >> 16 & 0xFFFF).value)
            elif what in (0x400, 0x401):
                choose(OPEN)
            elif what == 0x200:
                refresh()
        elif m == 0x8002:
            measure()
            if wp:
                refresh()
            elif more["on"]:
                note(1)
            else:
                show()
        elif m == 0x113 and wp == 1:
            was = percent()
            if not os.path.exists(os.path.join(HERE, "kernice.py")):
                a.DestroyWindow(h)
            elif measure() or was != percent():
                note(1)
            if S.get("stamp") != stamp():
                refresh()
        elif m in (again, 0x113):
            if m == again:
                more["tries"] = 0
            show()
        elif m in (0x7E, 0x2E0) and more["on"]:
            note(1)      # another screen or another scale: another size
        elif m == 0x10:
            a.DestroyWindow(h)
        elif m == 2 or m == 0x16 and wp:
            note(2)
            a.PostQuitMessage(0)
        else:
            return a.DefWindowProcW(h, m, wp, lp)
        return 0
    hold = a.Proc(proc)
    a.RegisterClassW(ctypes.byref(a.Class(proc=ctypes.cast(hold, ctypes.c_void_p), inst=inst, name=NAME)))
    hwnd = a.CreateWindowExW(0, NAME, "Kernice", 0, 0, 0, 0, 0, None, None, inst, None)      # a real one, never shown: the hidden kind is not told when the bar starts again
    if not hwnd:
        return 1
    refresh()
    a.SetTimer(hwnd, 1, EVERY * 1000, None)
    a.SetProcessWorkingSetSize(a.GetCurrentProcess(), ctypes.c_size_t(-1).value, ctypes.c_size_t(-1).value)
    msg = (ctypes.c_ubyte * 64)()
    while a.GetMessageW(msg, None, 0, 0) > 0:
        a.DispatchMessageW(msg)
    return 0


# ------------------------------------------------------------------------------------------------------------------------------------- mac
def _mac():
    import ctypes
    import fcntl
    home = os.path.join(os.path.expanduser("~"), "Library/Application Support/Kernice")
    os.makedirs(home, 0o700, exist_ok=True)
    keep = os.open(os.path.join(home, "tray.lock"), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(keep, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 0
    objc, P = ctypes.CDLL("/usr/lib/libobjc.dylib"), ctypes.c_void_p
    ctypes.CDLL("/System/Library/Frameworks/AppKit.framework/AppKit")
    for name, gives, *takes in (("objc_getClass", P, ctypes.c_char_p), ("sel_registerName", P, ctypes.c_char_p), ("objc_allocateClassPair", P, P, ctypes.c_char_p, ctypes.c_size_t), ("objc_registerClassPair", None, P),
                                ("class_addMethod", ctypes.c_bool, P, P, P, ctypes.c_char_p)):
        getattr(objc, name).restype, getattr(objc, name).argtypes = gives, takes
    cls, sel, at = (lambda n: objc.objc_getClass(n)), (lambda n: objc.sel_registerName(n)), ctypes.cast(objc.objc_msgSend, P).value

    def msg(to, what, *args, gives=P, takes=()):
        """Each message with its own types: with the general ones, the processors of Apple get it wrong."""
        return ctypes.CFUNCTYPE(gives, P, P, *(takes or [P] * len(args)))(at)(to, sel(what), *args)

    class Size(ctypes.Structure):
        _fields_ = [("w", ctypes.c_double), ("h", ctypes.c_double)]
    text = lambda s: msg(cls(b"NSString"), b"stringWithUTF8String:", str(s or "").encode(), takes=(ctypes.c_char_p,))

    def know(limit):
        """Asks the other process and waits for it: a menu of a Mac is not changed once it is open."""
        import select
        if time.monotonic() - S["looked"] < FRESH:
            return
        try:
            pid, fd = _start(helper("look"), True)
        except OSError:
            return
        got, end = b"", time.monotonic() + limit
        while select.select([fd], [], [], max(0, end - time.monotonic()))[0]:
            data = os.read(fd, 65536)
            got += data
            if not data:
                break
        else:
            os.kill(pid, 9)
        os.close(fd)
        os.waitpid(pid, 0)
        learn(got)

    def paint():
        import zlib
        raw, piece = draw(36, S["colour"]), lambda kind, d: struct.pack(">I", len(d)) + kind + d + struct.pack(">I", zlib.crc32(kind + d))
        png = b"\x89PNG\r\n\x1a\n" + piece(b"IHDR", struct.pack(">IIBBBBB", 36, 36, 8, 6, 0, 0, 0)) + piece(b"IDAT", zlib.compress(b"".join(b"\0" + raw[y * 144:y * 144 + 144] for y in range(36)))) + piece(b"IEND", b"")
        data = msg(cls(b"NSData"), b"dataWithBytes:length:", png, len(png), takes=(ctypes.c_char_p, ctypes.c_size_t))
        image = msg(msg(msg(cls(b"NSImage"), b"alloc"), b"initWithData:", data), b"autorelease")
        msg(image, b"setSize:", Size(18, 18), gives=None, takes=(Size,))
        msg(msg(item, b"button"), b"setImage:", image, gives=None)

    def fill(_self, _cmd, menu):
        know(1.5)
        if measure():
            paint()
        msg(menu, b"removeAllItems", gives=None)
        for n, words, mark, can in rows():
            if words is None:
                msg(menu, b"addItem:", msg(cls(b"NSMenuItem"), b"separatorItem"), gives=None)
                continue
            row = msg(msg(msg(cls(b"NSMenuItem"), b"alloc"), b"initWithTitle:action:keyEquivalent:", text(words), sel(b"chosen:"), text("")), b"autorelease")
            msg(row, b"setTarget:", target, gives=None)
            msg(row, b"setTag:", n, gives=None, takes=(ctypes.c_ssize_t,))
            msg(row, b"setEnabled:", can, gives=None, takes=(ctypes.c_bool,))
            msg(row, b"setState:", int(bool(mark)), gives=None, takes=(ctypes.c_ssize_t,))
            msg(menu, b"addItem:", row, gives=None)

    def chosen(_self, _cmd, row):
        n = msg(row, b"tag", gives=ctypes.c_ssize_t)
        if n == QUIT:
            os._exit(0)      # nothing is half done here: the system takes the icon away
        try:
            while os.waitpid(-1, os.WNOHANG)[0]:
                pass
        except ChildProcessError:
            pass
        if cmd := order(n):
            S["looked"] = -99.0
            _start(cmd)
    proto = ctypes.CFUNCTYPE(None, P, P, P)
    hold = proto(fill), proto(chosen)
    kind = objc.objc_allocateClassPair(cls(b"NSObject"), b"KerniceTray", 0)
    objc.class_addMethod(kind, sel(b"menuNeedsUpdate:"), ctypes.cast(hold[0], P), b"v@:@")
    objc.class_addMethod(kind, sel(b"chosen:"), ctypes.cast(hold[1], P), b"v@:@")
    objc.objc_registerClassPair(kind)
    know(20)
    if "tray.mem" not in S:
        return 1
    measure()
    msg(msg(cls(b"NSAutoreleasePool"), b"alloc"), b"init")
    app = msg(cls(b"NSApplication"), b"sharedApplication")
    msg(app, b"setActivationPolicy:", 1, gives=ctypes.c_bool, takes=(ctypes.c_ssize_t,))      # no icon in the Dock
    target = msg(msg(kind, b"alloc"), b"init")
    item = msg(msg(msg(cls(b"NSStatusBar"), b"systemStatusBar"), b"statusItemWithLength:", -1.0, takes=(ctypes.c_double,)), b"retain")
    menu = msg(msg(cls(b"NSMenu"), b"alloc"), b"initWithTitle:", text("Kernice"))
    msg(menu, b"setAutoenablesItems:", False, gives=None, takes=(ctypes.c_bool,))
    msg(menu, b"setDelegate:", target, gives=None)
    paint()
    msg(item, b"setMenu:", menu, gives=None)
    msg(app, b"run", gives=None)
    return 0


# ------------------------------------------------------------------------------------------------------------------------ starting and ending
def place(on=True):
    """What makes it start with the session, for whoever installs Kernice; nothing is written here. A file: {"kind": "file", "at": where,
    "text": what it says}; in Windows, {"kind": "reg", "at": key, "name": …, "text": value}. With on=False, `text` is None: it is to be removed."""
    import core
    python = os.path.join(os.path.dirname(sys.executable), "pythonw.exe") if WIN else sys.executable if MAC else "/usr/bin/python3"
    words = light(python, core.INSTALLED / "app")
    if WIN:
        return {"kind": "reg", "at": "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run", "name": "Kernice", "text": " ".join([f'"{words[0]}"', *words[1:5], f'"{words[5]}"']) if on else None}
    if MAC:
        words = "".join(f"<string>{x.replace('&', '&amp;').replace('<', '&lt;')}</string>" for x in words)
        text = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>Label</key><string>net.qhero.kernice.tray</string><key>ProgramArguments</key><array>{words}</array>
<key>RunAtLoad</key><true/><key>LimitLoadToSessionType</key><string>Aqua</string><key>ProcessType</key><string>Interactive</string></dict></plist>
"""
        return {"kind": "file", "at": "/Library/LaunchAgents/net.qhero.kernice.tray.plist", "text": text if on else None}
    text = f"""[Desktop Entry]
Type=Application
Name=Kernice
Exec={" ".join(words[:5])} "{words[5]}"
Icon=kernice
Terminal=false
NoDisplay=true
X-GNOME-Autostart-enabled=true
X-GNOME-Autostart-Delay=8
X-KDE-autostart-after=panel
"""
    return {"kind": "file", "at": "/etc/xdg/autostart/kernice.desktop", "text": text if on else None}


def stop():
    """Takes the icon of this user away, if there is one. True if there was."""
    if WIN:
        a = _api()
        hwnd = a.FindWindowW(NAME, None)
        return bool(hwnd and a.PostMessageW(hwnd, 0x10, 0, 0))
    if MAC:
        import core
        return core.ok(["launchctl", "bootout", f"gui/{os.getuid()}/net.qhero.kernice.tray"], 15)
    import bus
    try:
        b = bus.Bus(timeout=2)
        there = b.call("NameHasOwner", "s", [NAME])[0]
        if there:
            b.call("Quit", "", (), NAME, "/", NAME, 3)
        b.sock.close()
        return there
    except OSError:
        return False


def _no():
    """The file that says this person does not want the icon. The place is the folder of the user of core.py, without loading it."""
    home = os.path.expanduser("~")
    base = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local"), "Kernice") if WIN else os.path.join(home, "Library/Application Support/Kernice") if MAC \
        else os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local/share"), "kernice")
    if os.environ.get("KERNICE_STATE") and "core" in sys.modules:      # the tests
        base = str(sys.modules["core"].USER)
    return os.path.join(base, "noicon")


def shown():
    return not os.path.exists(_no())


def switch(on):
    """The icon, yes or no, from now on and for this person alone."""
    if on:
        if not shown():
            os.unlink(_no())
        if MAC:
            import core
            core.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", place()["at"]], 15)
        else:
            _start(light(os.path.join(os.path.dirname(sys.executable), "pythonw.exe") if WIN else sys.executable, HERE))
    else:
        os.makedirs(os.path.dirname(_no()), exist_ok=True)
        open(_no(), "w").close()
        stop()
    return {"on": shown()}


def main(argv=()):
    """Without arguments, the icon: it does not come back until the session ends or somebody chooses to quit."""
    argv = list(argv)
    if argv[:1] == ["look"]:
        look()
        return 0
    if argv[:1] == ["do"] and len(argv) in (2, 3):
        return do(*argv[1:])
    if argv == ["stop"]:
        return 0 if stop() else 1
    if argv:
        return 2
    if not shown():
        return 0
    if "core" in sys.modules:      # it came through «kernice tray», with everything loaded: it starts again with only what it needs
        if WIN:
            _start(light(os.path.join(os.path.dirname(sys.executable), "pythonw.exe"), HERE))
            return 0
        os.execv(sys.executable, light(sys.executable, HERE))  # noqa: S606 — a list, and it is this same Python
    try:
        return _windows() if WIN else _mac() if MAC else _linux()
    except (ConnectionError, KeyboardInterrupt):      # the session is over
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
