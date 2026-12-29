# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Space on the disk: what the programs make again by themselves when they need it. Never documents, passwords, sessions or history.
What is the user's own (the recycle bin, the previous Windows) is shown, but it is never chosen for them."""
from __future__ import annotations

import contextlib
import glob
import os
import re
from pathlib import Path

import machine
import memory
from core import OS, WINDIR, action, needs_root, ok, ps, run, size_of, tool, who
from reach import wipe

DAY = 86400
PLACES = {}   # id → {"side", "advised", "size", "do"}


def home():
    return who()[2]


def place(key, system, side, advised=True):
    """A function that gives the folders. What is in them goes when it is a day old, so nothing open now is touched."""
    def put(f):
        if system == OS:
            PLACES[key] = {"side": side, "advised": advised, "size": lambda: sum(size_of(p) for p in f()), "do": lambda ctx: sum(wipe(p, True, DAY) for p in f())}
        return f
    return put


def order(key, system, side, size, advised=True):
    """Something the system itself knows how to clean."""
    def put(f):
        if system == OS:
            PLACES[key] = {"side": side, "advised": advised, "size": size, "do": f}
        return f
    return put


def _there(*patterns):
    return [p for x in patterns for p in glob.glob(str(x)) if not os.path.islink(p)]


def temporary(path):
    """The folder of the variable, only if it is one of temporary files: there are PCs where it is a whole disk or a folder with work."""
    path = os.path.normpath(path) if path else ""
    named = re.fullmatch(r"te?mp", re.split(r"[\\/]", path)[-1], re.I)
    return [glob.escape(path)] if named and os.path.isabs(path) and os.path.normcase(path) != os.path.normcase(str(home() / "AppData/Local/Temp")) else []


def _open(*names):
    """Is any of these programs open? Its cache is left alone."""
    return any(re.sub(r"\W", "", memory.app_name(p).lower()).startswith(names) for p in memory.processes())


NET = ("browsers", "dns")       # what comes from the internet; the rest is of the system and its programs
OWN = ("trash", "component")    # what the person has to say

BROWSERS = {
    "chrome": {"linux": [".cache/google-chrome/*/Cache", ".cache/google-chrome/*/Code Cache"], "windows": ["AppData/Local/Google/Chrome/User Data/*/Cache", "AppData/Local/Google/Chrome/User Data/*/Code Cache"], "mac": ["Library/Caches/Google/Chrome/*/Cache", "Library/Caches/Google/Chrome/*/Code Cache"]},
    "chromium": {"linux": [".cache/chromium/*/Cache", "snap/chromium/common/.cache/chromium/*/Cache"], "windows": [], "mac": []},
    "msedge": {"linux": [".cache/microsoft-edge/*/Cache"], "windows": ["AppData/Local/Microsoft/Edge/User Data/*/Cache", "AppData/Local/Microsoft/Edge/User Data/*/Code Cache"], "mac": ["Library/Caches/Microsoft Edge/*/Cache"]},
    "brave": {"linux": [".cache/BraveSoftware/Brave-Browser/*/Cache"], "windows": ["AppData/Local/BraveSoftware/Brave-Browser/User Data/*/Cache"], "mac": ["Library/Caches/BraveSoftware/Brave-Browser/*/Cache"]},
    "firefox": {"linux": [".cache/mozilla/firefox/*/cache2", "snap/firefox/common/.cache/mozilla/firefox/*/cache2"], "windows": ["AppData/Local/Mozilla/Firefox/Profiles/*/cache2"], "mac": ["Library/Caches/Firefox/Profiles/*/cache2"]},
    "vivaldi": {"linux": [".cache/vivaldi/*/Cache", ".cache/vivaldi/*/Code Cache"], "windows": ["AppData/Local/Vivaldi/User Data/*/Cache", "AppData/Local/Vivaldi/User Data/*/Code Cache"], "mac": ["Library/Caches/Vivaldi/*/Cache"]},
    "opera": {"linux": [".cache/opera/Cache", ".cache/opera/*/Cache"], "windows": ["AppData/Local/Opera Software/*/Cache", "AppData/Local/Opera Software/*/*/Cache"], "mac": ["Library/Caches/com.operasoftware.Opera/*/Cache"]},
}


