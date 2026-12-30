# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""With how little memory a Mac and a Linux still work, and how much each program takes (K4, K67). tests/least.py is the same in Windows.

    python3 tests/little.py dist plain|kernice 0      a Mac of the cloud, as it is; then, with 4096, 3072… instead of 0, part of its memory is held so that nobody else can have it
    sh tests/small.sh dist 2048 little desk|text plain|kernice       a Linux in a virtual machine, each start with less memory

It works if there is a desktop, each program shows its window in a minute and answers, and at the end all of them are still there."""
import contextlib
import ctypes
import json
import mmap
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

MB, MAC = 1 << 20, sys.platform == "darwin"
NOTES, BAD = Path("/root/little.json"), []
AT = Path("/Users/Shared/ana" if MAC else "/home/ana")
TEXT = "What Ana wrote one afternoon, with nothing in particular to say. " * 12
# name, what opens it, who the window is of (Mac) or what its title says (Linux)
APPS = [
    ("Notes (TextEdit)", ["open", "-a", "TextEdit", f"{AT}/note.txt"], "TextEdit"),
    ("Calculator", ["open", "-a", "Calculator"], "Calculator"),
    ("Files (Finder)", ["open", f"{AT}/Zorb"], "Finder"),
    ("Pictures (Preview)", ["open", "-a", "Preview", f"{AT}/picture.png"], "Preview"),
    ("Safari", ["open", "-a", "Safari", f"{AT}/page.html"], "Safari"),
    ("Firefox", ["open", "-a", "Firefox", f"{AT}/page.html"], "Firefox"),
    ("LibreOffice Writer", ["open", "-a", "LibreOffice", f"{AT}/letter.rtf"], "LibreOffice"),
    ("VLC", ["open", "-a", "VLC"], "VLC"),
] if MAC else [
    ("Notes (FeatherPad)", ["featherpad", f"{AT}/note.txt"], "note"),
    ("Calculator (galculator)", ["galculator"], "alculator"),
    ("Files (PCManFM-Qt)", ["pcmanfm-qt", f"{AT}/Zorb"], "Zorb"),
    ("Pictures (LXImage-Qt)", ["lximage-qt", f"{AT}/picture.png"], "picture"),
    ("Chromium", ["chromium", "--no-first-run", "--password-store=basic", "--new-window", f"file://{AT}/page.html"], "Page of Ana"),
    ("Firefox", ["firefox-esr", f"file://{AT}/page.html"], "Page of Ana"),
    ("LibreOffice Writer", ["soffice", "--nologo", "--norestore", "--writer", f"{AT}/letter.rtf"], "letter"),
    ("VLC", ["vlc", "--no-qt-privacy-ask"], "VLC"),
]


def say(*a):
    print("SMALL", *a, flush=True)
    if MAC and Path("shots").is_dir():       # the machine may not live to tell it: each step of the job sends what there is so far
        with open("shots/said.txt", "a", encoding="utf-8") as f:
            print("SMALL", *a, file=f)


def sh(*cmd, timeout=120, **k):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout, stdin=subprocess.DEVNULL, check=False, **k)
        return p.returncode, (p.stdout + p.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, f"{type(e).__name__}: {e}"


def papers():
    (AT / "Zorb").mkdir(parents=True, exist_ok=True)
    (AT / "note.txt").write_text(f"{TEXT}\n" * 40)
    (AT / "letter.rtf").write_text("{\\rtf1\\ansi " + f"{TEXT}\\par\n" * 40 + "}")
    (AT / "page.html").write_text("<!doctype html><title>Page of Ana</title><style>div{padding:1em;background:linear-gradient(#fff,#cde)}</style>" + f"<div><h2>Zorb</h2><p>{TEXT}</p></div>" * 80)
    part = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + bytes(x for c in range(1200) for x in (c * r >> 8 & 255, r & 255, c & 255)) for r in range(800))
    (AT / "picture.png").write_bytes(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", 1200, 800, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(rows)) + part(b"IEND", b""))


# --------------------------------------------------------------------------------------------------------------------------- a Mac, looked at
EYE = r"""
#import <Cocoa/Cocoa.h>
#include <dlfcn.h>
#include <libproc.h>
int main(int c, char **v) { @autoreleasepool {
  if (c > 1) {
    int (*me)(void) = dlsym(RTLD_DEFAULT, "CGSMainConnectionID");
    bool (*dead)(int, void *) = dlsym(RTLD_DEFAULT, "CGSEventIsAppUnresponsive");
    int (*whois)(pid_t, void *) = dlsym(RTLD_DEFAULT, "GetProcessForPID");
    for (NSDictionary *d in CFBridgingRelease(CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements, 0))) {
      CGRect r; CGRectMakeWithDictionaryRepresentation((CFDictionaryRef)d[(id)kCGWindowBounds], &r);
      if ([d[(id)kCGWindowLayer] intValue] || r.size.width < 120 || r.size.height < 120) continue;
      int pid = [d[(id)kCGWindowOwnerPID] intValue], hung = -1; UInt32 psn[2];
      if (me && dead && whois && !whois(pid, psn)) hung = dead(me(), psn);
      printf("%d\t%d\t%d\t%s\n", [d[(id)kCGWindowNumber] intValue], pid, hung, [d[(id)kCGWindowOwnerName] UTF8String]);
    }
    return 0;
  }
  static pid_t all[20000]; int n = proc_listallpids(all, sizeof all); char path[PROC_PIDPATHINFO_MAXSIZE];
  for (int i = 0; i < n; i++) {
    struct rusage_info_v2 r; struct proc_bsdshortinfo b;
    if (proc_pid_rusage(all[i], RUSAGE_INFO_V2, (rusage_info_t *)&r) || proc_pidinfo(all[i], PROC_PIDT_SHORTBSDINFO, 0, &b, sizeof b) <= 0) continue;
    if (proc_pidpath(all[i], path, sizeof path) <= 0) strcpy(path, b.pbsi_comm);
    printf("%d\t%u\t%llu\t%llu\t%s\n", all[i], b.pbsi_uid, r.ri_phys_footprint, r.ri_resident_size, path);
  }
  return 0;
} }
"""
HELD = 0


def mac_mem():
    text = sh("vm_stat")[1]
    page = int(re.search(r"page size of (\d+)", text)[1])
    n = {k.strip().strip('"'): int(v) for k, v in re.findall(r"^(.+?):\s+(\d+)\.", text, re.M)}
    used = (n["Anonymous pages"] - n["Pages purgeable"] + n["Pages wired down"] + n["Pages occupied by compressor"]) * page // MB - HELD
    swap = re.search(r"used = ([\d.]+)M", sh("sysctl", "-n", "vm.swapusage")[1])
    return {"has": int(sh("sysctl", "-n", "hw.memsize")[1]) // MB - HELD, "used": used, "swap": round(float(swap[1])) if swap else 0,
            "wired": n["Pages wired down"] * page // MB - HELD, "squeezed": n["Pages stored in compressor"] * page // MB}


def mac_running():
    """{pid: (name, bytes that are its own, bytes in memory, is it of a person)}: the first number is the one of Activity Monitor."""
    out = {}
    for row in sh("sudo", "-n", "/tmp/eye")[1].splitlines():
        f = row.split("\t")
        if len(f) == 5:
            app = re.search(r"/([^/]+)\.app/", f[4])
            out[int(f[0])] = (app[1] if app else os.path.basename(f[4]), int(f[2]), int(f[3]), int(f[1]) >= 500)
    return out


def mac_windows():
    """{window: (who it is of, does it answer)}"""
    rows = [r.split("\t") for r in sh("/tmp/eye", "windows")[1].splitlines()]
    return {int(r[0]): (r[3], r[2] != "1", int(r[1])) for r in rows if len(r) == 4}


def hold(mb, minutes):
    """Memory that nobody else can use while this is running: a Mac with less memory. It lets it go by itself."""
    libc, kept = ctypes.CDLL(None, use_errno=True), []
    libc.mlock.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    while len(kept) * 64 < mb:
        m = mmap.mmap(-1, 64 * MB)
        at = ctypes.addressof(ctypes.c_char.from_buffer(m))
        if libc.mlock(at, 64 * MB):
            print("no more:", os.strerror(ctypes.get_errno()), file=sys.stderr, flush=True)
            break
        kept.append(m)
    print(len(kept) * 64, flush=True)
    time.sleep(minutes * 60)


# ----------------------------------------------------------------------------------------------------------------------- a Linux, looked at
def linux_mem():
    m = {k: int(v) >> 10 for k, v in re.findall(r"(\w+):\s+(\d+) kB", Path("/proc/meminfo").read_text())}
    return {"has": m["MemTotal"], "used": m["MemTotal"] - m["MemAvailable"], "swap": m["SwapTotal"] - m["SwapFree"], "of": m["SwapTotal"]}


def linux_running():
    out = {}
    for p in Path("/proc").iterdir():
        if p.name.isdigit():
            with contextlib.suppress(OSError):
                n = {k: int(v) << 10 for k, v in re.findall(r"^(Pss|SwapPss):\s+(\d+)", (p / "smaps_rollup").read_text(), re.M)}
                if n:
                    out[int(p.name)] = (os.path.basename(os.readlink(p / "exe")), n["Pss"] + n.get("SwapPss", 0), n["Pss"], p.stat().st_uid >= 1000)
    return out


X = {}


def linux_windows():
    """{window: (title, does it answer)}: each one is asked, as the desktop does before saying that a program does not respond."""
    from Xlib import X as x
    from Xlib import display, error
    from Xlib.protocol import event
    if not X:
        X["d"] = display.Display(":0")
        X["d"].screen().root.change_attributes(event_mask=x.SubstructureNotifyMask | x.StructureNotifyMask)      # programs made with GTK answer to the first and those with Qt to the second
    d, out, asked = X["d"], {}, {}
    root, atom = d.screen().root, d.intern_atom
    got = root.get_full_property(atom("_NET_CLIENT_LIST"), x.AnyPropertyType)
    for i in got.value if got else []:
        with contextlib.suppress(error.XError):
            win = d.create_resource_object("window", i)
            kind = win.get_full_property(atom("_NET_WM_WINDOW_TYPE"), x.AnyPropertyType)
            if kind and {atom("_NET_WM_WINDOW_TYPE_DESKTOP"), atom("_NET_WM_WINDOW_TYPE_DOCK")} & set(kind.value):
                continue
            name = win.get_full_property(atom("_NET_WM_NAME"), x.AnyPropertyType)
            name = name.value if name else win.get_wm_name() or ""
            out[i] = (name.decode(errors="replace") if isinstance(name, bytes) else str(name), False)
            if atom("_NET_WM_PING") in win.get_wm_protocols():
                win.send_event(event.ClientMessage(window=win, client_type=atom("WM_PROTOCOLS"), data=(32, [atom("_NET_WM_PING"), 1, i, 0, 0])))
                asked[i] = True
            else:
                out[i] = (out[i][0], True)
    d.flush()
    t = time.time()
    while asked and time.time() - t < 5:
        while d.pending_events():
            e = d.next_event()
            if e.type == x.ClientMessage and e.data[1][0] == atom("_NET_WM_PING") and asked.pop(e.data[1][2], None):
                out[e.data[1][2]] = (out[e.data[1][2]][0], True)
        time.sleep(0.02)
    return out


mem, running, windows = (mac_mem, mac_running, mac_windows) if MAC else (linux_mem, linux_running, linux_windows)


# ------------------------------------------------------------------------------------------------------------------------------- the hands
def heaviest(n=30):
    by = {}
    for name, own, there, _ in running().values():
        k = by.setdefault(name, [0, 0, 0])
        k[0], k[1], k[2] = k[0] + 1, k[1] + own, k[2] + there
    return [f"{name} ×{k[0]} {k[1] // MB}/{k[2] // MB}" for name, k in sorted(by.items(), key=lambda x: -x[1][1])[:n]]


def as_ana(screen=True):
    """What goes before an order so that it starts as if it came from the menu: with everything the desktop's own panel knows. With another
    address for D-Bus, the programs that keep one single copy open (PCManFM-Qt, LXImage-Qt) go away without a window and without a word."""
    pid = sh("pgrep", "-o", "-x", "lxqt-panel")[1].split()[0]
    own = [v for v in Path(f"/proc/{pid}/environ").read_text(errors="replace").split("\0") if "=" in v]
    return ["runuser", "-u", "ana", "--", "env", "-i", *(v for v in own if screen or v.split("=")[0] not in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY"))]


def start(cmd, n=0):
    if not MAC:
        cmd = [*as_ana(), *cmd]
    with open(f"/tmp/said-{n}.txt", "wb") as said:
        return subprocess.Popen(cmd, cwd=str(AT), stdin=subprocess.DEVNULL, stdout=said, stderr=said, start_new_session=True)


def hands(pause=15):
    """Opens each program and leaves it open, as anybody does; then goes back to look at each one."""
    out = {"quiet": mem(), "top": heaviest()}
    rows = out["apps"] = []
    for n, (name, cmd, title) in enumerate(APPS):
        old, before, was, t = windows(), running(), mem(), time.time()
        row = {"app": name, "opens": None}
        rows.append(row)
        first = start(cmd, n)
        while time.time() - t < (150 if MAC else 100) and not row["opens"]:
            time.sleep(0.4)
            for k, (whose, answers, *_) in windows().items():
                if k not in old and title.lower() in whose.lower() and answers:
                    row.update(opens=round(time.time() - t, 1), window=k)
        time.sleep(pause)
        after, now = running(), mem()
        new = [v for p, v in after.items() if p not in before and v[3]]
        if name.startswith("Files"):        # it opens inside the one that draws the desktop
            new += [(v[0], v[1] - before[p][1], v[2] - before[p][2], 1) for p, v in after.items() if p in before and v[0].lower() in ("finder", "pcmanfm-qt")]
        row.update(own=sum(v[1] for v in new) // MB, there=sum(v[2] for v in new) // MB, parts=len(new), more=now["used"] - was["used"], used=now["used"], swap=now["swap"])
        say("OPENED", name, row["opens"], now)      # if the PC gets stuck later, this is all there will be to read
        if not row["opens"]:
            row["seen"] = [v[0][:50] for k, v in windows().items() if k not in old]
            row["said"] = [first.poll(), Path(f"/tmp/said-{n}.txt").read_text(errors="replace")[-400:]]
            row["was"] = [(p, v[0]) for p, v in before.items() if p not in after and v[3]][:12]      # who is not there any more, and what the system says of it
            row["log"] = "" if MAC else sh("journalctl", "-b", "-q", "--no-pager", "-o", "short-monotonic", "--since", "-3min", "-g", "segfault|dumped|oom|killed|traps:|pcmanfm|exited|failed")[1][-1500:]
    out.update(all=mem(), top_all=heaviest(15))
    time.sleep(20)
    end = windows()
    for row in rows:
        row["alive"] = bool(row.get("window") in end and end[row["window"]][1])
    out["works"] = all(r["alive"] and r["opens"] <= 60 for r in rows)
    return out


def main_mac(dist, what, sizes):
    """The first time (sizes 0) it gets ready and looks at the whole Mac; then, once for each size, until one does not do."""
    if not os.environ.get("GITHUB_ACTIONS"):
        sys.exit("only in a machine that is thrown away")
    shots = Path("shots")
    shots.mkdir(exist_ok=True)
    if sizes != "0":
        return mac_sizes(what, [int(n) for n in sizes.split(",")])
    papers()
    Path("/tmp/eye.m").write_text(EYE)
    say("the eye:", sh("clang", "-fobjc-arc", "-Wno-everything", "-framework", "Cocoa", "-o", "/tmp/eye", "/tmp/eye.m"))
    say(sh("sw_vers")[1].replace("\n", " · "), sh("uname", "-m")[1], json.dumps(mem()))
    say("programs:", sh("brew", "install", "--cask", "firefox", "libreoffice", "vlc", timeout=1500)[1][-300:])
    for a in ("Firefox", "LibreOffice", "VLC"):
        sh("sudo", "xattr", "-dr", "com.apple.quarantine", f"/Applications/{a}.app")
    own = Path("/Applications/Firefox.app/Contents/Resources/distribution")
    sh("sudo", "mkdir", "-p", str(own))
    sh("sudo", "chmod", "777", str(own))
    (own / "policies.json").write_text(json.dumps({"policies": {"DontCheckDefaultBrowser": True, "OverrideFirstRunPage": "", "SkipTermsOfUse": True}}))
    sh("defaults", "write", "-g", "ApplePersistenceIgnoreState", "-bool", "YES")
    say("the first time:", json.dumps(hands(8)))
    sh("screencapture", "-x", str(shots / f"{what}-first.png"))
    mac_close()
    if what == "kernice":
        pkg = next(Path(dist).glob("*.pkg"))
        say("install:", sh("sudo", "installer", "-pkg", str(pkg), "-target", "/", timeout=300))
        got = sh("/usr/local/bin/kernice", "boost", "--yes", "--max", timeout=900)
        say("Kernice:", got[0], got[1][-3500:])
        if got[0]:
            BAD.append("boost")
    time.sleep(120)
    mac_sizes(what, [0])


def mac_close():
    for a in ("TextEdit", "Calculator", "Preview", "Safari", "Firefox", "LibreOffice", "VLC"):
        sh("osascript", "-e", f'if application "{a}" is running then tell application "{a}" to quit', timeout=25)
    sh("osascript", "-e", 'tell application "Finder" to close windows', timeout=25)
    time.sleep(5)
    for a in ("TextEdit", "Calculator", "Preview", "Safari", "firefox", "soffice", "VLC"):
        sh("killall", "-9", a)


def mac_sizes(what, sizes):
    global HELD
    shots, stop = Path("shots"), Path("/tmp/enough")
    total = mem()["has"]
    sh("sudo", "sysctl", f"vm.global_user_wire_limit={total * MB}", f"vm.user_wire_limit={total * MB}")
    for leave in sizes:
        if stop.exists():
            say("LEAST", what, leave, "not tried: with more it already did not do")
            continue
        keep, n = None, 0
        if leave:
            keep = subprocess.Popen(["sudo", "-n", sys.executable, os.path.abspath(__file__), "hold", str(total - leave), "25"], stdout=subprocess.PIPE, text=True)
            n = int(keep.stdout.readline().strip() or 0)
        HELD = n
        try:
            time.sleep(60)
            got = hands()
            sh("screencapture", "-x", str(shots / f"{what}-{leave}.png"))
        finally:
            if keep:
                sh("sudo", "pkill", "-9", "-f", "little.py hold")
                keep.wait()
            HELD = 0
        say("LEAST", what, leave or total, json.dumps(got, separators=(",", ":")))
        if leave and not got["works"]:
            stop.touch()
        mac_close()
        time.sleep(30)
    say("ALL WELL" if not BAD else f"WRONG {BAD}")
    sys.exit(bool(BAD))


# --------------------------------------------------------------------------------------------------------------------- each start of the Linux
def desk_ready():
    """Seconds that the desktop took."""
    os.environ["XAUTHORITY"] = "/home/ana/.Xauthority"
    t = time.time()
    while time.time() - t < 600:
        if {"lxqt-panel", "pcmanfm-qt"} <= {v[0] for v in running().values()}:
            with contextlib.suppress(Exception):
                windows()
                return round(float(Path("/proc/uptime").read_text().split()[0]))
        time.sleep(2)
    return None


def main_linux():
    if os.geteuid() or sh("systemd-detect-virt", "-q")[0]:
        sys.exit("only in a virtual machine")
    kind, what = Path("/root/what.txt").read_text().split()
    notes = json.loads(NOTES.read_text()) if NOTES.exists() else {"n": 0, "bad": []}
    n = notes["n"]
    BAD[:] = notes["bad"]
    say("START", n, kind, what, json.dumps(mem()))
    say("KEPT", {f: Path(f).read_text().strip() for f in ("/proc/sys/vm/min_free_kbytes", "/sys/kernel/mm/transparent_hugepage/enabled", "/proc/sys/vm/swappiness", "/proc/sys/vm/page-cluster")}, "does the disk spin:", sh("lsblk", "-dno", "NAME,ROTA,TRAN")[1].split("\n"))
    if n < 3:
        NOTES.write_text(json.dumps({"n": n + 1, "bad": BAD}))
    if n == 0:
        if what in ("swap", "both"):       # the image has none; many PCs have it, because the installer of Debian makes it
            say("swap on the disk:", sh("sh", "-c", "fallocate -l 1G /swapfile && chmod 600 /swapfile && mkswap /swapfile && echo '/swapfile none swap sw 0 0' >> /etc/fstab && swapon -a"),
                Path("/proc/swaps").read_text())
        if what in ("plain", "swap"):
            say("without Kernice:", sh("apt-get", "purge", "-qy", "kernice")[1][-200:])
        if kind == "desk":
            env = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
            sh("useradd", "-m", "-s", "/bin/bash", "ana")
            Path("/etc/sudoers.d/ana").write_text("ana ALL=(ALL) NOPASSWD: ALL\n")
            t = time.time()
            got = sh("apt-get", "install", "-qy", "--no-install-recommends", "lxqt-core", "openbox", "lightdm", "lightdm-gtk-greeter", "xserver-xorg", "dbus-user-session", "breeze-icon-theme",
                     "fonts-dejavu-core", "featherpad", "galculator", "lximage-qt", "chromium", "firefox-esr", "libreoffice-writer", "libreoffice-gtk3", "vlc", "python3-xlib", "sudo", timeout=2400, env=env)
            say(f"programs: {got[0]} [{time.time() - t:.0f} s]", got[1][-300:])
            BAD.extend(["programs"] * bool(got[0]))
            papers()
            shutil.chown(AT / "Zorb", "ana")
            Path("/etc/lightdm/lightdm.conf.d").mkdir(parents=True, exist_ok=True)
            Path("/etc/lightdm/lightdm.conf.d/50.conf").write_text("[Seat:*]\nautologin-user=ana\nautologin-session=lxqt\n")
            sh("systemctl", "set-default", "graphical.target")
    elif n == 1:
        if kind == "desk":
            say("desktop:", desk_ready(), "s,", sh("id", "ana")[1], [v for v in as_ana() if v.startswith(("DBUS", "XDG_RUN", "DISPLAY"))])
            say("the first time:", json.dumps(hands(8)))
            for cmd in {a[1][0] for a in APPS}:
                sh("pkill", "-u", "ana", "-f", f"{cmd}(.bin)?( |$)")
            time.sleep(20)
        if what in ("kernice", "both"):
            order = ["kernice", "boost", "--yes", "--max"]
            # from here there is no window where to type the password: as in a console, with sudo
            got = sh(*(as_ana(False) if kind == "desk" else []), *order, timeout=900)
            say("Kernice:", got[0], got[1][-3500:])
            BAD.extend(["boost"] * bool(got[0]))
    elif n == 2:
        time.sleep(180)       # what the system does by itself after so many changes
        say("ready", json.dumps(mem()), heaviest(15), Path("/proc/swaps").read_text())
        say("ALL WELL" if not BAD else f"WRONG {BAD}")
    elif kind == "desk":
        desk = desk_ready()
        got = {"desk": desk}
        if desk:
            time.sleep(max(0, 120 - float(Path("/proc/uptime").read_text().split()[0])))
            got.update(hands())
        say("LEAST", what, json.dumps(got, separators=(",", ":")))
        time.sleep(45)      # outside, a photo
    else:
        time.sleep(45)
        got = {"quiet": mem(), "top": heaviest()}
        sys.path.insert(0, "/root")
        import fits
        # 40 take 800 MB: past the reserve of the disk (1 GB) any PC gets stuck, with Kernice and without it
        got["fit"], got["slow"], got["why"] = fits.fits(40, lambda n, slow: say("FIT", n, round(slow, 2)))
        say("LEAST", what, json.dumps(got, separators=(",", ":")))
    NOTES.write_text(json.dumps({"n": n + 1, "bad": BAD}))
    sh("systemctl", "poweroff" if n >= 2 else "reboot")


if __name__ == "__main__":
    if sys.argv[1:2] == ["hold"]:
        hold(int(sys.argv[2]), int(sys.argv[3]))
    elif MAC:
        main_mac(*sys.argv[1:4])
    else:
        main_linux()
