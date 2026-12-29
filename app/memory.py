# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""RAM: what is used, by whom, and how to need less of it without closing anything.

Linux: what the programs are not using now goes, compressed, to zram (about a third of its size) and never to the disk. New kernels
choose the coldest pages themselves (memory.reclaim of cgroup v2); in the rest Kernice looks for a few seconds at which parts of each
program nobody touches. Windows: working sets are emptied, and what was not in use goes to the memory
compression of Windows. macOS compresses by itself: only the disk cache is given back. The figures are always measured, never estimated."""
from __future__ import annotations

import contextlib
import os
import re
import signal
import time
from pathlib import Path

from core import LINUX, MAC, WIN, Refused, action, read, run, who

if WIN:
    import win

MB = 1 << 20
CG = Path("/sys/fs/cgroup")

# Never put to sleep: the desktop, the sound, what talks to the hardware, what protects the PC, who keeps keys or mounts disks, the
# shops that start games and Kernice itself.
EXACT = """su sudo login bash zsh fish sh dash ash tmux screen init at-spi2-registr i3 sway river labwc marco awesome bspwm openbox fluxbox icewm muffin mutter
cinnamon marco compton picom gdm sddm lightdm xorg xwayland x steam lutris heroic wine wineserver wine64 origin upc obs vgc vgtray riotclient avp egui ekrn
registry idle csrss smss wininit winlogon services lsass lsaiso svchost dwm explorer sihost fontdrvhost taskhostw ctfmon textinputhost audiodg spoolsv conhost dllhost
runtimebroker shellexperiencehost startmenuexperiencehost searchhost applicationframehost systemsettings logonui taskmgr wudfhost msmpeng nissrv igfxem rtkuwp ravbg64
windowserver loginwindow dock finder systemuiserver controlcenter notificationcenter coreaudiod kernel_task launchd windowmanager cfprefsd terminal iterm2 iterm
discord vesktop mumble rclone sshfs encfs cryfs gocryptfs mergerfs s3fs onedriver insync ntfs-3g veracrypt keepassxc jack jackd sshd ssh runner.worker runner.listener
provisioner hosted-compute-agent waagent""".split()
KEEP = re.compile(r"(?:" + "|".join(map(re.escape, EXACT)) + r")$|(?:kernice|python|pkexec|polkit|systemd|dbus|gvfs|xdg-|ibus|fcitx|mozc|goa-|gsd-|ssh-agent|gpg-agent|gnome-(?:shell|session|"
                  r"keyring|settings|terminal)|csd-|cinnamon-|nemo-desktop|plasma|kwin|kded|kglobal|ksmserver|ksecret|kwallet|kactivity|kscreen|kaccess|startplasma|konsole|xterm|xfce|"
                  r"xfwm|xfdesktop|xfsettingsd|lxqt|lxpanel|lxsession|pcmanfm-desktop|hypr|wayfire|weston|mate-|budgie|cosmic|x11|nm-applet|blueman|pipewire|wireplumber|pulse|"
                  r"easyeffects|steamwebhelper|gameoverlay|proton|pressure-vessel|gamescope|gamemode|mangohud|epicgames|epicweb|goggalaxy|galaxyclient|battle\.net|eadesktop|"
                  r"eabackground|ubisoftconnect|vanguard|easyanticheat|beservice|teamspeak|ts3client|system|securityhealth|mpdefender|avast|avg|kaspersky|bdagent|mbam|"
                  r"nvcontainer|nvdisplay|nvidia|radeon|amdr|igfx|rtk|openvpn|wireguard|tailscale|nordvpn|protonvpn|runner)", re.I)


def usage():
    """Bytes: total, used (what is really not available) and, in Linux, what zram keeps and what it takes."""
    if LINUX:
        m = {k: int(v.split()[0]) * 1024 for k, v in (r.split(":", 1) for r in read("/proc/meminfo").splitlines() if ":" in r)}
        avail = m.get("MemAvailable", m.get("MemFree", 0) + m.get("Cached", 0))
        out = {"total": m["MemTotal"], "used": m["MemTotal"] - avail, "swap": m.get("SwapTotal", 0) - m.get("SwapFree", 0), "swap_total": m.get("SwapTotal", 0)}
        kept = takes = 0
        for z in Path("/sys/block").glob("zram*"):
            s = read(z / "mm_stat").split()
            if len(s) > 2:
                kept, takes = kept + int(s[0]), takes + int(s[2])
        return dict(out, zram=kept, zram_takes=takes)
    if WIN:
        total, avail = win.mem()
        return {"total": total, "used": total - avail, "swap": 0, "swap_total": 0}
    total = int(run(["sysctl", "-n", "hw.memsize"], 5)[1] or 0)
    text = run(["vm_stat"], 5)[1]
    page = int((re.search(r"page size of (\d+)", text) or [0, 4096])[1])
    n = {k.strip().strip('"'): int(v) for k, v in re.findall(r"^(.+?):\s+(\d+)\.", text, re.M)}
    # the same sum as «Memory used» of Activity Monitor: of the programs, of the system and compressed
    used = (n.get("Anonymous pages", 0) - n.get("Pages purgeable", 0) + n.get("Pages wired down", 0) + n.get("Pages occupied by compressor", 0)) * page
    return {"total": total, "used": min(total, max(0, used)), "swap": 0, "swap_total": 0}


def processes():
    """Each process: pid, parent, name, path, bytes of its own, user."""
    out = []
    if WIN:
        return [{"pid": p, "ppid": pp, "name": re.sub(r"\.exe$", "", n, flags=re.I), "path": path, "mem": used, "uid": s} for p, pp, n, path, used, s in win.processes()]
    if MAC:
        for row in run(["ps", "-axo", "pid=,ppid=,uid=,rss=,comm="], 15)[1].splitlines():
            f = row.split(None, 4)
            if len(f) == 5:
                app = re.search(r"/([^/]+)\.app/", f[4])
                out.append({"pid": int(f[0]), "ppid": int(f[1]), "uid": int(f[2]), "mem": int(f[3]) * 1024, "path": f[4], "name": app[1] if app else os.path.basename(f[4])})
        return out
    page = os.sysconf("SC_PAGE_SIZE")
    for p in Path("/proc").iterdir():
        if not p.name.isdigit():
            continue
        with contextlib.suppress(OSError, ValueError, IndexError):
            stat = (p / "stat").read_text(errors="replace")
            comm, rest = stat[stat.index("(") + 1:stat.rindex(")")], stat[stat.rindex(")") + 2:].split()
            size = (p / "statm").read_text().split()
            path = ""
            with contextlib.suppress(OSError):
                path = os.readlink(p / "exe")
            swap = re.search(r"VmSwap:\s+(\d+)", read(p / "status"))
            out.append({"pid": int(p.name), "ppid": int(rest[1]), "uid": p.stat().st_uid, "name": comm, "path": path.replace(" (deleted)", ""), "state": rest[0],
                        "mem": (int(size[1]) - int(size[2])) * page, "swap": int(swap[1]) * 1024 if swap else 0})
    return out


ALIAS = {"web content": "firefox", "isolated web co": "firefox", "webextensions": "firefox", "privileged cont": "firefox", "chrome_crashpad": "chrome"}


def app_name(p):
    """The program a process belongs to: the many of a browser are one."""
    base = re.sub(r"\.(exe|bin)$", "", re.split(r"[\\/]", p["path"])[-1], flags=re.I) if p["path"] else ""
    name = base if base and not re.match(r"(python|perl|ruby|node|java|electron|gjs|sh|bash|dash|busybox)", base, re.I) else p["name"]
    return ALIAS.get(name.lower(), name)


def apps(uid=None, least=25 * MB):
    """The programs open now, the biggest first, and whether each one can be put to sleep."""
    if uid is None:
        uid = win.session() if WIN else who()[0]
    mine, groups = processes(), {}
    family = _family(mine)
    for p in mine:
        if p["uid"] != uid or p["pid"] == os.getpid():
            continue
        g = groups.setdefault(app_name(p).lower(), {"name": app_name(p), "mem": 0, "swap": 0, "pids": [], "asleep": False})
        g["mem"] += p["mem"]
        g["swap"] += p.get("swap", 0)
        g["pids"].append(p["pid"])
        g["asleep"] |= p.get("state") == "T"
    out = [dict(g, can=not KEEP.match(g["name"]) and not family & set(g["pids"])) for g in groups.values() if g["mem"] + g["swap"] >= least or g["asleep"]]
    if WIN or MAC:
        slept = set(SLEPT)
        for g in out:
            g["asleep"] = bool(slept & set(g["pids"]))
    return sorted(out, key=lambda g: -g["mem"])


SLEPT = set()     # Windows and macOS do not say who is stopped: the ones this Kernice put to sleep


def _mounts(pid):
    """This process serves a disk (rclone, sshfs…): asleep, whoever opened that folder would wait for ever."""
    with contextlib.suppress(OSError):
        return any(os.readlink(f) == "/dev/fuse" for f in Path(f"/proc/{pid}/fd").iterdir())
    return False


def _family(mine):
    """Who started Kernice, up to the first process: never to sleep either."""
    up, pid, out = {p["pid"]: p["ppid"] for p in mine}, os.getpid(), set()
    while pid and pid not in out:
        out.add(pid)
        pid = up.get(pid)
    return out


def _signal(pid, sleep):
    if WIN:
        return win.suspend(pid, sleep)
    with contextlib.suppress(OSError):
        os.kill(pid, signal.SIGSTOP if sleep else signal.SIGCONT)
        return True
    return False


def sleep(names, uid=None, whole=True):
    """Stops programs where they are, with nothing lost, and gives their RAM back. (pids that are asleep)
    In Windows a stopped window can make others wait for its answer: unless `whole`, it only leaves them last in line for everything."""
    names, pids = {n.lower() for n in names}, []
    for g in apps(uid, 0):
        if g["name"].lower() in names and g["can"] and not g["asleep"] and not (LINUX and any(map(_mounts, g["pids"]))):
            if WIN and not whole:
                for p in g["pids"]:
                    win.efficient(p)
                    win.trim(p)
                continue
            pids += [p for p in g["pids"] if _signal(p, True)]
    SLEPT.update(pids)
    for p in pids:
        if WIN:
            win.trim(p)
        elif LINUX:
            page_out(p)
    return pids


def wake(pids):
    for p in pids:
        _signal(p, False)
        SLEPT.discard(p)


def awake_all(uid=None):
    """Any program of the user that was left asleep."""
    n = 0
    for g in apps(uid, 0):
        if g["asleep"] and g["can"]:
            wake(g["pids"])
            n += 1
    return n


def _cold(pid):
    """The parts of a program that hardly anyone has touched since its marks were wiped: [(start, end)]"""
    out, area, used = [], None, 0
    for a, b, what, n in re.findall(r"^(?:([0-9a-f]+)-([0-9a-f]+) .w.p |(Referenced|Anonymous): +(\d+) kB)", read(f"/proc/{pid}/smaps", 1 << 27), re.M):
        if a:
            area = int(a, 16), int(b, 16)
        elif what == "Referenced":
            used = int(n)
        elif area:
            if int(n) >= 128 and used <= int(n) / 4:
                out.append(area)
            area = None
    return out


def page_out(pid, areas):
    """Linux 5.10+: asks the kernel to put aside these parts of one process (process_madvise, MADV_PAGEOUT)."""
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)

    class Vec(ctypes.Structure):
        _fields_ = [("base", ctypes.c_void_p), ("len", ctypes.c_size_t)]
    fd = libc.syscall(434, pid, 0)
    if fd < 0:
        return
    try:
        for i in range(0, len(areas), 512):
            part = [Vec(a, b - a) for a, b in areas[i:i + 512]]
            libc.syscall(440, fd, (Vec * len(part))(*part), ctypes.c_size_t(len(part)), 21, 0)
    finally:
        os.close(fd)


# ------------------------------------------------------------------------------------------------------------------------- squeeze
MACHINES = re.compile(r"qemu|kvm|virtualbox|vbox|vmware|crosvm|firecracker|cloud-hyp", re.I)      # what goes on inside them cannot be seen from here


def _anon(group):
    m = re.search(r"^anon (\d+)", read(group / "memory.stat"), re.M)
    return int(m[1]) if m else 0


def _room():
    """What still fits in the compressed memory. What is put aside must never go to the disk."""
    return sum(int(size) - int(used) for size, used in re.findall(r"^/dev/zram\d+\s+\S+\s+(\d+)\s+(\d+)", read("/proc/swaps"), re.M)) * 1024


def _pressure():
    """How much of the last 10 s something waited for memory, in %."""
    m = re.search(r"some avg10=([\d.]+)", read("/proc/pressure/memory"))
    return float(m[1]) if m else 0.0


def _by_group(ctx, depth, enough):
    """The kernel chooses, the coldest first. False if this kernel cannot be told to leave the files in peace (before 6.16)."""
    groups = [g for g in (CG / "user.slice", CG / "system.slice") if (g / "memory.reclaim").exists()]
    want = {g: _anon(g) * depth for g in groups}
    total, asked, step = sum(want.values()) or 1, 0, max(4 * MB, min(64 * MB, usage()["total"] // 64))
    for g in groups:
        left, dry = want[g], 0
        while left > 0 and dry < 3 and not enough():
            n = int(min(step, left))
            try:
                (g / "memory.reclaim").write_text(f"{n} swappiness=max")
            except OSError as e:
                if e.errno == 22:
                    return False
                dry += 1        # it could not take out all of it
            left -= n
            asked += n
            ctx.bar(min(1, asked / total))
    return bool(groups)


def _by_program(ctx, depth, enough):
    """Program by program, the biggest first: what nobody has touched in four seconds."""
    todo = sorted((p for p in processes() if p["mem"] > 8 * MB and p["pid"] != os.getpid() and not MACHINES.search(p["name"] + p["path"])), key=lambda p: -p["mem"])
    for p in todo:
        with contextlib.suppress(OSError):
            Path(f"/proc/{p['pid']}/clear_refs").write_text("1")
    ctx.stop.wait(4)
    left = sum(p["mem"] for p in todo) * depth
    for i, p in enumerate(todo):
        if left <= 0 or enough():
            return
        if areas := _cold(p["pid"]):
            before = _room()
            page_out(p["pid"], areas)
            left -= max(0, before - _room())
        ctx.bar((i + 1) / len(todo))


def squeeze_linux(ctx, depth=0.6):
    """Puts aside up to `depth` of what the programs hold. It stops when there is no more, when zram is nearly full or when something
    starts to wait."""
    if _room() < 32 * MB:
        raise Refused("err.noswap")
    limit = time.time() + 60

    def enough():
        return ctx.stop.is_set() or time.time() > limit or _room() < 16 * MB or _pressure() > 25
    if not _by_group(ctx, depth, enough):
        _by_program(ctx, depth, enough)


def squeeze_windows(ctx):
    win.privilege("SeProfileSingleProcessPrivilege")
    win.privilege("SeIncreaseQuotaPrivilege")
    win.privilege("SeDebugPrivilege")
    front = win.session()
    rows = win.processes()
    for i, (pid, _pp, name, path, used, session) in enumerate(rows):
        if pid > 4 and pid != os.getpid() and used > 4 * MB and name.lower() not in ("memory compression", "registry", "audiodg.exe"):
            win.trim(pid)
            if session and session == front and path and not KEEP.match(name):
                win.efficient(pid)
        ctx.bar((i + 1) / len(rows))
    win.memory_list(3)
    win.memory_list(5)


@action("squeeze", "root")
def squeeze(ctx, args):
    """Less RAM in use, with everything open. Before and after are measured."""
    before = usage()
    ctx.say("mem.squeezing")
    if LINUX:
        squeeze_linux(ctx, 0.85 if (args or {}).get("deep") else 0.6)
    elif WIN:
        squeeze_windows(ctx)
    else:
        run(["purge"], 60)
    time.sleep(1.5)
    after = usage()
    return {"before": before, "after": after, "freed": max(0, before["used"] - after["used"])}


@action("sleep", "user")
def _sleep(_ctx, args):
    names = [str(n) for n in args.get("names", [])][:50]
    return {"asleep": len(sleep(names, None, not WIN or bool(args.get("whole"))))}


@action("wake", "user")
def _wake(_ctx, args):
    names = {str(n).lower() for n in args.get("names", [])}
    for g in apps(None, 0):
        if g["name"].lower() in names:
            wake(g["pids"])
    return {}