def _browsers():
    out = []
    for name, where in BROWSERS.items():
        found = _there(*(home() / p for p in where[OS]))
        if found and not _open(name):
            out += found
    return out


for _s in ("linux", "windows", "mac"):
    place("browsers", _s, "user")(_browsers)


def _names(_ctx):
    """The addresses of the pages the PC has learnt: with an old one, a page that moved does not open. It takes no space."""
    for c in {"windows": [["ipconfig", "/flushdns"]], "mac": [["dscacheutil", "-flushcache"], ["killall", "-HUP", "mDNSResponder"]]}.get(OS, [["resolvectl", "flush-caches"], ["nscd", "-i", "hosts"]]):
        if tool(c[0]):
            run(c, 20)
    return 0


for _s, _side in (("linux", "root"), ("windows", "user"), ("mac", "root")):
    order("dns", _s, _side, lambda: 0, False)(_names)


# --------------------------------------------------------------------------------------------------------------------------- Linux
@place("thumbs", "linux", "user")
def _():
    return _there(home() / ".cache/thumbnails")


@place("devcache", "linux", "user", False)
def _():
    return _there(home() / ".cache/pip", home() / ".npm/_cacache", home() / ".cache/yarn", home() / ".cache/go-build")


@place("trash", "linux", "user", False)
def _():
    return _there(home() / ".local/share/Trash/files", home() / ".local/share/Trash/info")


PKG = [("apt-get", ["/var/cache/apt/archives/*.deb", "/var/cache/apt/archives/partial/*"], ["apt-get", "clean"]), ("dnf", ["/var/cache/dnf", "/var/cache/libdnf5"], ["dnf", "clean", "packages"]),
       ("zypper", ["/var/cache/zypp/packages"], ["zypper", "clean"]), ("apk", ["/var/cache/apk/*"], ["apk", "cache", "clean"])]


@order("packages", "linux", "root", lambda: sum(size_of(p) for t, w, _ in PKG if tool(t) for p in _there(*w)) + sum(map(size_of, _there("/var/cache/pacman/pkg/*"))))
def _packages(_ctx):
    """Installers already installed. In Arch only the unfinished ones: the rest let you go back to an earlier version."""
    n = 0
    for t, where, cmd in PKG:
        if tool(t):
            before = sum(size_of(p) for p in _there(*where))
            run(cmd, 120)
            n += max(0, before - sum(size_of(p) for p in _there(*where)))
    if tool("paccache"):
        before = size_of("/var/cache/pacman/pkg")
        run(["paccache", "-rk2"], 300)
        n += max(0, before - size_of("/var/cache/pacman/pkg"))
    return n


@order("logs", "linux", "root", lambda: max(0, size_of("/var/log/journal") - (200 << 20)))
def _logs(_ctx):
    before = size_of("/var/log/journal")
    if tool("journalctl"):
        run(["journalctl", "--vacuum-size=200M"], 120)
    return max(0, before - size_of("/var/log/journal"))


def _snaps():
    """The versions of before. A program the person turned off has all of its versions like that: those are the program, and stay."""
    rows = [r for r in (x.split() for x in run(["snap", "list", "--all"], 30)[1].splitlines()) if len(r) > 4] if tool("snap") else []
    live = {r[0] for r in rows if "disabled" not in r[-1]}
    return [(r[0], r[2]) for r in rows if r[0] in live and "disabled" in r[-1] and r[2].isdigit()]


@order("snaps", "linux", "root", lambda: sum(size_of(f"/var/lib/snapd/snaps/{n}_{r}.snap") for n, r in _snaps()))
def _old_snaps(_ctx):
    n = 0
    for name, rev in _snaps():
        size = size_of(f"/var/lib/snapd/snaps/{name}_{rev}.snap")
        if ok(["snap", "remove", name, f"--revision={rev}"], 180):
            n += size
    return n


# ------------------------------------------------------------------------------------------------------------------------- Windows
@place("tmp", "windows", "user")
def _():
    return _there(*temporary(os.environ.get("TEMP", "")), home() / "AppData/Local/Temp", home() / "AppData/Local/CrashDumps")


