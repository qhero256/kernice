# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The improvements. Each one is small, says what it does and writes down what was there before, so it can be put back exactly.

Level 1 suits any PC. Level 2 gives up something small (animations, widgets) for memory: only PCs with little RAM, or who asks for it.
Level 3 is never done by itself. A service that is not needed is left «when asked», not forbidden: if something does need it, it starts."""
from __future__ import annotations

import contextlib
import glob
import os
import re
import sys
from pathlib import Path

import machine
from core import HOME, MAC, OS, STATE, WIN, Refused, action, journal, load, needs_root, ok, ps_with, psj, read, run, save, set_file, set_sys, tool, undoes, wish

if WIN:
    import win

TWEAKS = {}   # id → {"os", "side", "level", "when", "do"}


def tweak(key, system, side="root", level=1, when=None, restart=False):
    def put(f):
        if system == OS:
            TWEAKS[key] = {"side": side, "level": level, "when": when or (lambda: True), "do": f, "restart": restart}
        return f
    return put


@undoes("none")
def _none(_d):
    """It was already as it should be: there is nothing to put back."""


# --------------------------------------------------------------------------------------------------------------------------- Linux
UNIT = Path("/etc/systemd/system/kernice-boot.service")
CRON = Path("/etc/cron.d/kernice-boot")
SCRIPT = """#!/bin/sh
# Kernice: what has to be set again each time this PC starts. «kernice undo» takes it away.
w() { [ -e "$1" ] && echo "$2" > "$1" 2>/dev/null; }
d() {
  while read -r k m _; do [ "$k" != MemTotal: ] || break; done < /proc/meminfo
  d=0
  while read -r p _ k _; do case "$p" in /dev/zram*) ;; /*) d=$((d + k)) ;; esac; done < /proc/swaps
  [ $((d * 2)) -ge "$m" ]
}
q() {
  while read -r p _; do
    case "$p" in /dev/zram*) continue ;; /dev/*) ;; /*) p=$(findmnt -nvo SOURCE -T "$(printf %b "$p")" 2>/dev/null) || return ;; *) continue ;; esac
    r=$(lsblk -nPso TYPE,ROTA,TRAN,NAME "$p" 2>/dev/null | grep '^TYPE="disk"') || return
    case "$r" in *'ROTA="1"'*|*'TRAN="usb"'*|*'NAME="mmcblk'*) return 1 ;; esac
  done < /proc/swaps
}
z() {
  grep -q '^/dev/zram' /proc/swaps && return
  if d; then [ "$m" -ge 114688 ] || return; [ "$m" -ge 655360 ] || ! q || return; elif [ "$m" -le 1048576 ]; then m=$((m * 2)); elif [ "$m" -le 4194304 ]; then m=$((m * 3 / 2)); fi
  [ "$m" -le 8388608 ] || m=8388608
  modprobe zram 2>/dev/null
  n=0
  [ "$(cat /sys/block/zram0/disksize 2>/dev/null)" = 0 ] || n=$(cat /sys/class/zram-control/hot_add) || return
  for a in zstd lz4 lzo-rle; do echo $a > /sys/block/zram$n/comp_algorithm 2>/dev/null && break; done
  echo "${m}K" > /sys/block/zram$n/disksize && mkswap /dev/zram$n >/dev/null && swapon -p 100 /dev/zram$n && echo $n > /run/kernice-zram
}
v() { grep -q '^/dev/zram' /proc/swaps && w "$1" "$2"; }
a() { d || v "$1" "$2"; }
t() { grep -q '\\[always\\]' "$1" 2>/dev/null && w "$1" "$2"; }
"""
# d: whether there is a good part of the memory kept on the disk too: half of the RAM or more (estimated). Nothing goes there until the compressed one is
# full, so a big one takes all the RAM and the programs die with the disk still empty. As big as the RAM, and reading ahead as before (the disk needs it), more
# programs fit than without Kernice, with a fast disk and with a slow one (measured with 160, 256, 512 and 768 MB). With 128 MB (87 for the programs) it takes
# what they need to go to the disk, and 2 fit instead of 32: there is none
# q: whether the disk where that is kept is one without moving parts, and inside the PC (a card or a USB may say the same and be slow). With one of those and
# little memory there is none either: it takes the RAM of the big programs, and Firefox took 14 to 19 s to open instead of 4 to 11 (384 MB).
# From 768 MB on it is the other way round: 1.8 and 2.6 s with it, 2.4 and 4.6 without. The limit, 640, is between what was measured
AHEAD = "/proc/sys/vm/page-cluster"
# With less than 512 MB Linux turns the large pages off by itself. Any value but «never» wakes up what makes them, and that keeps memory apart for it that the
# programs lose: it is only set where they are on for everything
LARGE = "/sys/kernel/mm/transparent_hugepage/enabled"
ONLY_ZRAM = ("/proc/sys/vm/swappiness", AHEAD, "/proc/sys/vm/watermark_boost_factor", "/sys/module/zswap/parameters/enabled")     # good with it, and bad if it did not turn on


def _boot(change):
    """Rewrites what is set at each start. With nothing left, not a file of it stays."""
    data = load(STATE / "boot.json", {})
    change(data)
    data = {k: v for k, v in data.items() if v}
    sh = STATE / "boot.sh"
    if not data:
        if tool("systemctl") and UNIT.exists():
            run(["systemctl", "disable", UNIT.name], 30)
        for f in (UNIT, CRON, sh, STATE / "boot.json"):
            with contextlib.suppress(OSError):
                f.unlink()
        if tool("systemctl"):
            run(["systemctl", "daemon-reload"], 30)
        return
    if not os.path.isdir("/run/systemd/system") and not CRON.parent.is_dir():
        raise Refused("err.noboot")        # it would be lost the next time the PC starts, and nobody would know
    save(STATE / "boot.json", data)
    rows = ["z"] if data.get("zram") else []       # how big, it is seen at each start: the PC may have another memory by then
    rows += [f"{'a' if p == AHEAD else 't' if p == LARGE else 'v' if p in ONLY_ZRAM else 'w'} '{p}' '{v}'" for p, v in sorted(data.get("sys", {}).items())]
    save(sh, SCRIPT + "\n".join(rows) + "\nexit 0\n")
    if os.path.isdir("/run/systemd/system"):
        UNIT.write_text(f"[Unit]\nDescription=Kernice: memory settings\nAfter=local-fs.target systemd-sysctl.service\n\n"
                        f"[Service]\nType=oneshot\nRemainAfterExit=yes\nExecStart=/bin/sh {sh}\n\n[Install]\nWantedBy=multi-user.target\n")
        run(["systemctl", "daemon-reload"], 30)
        run(["systemctl", "enable", UNIT.name], 30)
    elif CRON.parent.is_dir():
        CRON.write_text(f"@reboot root /bin/sh {sh}\n")


def at_boot(key, path, value):
    """Sets a value of the kernel now and at every start."""
    if not set_sys(key, path, value):
        return False
    journal().add(key, "boot", {"at": path})
    _boot(lambda d: d.setdefault("sys", {}).update({path: str(value)}))
    return True


def renewed():
    """Another version of Kernice is in: what is set at each start is written its way. What is on now waits for the next start."""
    if (STATE / "boot.json").exists():
        _boot(lambda _d: None)


@undoes("boot")
def _unboot(d):
    _boot(lambda b: b.pop("zram", None) if d["at"] == "zram" else b.get("sys", {}).pop(d["at"], None))


@undoes("zram")
def _unzram(_d):
    journal().undo("boost", "vm")       # its values are only good with it: without it, everything would go to the disk
    n = read("/run/kernice-zram")
    if not n.isdigit() or not re.search(rf"^/dev/zram{n}\s", read("/proc/swaps"), re.M):
        return
    m = {k: int(v) * 1024 for k, v in re.findall(r"^(\w+):\s+(\d+)", read("/proc/meminfo"), re.M)}
    row = re.search(rf"^/dev/zram{n}\s+\S+\s+\d+\s+(\d+)", read("/proc/swaps"), re.M)
    if int(row[1]) * 1024 > m["MemAvailable"] * 0.8:
        return   # it does not fit in the RAM now. It is already out of the start: the next time the PC starts it is gone
    if ok(["swapoff", f"/dev/zram{n}"], 300):
        for f, v in ((f"/sys/block/zram{n}/reset", "1"), ("/sys/class/zram-control/hot_remove", n)):
            with contextlib.suppress(OSError):
                Path(f).write_text(v)
        os.unlink("/run/kernice-zram")


def has_zram():
    return bool(re.search(r"^/dev/zram", read("/proc/swaps"), re.M))


def on_disk(least=0):
    """The same as `d` in what runs at each start. With `least`, only if the PC has less than those kB."""
    m = re.search(r"^MemTotal:\s+(\d+)", read("/proc/meminfo"), re.M)
    return bool(m) and not 0 < least <= int(m[1]) and sum(int(k) for k in re.findall(r"^/(?!dev/zram)\S+\s+\S+\s+(\d+)", read("/proc/swaps"), re.M)) * 2 >= int(m[1])


def quick():
    """Is what is kept on the disk on a fast one? It asks what runs at each start, so that both say the same."""
    return ok(["/bin/sh", "-c", SCRIPT + "q"], 10)


def can_zram():
    """Some kernels, like those of rented machines, come without it."""
    return has_zram() or not on_disk(114688) and not (on_disk(655360) and quick()) and (os.path.isdir("/sys/class/zram-control") or ok(["modinfo", "zram"], 10))


@tweak("zram", "linux", when=can_zram)
def zram():
    if has_zram():
        return
    if run(["modprobe", "zram"], 20)[0] and not os.path.isdir("/sys/class/zram-control"):
        raise Refused("err.nozram")
    journal().add("zram", "zram", {"at": "zram"})
    journal().add("zram", "boot", {"at": "zram"})
    _boot(lambda d: d.update(zram=True))
    run(["/bin/sh", str(STATE / "boot.sh")], 60)
    if not has_zram():
        raise Refused("err.nozram")


@tweak("vm", "linux", when=can_zram)
def vm():
    """With zram, putting aside is cheaper than reading from the disk again: the kernel's own guide says to go over 100."""
    if not has_zram():
        raise Refused("err.nozram")
    if not at_boot("vm", "/proc/sys/vm/swappiness", 180):
        at_boot("vm", "/proc/sys/vm/swappiness", 100)
    # watermark_scale_factor stays as it is: 125, as others advise, takes 3.7 % of the RAM from the programs (550 MB of 16 GB, measured)
    for path in ([] if on_disk() else [AHEAD]) + ["/proc/sys/vm/watermark_boost_factor"]:
        at_boot("vm", path, 0)
    if read("/sys/module/zswap/parameters/enabled") == "Y":   # compressing twice is of no use
        at_boot("vm", "/sys/module/zswap/parameters/enabled", "N")


@tweak("lru", "linux", when=lambda: os.path.exists("/sys/kernel/mm/lru_gen/enabled"))
def lru():
    if not int(read("/sys/kernel/mm/lru_gen/enabled") or "0", 16) & 1:
        at_boot("lru", "/sys/kernel/mm/lru_gen/enabled", "0x0007")


@tweak("thp", "linux", level=2, when=lambda: os.path.exists(LARGE))
def thp():
    if "[always]" in read(LARGE):
        at_boot("thp", LARGE, "madvise")


def unit_state(unit, user=False):
    c = ["systemctl", *(["--user"] if user else [])]
    return run([*c, "is-enabled", unit], 10)[1].split("\n")[0].strip(), run([*c, "is-active", unit], 10)[1].strip() == "active"


def unit_off(key, unit, user=False, group="boost", mask=False):
    """A service that does not start by itself any more. Whoever needs it can still start it, except with `mask`: some are called by the programs
    themselves as soon as they open, and «off» would last until then."""
    enabled, active = unit_state(unit, user)
    if enabled not in ("enabled", "static", "disabled") if mask else enabled != "enabled" and not (active and enabled in ("static", "enabled-runtime")):
        return
    c = ["systemctl", *(["--user"] if user else [])]
    rid = journal().add(key, "unit", {"at": unit, "enabled": enabled == "enabled", "active": active, "user": user, **({"mask": True} if mask else {})}, group)
    code = run([*c, "mask", "--now", unit] if mask else [*c, "disable", "--now", unit] if enabled == "enabled" else [*c, "stop", unit], 60)[0]
    if code and rid and mask:
        journal().undo(ids=[rid])


@undoes("unit")
def _unit(d):
    c = ["systemctl", *(["--user"] if d["user"] else [])]
    if not d.get("mask"):
        for _ in range(2):
            if "No files found" not in run([*c, "cat", d["at"]], 30)[1]:
                break
            run([*c, "daemon-reload"], 60)      # its file may have just come back
        else:
            return          # its program is not here any more: there is nothing to put back
    if d.get("mask"):       # it was only covered: whether it starts by itself was never touched
        if not ok([*c, "unmask", d["at"]], 60):
            raise OSError(d["at"])
    elif d["enabled"] and not ok([*c, "enable", d["at"]], 60):
        raise OSError(d["at"])
    if d["active"]:
        run([*c, "start", "--no-block", d["at"]], 60)


def _none_of(*patterns):
    return not any(glob.glob(p) for p in patterns)


# Only what this PC cannot use, or what sends reports of errors to others
IDLE_UNITS = [
    ("multipathd.service", lambda: not any(read(p).startswith("mpath-") for p in glob.glob("/sys/block/dm-*/dm/uuid"))),
    ("pcscd.service", lambda: unit_state("pcscd.socket")[0] == "enabled"),   # it starts when a card reader is asked for
    ("whoopsie.service", lambda: True), ("kerneloops.service", lambda: True),
    ("cups-browsed.service", lambda: not run(["lpstat", "-e"], 10)[1].strip()),   # it is who finds the network printers
    ("thermald.service", lambda: "GenuineIntel" not in read("/proc/cpuinfo")),
]


