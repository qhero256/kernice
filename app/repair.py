# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""What failed in this PC, said so that anyone understands it, and the repairs that are safe.

Reading does not change anything. The repairs are the ones of the system itself: none formats, none touches the start of the PC, none
deletes files of the user, and the ones that could bother (the network, the search) are only done if they are asked for one by one."""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import codes
import machine
from core import HOME, LINUX, MAC, STATE, WIN, WINDIR, Refused, action, is_admin, journal, ok, ps, psj, read, run, tool, who
import reach

DAY = 86400
WEIGHT = {"screen": 3, "panic": 3, "cut": 3, "cpu": 3, "disk": 3, "ram": 3, "fs": 3, "nomem": 2, "gpu": 2, "app": 1, "hang": 1, "service": 1, "update": 1, "heat": 2, "corrected": 1, "button": 2, "asleep": 2, "burnt": 3}
# what to do about each family, in order; the ones with a dot are repairs of this same module
ADVICE = {"driver": ["go.drivers", "do.undo_driver"], "ram": ["do.memtest", "do.ram"], "disk": ["do.backup", "rp.disk", "do.cable"], "gpu": ["go.drivers", "do.heat"], "cpu": ["do.heat", "do.clock"],
          "power": ["go.drivers", "do.power"], "system": ["rp.files", "do.backup"], "app": ["do.reinstall"], "missing": ["do.runtime", "do.reinstall"], "old": ["do.old"], "nomem": ["go.memory"],
          "service": ["rp.services"], "update": ["rp.update"], "heat": ["do.heat"], "cut": ["do.power", "do.heat"]}


def event(kind, family, when, what="", code="", name="", detail=""):
    return {"kind": kind, "family": family, "when": float(when or 0), "what": str(what)[:120], "code": code, "name": name, "detail": str(detail)[:400]}


def group(events):
    """The same thing many times is one line that says how many."""
    out = {}
    for e in sorted(events, key=lambda e: -e["when"]):
        k = (e["kind"], e["family"], e["what"].lower(), e["code"])
        if k in out:
            out[k]["times"] += 1
            if len(out[k]["dates"]) < 8:
                out[k]["dates"].append(e["when"])
        else:
            out[k] = dict(e, times=1, dates=[e["when"]], weight=WEIGHT.get(e["kind"], 1), advice=ADVICE.get(e["family"], []))
    return sorted(out.values(), key=lambda e: (-e["weight"], -e["when"]))


# --------------------------------------------------------------------------------------------------------------------------- Windows
WANTED = {
    "System": "(Provider[@Name='Microsoft-Windows-WER-SystemErrorReporting'] and EventID=1001) or (Provider[@Name='Microsoft-Windows-Kernel-Power'] and EventID=41) or "
              "(Provider[@Name='Microsoft-Windows-WHEA-Logger']) or (Provider[@Name='disk'] and (EventID=7 or EventID=11 or EventID=51 or EventID=153 or EventID=154)) or "
              "((Provider[@Name='Ntfs'] or Provider[@Name='Microsoft-Windows-Ntfs']) and (EventID=55 or EventID=137 or EventID=140)) or (Provider[@Name='Display'] and EventID=4101) or "
              "(Provider[@Name='Service Control Manager'] and (EventID=7000 or EventID=7009 or EventID=7023 or EventID=7024 or EventID=7031 or EventID=7034)) or "
              "(Provider[@Name='Microsoft-Windows-WindowsUpdateClient'] and EventID=20) or (Provider[@Name='Microsoft-Windows-Resource-Exhaustion-Detector'] and EventID=2004)",
    "Application": "(Provider[@Name='Application Error'] and EventID=1000) or (Provider[@Name='Application Hang'] and EventID=1002)"}
EVENTS = """Get-WinEvent -LogName $env:K_LOG -FilterXPath $env:K_WHAT -MaxEvents 400 | ForEach-Object { [pscustomobject]@{ Id=$_.Id; From=$_.ProviderName;
When=([DateTimeOffset]$_.TimeCreated).ToUnixTimeSeconds(); P=@($_.Properties | Select-Object -First 14 | ForEach-Object { "$($_.Value)" }) } }"""


def _windows_events():
    def ask(log):
        return psj(EVENTS, 120, K_LOG=log, K_WHAT=f"*[System[({WANTED[log]}) and TimeCreated[timediff(@SystemTime) <= {90 * DAY * 1000}]]]")
    with ThreadPoolExecutor(2) as pool:
        rows = [r for part in pool.map(ask, WANTED) for r in part]
    out = []
    for r in rows:
        i, src, t, p = r["Id"], r["From"], r["When"], [str(x) for x in r.get("P") or []] + [""] * 14
        if i == 1001 and (m := re.match(r"\s*(0x[0-9a-f]+)(?:\s*\((.*)\))?", p[0], re.I)):
            s = codes.screen(int(m[1], 16))
            out.append(event("screen", s["family"], t, "", s["code"], s["name"], m[2] or ""))
            out[-1]["hint"] = codes.hint(int(m[1], 16), m[2] or "")
        elif i == 41:
            if p[0].isdigit() and int(p[0]):
                s = codes.screen(int(p[0]))
                if not any(e["kind"] == "screen" and abs(e["when"] - t) < 600 for e in out):
                    out.append(event("screen", s["family"], t, "", s["code"], s["name"]))
                    out[-1]["hint"] = codes.hint(int(p[0]), [int(x) if x.isdigit() else int(x, 16) if re.fullmatch(r"0x[0-9a-fA-F]+", x) else 0 for x in p[1:5]])
            else:      # Windows wrote down if somebody held the button and if it was going to sleep
                out.append(event(codes.cut(p[6].isdigit() and int(p[6]), p[5].lower() == "true" or p[5].isdigit() and int(p[5])), "cut", t))
        elif "WHEA" in src:
            out.append(event("cpu" if i in (1, 18, 20, 46) else "corrected", "cpu", t, detail=f"WHEA {i}"))
        elif src == "disk":
            out.append(event("disk", "disk", t, p[0], f"disk {i}"))
        elif "Ntfs" in src:
            out.append(event("fs", "disk", t, next((x for x in p if re.match(r"[A-Z]:", x)), ""), f"Ntfs {i}"))
        elif src == "Display":
            out.append(event("gpu", "gpu", t, p[0]))
        elif src == "Service Control Manager":
            out.append(event("service", "service", t, p[1] if i == 7009 else p[0], detail=p[1] if i != 7009 else ""))
        elif "WindowsUpdate" in src:
            out.append(event("update", "update", t, p[1], p[0]))
        elif i == 2004:
            out.append(event("nomem", "nomem", t))
        elif i == 1000:
            code = re.sub(r"^0x", "", p[6].lower()).zfill(8)
            out.append(event("app", codes.STOPS.get(code, "app"), t, p[0], f"0x{code}", detail=f"{p[3]} {p[1]}"))
        elif i == 1002:
            out.append(event("hang", "app", t, p[0], detail=p[1]))
    return out


DISKS = """Get-PhysicalDisk | ForEach-Object { $r=$_ | Get-StorageReliabilityCounter; [pscustomobject]@{Id=$_.DeviceId; Name=$_.FriendlyName; Bus="$($_.BusType)"; Health=$_.CimInstanceProperties['HealthStatus'].Value; Wear=$r.Wear; Heat=$r.Temperature} }"""


# ----------------------------------------------------------------------------------------------------------------------------- Linux
KERNEL = [
    (r"Kernel panic", "panic", "system"), (r"(?:BUG:|Oops:|general protection fault|kernel BUG at)", "panic", "driver"), (r"Out of memory: Killed process \d+ \(([^)]+)\)", "nomem", "nomem"),
    (r"(?:Hardware Error|Machine check).*(?:Uncorrected|fatal)", "cpu", "cpu"), (r"EDAC .*UE", "ram", "ram"), (r"(?:Hardware Error|EDAC .*CE)", "corrected", "cpu"),
    (r"(?:I/O error|critical medium error|Unrecovered read error).*?\bdev (\w+)", "disk", "disk"), (r"\b(ata\d+(?:\.\d+)?): (?:failed command|exception)", "disk", "disk"),
    (r"(nvme\w*): .*(?:timeout|controller is down)", "disk", "disk"), (r"(?:EXT4-fs error|BTRFS (?:error|critical)|XFS .*[Cc]orruption|F2FS-fs.*[Ii]nconsisten).*?\(?(?:device )?(\w+-?\w*)\)?", "fs", "disk"),
    (r"ntfs3?: ([\w-]+): .*(?:expect seq|corrupt|dirty|mi_enum_attr|failed)", "fs", "disk"), (r"(?:GPU HANG|NVRM: Xid|ring \S+ timeout|\*ERROR\* .*(?:hang|timeout))", "gpu", "gpu"),
    (r"(?:temperature above threshold|thermal.*critical)", "heat", "heat"),
]


def _linux_events():
    out = []
    since = ["--since", "-30 days", "--no-pager", "-o", "short-unix"]
    with ThreadPoolExecutor(3) as pool:
        kernel = pool.submit(run, ["journalctl", "-k", "-p", "4", "-n", "20000", *since], 60)
        crashed = pool.submit(run, ["coredumpctl", "--json=short", "list", "--since", "-30 days"], 30)
        boots = pool.submit(run, ["last", "-x", "-F", "-n", "60", "reboot", "shutdown"], 15)
        for line in kernel.result()[1].splitlines():
            for rx, kind, family in KERNEL:
                if m := re.search(rx, line):
                    what = next((g for g in m.groups() if g), "") if m.groups() else ""
                    out.append(event(kind, family, re.match(r"\d+(?:\.\d+)?|", line)[0] or 0, what, detail=re.sub(r"^\S+ \S+ kernel: ", "", line)))
                    break
        with contextlib.suppress(ValueError):
            for c in json.loads(crashed.result()[1] or "[]"):
                if c.get("sig") in (4, 6, 7, 8, 11) and c.get("uid") in (os.getuid(), 0):
                    out.append(event("app", "app", c["time"] / 1e6, os.path.basename(c.get("exe") or ""), "", detail=f"{c.get('exe') or ''} · signal {c['sig']}"))
        out += _cuts() if boots.result()[0] == 127 else []
        lines = [x for x in boots.result()[1].splitlines() if x.startswith(("reboot", "shutdown"))]
        for x in lines[1:]:
            if x.startswith("reboot") and x.rstrip().endswith("crash"):
                with contextlib.suppress(ValueError):
                    when = re.search(r"\w{3} (\w{3} +\d+ [\d:]{8} \d{4})", x)[1]
                    out.append(event("cut", "cut", datetime.strptime(re.sub(r" +", " ", when), "%b %d %H:%M:%S %Y").timestamp()))
        for f in Path("/var/lib/systemd/pstore").glob("*") if os.path.isdir("/var/lib/systemd/pstore") else ():      # what the core managed to write before stopping
            with contextlib.suppress(OSError):
                if time.time() - f.stat().st_mtime < 30 * DAY:
                    out.append(event("panic", "system", f.stat().st_mtime, "", detail=f.name))
    for u in failed_units():
        out.append(event("service", "service", time.time(), u["name"], detail=u["about"]))
    return out


def failed_units():
    """The parts of the system that did not start. `ours`: from the distribution and meant to stay on, so starting them again is safe. The ones
    somebody wrote by hand are only shown: who knows what they do."""
    out = []
    for line in run(["systemctl", "--failed", "--plain", "--no-legend", "--no-pager"], 15)[1].splitlines():
        name = line.split(maxsplit=1)[0] if line.split() else ""
        if not name or name.startswith("casper-md5check"):
            continue
        info = dict(x.split("=", 1) for x in run(["systemctl", "show", name, "-p", "FragmentPath,Type,Description,DropInPaths"], 10)[1].splitlines() if "=" in x)
        system = info.get("FragmentPath", "").startswith(("/usr/lib/systemd/", "/lib/systemd/")) and not info.get("DropInPaths")
        out.append({"name": name, "about": info.get("Description", ""), "ours": system and name.endswith((".service", ".socket", ".timer")) and info.get("Type") != "oneshot"})
    return out


# ------------------------------------------------------------------------------------------------------------------------------- mac
def _mac_events():
    out = []
    for base in (Path("/Library/Logs/DiagnosticReports"), HOME / "Library/Logs/DiagnosticReports"):
        for f in [*base.glob("*.ips"), *base.glob("*.panic"), *base.glob("*.crash")] if base.is_dir() else []:
            when = f.stat().st_mtime
            if time.time() - when > 90 * DAY:
                continue
            head = {}
            with contextlib.suppress(ValueError, IndexError):
                head = json.loads(read(f, 4000).splitlines()[0])
            kind = str(head.get("bug_type", ""))
            if f.suffix == ".panic" or kind == "210":
                text = read(f, 60000)
                m = re.search(r"panic\(cpu \d+ caller [^)]*\): ?([^\\\n]{0,160})", text)
                kext = re.search(r"Kernel Extensions in backtrace:\\?n?\s*([\w.]+)", text)
                out.append(event("panic", "driver" if kext else "system", when, kext[1] if kext else "", detail=m[1] if m else ""))
            elif f.name.startswith("ResetCounter") or kind == "115":      # it turned itself off or had to be restarted by force
                out.append(event("cut", "cut", when, detail=str(head.get("incident_id") or "")))
            elif kind == "298" or f.name.startswith("JetsamEvent"):
                out.append(event("nomem", "nomem", when))
            elif kind in ("309", "109") or f.suffix == ".crash":
                out.append(event("app", "app", when, head.get("app_name") or f.name.split("_")[0].split("-20")[0]))
    return out


# ---------------------------------------------------------------------------------------------------------------------- the repairs
REPAIRS = {}


def repair(key, system, side="root", every=True, minutes=1, need=None):
    """every: it goes in «repair everything»; need: says whether it is really needed now (None is «it cannot be known without doing it»)."""
    def put(f):
        if system == ("windows" if WIN else "mac" if MAC else "linux"):
            REPAIRS[key] = {"side": side, "every": every, "min": minutes, "need": need, "do": f}
        return f
    return put


def _bad(done, text=""):
    if not done:
        raise OSError(text[-200:] or "?")


def _up(service):
    """It is said that it is repaired when it is running, not when it was told to run."""
    import win
    end = time.monotonic() + 10
    while not win.running(service):
        _bad(time.monotonic() < end, service)
        time.sleep(.3)


def _hour(ctx):
    """The system could not put the hour right by itself: Kernice asks and puts it."""
    import clock
    if clock.fix(ctx, {})["how"] != "net":
        raise Refused("err.nonet")


def _checker(since):
    """What the checker of Windows wrote down from that moment on: ({pieces put back}, {pieces it could not}), or None if it cannot be read."""
    f = WINDIR / "Logs/CBS/CBS.log"
    try:
        with open(f, "rb") as h:
            h.seek(max(0, f.stat().st_size - (32 << 20)))
            rows = [x for x in h.read(32 << 20).decode("utf-8", "replace").splitlines() if "[SR]" in x and x[:19] >= since]
    except OSError:
        return None
    if not rows:
        return None
    names = [(x, (re.findall(r'"([^"]+)"', x.split(" of ")[0]) or ["?"])[-1]) for x in rows]
    fixed = {n for x, n in names if re.search(r"\[SR\] Repair(?:ing corrupted|ed) file", x)}
    return fixed, {n for x, n in names if "[SR] Cannot repair" in x} - fixed


@repair("files", "windows", minutes=20)
def _(ctx):
    since = time.strftime("%Y-%m-%d %H:%M:%S")
    bad, text = run(["dism", "/Online", "/Cleanup-Image", "/RestoreHealth"], 3600, line=ctx.line)
    if bad:
        ctx.raw(text[-200:])     # sfc can still repair with what is in the disk
    code, _ = run(["sfc", "/scannow"], 3600, line=ctx.line)
    _bad(code in (0, 1), f"sfc {code}")
    fixed, left = _checker(since) or (None, set())
    _bad(not left, ", ".join(sorted(left)[:6]))
    _bad(not (bad and code), text.strip())      # neither of the two says that it is well
    return {"pieces": len(fixed) if fixed is not None else -1 if code else 0}


@repair("disk", "windows", minutes=5)
def _(ctx):
    import disks
    if any(d.get("Health") in (1, 2) for d in disks.told(psj(DISKS, 60))):      # 1 is already «it says it is about to fail»
        raise Refused("err.dying")       # a disk that is dying is copied, not worked
    letter = os.environ.get("SystemDrive", "C:")[0]
    said = disks.glance(letter)
    ctx.raw(said)
    if said not in disks.FINE:       # the disk of the system is repaired before it starts, when nothing is using it
        return {"restart": bool(disks.repair(ctx, {"part": letter}).get("boot"))}
    return {}


def _anew(folder, services, secs=60):
    """Out of the way, so that Windows makes another one; the old one waits until the next time. Its services come back by themselves as soon as
    anybody asks them for something: it goes the moment they stop. True if it has to be at the next start."""
    import win
    names = [folder.with_name(folder.name + ".kernice" + n) for n in ("", "2", "3")]
    for old in names:
        shutil.rmtree(old, ignore_errors=True)
    old = next((x for x in names if not x.exists()), None)
    _bad(old, f"{names[0]} is in use")
    end = time.monotonic() + secs
    while folder.is_dir():
        for s in filter(win.running, services):
            run(["sc", "stop", s], 60)
        try:
            folder.rename(old)
            return False
        except OSError:
            if time.monotonic() > end:
                if not win.next_start(folder, old):
                    raise
                return True
            time.sleep(.3)
    return False


@repair("update", "windows", every=False, minutes=2)
def _(_ctx):
    services = ["wuauserv", "bits", "cryptsvc"]
    try:
        return {"restart": any([_anew(WINDIR / "SoftwareDistribution", services[:2]), _anew(WINDIR / "System32/catroot2", services)])}
    finally:
        for s in reversed(services):
            run(["sc", "start", s], 60)


@repair("printer", "windows")
def _(_ctx):
    run(["sc", "stop", "Spooler"], 60)
    time.sleep(3)
    try:
        for f in (WINDIR / "System32/spool/PRINTERS").glob("*.*"):
            if f.suffix.lower() in (".spl", ".shd"):
                f.unlink()
    finally:
        run(["sc", "start", "Spooler"], 60)
    _up("Spooler")


@repair("sound", "windows")
def _(_ctx):
    ps("Restart-Service AudioEndpointBuilder -Force; Start-Service Audiosrv", 60)
    _up("Audiosrv")


@repair("clock", "windows")
def _(ctx):
    run(["sc", "start", "w32time"], 30)
    time.sleep(2)
    if run(["w32tm", "/resync", "/force"], 60)[0]:
        _hour(ctx)


@repair("wmi", "windows")
def _(_ctx):
    if run(["winmgmt", "/verifyrepository"], 120)[0]:
        code, text = run(["winmgmt", "/salvagerepository"], 300)
        _bad(code == 0, text)


@repair("dns", "windows")
def _(_ctx):
    _bad(ok(["ipconfig", "/flushdns"], 30))


@repair("net", "windows", every=False)
def _(_ctx):
    keep = STATE / "winsock.reg"
    if not keep.exists() or not any(r["data"].get("at") == "winsock" for r in journal().all()):        # one from another time is not how it is today
        _bad(ok(["reg", "export", r"HKLM\SYSTEM\CurrentControlSet\Services\WinSock2", str(keep), "/y"], 60))
    journal().add("rp.net", "cmd", {"at": "winsock", "back": ["reg", "import", str(keep)]}, "repair")
    _bad(ok(["netsh", "winsock", "reset"], 60))
    return {"restart": True}


@repair("search", "windows", every=False)
def _(_ctx):
    import win
    win.put(r"HKLM\SOFTWARE\Microsoft\Windows Search", "SetupCompletedSuccessfully", 0, win.DWORD)
    ps("Restart-Service WSearch -Force", 120)


@repair("icons", "windows", "user")
def _(_ctx):
    run(["ie4uinit", "-show"], 60)


@repair("tools", "windows")
def _(_ctx):
    """What some viruses leave closed: the task manager, the registry editor and the console. Only an administrator can write there, and the one who
    gives the permission may be somebody else: it is done in the settings of whoever has the desktop open."""
    import win
    if win.get(r"HKLM\SYSTEM\CurrentControlSet\Services\Tcpip\Parameters", "Domain"):
        return        # in a company this is decided by the company
    sid = win.desktop()
    if not sid:
        raise Refused("err.failed", why="explorer.exe")
    base = rf"HKU\{sid}\Software\Microsoft\Windows\CurrentVersion\Policies"
    for path, name in ((base + r"\System", "DisableTaskMgr"), (base + r"\System", "DisableRegistryTools"), (rf"HKU\{sid}\Software\Policies\Microsoft\Windows\System", "DisableCMD"),
                       (base + r"\Explorer", "NoControlPanel"), (base + r"\Explorer", "NoFolderOptions")):
        if win.get(path, name):
            win.set_reg("rp.tools", path, name, 0, group="repair")


def _apt():
    return tool("apt-get") and tool("dpkg")


@repair("packages", "linux", minutes=3, need=lambda: bool(_apt() and run(["dpkg", "--audit"], 30)[1].strip()) or os.path.exists("/var/lib/pacman/db.lck") and not ok(["pgrep", "-x", "pacman"]))
def _(ctx):
    quiet = {"DEBIAN_FRONTEND": "noninteractive"}
    if _apt():
        run(["dpkg", "--force-confold", "--configure", "-a"], 1800, env=quiet, line=ctx.line)
        code, text = run(["apt-get", "-y", "-f", "--no-remove", "-o", "Dpkg::Options::=--force-confold", "install"], 1800, env=quiet, line=ctx.line)
        _bad(code == 0, text)
        _bad(not (left := run(["dpkg", "--audit"], 30)[1].strip()), left)
    elif tool("pacman"):
        if ok(["pgrep", "-x", "pacman|pamac.*|packagekitd"]):
            raise Refused("err.busy")
        with contextlib.suppress(FileNotFoundError):
            os.unlink("/var/lib/pacman/db.lck")


@repair("services", "linux", need=lambda: any(u["ours"] for u in failed_units()))
def _(_ctx):
    bad = []
    for u in failed_units():
        if u["ours"]:
            run(["systemctl", "reset-failed", u["name"]], 15)
            if not ok(["systemctl", "restart", u["name"]], 90):
                bad.append(u["name"])
    _bad(not bad, " ".join(bad))


HOME_FILES = [".Xauthority", ".ICEauthority", ".xsession-errors", ".cache", ".config", ".local", ".local/share", ".dbus", ".bashrc", ".profile", ".config/dconf", ".config/pulse", ".cache/thumbnails"]


def _foreign():
    """What is of the administrator inside the home folder: it is why some sessions do not start and some programs forget everything."""
    uid, _, home = who()
    if uid == 0:
        return []
    out = []
    for f in HOME_FILES:
        with contextlib.suppress(OSError):
            s = os.lstat(home / f)
            if s.st_uid == 0 and s.st_nlink < 2 + 5000 * os.path.isdir(home / f):
                out.append(home / f)
    return out


@repair("home", "linux", need=lambda: bool(_foreign()))
def _(_ctx):
    uid, gid, _ = who()
    for f in _foreign():
        with contextlib.suppress(OSError):      # a door on the way: whoever put it there does not get given what is behind
            reach.give(f, uid, gid)
    left = _foreign()
    _bad(not left, " ".join(f.name for f in left))


@repair("printer", "linux", need=lambda: bool(tool("lpstat") and re.search(r"disabled since", run(["lpstat", "-p"], 10)[1])))
def _(_ctx):
    if tool("cancel"):
        names = re.findall(r"^printer (\S+) disabled", run(["lpstat", "-p"], 10)[1], re.M)
        for n in names:
            run(["cancel", "-a", n], 20)
            code, text = run(["cupsenable", n], 20)
            _bad(code == 0, text)


@repair("clock", "linux", need=lambda: {"NTP=no", "CanNTP=yes"} <= set(run(["timedatectl", "show"], 10)[1].splitlines()))
def _(ctx):
    if tool("timedatectl") and "CanNTP=yes" in run(["timedatectl", "show"], 10)[1]:
        _bad(ok(["timedatectl", "set-ntp", "true"], 20))
    else:
        _hour(ctx)


@repair("dns", "linux")
def _(_ctx):
    if ok(["systemctl", "is-active", "-q", "systemd-resolved"], 5):
        run(["resolvectl", "flush-caches"], 20)


@repair("net", "linux", every=False)
def _(_ctx):
    if ok(["systemctl", "is-active", "-q", "NetworkManager"], 5):
        _bad(ok(["systemctl", "restart", "NetworkManager"], 60))


@repair("sound", "linux", "user", every=False)
def _(_ctx):
    if ok(["systemctl", "--user", "is-active", "-q", "pipewire"], 5):
        run(["systemctl", "--user", "restart", "pipewire", "pipewire-pulse", "wireplumber"], 30)
    else:
        run(["pulseaudio", "-k"], 10)


@repair("icons", "linux", "user")
def _(_ctx):
    for cmd in (["fc-cache"], ["update-desktop-database", str(HOME / ".local/share/applications")], ["update-mime-database", str(HOME / ".local/share/mime")]):
        if tool(cmd[0]) and (len(cmd) < 2 or os.path.isdir(cmd[1]) and (cmd[0] != "update-mime-database" or os.path.isdir(cmd[1] + "/packages"))):
            run(cmd, 120)


@repair("disk", "mac", minutes=10)
def _(ctx):
    code, text = run(["diskutil", "verifyVolume", "/"], 3600, line=ctx.line)
    if code:
        raise Refused("err.macdisk")


@repair("dns", "mac")
def _(_ctx):
    run(["dscacheutil", "-flushcache"], 20)
    run(["killall", "-HUP", "mDNSResponder"], 20)


@repair("sound", "mac")
def _(_ctx):
    run(["killall", "coreaudiod"], 20)


@repair("printer", "mac")
def _(_ctx):
    run(["cancel", "-a"], 20)


@repair("clock", "mac")
def _(ctx):
    run(["systemsetup", "-setusingnetworktime", "on"], 30)
    if "on" not in run(["systemsetup", "-getusingnetworktime"], 30)[1].lower().rpartition(":")[2]:
        _hour(ctx)


@repair("search", "mac", every=False)
def _(_ctx):
    _bad(ok(["mdutil", "-E", "/"], 60))


@repair("icons", "mac", "user")
def _(_ctx):
    run(["killall", "Dock"], 20)


# ------------------------------------------------------------------------------------------------------------- what the app asks for
def disks():
    """The disks that say themselves they are failing."""
    if WIN:
        import disks as them
        return [{"name": d["Name"], "bad": d.get("Health") in (1, 2), "warn": (d.get("Wear") or 0) >= 90} for d in them.told(psj(DISKS, 60))]
    out = []
    if LINUX and tool("udisksctl"):
        text = run(["busctl", "--json=short", "call", "org.freedesktop.UDisks2", "/org/freedesktop/UDisks2", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects"], 15)[1]
        with contextlib.suppress(ValueError, KeyError, IndexError):
            for o in json.loads(text)["data"][0].values():
                ata, nvme, drive = (o.get("org.freedesktop.UDisks2." + n) for n in ("Drive.Ata", "NVMe.Controller", "Drive"))
                if ata and drive:
                    sectors = int(ata["SmartNumBadSectors"]["data"])
                    out.append({"name": drive["Model"]["data"], "bad": bool(ata["SmartFailing"]["data"]) or sectors >= 500, "warn": sectors > 0, "sectors": max(0, sectors)})
                elif nvme and drive:
                    out.append({"name": drive["Model"]["data"], "bad": bool({*nvme["SmartCriticalWarning"]["data"]} - {"temperature"}), "warn": False})
    if MAC:
        with contextlib.suppress(ValueError):
            todo = [json.loads(run(["system_profiler", "SPSerialATADataType", "SPNVMeDataType", "-json"], 40)[1])]
            while todo:     # the disks hang from their connector, and that one can hang from another
                x = todo.pop()
                if isinstance(x, dict) and "smart_status" in x:
                    out.append({"name": str(x.get("device_model") or x.get("_name") or "").strip(), "bad": "fail" in str(x["smart_status"]).lower(), "warn": False})
                todo += x.values() if isinstance(x, dict) else x if isinstance(x, list) else ()
    return out


def _cuts():
    """Newer systems come without the list of starts («last»), but the log says how each one ended: closing it, or with nothing."""
    text = run(["journalctl", "--list-boots", "-o", "json", "--no-pager"], 30)[1]
    ends = run(["journalctl", "MESSAGE_ID=d93fb3c9c24d451a97cea615ce59c00b", "-o", "json", "--output-fields=_BOOT_ID", "--since", "-30 days", "--no-pager"], 30)[1]
    out, last = [], {}
    with contextlib.suppress(ValueError, KeyError, TypeError):
        for line in ends.splitlines():      # it also closes for a moment while starting: only the last one of each start counts
            r = json.loads(line)
            last[r["_BOOT_ID"]] = max(last.get(r["_BOOT_ID"], 0), int(r["__REALTIME_TIMESTAMP"]))
        boots = [b for b in json.loads(text) if b["index"] < 0 and time.time() - b["last_entry"] / 1e6 < 30 * DAY]
        bad = [b for b in boots if last.get(b["boot_id"], 0) < b["last_entry"] - 5e6]
        if len(bad) < len(boots):       # if none closed well, what happens is that this person is not allowed to read it
            out = [event("cut", "cut", b["last_entry"] / 1e6) for b in bad]
    return out


def burnt(events):
    """A PC that goes off a few minutes after warning of heat did not have a power cut."""
    hot = [e["when"] for e in events if e["kind"] == "heat"]
    for e in events:
        if e["kind"] == "cut" and any(0 <= e["when"] - t < 900 for t in hot):
            e["kind"], e["family"] = "burnt", "heat"
    return events


def _state(r):
    if not r["need"]:
        return "can"
    try:
        return "needed" if r["need"]() else "ok"
    except Exception:
        return "can"


@action("scan_repair", "user")
def scan(ctx, _args):
    ctx.say("rp.look")
    with ThreadPoolExecutor(3) as pool:
        events, health = pool.submit(_windows_events if WIN else _mac_events if MAC else _linux_events), pool.submit(disks)
        states = pool.submit(lambda: {k: _state(r) for k, r in REPAIRS.items()})
        found = group(burnt(events.result()))
        wanted = {a[3:] for e in found if time.time() - e["when"] < 30 * DAY for a in e["advice"][:1] if a.startswith("rp.")}
        rows = [{"id": k, "side": r["side"], "every": r["every"], "min": r["min"], "state": "needed" if k in wanted and s == "can" else s}
                for (k, r), s in zip(REPAIRS.items(), states.result().values())]
        return {"events": found[:80], "disks": health.result(), "repairs": rows, "dumps": WIN and any(e["kind"] == "screen" for e in found), "pc": machine.system_name()}


def _repair(side, ctx, args):
    names = [n for n in args.get("ids", []) if n in REPAIRS and REPAIRS[n]["side"] == side]
    out = {"done": [], "failed": [], "restart": 0}
    for n, name in enumerate(names):
        ctx.say("rp.now", name={"key": f"rp.{name}"})
        ctx.bar(n / len(names))
        try:
            got = REPAIRS[name]["do"](ctx) or {}
            out["restart"] += bool(got.get("restart"))
            out.update({k: v for k, v in got.items() if k == "pieces"})
            out["done"].append(name)
        except Refused as e:
            out["failed"].append({"id": name, "key": e.key, "a": e.args_})
        except Exception as e:     # one that fails does not stop the rest
            out["failed"].append({"id": name, "key": "err.failed", "a": {"why": f"{type(e).__name__}: {e}"[:200]}})
    return out


@action("repair", "root")
def _root(ctx, args):
    return _repair("root", ctx, args)


@action("repair", "user")
def _user(ctx, args):
    return _repair("user", ctx, args)


@action("dumps", "root")
def dumps(_ctx, _args):
    """The files Windows keeps of each blue screen are only for administrators: which driver do they point at?"""
    out = []
    for f in sorted((WINDIR / "Minidump").glob("*.dmp"), key=lambda f: -f.stat().st_mtime)[:20] if WIN and is_admin() else []:
        with contextlib.suppress(OSError):
            with open(f, "rb") as h:
                d = codes.dump(h.read(8 << 20))
            if d:
                about = {}
                if d["driver"]:
                    about = (psj("Get-Item -LiteralPath $env:K_1,$env:K_2 | Select-Object -First 1 | ForEach-Object { [pscustomobject]@{What=$_.VersionInfo.FileDescription; Who=$_.VersionInfo.CompanyName} }", 30,
                                 K_1=str(WINDIR / "System32/drivers" / d["driver"]), K_2=str(WINDIR / "System32" / d["driver"])) or [{}])[0]
                out.append({**codes.screen(d["code"]), "when": d.get("when", f.stat().st_mtime), "driver": d["driver"], "about": about.get("What") or "", "maker": about.get("Who") or "", "stack": d["stack"]})
    return {"dumps": out}