@place("thumbs", "windows", "user")
def _():
    return _there(home() / "AppData/Local/Microsoft/Windows/Explorer/thumbcache_*.db", home() / "AppData/Local/Microsoft/Windows/Explorer/iconcache_*.db")


@place("systmp", "windows", "root")
def _():
    return _there(WINDIR / "Temp", WINDIR / "Logs/CBS/CbsPersist_*", Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft/Windows/WER/ReportArchive")


@order("updates", "windows", "root", lambda: size_of(WINDIR / "SoftwareDistribution/Download"))
def _updates(_ctx):
    """Updates already installed. Windows is not left half way: if it is installing, it is not touched."""
    if _open("trustedinstaller", "tiworker"):
        return 0
    was = [s for s in ("wuauserv", "bits") if "RUNNING" in run(["sc", "query", s], 15)[1]]
    for s in was:
        run(["sc", "stop", s], 60)
    try:
        return wipe(WINDIR / "SoftwareDistribution/Download", True, DAY)
    finally:
        for s in was:
            run(["sc", "start", s], 60)


@order("component", "windows", "root", lambda: 0, False)
def _component(ctx):
    """Old versions of the pieces of Windows, with its own tool. It can take many minutes."""
    before = machine.disk()["free"]
    run(["dism", "/Online", "/Cleanup-Image", "/StartComponentCleanup"], 3600, line=ctx.line)
    return max(0, machine.disk()["free"] - before)


@order("trash", "windows", "user", lambda: _bin(), False)
def _trash(_ctx):
    n = _bin()
    ps("Clear-RecycleBin -Force", 300)
    return n


def _bin():
    import ctypes

    class Info(ctypes.Structure):
        _pack_ = 1 if ctypes.sizeof(ctypes.c_void_p) == 4 else 8        # Windows of 32 bits has it without gaps
        _fields_ = [("cb", ctypes.c_ulong), ("size", ctypes.c_longlong), ("items", ctypes.c_longlong)]
    i = Info(cb=ctypes.sizeof(Info))
    ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(i))
    return i.size


# --------------------------------------------------------------------------------------------------------------------------- macOS
@place("tmp", "mac", "user")
def _():
    return _there(home() / "Library/Logs/*")


@place("devcache", "mac", "user", False)
def _():
    return _there(home() / "Library/Caches/Homebrew", home() / "Library/Caches/pip", home() / ".npm/_cacache", home() / "Library/Developer/Xcode/DerivedData")


@place("apps", "mac", "user")
def _():
    """The caches of the programs that are not open now. Those of the system are the business of macOS."""
    live = {memory.app_name(p).lower() for p in memory.processes()}
    out = []
    for p in _there(home() / "Library/Caches/*"):
        n = os.path.basename(p).lower()
        if os.path.isdir(p) and not n.startswith(("com.apple", "apple", "cloudkit", "familycircle", "google", "microsoft edge", "bravesoftware", "firefox", "homebrew", "pip")) \
                and not any(len(x) > 3 and x in n for x in live):
            out.append(p)
    return out


@place("trash", "mac", "user", False)
def _():
    return _there(home() / ".Trash")


# ---------------------------------------------------------------------------------------------------------------------------- orders
def listing():
    out = []
    for k, p in PLACES.items():
        size = 0
        with contextlib.suppress(Exception):
            size = p["size"]()
        if size > 1 << 20 or k in ("component", "dns"):
            out.append({"id": k, "size": size, "advised": p["advised"], "group": "net" if k in NET else "own" if k in OWN else "system"})
    return sorted(out, key=lambda x: (not x["advised"], -x["size"]))


def _clean(side, ctx, args):
    ids = [i for i in args.get("ids", []) if i in PLACES and PLACES[i]["side"] == side]
    freed = 0
    for n, i in enumerate(ids):
        ctx.say(f"cl.{i}")
        with contextlib.suppress(OSError):
            freed += PLACES[i]["do"](ctx)
        ctx.bar((n + 1) / len(ids))
    return {"freed": freed}


@action("clean", "root")
def _root(ctx, args):
    return _clean("root", ctx, args)


@action("clean", "user")
def _user(ctx, args):
    return _clean("user", ctx, args)


needs_root("clean", lambda args: any(PLACES.get(i, {}).get("side") == "root" for i in args.get("ids", [])))