@tweak("units", "linux", when=lambda: os.path.isdir("/run/systemd/system"))
def units():
    for unit, useless in IDLE_UNITS:
        if useless():
            unit_off("units", unit)


@tweak("modem", "linux", level=2, when=lambda: os.path.isdir("/run/systemd/system") and _none_of("/sys/class/net/ww*", "/dev/cdc-wdm*", "/dev/ttyUSB*", "/dev/ttyACM*", "/dev/wwan*"))
def modem():
    unit_off("modem", "ModemManager.service")


def _sized():
    """Has somebody already said how much the log can take? Theirs stays."""
    files = [Path("/etc/systemd/journald.conf"), *(f for d in ("/etc", "/run", "/usr/lib", "/lib") for f in Path(d, "systemd/journald.conf.d").glob("*.conf") if f.name != "kernice.conf")]
    return any(re.search(r"^\s*(System|Runtime)MaxUse\s*=\s*\S", read(f), re.M) for f in files)


@tweak("journal", "linux", when=lambda: os.path.isdir("/run/systemd/system") and not _sized())
def journal_size():
    """The log of the system keeps less in RAM and on the disk."""
    journal().add("journal", "cmd", {"at": "journald", "back": ["systemctl", "try-restart", "systemd-journald"], "may_fail": True})      # what is undone last: with the file already gone
    set_file("journal", "/etc/systemd/journald.conf.d/kernice.conf", "[Journal]\nSystemMaxUse=200M\nRuntimeMaxUse=16M\n")
    run(["systemctl", "try-restart", "systemd-journald"], 30)


