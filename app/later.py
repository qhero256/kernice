# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The process that waits for the moment to turn the PC off (or sleep, restart, lock…). What is programmed is in power.py.

It loads nothing of Kernice until the last minute and sleeps nearly all the time: every quarter of a minute it looks whether it is still
wanted (power.json carries its number; if it does not, somebody cancelled or programmed another) and how much is left.

Limits: an hour that went by while the PC was asleep is not made up for later than 15 minutes; «nobody is here» is not known in Linux
with Wayland outside GNOME and Cinnamon; a program that goes on in the background when its window is closed is still open."""
import os
import sys
import time

WIN, MAC = os.name == "nt", sys.platform == "darwin"
MINUTE, LAST, TICK, LATE, SLOW = 60, 60, 15, 900, 20 << 10      # seconds: a minute, the notice, between looks, too late; and bytes a second: nothing is being downloaded


def awake():
    """Seconds this PC has been awake since it was turned on: neither the time asleep nor a change of the clock count."""
    if not WIN:
        return time.monotonic()
    import ctypes
    t = ctypes.c_ulonglong()
    ctypes.windll.kernel32.QueryUnbiasedInterruptTime(ctypes.byref(t))
    return t.value / 1e7


def hold(path, n):
    """Takes the byte `n` of a file while this process lives; None if another has it. It is how it is known that who waits is still there."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0), 0o600)
    try:
        if WIN:
            import msvcrt
            os.lseek(fd, n, 0)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB, 1, n)
        return fd
    except OSError:
        os.close(fd)
        return None


# --------------------------------------------------------------------------------------- how much is left: seconds, or None if it went by
def due(clock, since, now=None):
    """The first time after `since` that the clock says «HH:MM». If it is more than a day away, the clock was wrong and it is worked out again."""
    now, (h, m) = time.time() if now is None else now, map(int, clock.split(":"))
    for start in (since, now):
        t = time.localtime(start)
        when = next((x for x in (time.mktime((t[0], t[1], t[2] + day, h, m, 0, 0, 0, -1)) for day in (0, 1)) if x > start), start + 86400)
        if when - now < 90000:
            break
    return when


def at(clock, _pids):
    since = time.time()

    def left():
        n = due(clock, since) - time.time()
        return n if n > -LATE else None
    return left


def after(minutes, _pids):
    end = awake() + int(minutes) * MINUTE
    return lambda: end - awake()


def idle(minutes, _pids):
    quiet = still()
    if not quiet:
        return None
    s = {"base": -1e9, "asked": -1e9}

    def left():
        n = int(minutes) * MINUTE - min(quiet(), awake() - s["base"])
        if n <= LAST and awake() - s["asked"] >= TICK:
            s["asked"] = awake()
            if playing():
                s["base"] = awake()      # it counts from when the film ends
                return int(minutes) * MINUTE
        return n
    return left


def net_quiet(minutes, _pids):
    s = {"n": traffic(), "t": awake(), "since": awake()}

    def left():
        now = awake()
        if now - s["t"] >= min(TICK, 10):
            new = traffic()
            most = max((((new[k] - n) % 2**32 if WIN else new[k] - n) for k, n in s["n"].items() if k in new), default=0)
            if not new or not s["n"] or most / (now - s["t"]) >= SLOW or any(new.get(k, 0) < n for k, n in s["n"].items() if not WIN):
                s["since"] = now      # without a connection nothing has finished: it was cut
            s.update(n=new, t=now)
        return int(minutes) * MINUTE - (now - s["since"])
    return left


def closes(name, pids):
    s = {"alive": watch(pids), "gone": None}
    if not s["alive"]:
        return None

    def left():
        if s["gone"] is None:
            s["alive"] = [f for f in s["alive"] if f()]
            if not s["alive"] and name:      # was it opened again, or has it left another of its own?
                import power
                s["alive"] = watch(power.pids(name))
            if s["alive"]:
                return 1e9
            s["gone"] = awake()
        return LAST - (awake() - s["gone"])
    return left


WAITS = {"at": at, "in": after, "idle": idle, "net_quiet": net_quiet, "closes": closes}


# ------------------------------------------------------------------------------------------------------------------ what the PC is doing
def watch(pids):
    """For each process that is there, a function that says whether it still is. Another one with the same number does not count."""
    return [f for f in map(_watch, map(int, pids)) if f and f()]


