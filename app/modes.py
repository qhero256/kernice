# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""How the PC is used now: reading, saving, everyday or at full power. One at a time, and going back to everyday undoes the other.

The charge limit of the battery is of another module and is not touched here. At full power, if the processor gets too hot or the battery
is running out, the automatic part goes back to everyday."""
from __future__ import annotations

import contextlib
import ctypes
import os
import re
import time
from pathlib import Path

import machine
from core import LINUX, MAC, STATE, USER, WIN, Journal, Refused, action, checks, is_admin, journal, load, needs_root, read, run, save, set_sys, tool, undoes, wish

MODES = ("even", "read", "save", "max")
WARM = (1.0, 0.86, 0.68)     # how much of red, green and blue is left: a warm paper, not orange
KELVIN = 3800


def state():
    """{mode, since, light, battery}. The administrator's part and the user's are two files: the newest one is the good one."""
    a, b = load(STATE / "mode.json", {}), load(USER / "mode.json", {})
    now = max((a, b), key=lambda x: x.get("t", 0))
    return {"mode": now.get("mode", "even") if now.get("mode") in MODES else "even", "since": now.get("t", 0), "did": now.get("did", []), "battery": bool(machine.battery()[0])}


# --------------------------------------------------------------------------------------------------------- the light and the notices
def _setting(schema, name, value):
    code, old = run(["gsettings", "get", schema, name], 10)
    if code:
        return False
    if old.strip() != value:
        journal().add("mode", "cmd", {"at": f"{schema} {name}", "back": wish(schema, name, old.strip()), "may_fail": True}, "mode")
        return run(["gsettings", "set", schema, name, value], 10)[0] == 0
    return True


def _kde(write, *rows):
    """(group, key, value)… of the window manager of KDE. It only hears of a change if somebody tells it."""
    reader, loud = write.replace("write", "read"), ["--notify"] if "--notify" in run([write, "--help"], 10)[1] else []
    for group, key, value in rows:
        old = run([reader, "--file", "kwinrc", "--group", group, "--key", key], 10)[1].strip()
        put = [write, *loud, "--file", "kwinrc", "--group", group, "--key", key]
        tell = [] if loud else [["busctl", "--user", "emit", "/kwinrc", "org.kde.kconfig.notify", "ConfigChanged", "a{saay}", "1", group, "1", str(len(key)), *(str(b) for b in key.encode())]]
        journal().add("mode", "many", {"at": f"kwin {group} {key}", "back": [[*put, *([old] if old else ["--delete"])], *tell], "may_fail": True}, "mode")
        for c in ([*put, value], *tell):
            run(c, 10)
    again = ["dbus-send", "--type=method_call", "--dest=org.kde.KWin", "/KWin", "org.kde.KWin.reconfigure"]
    return run(again, 10)[0] == 0


def _gamma():
    """Any other desktop on X11: the table of colours of each screen."""
    if not os.environ.get("DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "wayland" or not tool("xrandr"):
        return False
    done = False
    for name in re.findall(r"^(\S+) connected.*?\d+x\d+\+", run(["xrandr", "--query"], 10)[1], re.M):
        if run(["xrandr", "--output", name, "--gamma", ":".join(map(str, WARM))], 10)[0] == 0:
            journal().add("mode", "cmd", {"at": f"gamma {name}", "back": ["xrandr", "--output", name, "--gamma", "1:1:1"], "may_fail": True}, "mode")
            done = True
    return done


def _light_linux():
    desk = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    if "cinnamon" in desk and tool("gsettings"):
        s = "org.cinnamon.settings-daemon.plugins.color"
        return _setting(s, "night-light-temperature", f"uint32 {KELVIN}") and _setting(s, "night-light-schedule-mode", "'always'") and _setting(s, "night-light-enabled", "true")
    if any(d in desk for d in ("gnome", "unity", "budgie", "pantheon")) and tool("gsettings"):
        s = "org.gnome.settings-daemon.plugins.color"
        rows = (("night-light-temperature", f"uint32 {KELVIN}"), ("night-light-schedule-automatic", "false"), ("night-light-schedule-from", "0.0"), ("night-light-schedule-to", "23.99"), ("night-light-enabled", "true"))
        return all([_setting(s, k, v) for k, v in rows])
    if "kde" in desk:
        write = tool("kwriteconfig6") or tool("kwriteconfig5")
        if write:
            return _kde(write, ("NightColor", "NightTemperature", str(KELVIN)), ("NightColor", "Mode", "Constant"), ("NightColor", "Active", "true"))
    return _gamma()


def _quiet_linux():
    desk = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    if "cinnamon" in desk:
        return _setting("org.cinnamon.desktop.notifications", "display-notifications", "false")
    if any(d in desk for d in ("gnome", "unity", "budgie", "pantheon")):
        return _setting("org.gnome.desktop.notifications", "show-banners", "false")
    if "mate" in desk:
        return _setting("org.mate.NotificationDaemon", "do-not-disturb", "true")
    if "xfce" in desk and tool("xfconf-query"):
        row = ["xfconf-query", "-c", "xfce4-notifyd", "-p", "/do-not-disturb"]
        old = run(row, 10)
        if old[0] == 0 and old[1].strip() == "true":
            return True
        journal().add("mode", "cmd", {"at": "xfce quiet", "back": [*row, "-r"] if old[0] else [*row, "-n", "-t", "bool", "-s", "false"], "may_fail": True}, "mode")
        return run([*row, "-n", "-t", "bool", "-s", "true"], 10)[0] == 0
    return False


RAMP = ctypes.c_ushort * 768


def _screens():
    """The screens Windows is drawing on, each with a handle of its own that is closed after."""
    class Device(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("name", ctypes.c_wchar * 32), ("text", ctypes.c_wchar * 128), ("flags", ctypes.c_ulong), ("id", ctypes.c_wchar * 128), ("key", ctypes.c_wchar * 128)]
    user, gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    gdi.CreateDCW.restype = ctypes.c_void_p
    for i in range(32):
        d = Device(cb=ctypes.sizeof(Device))
        if not user.EnumDisplayDevicesW(None, i, ctypes.byref(d), 0):
            return
        if d.flags & 1:
            dc = gdi.CreateDCW(None, d.name, None, None)
            if dc:
                try:
                    yield d.name, gdi, ctypes.c_void_p(dc)
                finally:
                    gdi.DeleteDC(ctypes.c_void_p(dc))


def warm(old):
    """The same table of colours with the warmth on top. Never on top of itself: `old` is always the one of before."""
    return [min(65535, int(v * WARM[i // 256])) for i, v in enumerate(old)]


def _light_windows():
    done = False
    kept = {r["data"]["at"]: r["data"]["old"] for r in journal().all() if r["kind"] == "ramp"}
    for name, gdi, dc in _screens():
        now = RAMP()
        if not gdi.GetDeviceGammaRamp(dc, ctypes.byref(now)):
            continue
        old = kept.get(name) or list(now)
        journal().add("mode", "ramp", {"at": name, "old": old}, "mode")
        done = bool(gdi.SetDeviceGammaRamp(dc, ctypes.byref(RAMP(*warm(old))))) or done
    return done


@undoes("ramp")
def _ramp(d):
    if WIN and isinstance(d.get("old"), list) and len(d["old"]) == 768:
        for name, gdi, dc in _screens():
            if name == d["at"]:
                gdi.SetDeviceGammaRamp(dc, ctypes.byref(RAMP(*d["old"])))


def _quiet_windows():
    import win
    win.set_reg("mode", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Notifications\Settings", "NOC_GLOBAL_SETTING_TOASTS_ENABLED", 0, group="mode")
    win.set_reg("mode", r"HKCU\Software\Microsoft\Windows\CurrentVersion\PushNotifications", "ToastEnabled", 0, group="mode")
    return True


def _night_shift(on=None):
    """The warm light macOS brings has no order of its own: it is asked for as its settings do. Gives whether it is on, or None."""
    try:
        objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
        ctypes.CDLL("/System/Library/PrivateFrameworks/CoreBrightness.framework/CoreBrightness")
        objc.objc_getClass.restype = objc.sel_registerName.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = objc.sel_registerName.argtypes = [ctypes.c_char_p]

        def send(to, what, *a, types=(), gives=ctypes.c_void_p):
            return ctypes.CFUNCTYPE(gives, ctypes.c_void_p, ctypes.c_void_p, *types)(("objc_msgSend", objc))(to, objc.sel_registerName(what), *a)
        cls = objc.objc_getClass(b"CBBlueLightClient")
        me = send(send(cls, b"alloc"), b"init") if cls else None
        if not me:
            return None
        if on is not None:
            if on:
                send(me, b"setStrength:commit:", 0.6, True, types=(ctypes.c_float, ctypes.c_bool), gives=ctypes.c_bool)
            return bool(send(me, b"setEnabled:", bool(on), types=(ctypes.c_bool,), gives=ctypes.c_bool))
        room = ctypes.create_string_buffer(128)      # the structure starts with two yes/no: working now, turned on
        return room.raw[1] == 1 if send(me, b"getBlueLightStatus:", room, types=(ctypes.c_char_p,), gives=ctypes.c_bool) else None
    except (OSError, AttributeError, TypeError):
        return None


@undoes("nightshift")
def _back_shift(_d):
    _night_shift(False)


def _light_mac():
    if _night_shift() is False:
        journal().add("mode", "nightshift", {"at": "light"}, "mode")
        return bool(_night_shift(True))
    return _night_shift() is True


def _read(did):
    if WIN:
        light, quiet = _light_windows(), _quiet_windows()
    elif MAC:
        light, quiet = _light_mac(), False
    else:
        light, quiet = _light_linux(), _quiet_linux()
    did += ["md.light"] if light else ["md.nolight"]
    did += ["md.quiet"] if quiet else ["md.noquiet"]


# ------------------------------------------------------------------------------------------------------------------- power
def _chip(want, board):
    """What the processor and the board of this PC let choose, by their own names and only if they offer it."""
    done = False
    for p in Path("/sys/devices/system/cpu/cpufreq").glob("policy*"):
        if want in read(p / "energy_performance_available_preferences").split():
            done = set_sys("mode", str(p / "energy_performance_preference"), want, "mode") or done
    offers = read("/sys/firmware/acpi/platform_profile_choices").split()
    pick = next((b for b in board if b in offers), None)
    return bool(pick) and set_sys("mode", "/sys/firmware/acpi/platform_profile", pick, "mode") or done


def _dim():
    """The screen is what spends the most in a laptop: down to 60 %, never up."""
    done = False
    for p in Path("/sys/class/backlight").glob("*"):
        now, top = read(p / "brightness"), read(p / "max_brightness")
        if now.isdigit() and top.isdigit() and int(now) > int(top) * 0.6:
            done = set_sys("mode", str(p / "brightness"), int(int(top) * 0.6), "mode") or done
    return done


SAVER = ("de830923-a562-41af-a086-e3a2c6bad2da", "e69653ca-cf7f-4f05-aa73-cb833fa90ad4")      # the battery saver, and from what charge it works


def _windows_saver():
    """The saver Windows has works from a charge that can be chosen: from 100 %, it is always on when it is not plugged in."""
    plan = re.search(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", run(["powercfg", "/getactivescheme"], 15)[1], re.I)
    got = re.findall(r"0x([0-9a-f]{8})", run(["powercfg", "/q", "SCHEME_CURRENT", *SAVER], 15)[1], re.I)
    if not plan or not got or int(got[-1], 16) > 100:
        return False
    head = ["powercfg", "/setdcvalueindex", plan[0], *SAVER]
    journal().add("mode", "many", {"at": "saver", "back": [[*head, str(int(got[-1], 16))], ["powercfg", "/setactive", plan[0]]], "may_fail": True}, "mode")
    return run([*head, "100"], 15)[0] == 0 and run(["powercfg", "/setactive", "SCHEME_CURRENT"], 15)[0] == 0


def _changes():
    return sum(r["group"] == "mode" for r in journal().all())


def _save(did):
    import auto
    battery = machine.battery()[0]
    n = _changes()
    auto.saver("mode")
    more = _chip("power", ("low-power", "quiet", "cool")) if LINUX else _windows_saver() if WIN and battery else False
    if more or _changes() > n:
        did.append("md.saving")
    if LINUX and battery and _dim():
        did.append("md.dim")


def _mac_full():
    """The Macs that have a high power mode say so in their list; in the others, low power is turned off."""
    from tweaks import pmset
    pmset("mode", "mode", [("powermode", "2"), ("lowpowermode", "0")])


def _max(did):
    import games
    n = _changes()
    _mac_full() if MAC else games.full("mode")
    if LINUX and not tool("powerprofilesctl"):
        _chip("performance", ("performance",))
    if _changes() > n:
        did.append("md.full")


def _note(mode, did):
    folder = STATE if is_admin() else USER
    folder.mkdir(parents=True, exist_ok=True)
    save(folder / "mode.json", {"mode": mode, "t": time.time(), "did": did})


@action("mode", "root")
def _mode_root(_ctx, args):
    to, did = args["to"], []
    journal().undo("mode")
    if to == "save":
        _save(did)
    elif to == "max":
        _max(did)
    if to in ("save", "max") and not did:
        did.append("md.already")
    _note(to, did)
    with contextlib.suppress(OSError):
        if to != "even" and (STATE / "next").exists():
            (STATE / "next").write_text("0\n")      # the automatic part looks after the battery and the heat from now on, and not in an hour
    return {"did": did}


@action("mode", "user")
def _mode_user(_ctx, args):
    to, did = args["to"], []
    journal().undo("mode")
    if to == "read":
        _read(did)
        if did == ["md.nolight", "md.noquiet"]:
            journal().undo("mode")      # half of it could be there
            _note("even", [])
            raise Refused("err.nolight")
    if to == "read" or not _in_root(args):
        _note(to, did)
    return {"did": did, "mode": to}


def _in_root(args):
    return args.get("to") in ("save", "max") or any(r["group"] == "mode" for r in Journal(STATE / "undo.json").all()) or load(STATE / "mode.json", {}).get("mode") in ("save", "max")


def _low():
    """What is left in the battery, if the PC runs on it and it is 20 % or less."""
    if not machine.battery()[1]:
        return None
    import sensors
    pct = (sensors.live().get("battery") or {}).get("pct")
    return pct if pct is not None and pct <= 20 else None


def _fine(args):
    if args.get("to") not in MODES:
        raise Refused("err.unknown")
    import auto
    if auto.root_busy():
        raise Refused("err.gameon")
    if args["to"] == "max" and _low() is not None:
        raise Refused("err.lowbattery", n=_low())


needs_root("mode", _in_root)
checks("mode", _fine)


# --------------------------------------------------------------------------------------------------------------- the automatic look
def tick():
    """The administrator's: at full power, hot twice in a row or with the battery at 20 %, back to everyday. Gives why, or None."""
    f = STATE / "mode.json"
    data = load(f, {})
    if data.get("mode") != "max":
        return None
    why = "au.modelow" if _low() is not None else None
    if not why:
        import sensors
        hot = any(t["state"] == "hot" and t["part"] in ("cpu", "gpu") for t in sensors.live()["temps"])
        if hot and data.get("hot"):
            why = "au.modehot"
        elif hot != bool(data.get("hot")):
            save(f, dict(data, hot=hot))
    if why:
        _mode_root(None, {"to": "even"})
    return why


def again():
    """The user's: Windows forgets the warm light when the PC sleeps or a screen changes, so it is put again."""
    if WIN and load(USER / "mode.json", {}).get("mode") == "read" and state()["mode"] == "read":
        _light_windows()


def off():
    """For «as it was before»: what was written down goes with the journal; this only forgets the choice."""
    for folder in (STATE, USER):
        with contextlib.suppress(OSError):
            (folder / "mode.json").unlink()