def gset(key, schema, name, value):
    code, old = run(["gsettings", "get", schema, name], 10)
    if code == 0 and old.strip() != value:
        journal().add(key, "cmd", {"at": f"{schema} {name}", "back": wish(schema, name, old.strip()), "may_fail": True})
        run(["gsettings", "set", schema, name, value], 10)


EFFECTS = [(("gnome", "unity", "budgie", "pantheon"), [("org.gnome.desktop.interface", "enable-animations")]),
           (("cinnamon",), [("org.cinnamon", "desktop-effects"), ("org.cinnamon.desktop.interface", "enable-animations")]),
           (("mate",), [("org.mate.interface", "enable-animations")])]


def _effects():
    """Those of the desktop in use: the settings of the others may be here too, and nobody reads them."""
    desk = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    return [row for names, rows in EFFECTS if any(n in desk for n in names) for row in rows]


@tweak("effects", "linux", "user", 2, when=lambda: bool(tool("gsettings") and _effects()))
def effects_linux():
    for schema, name in _effects():
        gset("effects", schema, name, "false")


@tweak("index", "linux", "user", 2, when=lambda: os.path.isdir("/run/systemd/system"))
def index_linux():
    """The one that reads all your files to find them sooner."""
    for unit in ("tracker-miner-fs-3.service", "localsearch-3.service", "tracker-miner-fs.service"):
        unit_off("index", unit, True, mask=True)
    if tool("balooctl") or tool("balooctl6"):
        b = "balooctl6" if tool("balooctl6") else "balooctl"
        if "running" in run([b, "status"], 15)[1].lower():
            journal().add("index", "cmd", {"at": "baloo", "back": [b, "enable"], "may_fail": True})
            run([b, "disable"], 30)