def _watch(pid):
    if WIN:
        import ctypes
        from ctypes import wintypes as w
        k = ctypes.WinDLL("kernel32")
        k.OpenProcess.restype, k.OpenProcess.argtypes, k.WaitForSingleObject.argtypes = w.HANDLE, [w.DWORD, w.BOOL, w.DWORD], [w.HANDLE, w.DWORD]
        h = k.OpenProcess(0x100000, False, pid)      # while it is held, Windows does not give its number to another
        return h and (lambda: k.WaitForSingleObject(h, 0) == 0x102)
    if MAC:
        def there():
            try:
                os.kill(pid, 0)      # 0 does nothing: it only asks
                return True
            except OSError as e:
                return isinstance(e, PermissionError)
        return there

    def born():
        try:
            with open(f"/proc/{pid}/stat", "rb") as f:
                rest = f.read().rpartition(b")")[2].split()
            return rest[19] if rest[0] not in (b"Z", b"X") else None
        except (OSError, IndexError):
            return None
    first = born()
    return first and (lambda: born() == first)


def traffic():
    """Bytes that have gone through each connection that is up. Several can be the same one seen twice (a VPN over a cable): they are not added."""
    if WIN:
        import ctypes
        import struct
        size, f = ctypes.c_ulong(0), ctypes.WinDLL("iphlpapi").GetIfTable
        f.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
        f(None, ctypes.byref(size), 0)
        buf = ctypes.create_string_buffer(size.value + 8600)
        size.value += 8600      # one may appear between the two
        if f(buf, ctypes.byref(size), 0):
            return {}
        rows = [struct.unpack_from("<2I24xI4xI20xI", buf, 516 + i) for i in range(0, 860 * struct.unpack_from("<I", buf)[0], 860)]
        return {i: down + up for i, kind, state, down, up in rows if kind != 24 and state >= 4}
    if MAC:
        import subprocess
        out = {}
        for r in subprocess.run(["/usr/sbin/netstat", "-ibn"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False).stdout.decode("ascii", "replace").splitlines():
            r = r.split()
            if len(r) >= 10 and r[2].startswith("<Link#") and not r[0].startswith("lo"):
                r = r if len(r) > 10 else [*r[:3], "", *r[3:]]      # a card without an address leaves its column empty
                out[r[0]] = int(r[6]) + int(r[9])
        return out
    base, out = "/sys/class/net/", {}
    for name in os.listdir(base):
        try:
            if name != "lo" and _word(base + name + "/operstate") in (b"up", b"unknown"):
                out[name] = sum(int(_word(f"{base}{name}/statistics/{x}_bytes")) for x in ("rx", "tx"))
        except (OSError, ValueError):
            continue
    real = {k: v for k, v in out.items() if os.path.exists(f"{base}{k}/device")}
    return real or out


def _word(path):
    with open(path, "rb") as f:
        return f.read(64).strip()


def still():
    """A function that says how many seconds nobody has touched the PC, or None if this PC does not tell."""
    if WIN:
        import ctypes
        last, user, tick = (ctypes.c_uint32 * 2)(8), ctypes.windll.user32, ctypes.windll.kernel32.GetTickCount
        tick.restype = ctypes.c_uint32
        return lambda: (tick() - last[1]) % 2**32 / 1000 if user.GetLastInputInfo(ctypes.byref(last)) else 0
    if MAC:
        import ctypes
        f = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices").CGEventSourceSecondsSinceLastEventType
        f.restype, f.argtypes = ctypes.c_double, [ctypes.c_int32, ctypes.c_uint32]
        return lambda: f(0, 0xFFFFFFFF)
    import bus
    for desk in ("org.gnome.Mutter", "org.cinnamon.Muffin"):
        b = None
        try:
            b = bus.Bus()
            ask = lambda b=b, name=desk + ".IdleMonitor", path="/" + desk.replace(".", "/") + "/IdleMonitor/Core": b.call("GetIdletime", "", (), name, path, name, 3)[0] / 1000
            ask()
        except (OSError, LookupError, TypeError):
            if b:
                b.sock.close()
            continue

        def quiet():
            try:
                return ask()
            except bus.BusError:      # the desktop is starting again
                return 0
        return quiet
    if os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        return _x11()
    return None


def _x11():
    import ctypes
    P, long = ctypes.c_void_p, ctypes.c_ulong

    class Info(ctypes.Structure):
        _fields_ = [("window", long), ("state", ctypes.c_int), ("kind", ctypes.c_int), ("since", long), ("idle", long), ("mask", long)]
    try:
        x, s = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXss.so.1")
        x.XOpenDisplay.restype, x.XOpenDisplay.argtypes = P, [ctypes.c_char_p]
        x.XDefaultRootWindow.restype, x.XDefaultRootWindow.argtypes = long, [P]
        s.XScreenSaverQueryInfo.restype, s.XScreenSaverQueryInfo.argtypes = ctypes.c_int, [P, long, P]
        s.XScreenSaverQueryExtension.argtypes = [P, P, P]
        screen, a, b, info = x.XOpenDisplay(None), ctypes.c_int(), ctypes.c_int(), Info()
        if not screen or not s.XScreenSaverQueryExtension(screen, ctypes.byref(a), ctypes.byref(b)):
            return None
    except (OSError, AttributeError):
        return None
    root = x.XDefaultRootWindow(screen)
    return lambda: info.idle / 1000 if s.XScreenSaverQueryInfo(screen, root, ctypes.byref(info)) else 0


def playing():
    """Whether some program asks for the screen to stay on: a film, a call, a presentation. It is as if somebody were there."""
    if WIN:
        import ctypes
        n, f = ctypes.c_ulong(0), ctypes.WinDLL("powrprof").CallNtPowerInformation
        f.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong]
        return f(16, None, 0, ctypes.byref(n), 4) == 0 and bool(n.value & 2)
    if MAC:
        import subprocess
        out = subprocess.run(["/usr/bin/pmset", "-g", "assertions"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False).stdout.split(b"\n")
        return any(r.split() == [b"PreventUserIdleDisplaySleep", b"1"] for r in out)
    import bus
    desk, energy, login = "org.gnome.SessionManager", "org.freedesktop.PowerManagement", "org.freedesktop.login1"
    for where, name, path, iface, member, takes, args in (
            ("session", desk, "/org/gnome/SessionManager", desk, "IsInhibited", "u", [8]), ("session", energy, "/org/freedesktop/PowerManagement/Inhibit", energy + ".Inhibit", "HasInhibit", "", []),
            ("system", login, "/org/freedesktop/login1", bus.DBUS + ".Properties", "Get", "ss", [login + ".Manager", "BlockInhibited"])):
        try:
            b = bus.Bus(where)
            got = b.call(member, takes, args, name, path, iface, 3)[0]
            b.sock.close()
        except (OSError, LookupError):
            continue
        if got is True or isinstance(got, tuple) and "idle" in str(got[1]).split(":"):
            return True
    return False


# ------------------------------------------------------------------------------------------------------------------------------ the wait
def _doomed():
    """In Windows, whether this process would be closed together with who started it."""
    if not WIN:
        return False
    import ctypes
    f, info = ctypes.WinDLL("kernel32").QueryInformationJobObject, (ctypes.c_uint32 * (36 if sys.maxsize > 2**32 else 28))()
    f.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
    return bool(f(None, 9, info, ctypes.sizeof(info), None) and info[4] & 0x2000)


def main(argv):
    """folder, number, what, when, value and the processes to look at. It says «ready», and only stays if it is told «go»."""
    folder, token, what, kind, value, *pids = argv
    path, left = os.path.join(folder, "power.json"), WAITS[kind](value, pids)
    keep = hold(os.path.join(folder, "power.run"), int(token))
    if left is None or keep is None or _doomed():
        return 1
    os.write(1, b"ready\n")
    if os.read(0, 2) != b"go":
        return 1
    for fd in (0, 1):
        os.close(fd)
        os.open(os.devnull, os.O_RDWR)
    try:
        _wait(path, token, what, left)
    except ConnectionError:      # the session is over
        pass
    return 0


def _wait(path, token, what, left):
    seen, notice, begun = None, None, 0.0
    try:
        while True:
            try:
                s = os.stat(path)
                if (s.st_mtime_ns, s.st_ino, s.st_size) != seen:
                    seen = s.st_mtime_ns, s.st_ino, s.st_size
                    with open(path, "rb") as f:
                        if f'"{token}"'.encode() not in f.read(65536):
                            return
            except OSError:      # it was cancelled
                return
            n = left()
            if n is not None and n > LAST:
                if notice:      # somebody came back, or it began to download again
                    import power
                    notice[1]()
                    notice = None
                    power.mark(token, None)
                time.sleep(min(TICK, n - LAST))
                continue
            import power
            if n is None:
                return power.finish(token, None)
            if not notice:
                notice, begun = power.warn(what), awake()
                power.mark(token, begun + LAST)
            n = max(n, begun + LAST - awake())      # if it was asleep in the middle, the minute is whole again
            if n <= 0:
                notice[1]()
                notice = None
                return power.finish(token, what)
            if notice[0](min(1, n)):
                return power.cancel(token)
    finally:
        if notice:
            notice[1]()
