# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The devices that always fail: sound, microphone, camera, Bluetooth, printer, USB, screens, wifi and keyboard. For each one, first it looks at why
it does not work, then it fixes that reason alone, from the lightest cure to the heaviest, and looks again. Nothing is formatted or erased here."""
from __future__ import annotations

import contextlib
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import core
from core import MAC, WIN, Refused, action, journal, needs_root, ps, psj, read, run, tool

KINDS = ("sound", "mic", "camera", "bluetooth", "printer", "usb", "screen", "wifi", "keys")
CURES = {}       # name → (side, function); the faults carry the name of their cure


def cure(name, side="user"):
    def put(f):
        CURES[name] = (side, f)
        return f
    return put


def fault(key, how="", **a):
    """how: the cure; none if it is up to the person (a cable, a switch, a decision about their privacy)."""
    return {"k": f"dv.{key}", "a": a, "cure": how}


# ------------------------------------------------------------------------------------------------------------------------------ Linux
def _rfkill(kind):
    """soft: a program turned it off; hard: a key or a switch of the PC."""
    for d in Path("/sys/class/rfkill").glob("rfkill*"):
        if read(d / "type") == kind:
            if read(d / "hard") == "1":
                return [fault("switch")]
            if read(d / "soft") == "1":
                return [fault("off", "unblock", kind=kind)]
    return []


def _unit(name, user=False):
    s = run(["systemctl", *(["--user"] if user else []), "show", name, "-p", "LoadState,ActiveState,UnitFileState"], 10)[1]
    return dict(x.split("=", 1) for x in s.splitlines() if "=" in x)


def _pa(*a, env=None):
    """The sound belongs to the session of the person: whoever looks as the administrator asks in their name, or would see it as stopped."""
    head = []
    if hasattr(os, "geteuid") and not os.geteuid() and core.who()[0]:
        import pwd
        uid = core.who()[0]
        head = ["runuser", "-u", pwd.getpwuid(uid).pw_name, "--", "env", f"XDG_RUNTIME_DIR=/run/user/{uid}"]
    return run([*head, "pactl", *a], 10, env=env)


def _pactl(what):
    t = _pa("-f", "json", "list", what)[1]
    with contextlib.suppress(ValueError):      # it mixes warnings about names it cannot write with the list
        return json.loads(t[t.index("["):] if not t.startswith("[") else t)
    return []


def _linux_sound(what="sinks"):
    if not tool("pactl"):
        return [fault("nosound")] if not Path("/proc/asound/card0").exists() else []
    if _pa("info")[0]:
        return [fault("stopped", "sound_server")]
    rows = [s for s in _pactl(what) if ".monitor" not in s.get("name", "")]
    real = [s for s in rows if "auto_null" not in s["name"]]
    if not real:
        off = [c for c in _pactl("cards") if c.get("active_profile") == "off"]
        if off:
            return [fault("cardoff", "sound_profile", card=off[0]["name"])]
        return [fault("nomic" if what == "sources" else "nocard", "" if what == "sources" else "sound_card")]
    main = re.search(rf"^Default {'Sink' if what == 'sinks' else 'Source'}: (.+)$", _pa("info")[1], re.M)
    now = next((s for s in real if main and s["name"] == main[1]), None)

    def plugged(s):
        ports = s.get("ports") or []
        return not ports or any(p.get("name") == s.get("active_port") and p.get("availability") != "not available" for p in ports)
    out = []
    better = next((s for s in real if plugged(s)), None)
    if better and (not now or not plugged(now)):
        out.append(fault("wrong", "sound_main", kind=what, name=better["name"], to=better.get("description", "")))
        now = better
    if now and now.get("mute"):
        out.append(fault("mute", "sound_open", kind=what, name=now["name"]))
    if now:
        loud = [int(m[1]) for v in (now.get("volume") or {}).values() if (m := re.match(r"(\d+)%", str(v.get("value_percent", ""))))]
        if loud and max(loud) < 10:
            out.append(fault("low", "sound_open", kind=what, name=now["name"], n=max(loud)))
    return out


@cure("sound_server")
def _(_a):
    for n in ("pipewire", "pipewire-pulse", "wireplumber", "pulseaudio"):
        if _unit(f"{n}.service", True).get("LoadState") == "loaded":
            run(["systemctl", "--user", "reset-failed", f"{n}.service"], 10)
            run(["systemctl", "--user", "restart", f"{n}.service"], 30)
    time.sleep(2)


@cure("sound_main")
def _(a):
    run(["pactl", f"set-default-{a['kind'][:-1]}", a["name"]], 10)


@cure("sound_open")
def _(a):
    one = a["kind"][:-1]
    run(["pactl", f"set-{one}-mute", a["name"], "0"], 10)
    if a.get("n") is not None:
        run(["pactl", f"set-{one}-volume", a["name"], "50%"], 10)


@cure("sound_profile")
def _(a):
    c = next((c for c in _pactl("cards") if c["name"] == a["card"]), None)
    best = sorted(((p.get("priority", 0), n) for n, p in (c or {}).get("profiles", {}).items() if n != "off" and p.get("available", True)), reverse=True)
    if best:
        run(["pactl", "set-card-profile", a["card"], best[0][1]], 10)


@cure("sound_card", "root")
def _(_a):
    """The card is there and nobody speaks to it: its default levels, and look for it again."""
    if tool("alsactl"):
        run(["alsactl", "init"], 30)
    run(["udevadm", "trigger", "--subsystem-match=sound"], 30)


@cure("unblock", "root")
def _(a):
    run(["rfkill", "unblock", a["kind"]], 10)


@cure("unit", "root")
def _(a):
    if a["name"] in ("bluetooth.service", "cups.service", "NetworkManager.service"):
        run(["systemctl", "reset-failed", a["name"]], 10)
        run(["systemctl", "restart", a["name"]], 60)


@cure("module", "root")
def _(a):
    """Lets go of the device and takes it again, like unplugging it and plugging it in."""
    if a["name"] in ("btusb", "uvcvideo") and Path("/sys/module", a["name"]).is_dir():
        run(["modprobe", "-r", a["name"]], 20)
        run(["modprobe", a["name"]], 20)
        time.sleep(3)


def _firmware(word):
    t = run(["journalctl", "-k", "-b", "--no-pager", "-o", "cat", "-g", "firmware.*(fail|not found|No such)"], 15)[1]
    m = next((x for x in t.splitlines() if re.search(word, x, re.I)), "")
    return [fault("firmware", why=m[:120])] if m else []


def _linux(kind):
    if kind in ("sound", "mic"):
        return _linux_sound("sinks" if kind == "sound" else "sources")
    if kind == "bluetooth":
        if not list(Path("/sys/class/bluetooth").glob("hci*")):
            return _rfkill("bluetooth") or _firmware(r"bluetooth|btusb|intel/ibt|rtl_bt|qca|BCM") or [fault("none")]
        out = _rfkill("bluetooth")
        u = _unit("bluetooth.service")
        if u.get("LoadState") == "loaded" and u.get("ActiveState") != "active":
            out.append(fault("stopped", "unit", name="bluetooth.service"))
        elif not out and "Powered: no" in run(["bluetoothctl", "show"], 10)[1]:
            out.append(fault("off", "bt_on"))
        return out
    if kind == "wifi":
        if not list(Path("/sys/class/net").glob("*/wireless")) and not list(Path("/sys/class/net").glob("*/phy80211")):
            return _rfkill("wlan") or _firmware(r"iwlwifi|ath|rtw|rtl|brcm|mt7") or [fault("none")]
        out = _rfkill("wlan")
        if tool("nmcli") and run(["nmcli", "radio", "wifi"], 10)[1].strip() == "disabled" and not out:
            out.append(fault("off", "wifi_on"))
        return out
    if kind == "printer":
        if not tool("lpstat"):
            return [fault("none")]
        out = []
        u = _unit("cups.service")
        if u and u.get("ActiveState") != "active" and _unit("cups.socket").get("ActiveState") != "active":      # without systemd there is nobody to ask
            return [fault("stopped", "unit", name="cups.service")]
        t = run(["lpstat", "-p"], 15)[1]
        if not t.strip() or "No destinations" in t:
            return [fault("noprinter")]
        out += [fault("paused", "print_on", name=m) for m in re.findall(r"^printer (\S+) disabled", t, re.M)]
        jobs = _stuck()
        return ([fault("queue", "print_clear", n=len(jobs))] if jobs else []) + out      # first: with the printer on again, the old papers would come out
    if kind == "camera":
        if not list(Path("/dev").glob("video*")):
            return [fault("nocam", "module", name="uvcvideo")] if "Video" in run(["lsusb", "-v"], 15)[1] else [fault("none")]
        used = run(["fuser", *map(str, Path("/dev").glob("video*"))], 10)[1] if tool("fuser") else ""
        names = {read(f"/proc/{p}/comm") for p in re.findall(r"\s(\d+)[a-zA-Z]*\b", used)} - {"pipewire", "wireplumber", ""}      # «1234m»: the one that is recording
        return [fault("used", name=", ".join(sorted(names)))] if names else []
    if kind == "usb":
        t = run(["journalctl", "-k", "--since", "-1 day", "--no-pager", "-o", "cat", "-g", r"usb .*(descriptor read|not accepting address|unable to enumerate|over-current|disabled by hub)"], 15)[1]
        out = [fault("usbbad", n=len(t.splitlines()))] if t.strip() and "No entries" not in t else []
        import disks
        for d in disks.listing():
            for p in d["parts"] if d["usb"] else ():
                if not p["at"] and p["fs"]:
                    out.append(fault("notopen", "mount", id=p["id"], name=p["label"] or d["name"]))
            if d["usb"] and not d["parts"]:
                out.append(fault("nofiles", name=d["name"]))
        return out
    if kind == "screen":
        if not os.environ.get("DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "wayland" or not tool("xrandr"):
            return []
        t = run(["xrandr", "--query"], 10)[1]
        shut = any("closed" in read(f) for f in Path("/proc/acpi/button/lid").glob("*/state"))      # with the lid down, its own screen has to be off
        return [fault("dark", "screen_on", name=m) for m in re.findall(r"^(\S+) connected (?!primary|\d+x)", t, re.M) if not (shut and m.startswith(("eDP", "LVDS", "DSI")))]
    if kind == "keys":
        schema = "org.gnome.desktop.a11y.keyboard" if "gnome" in os.environ.get("XDG_CURRENT_DESKTOP", "").lower() else "org.cinnamon.desktop.a11y.keyboard"
        return [fault("slowkeys", "keys_normal", schema=schema, name=n) for n in ("slowkeys-enable", "bouncekeys-enable") if run(["gsettings", "get", schema, n], 5)[1].strip() == "true"] if tool("gsettings") else []
    return []


@cure("bt_on")
def _(_a):
    run(["bluetoothctl", "power", "on"], 15)


@cure("wifi_on")
def _(_a):
    run(["nmcli", "radio", "wifi", "on"], 15)


@cure("print_on", "root")
def _(a):
    if WIN:
        if a["name"].isprintable() and len(a["name"]) <= 220:
            ps("$p=Get-CimInstance Win32_Printer | Where-Object { $_.Name -eq $env:K_N } | Select-Object -First 1; if($p){ if($p.WorkOffline){ Set-CimInstance -InputObject $p -Property @{WorkOffline=$false} }; "
               "Invoke-CimMethod -InputObject $p -MethodName Resume | Out-Null }", 60, K_N=a["name"])
    elif re.fullmatch(r"[\w.+-]{1,100}", a["name"]):
        run(["cupsaccept", a["name"]], 15)
        run(["cupsenable", a["name"]], 15)


# In Windows: with an error, without connection, without paper, blocked or waiting for somebody; being taken out and still there; or half an hour there.
STUCK = "@(Get-CimInstance Win32_PrintJob | Where-Object { $m = ((Get-Date) - $_.TimeSubmitted).TotalMinutes; ($_.StatusMask -band 1634) -or (($_.StatusMask -band 4) -and $m -gt 2) -or $m -gt 30 })"
# It asks for them to be taken out and waits for it: Windows says yes at once, and they may stay there «Deleting» for good.
TAKE = f"$s = @({STUCK} | ForEach-Object {{ $_.JobId }}); {STUCK} | Remove-CimInstance -ErrorAction SilentlyContinue; foreach ($i in 1..8) {{ Start-Sleep 1; $l = @(Get-CimInstance Win32_PrintJob | Where-Object {{ $s -contains $_.JobId }} | ForEach-Object {{ $_.JobId }}); if (!$l) {{ break }} }}; 'left:' + ($l -join ',')"
STILL = "Start-Sleep 3; 'left:' + (@(Get-CimInstance Win32_PrintJob | Where-Object { ($env:K_J -split ',') -contains $_.JobId } | ForEach-Object { $_.JobId }) -join ',')"


def _stuck():
    """The papers that have been waiting for half an hour (Linux and Mac): «HP-12 ana 1024 Tue Dec 29 10:00:00 2026»."""
    out = []
    for row in run(["lpstat", "-o"], 15)[1].splitlines():
        b = row.split(None, 3)
        for shape in ("%a %b %d %H:%M:%S %Y", "%a %d %b %Y %H:%M:%S", "%a %d %b %Y %I:%M:%S %p"):
            with contextlib.suppress(ValueError, IndexError):
                if time.time() - time.mktime(time.strptime(b[3].strip(), shape)) > 1800:
                    out.append(b[0])
    return out


def _paper(f):
    """Which paper a file of the queue of Windows belongs to. It is written in its .shd: the name of the file (FP00000) does not say it, except in some old ones (00002)."""
    with contextlib.suppress(OSError):
        head = f.with_suffix(".SHD").read_bytes()[:16]
        if len(head) == 16 and head[:4] == b"\x23\x51\0\0":
            return int.from_bytes(head[12:], "little")
    return int(f.stem) if f.stem.isdigit() else None


@cure("print_clear", "root")
def _(_a):
    if not WIN:
        for one in _stuck():
            run(["cancel", one], 15)
        if _stuck():
            raise Refused("err.nochange")
        return
    left = re.search(r"left:([\d,]*)\s*$", ps(TAKE, 90)[1])
    if left and not left[1]:
        return
    ids = {int(x) for x in left[1].split(",") if x} if left else set()
    run(["net", "stop", "Spooler", "/y"], 60)       # what does not let itself be taken out is taken out with the service still
    try:
        for f, paper in [(f, _paper(f)) for f in (core.SYS32 / "spool" / "PRINTERS").glob("*") if f.suffix.lower() in (".spl", ".shd")]:
            with contextlib.suppress(OSError):
                if paper in ids or time.time() - f.stat().st_mtime > 1800:      # one that somebody has just sent stays
                    f.unlink()
    finally:
        run(["net", "start", "Spooler"], 60)
    left = re.search(r"left:([\d,]*)\s*$", ps(STILL, 60, K_J=",".join(map(str, ids)))[1]) if ids else None
    if left and left[1]:        # with the service on again, it reads its papers again
        raise Refused("err.nochange")


@cure("mount")
def _(a):
    if re.fullmatch(r"[\w-]+", a["id"]):
        code, text = run(["udisksctl", "mount", "--no-user-interaction", "-b", f"/dev/{a['id']}"], 60)
        if code:
            raise Refused("err.failed", why=text[-160:])


@cure("screen_on")
def _(a):
    first = re.search(r"^(\S+) connected (?:primary )?\d+x", run(["xrandr", "--query"], 10)[1], re.M)
    run(["xrandr", "--output", a["name"], "--auto", *(["--right-of", first[1]] if first else [])], 15)


@cure("keys_normal")
def _(a):
    if WIN:
        _filter_keys(False)
    elif a["schema"].endswith(".a11y.keyboard"):
        run(["gsettings", "set", a["schema"], a["name"], "false"], 5)


# ---------------------------------------------------------------------------------------------------------------------------- Windows
CLASSES = {"sound": ("MEDIA", "AudioEndpoint"), "mic": ("AudioEndpoint", "MEDIA"), "camera": ("Camera", "Image"), "bluetooth": ("Bluetooth",), "usb": ("USB",), "screen": ("Display", "Monitor"), "wifi": ("Net",), "keys": ("Keyboard", "Mouse", "HIDClass")}
SERVICES = {"sound": ("AudioEndpointBuilder", "Audiosrv"), "mic": ("AudioEndpointBuilder", "Audiosrv"), "camera": ("FrameServer",), "bluetooth": ("bthserv",), "printer": ("Spooler",), "wifi": ("WlanSvc",), "usb": (), "screen": (), "keys": ()}
START = {"AudioEndpointBuilder": 2, "Audiosrv": 2, "FrameServer": 3, "bthserv": 3, "Spooler": 2, "WlanSvc": 2}


def _windows(kind):
    import win
    out = []
    for s in SERVICES[kind]:
        at = win.get(rf"HKLM\SYSTEM\CurrentControlSet\Services\{s}", "Start")
        if at == 4 or s in ("AudioEndpointBuilder", "Audiosrv", "Spooler", "WlanSvc") and at is not None and "RUNNING" not in run(["sc", "query", s], 15)[1]:
            out.append(fault("stopped", "service", name=s))
    if kind == "printer":
        rows = psj("Get-Printer | Select-Object Name,@{n='S';e={[int]$_.PrinterStatus}},@{n='O';e={$_.WorkOffline}},@{n='J';e={$_.JobCount}}", 40) if not out else []
        if not rows and not out:
            return [fault("noprinter")]
        out += [fault("paused", "print_on", name=r["Name"]) for r in rows if r.get("O") or (r.get("S") or 0) & 1]
        jobs = (psj(f"[pscustomobject]@{{N={STUCK}.Count}}", 40) or [{}])[0].get("N") if any(r.get("J") for r in rows) else 0
        return ([fault("queue", "print_clear", n=jobs)] if jobs else []) + out
    rows = psj("Get-PnpDevice -PresentOnly -Class ($env:K_C -split ',') -ErrorAction SilentlyContinue | Select-Object @{n='N';e={$_.FriendlyName}},@{n='I';e={$_.InstanceId}},@{n='P';e={[int]$_.Problem}},@{n='C';e={$_.Class}}", 60, K_C=",".join(CLASSES[kind]))
    if kind == "wifi":
        rows = [r for r in rows if re.search(r"(?i)wi-?fi|wireless|802\.11|wlan", r.get("N") or "")]
    if not rows and kind in ("bluetooth", "camera", "wifi", "sound"):
        lost = psj("Get-PnpDevice -PresentOnly -Status ERROR -ErrorAction SilentlyContinue | Select-Object @{n='N';e={$_.FriendlyName}},@{n='P';e={[int]$_.Problem}}", 60)
        return out + ([fault("nodriver", name=lost[0].get("N") or "?")] if any(x.get("P") == 28 for x in lost) else [fault("none")])
    for r in rows:
        p, a = r.get("P") or 0, {"id": r["I"], "name": r.get("N") or "?"}
        if p == 22:
            out.append(fault("disabled", "enable", **a))
        elif p == 28:
            out.append(fault("nodriver", **a))
        elif p == 43 and kind == "usb":
            out.append(fault("usbbad", "restart", n=1, **a))
        elif p in (10, 14, 18, 19, 31, 32, 37, 38, 39, 41, 43, 52):
            out.append(fault("broken", "restart", code=p, **a))
    if kind in ("sound", "mic"):
        v = _endpoint(kind == "mic")
        if v is None and not out:
            out.append(fault("nomic" if kind == "mic" else "nocard"))
        elif v and v["mute"]:
            out.append(fault("mute", "sound_win", mic=kind == "mic"))
        elif v and v["level"] < 0.1:
            out.append(fault("low", "sound_win", mic=kind == "mic", n=round(v["level"] * 100)))
    if kind in ("mic", "camera"):
        name = "microphone" if kind == "mic" else "webcam"
        for hive in ("HKLM", "HKCU"):
            if win.get(rf"{hive}\SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\{name}", "Value") == "Deny":
                out.append(fault("private", open=f"ms-settings:privacy-{name}"))      # it is their privacy: the button takes them there and they decide
                break
    if kind == "usb":
        for v in psj("Get-Disk | Where-Object BusType -eq USB | Get-Partition | Where-Object { -not $_.DriveLetter -and $_.Size -gt 50MB -and $_.Type -ne 'System' -and $_.Type -ne 'Reserved' -and $_.Type -ne 'Recovery' } | Select-Object DiskNumber,PartitionNumber", 40):
            out.append(fault("notopen", "letter", disk=v["DiskNumber"], part=v["PartitionNumber"], name="USB"))
        if win.get(r"HKLM\SYSTEM\CurrentControlSet\Control\StorageDevicePolicies", "WriteProtect") == 1:
            out.append(fault("readonly", "writable"))
    if kind == "keys" and _filter_keys():
        out.append(fault("slowkeys", "keys_normal"))
    return out


def _filter_keys(on=None):
    """The help that ignores short presses: turned on by accident by holding Shift, it looks like a broken keyboard."""
    import ctypes

    class Keys(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_uint), ("flags", ctypes.c_uint), ("wait", ctypes.c_uint), ("delay", ctypes.c_uint), ("repeat", ctypes.c_uint), ("bounce", ctypes.c_uint)]
    k = Keys(cb=ctypes.sizeof(Keys))
    u = ctypes.windll.user32
    u.SystemParametersInfoW(0x32, k.cb, ctypes.byref(k), 0)
    if on is None:
        return bool(k.flags & 1)
    k.flags = k.flags | 1 if on else k.flags & ~1
    return bool(u.SystemParametersInfoW(0x33, k.cb, ctypes.byref(k), 3))


def _endpoint(mic, set_to=None):
    """The volume of what Windows is using now. None if there is nothing to be heard through."""
    import ctypes
    import uuid
    ole = ctypes.windll.ole32

    def guid(s):
        return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(s).bytes_le)

    def call(at, n, *a, types=()):
        table = ctypes.cast(at, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[n])(at, *a)
    P = ctypes.c_void_p
    ole.CoInitializeEx(None, 0)
    e, d, v = P(), P(), P()
    if ole.CoCreateInstance(guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), None, 23, guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), ctypes.byref(e)):
        return None
    try:
        if call(e, 4, 1 if mic else 0, 0, ctypes.byref(d), types=(ctypes.c_int, ctypes.c_int, P)) or not d:
            return None
        if call(d, 3, guid("5CDF2C82-841E-4546-9722-0CF74078229A"), 23, None, ctypes.byref(v), types=(P, ctypes.c_uint, P, P)) or not v:
            return None
        if set_to:
            call(v, 14, 0, None, types=(ctypes.c_int, P))
            if set_to["level"]:
                call(v, 7, set_to["level"], None, types=(ctypes.c_float, P))
        level, mute = ctypes.c_float(), ctypes.c_int()
        call(v, 9, ctypes.byref(level), types=(P,))
        call(v, 15, ctypes.byref(mute), types=(P,))
        return {"level": level.value, "mute": bool(mute.value)}
    finally:
        for x in (v, d, e):
            if x:
                call(x, 2)


@cure("sound_win")
def _(a):
    _endpoint(a["mic"], {"level": 0.5 if a.get("n") is not None else 0})


@cure("service", "root")
def _(a):
    import win
    s = a["name"]
    if s in START:
        if win.get(rf"HKLM\SYSTEM\CurrentControlSet\Services\{s}", "Start") == 4:
            win.set_service("hi.fixed", s, START[s], "device")
        ps("Restart-Service -Name $env:K_S -Force", 60, K_S=s)
        ps("Start-Service -Name Audiosrv", 60) if s == "AudioEndpointBuilder" else None


def _present(i):
    return re.fullmatch(r"[\w\\&{}.#()+, -]{4,300}", i) and bool(psj("Get-PnpDevice -InstanceId $env:K_I | Select-Object Status", 30, K_I=i))


@cure("enable", "root")
def _(a):
    if WIN and _present(a["id"]):
        journal().add("hi.fixed", "device", {"at": a["id"], "name": a["name"]}, "device")
        ps("Enable-PnpDevice -InstanceId $env:K_I -Confirm:$false", 60, K_I=a["id"])


@core.undoes("device")
def _disable(d):
    ps("Disable-PnpDevice -InstanceId $env:K_I -Confirm:$false", 60, K_I=d["at"])


@cure("restart", "root")
def _(a):
    if WIN and _present(a["id"]):
        if run(["pnputil", "/restart-device", a["id"]], 60)[0] not in (0, 3010):      # before Windows 10 2004 it does not have that order
            ps("Disable-PnpDevice -InstanceId $env:K_I -Confirm:$false; Start-Sleep 2; Enable-PnpDevice -InstanceId $env:K_I -Confirm:$false", 90, K_I=a["id"])
        run(["pnputil", "/scan-devices"], 60)


@cure("letter", "root")
def _(a):
    ps("Add-PartitionAccessPath -DiskNumber $env:K_D -PartitionNumber $env:K_P -AssignDriveLetter", 60, K_D=str(int(a["disk"])), K_P=str(int(a["part"])))


@cure("writable", "root")
def _(_a):
    import win
    win.set_reg("hi.fixed", r"HKLM\SYSTEM\CurrentControlSet\Control\StorageDevicePolicies", "WriteProtect", 0, group="device")


# -------------------------------------------------------------------------------------------------------------------------------- mac
def _mac(kind):
    if kind in ("sound", "mic"):
        t = run(["osascript", "-e", "get volume settings"], 10)[1]
        m = re.search(r"(?:output|input) volume:(\d+)", t if kind == "sound" else t[t.find("input"):])
        if kind == "sound" and "output muted:true" in t:
            return [fault("mute", "sound_mac", mic=False)]
        return [fault("low", "sound_mac", mic=kind == "mic", n=int(m[1]))] if m and int(m[1]) < 10 else []
    if kind == "bluetooth":
        t = run(["system_profiler", "SPBluetoothDataType", "-json"], 30)[1]
        if not re.search(r'"(controller_properties|local_device_title)"', t):
            return [fault("none")] if _asked(t, "SPBluetoothDataType") else []
        return [fault("off", open="x-apple.systempreferences:com.apple.BluetoothSettings")] if re.search(r'"(controller_state|general_power)"\s*:\s*"attrib_off"', t, re.I) else []
    if kind == "wifi":
        dev = re.search(r"Wi-Fi\nDevice: (\w+)", run(["networksetup", "-listallhardwareports"], 15)[1])
        return [fault("none")] if not dev else [fault("off", "wifi_mac", dev=dev[1])] if ": Off" in run(["networksetup", "-getairportpower", dev[1]], 15)[1] else []
    if kind == "printer":
        t = run(["lpstat", "-p"], 15)[1]
        if not t.strip() or "No destinations" in t:
            return [fault("noprinter")]
        out = [fault("paused", "print_on", name=m) for m in re.findall(r"^printer (\S+) disabled", t, re.M)]
        jobs = _stuck()
        return ([fault("queue", "print_clear", n=len(jobs))] if jobs else []) + out      # first: with the printer on again, the old papers would come out
    if kind == "camera":
        return [fault("none")] if _asked(run(["system_profiler", "SPCameraDataType", "-json"], 30)[1], "SPCameraDataType") else []
    return []


def _asked(text, kind):
    """Did it answer, and was the answer that there is none? An error is not «there is none»."""
    try:
        return not any(json.loads(text[text.index("{"):])[kind])
    except (ValueError, KeyError, TypeError):
        return False


@cure("sound_mac")
def _(a):
    run(["osascript", "-e", "set volume input volume 60" if a["mic"] else "set volume output volume 50 without output muted"], 10)


@cure("wifi_mac")
def _(a):
    run(["networksetup", "-setairportpower", a["dev"], "on"], 20)


@cure("daemon_mac", "root")
def _(a):
    run(["killall", {"sound": "coreaudiod", "mic": "coreaudiod", "bluetooth": "bluetoothd", "camera": "appleh13camerad"}[a["kind"]]], 15)      # macOS starts it again by itself
    time.sleep(3)


# ----------------------------------------------------------------------------------------------------------------------- the same for all
def faults(kind):
    try:
        return (_windows if WIN else _mac if MAC else _linux)(kind)
    except Exception as e:      # one that cannot be looked at does not take away the others, nor is it said to be fine
        return [fault("unread", why=f"{type(e).__name__}: {e}"[:160])]


def again(kind):
    """What is tried when nothing looks wrong and even so it does not work: let go of it and take it again."""
    if WIN:
        rows = [fault("again", "service", name=s) for s in SERVICES[kind] if s != "FrameServer"]
        if kind in ("sound", "camera", "bluetooth", "wifi", "screen"):      # never the keyboard, nor the USB everything hangs from
            rows += [fault("again", "restart", id=r["I"], name=r.get("N") or "?") for r in
                     psj("Get-PnpDevice -PresentOnly -Class $env:K_C -ErrorAction SilentlyContinue | Where-Object { $_.InstanceId -match '^(PCI|USB|HDAUDIO|INTELAUDIO|BTHUSB)' } | Select-Object -First 4 @{n='N';e={$_.FriendlyName}},@{n='I';e={$_.InstanceId}}", 40, K_C=CLASSES[kind][0])
                     if kind != "wifi" or re.search(r"(?i)wi-?fi|wireless|802\.11", r.get("N") or "")]
        return rows
    if MAC:
        return [fault("again", "daemon_mac", kind=kind)] if kind in ("sound", "mic", "bluetooth", "camera") else []
    return {"sound": [fault("again", "sound_server")], "mic": [fault("again", "sound_server")], "camera": [fault("again", "module", name="uvcvideo")], "bluetooth": [fault("again", "module", name="btusb"), fault("again", "unit", name="bluetooth.service")],
            "printer": [fault("again", "unit", name="cups.service")], "wifi": [fault("again", "unit", name="NetworkManager.service")]}.get(kind, [])


@action("dev_look", "user")
def look(ctx, args):
    """[{id, state: ok|fix|you|none, why}] — «you» is what only the person can do: a cable, a switch, a permission."""
    ctx.say("dv.looking")
    rows, kinds = [], [k for k in args.get("ids") or KINDS if k in KINDS]
    with ThreadPoolExecutor(3) as pool:      # almost all the time goes in waiting for the system to answer
        for n, (k, why) in enumerate(zip(kinds, pool.map(faults, kinds))):
            ctx.bar((n + 1) / len(kinds))
            rows.append({"id": k, "why": why, "state": "ok" if not why else "none" if why[0]["k"] == "dv.none" else "fix" if any(w["cure"] for w in why) else "you"})
    return {"rows": rows}


def _todo(args):
    kind = args.get("id")
    if kind not in KINDS:
        raise Refused("err.unknown")
    rows = [f for f in faults(kind) if f["cure"]]
    return rows + (again(kind) if args.get("more") or not rows else [])


def _fix(side, ctx, args):
    out = {"done": [], "failed": []}
    for f in _todo(args):
        where, do = CURES[f["cure"]]
        if where != side:
            continue
        ctx.say("dv.fixing", why={"key": f["k"], "a": f["a"]})
        try:
            do(f["a"])
            out["done"].append(f)
        except Refused as e:
            out["failed"].append({**f, "key": e.key, "args": e.args_})
        except Exception as e:      # one cure that fails does not take away the others
            out["failed"].append({**f, "key": "err.failed", "args": {"why": f"{type(e).__name__}: {e}"[:160]}})
    return out


@action("dev_fix", "root")
def _root(ctx, args):
    return _fix("root", ctx, args)


@action("dev_fix", "user")
def _user(ctx, args):
    out = _fix("user", ctx, args)
    time.sleep(1)
    return {**out, "left": faults(args["id"]), "ask": args["id"] in ("sound", "mic", "screen", "keys", "bluetooth", "printer", "camera")}


needs_root("dev_fix", lambda a: any(CURES[f["cure"]][0] == "root" for f in _todo(a)))