SHOPS = ["org.gnome.Software.desktop", "gnome-software-service.desktop", "org.kde.discover.notifier.desktop", "update-notifier.desktop", "mintupdate.desktop", "snap-userd-autostart.desktop"]


def autostart_off(key, name, group="boost"):
    """What an app starts with the session, hidden the way the standard says: with a copy of the user that says no."""
    source = next((p for p in (HOME / ".config/autostart" / name, Path("/etc/xdg/autostart") / name) if p.is_file()), None)
    if not source:
        return False
    body = source.read_text("utf-8", "replace")
    if re.search(r"^Hidden\s*=\s*true", body, re.M | re.I):
        return True
    head, rest = body.split("\n", 1) if "\n" in body else (body, "")
    while not head.startswith("[Desktop Entry]") and rest:
        head, rest = rest.split("\n", 1) if "\n" in rest else (rest, "")
    rest = re.sub(r"(?mi)^Hidden[ \t]*=.*$", "", rest)
    set_file(key, HOME / ".config/autostart" / name, f"[Desktop Entry]\nHidden=true\n{rest}", group)
    return True


@tweak("shops", "linux", "user", 2, when=lambda: any(os.path.exists(f"/etc/xdg/autostart/{n}") for n in SHOPS[:3]))
def shops():
    """The app shop open all day in the background. It still opens when you ask for it."""
    for n in SHOPS[:3]:
        autostart_off("shops", n)


@tweak("net", "linux", level=3, when=lambda: ok(["modinfo", "tcp_bbr"], 10))
def net():
    """Google's BBR, for connections that lose packets."""
    run(["modprobe", "tcp_bbr"], 10)
    at_boot("net", "/proc/sys/net/core/default_qdisc", "fq")
    at_boot("net", "/proc/sys/net/ipv4/tcp_congestion_control", "bbr")


# ------------------------------------------------------------------------------------------------------------------------- Windows
CDM = r"HKCU\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager"
ADVANCED = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
# Start with Windows and hardly anyone uses them. Microsoft's own table marks them «OK to disable»; here they stay «when asked».
ON_DEMAND = ["Fax", "MapsBroker", "WMPNetworkSvc", "wisvc", "TrkWks", "AJRouter", "PcaSvc", "edgeupdate", "gupdate", "AdobeARMservice", "brave", "SkypeUpdate", "dbupdate"]
TASKS = [r"\Microsoft\Windows\Application Experience\Microsoft Compatibility Appraiser", r"\Microsoft\Windows\Application Experience\ProgramDataUpdater",
         r"\Microsoft\Windows\Customer Experience Improvement Program\Consolidator", r"\Microsoft\Windows\Customer Experience Improvement Program\UsbCeip",
         r"\Microsoft\Windows\Feedback\Siuf\DmClient", r"\Microsoft\Windows\Feedback\Siuf\DmClientOnScenarioDownload", r"\Microsoft\Windows\Maps\MapsUpdateTask"]


def task_off(key, name, group="boost"):
    code, xml = run(["schtasks", "/Query", "/TN", name, "/XML"], 20)
    if code or re.search(r"<Settings>.*?<Enabled>false</Enabled>", xml, re.S):
        return
    note = journal().add(key, "cmd", {"at": name, "back": ["schtasks", "/Change", "/TN", name, "/ENABLE"]}, group)
    if not ok(["schtasks", "/Change", "/TN", name, "/DISABLE"], 20) and note:
        journal().drop(note)


@tweak("services", "windows")
def services_windows():
    names = win.subkeys(win.SERVICES)
    for s in ON_DEMAND:
        for n in names:
            if (n.lower() == s.lower() or n.lower().startswith("googleupdater")) and win.service(n) == 2:
                win.set_service("services", n, 3)


@tweak("telemetry", "windows")
def telemetry():
    at = r"HKLM\SOFTWARE\Policies\Microsoft\Windows\DataCollection"
    if win.get(at, "AllowTelemetry") != 0:          # whoever had it lower keeps it lower
        win.set_reg("telemetry", at, "AllowTelemetry", 1)
    for s in ("DiagTrack", "RetailDemo"):
        win.set_service("telemetry", s, 4)
    for t in TASKS:
        task_off("telemetry", t)


@tweak("compress", "windows")
def compress():
    """The memory compression of Windows, if someone turned it off."""
    now = (psj("Get-MMAgent | Select-Object MemoryCompression,PageCombining") or [{}])[0]
    for name, flag in (("MemoryCompression", "-MemoryCompression"), ("PageCombining", "-PageCombining")):
        if now.get(name) is not False:
            continue
        win.set_service("compress", "SysMain", 2)      # who does it: Windows would turn it on by itself, and nobody would turn it off again
        note = journal().add("compress", "cmd", {"at": name, "back": ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_with(f"Disable-MMAgent {flag}")]})
        if not psj(f"Enable-MMAgent {flag} -ErrorAction Stop; 1") and note:
            journal().drop(note)


@tweak("pagefile", "windows", restart=True, when=lambda: win.mem()[0] < 32 << 30)
def pagefile():
    """Without a page file, Windows closes programs when the RAM is full: let Windows manage it."""
    key = r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management"
    if not [x for x in win.get(key, "PagingFiles", []) or [] if x.strip()]:
        win.set_reg("pagefile", key, "PagingFiles", [r"?:\pagefile.sys"], win.winreg.REG_MULTI_SZ)


def of_taskbar(key, name):
    """Off, in the folder of the taskbar. Windows 11 guards it (UCPD): it can be made and written in, but not taken out again. An account without it has
    never had a taskbar: there is nothing to set there, and an empty folder would stay for good."""
    if win.there(ADVANCED):
        win.set_reg(key, ADVANCED, name, 0)


@tweak("ads", "windows", "user")
def ads():
    for n in ("SilentInstalledAppsEnabled", "SystemPaneSuggestionsEnabled", "SoftLandingEnabled", "PreInstalledAppsEnabled", "OemPreInstalledAppsEnabled", "ContentDeliveryAllowed",
              "SubscribedContent-338388Enabled", "SubscribedContent-338389Enabled", "SubscribedContent-353698Enabled", "SubscribedContent-338393Enabled"):
        if win.get(CDM, n) not in (None, 0):
            win.set_reg("ads", CDM, n, 0)
    of_taskbar("ads", "Start_IrisRecommendations")
    of_taskbar("ads", "ShowSyncProviderNotifications")


@tweak("dvr", "windows", "user")
def dvr():
    """Recording games all the time, in case you want the last seconds."""
    win.set_reg("dvr", r"HKCU\System\GameConfigStore", "GameDVR_Enabled", 0)
    win.set_reg("dvr", r"HKCU\Software\Microsoft\Windows\CurrentVersion\GameDVR", "AppCaptureEnabled", 0)
    win.set_reg("dvr", r"HKCU\Software\Microsoft\GameBar", "AutoGameModeEnabled", 1)


@tweak("sharing", "windows")
def sharing():
    """Sending Windows updates to other people's PCs with your connection."""
    win.set_reg("sharing", r"HKLM\SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization", "DODownloadMode", 0)


# Windows 11 guards this one with a driver (UCPD): what is made there can neither be written nor taken out again, so it is not even tried.
@tweak("widgets", "windows", level=2, when=lambda: win.get(r"HKLM\SYSTEM\CurrentControlSet\Services\UCPD", "Start", 4) == 4)
def widgets():
    if sys.getwindowsversion().build >= 22000:
        win.set_reg("widgets", r"HKLM\SOFTWARE\Policies\Microsoft\Dsh", "AllowNewsAndInterests", 0)
    else:
        win.set_reg("widgets", r"HKLM\SOFTWARE\Policies\Microsoft\Windows\Windows Feeds", "EnableFeeds", 0)


@tweak("ai", "windows", level=2)
def ai():
    win.set_reg("ai", r"HKLM\SOFTWARE\Policies\Microsoft\Windows\WindowsAI", "DisableAIDataAnalysis", 1)
    win.set_reg("ai", r"HKLM\SOFTWARE\Policies\Microsoft\Windows\WindowsCopilot", "TurnOffWindowsCopilot", 1)


@tweak("browsers", "windows", level=2)
def browsers():
    """Browsers that stay open after you close them."""
    win.set_reg("browsers", r"HKLM\SOFTWARE\Policies\Microsoft\Edge", "StartupBoostEnabled", 0)
    win.set_reg("browsers", r"HKLM\SOFTWARE\Policies\Microsoft\Edge", "BackgroundModeEnabled", 0)
    if win.subkeys(r"HKLM\SOFTWARE\Google\Chrome") or win.values(r"HKLM\SOFTWARE\Google\Chrome"):
        win.set_reg("browsers", r"HKLM\SOFTWARE\Policies\Google\Chrome", "BackgroundModeEnabled", 0)


@tweak("background", "windows", "user", 2)
def background():
    win.set_reg("background", r"HKCU\Software\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications", "GlobalUserDisabled", 1)


@tweak("effects", "windows", "user", 2)
def effects_windows():
    of_taskbar("effects", "TaskbarAnimations")
    win.set_reg("effects", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "EnableTransparency", 0)
    win.set_reg("effects", r"HKCU\Control Panel\Desktop\WindowMetrics", "MinAnimate", "0", win.SZ)


@tweak("svchost", "windows", level=2, restart=True)
def svchost():
    """Windows splits its services into dozens of processes from 3.5 GB of RAM on. Together they take less."""
    win.set_reg("svchost", r"HKLM\SYSTEM\CurrentControlSet\Control", "SvcHostSplitThresholdInKB", win.mem()[0] // 1024 + (1 << 20))


@tweak("search", "windows", level=3)
def search():
    win.set_service("search", "WSearch", 4)


@tweak("hibernate", "windows", level=3)
def hibernate():
    """The file that keeps the RAM on the disk: gigabytes back, but the PC starts slower and cannot hibernate."""
    if win.get(r"HKLM\SYSTEM\CurrentControlSet\Control\Power", "HibernateEnabled", 0):
        journal().add("hibernate", "cmd", {"at": "hibernate", "back": ["powercfg", "/hibernate", "on"]})
        run(["powercfg", "/hibernate", "off"], 30)


# --------------------------------------------------------------------------------------------------------------------------- macOS
def pmset(key, group, options, only="bcu"):
    """How a Mac spends, each source with its own value (battery, plugged in, UPS). options: [(name, value)], from which the first one this Mac has."""
    have = {}
    for source, body in re.findall(r"^(Battery|AC|UPS) Power:[ \t]*\n((?:[ \t]+.*\n?)*)", run(["pmset", "-g", "custom"], 10)[1], re.M):
        have["-" + {"Battery": "b", "AC": "c", "UPS": "u"}[source]] = dict(re.findall(r"^\s+(\w+)[ \t]+(-?\d+)[ \t]*$", body, re.M))
    for name, want in options:
        if any(name in v for v in have.values()):
            was = {s: v[name] for s, v in have.items() if s[1] in only and v.get(name, want) != want}
            if was:
                journal().add(key, "many", {"at": name, "back": [["pmset", s, name, v] for s, v in was.items()]}, group)
            for s in was:
                run(["pmset", s, name, want], 10)
            return bool(was)
    return False


def default(key, domain, name, kind, value, group="boost", then=None):
    """A setting of the Mac. `then`: the order that makes it be seen when it goes back. Says whether there was something to change."""
    code, old = run(["defaults", "read", domain, name], 10)
    old = old.strip()
    t = re.sub(r"^Type is ", "", run(["defaults", "read-type", domain, name], 10)[1].strip())
    t = {"boolean": "bool", "integer": "int"}.get(t, t)
    if t == "bool":        # it reads 1 and 0 and is written with words
        old = {"1": "true", "0": "false"}.get(old, old)
    if code == 0 and old == str(value):
        return False
    back = ["defaults", "write", domain, name, f"-{t}", old] if code == 0 else ["defaults", "delete", domain, name]
    journal().add(key, "cmd", {"at": f"{domain} {name}", "back": back, "may_fail": True, **({"then": then} if then else {})}, group)
    run(["defaults", "write", domain, name, f"-{kind}", str(value)], 10)
    return True


@tweak("effects", "mac", "user", 2)
def effects_mac():
    default("effects", "NSGlobalDomain", "NSAutomaticWindowAnimationsEnabled", "bool", "false")
    again = ["killall", "Dock"]        # once: with the last one to go back, which is the first one written down
    for name, kind, value in (("launchanim", "bool", "false"), ("expose-animation-duration", "float", "0.1")):
        if default("effects", "com.apple.dock", name, kind, value, then=again):
            again = None


@tweak("reopen", "mac", "user")
def reopen():
    """Every window of yesterday opened again when the Mac starts."""
    default("reopen", "com.apple.loginwindow", "TALLogoutSavesState", "bool", "false")


@tweak("nap", "mac")
def nap():
    """Waking up while it sleeps to look for mail."""
    pmset("nap", "boost", [("powernap", "0")])


# ---------------------------------------------------------------------------------------------------------------------------- orders
def rows():
    """What was changed, by the administrator and by the user."""
    from core import USER, Journal
    return Journal(STATE / "undo.json").all() + Journal(USER / "undo.json").all()


def listing():
    done = {r["key"] for r in rows() if r["group"] == "boost"}
    out = []
    for k, t in TWEAKS.items():
        with contextlib.suppress(Exception):
            if k in done or t["when"]():
                out.append({"id": k, "on": k in done, "level": t["level"], "restart": t["restart"], "advised": t["level"] == 1 or t["level"] == 2 and machine.low()})
    return out


def _apply(side, ctx, args):
    ids = [i for i in args.get("ids", []) if i in TWEAKS and TWEAKS[i]["side"] == side]
    out = {"done": [], "already": [], "failed": []}
    if ids and side == "root" and WIN:
        ctx.say("boost.point")
        win.restore_point()
    for n, i in enumerate(ids):
        ctx.bar(n / len(ids))
        ctx.say(f"tw.{i}")
        before = len(journal().all())
        try:
            if TWEAKS[i]["when"]():
                TWEAKS[i]["do"]()
            if len(journal().all()) > before:
                out["done"].append(i)
            else:
                out["already"].append(i)
                journal().add(i, "none", {"at": i})
        except Refused as e:
            out["failed"].append({"id": i, "key": e.key, "a": e.args_})
        except PermissionError:
            out["failed"].append({"id": i, "key": "err.guarded"})
        except Exception as e:   # one that fails is put back, and the rest go on
            out["failed"].append({"id": i, "why": f"{type(e).__name__}: {e}"[:200]})
        if out["failed"] and out["failed"][-1]["id"] == i:
            journal().undo("boost", i)
    ctx.bar(1)
    return out


@action("boost", "root")
def _boost_root(ctx, args):
    return _apply("root", ctx, args)


@action("boost", "user")
def _boost_user(ctx, args):
    out = _apply("user", ctx, args)
    if MAC and "effects" in out["done"]:
        run(["killall", "Dock"], 10)
    return out


def _of_root(args):
    return any(TWEAKS.get(i, {}).get("side") == "root" for i in args.get("ids", []))


needs_root("boost", _of_root)


def _off(side, args):
    ids = {i for i in args.get("ids", []) if i in TWEAKS and TWEAKS[i]["side"] == side}
    failed = []
    for i in ids:
        failed += journal().undo("boost", i)[1]
    return {"failed": failed}


@action("unboost", "root")
def _unboost_root(_ctx, args):
    return _off("root", args)


@action("unboost", "user")
def _unboost_user(_ctx, args):
    return _off("user", args)


needs_root("unboost", _of_root)
