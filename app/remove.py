# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Takes a program out and what it leaves behind, as if it had never been there.

First its own uninstaller, which is who knows it best; then what it forgot: folders, settings, services, tasks. Nothing of that is deleted:
it goes to a quarantine for 30 days, and comes back with a button. Only folders that carry the name of the program and nobody else uses
are taken; those of the system, those shared by several programs and the documents of the user are out of reach by construction."""
from __future__ import annotations

import contextlib
import os
import plistlib
import re
import secrets
import shutil
import time
from pathlib import Path

import core
from core import HOME, MAC, STATE, USER, WIN, WINDIR, Refused, action, is_admin, journal, load, ok, ps, psj, read, run, save, size_of, tool, undoes, who

if WIN:
    import winreg

    import win

KEEP_DAYS = 30
PF, PF86 = os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")
DATA = os.environ.get("ProgramData", "")
# names that are of everybody: a folder called like this is never taken, whatever the program is called
SHARED = set("""microsoft windows windowsapps windowspowershell windowsdefender commonfiles common google mozilla apple intel nvidia nvidiacorporation amd ati realtek adobe oracle java jetbrains valve
epicgames ubisoft electronicarts rockstargames internetexplorer packagecache packages programs program apps applications temp tmp cache config local roaming data system system32 default public users user
desktop documents downloads music pictures videos fonts icons themes games saved savedgames microsoftedge edge msbuild referenceassemblies modifiablewindowsapps uninstallinformation onedrive connecteddevicesplatform
virtualstore crashdumps diagnostics d3dscache history peernetworking publishers comms startmenu startup dotnet installer setup update updates updater tools utilities share state bin lib etc opt var usr home
gnome kde plasma cinnamon xfce mate gtk qt x11 dconf pulse pipewire systemd dbus autostart menus ssh gnupg gnupg2 pki certs keyrings nautilus nemo thunar dolphin mime fontconfig ibus fcitx python perl ruby node npm
library applicationsupport preferences containers groupcontainers caches logs launchagents launchdaemons com org net io dell hp lenovo asus acer msi samsung logitech corsair razer steam kernice policies classes
wow6432node clients registeredapplications android flatpak snap nix docker""".split())
DESKTOP = re.compile(r"^(sudo|bash|apt|dpkg|snapd|flatpak|systemd|init|libc6|grub|shim|linux-(image|generic|modules|headers|base)|network-?manager(-gnome|-applet)?|nm-applet|wpasupplicant|xorg|xserver-xorg|wayland|lightdm|gdm3?|sddm|slick-greeter|"
                     r"cinnamon|gnome-(shell|session|control-center|settings-daemon)|kde-plasma|plasma-(desktop|workspace)|kwin|mate-(desktop|panel|session)|xfce4(-panel|-session)?|xfwm4|muffin|mutter|marco|"
                     r"(ubuntu|kubuntu|xubuntu|lubuntu|mint-meta|task|gnome|kde|cosmic|pop)-(desktop|core|cinnamon|mate|xfce|standard|full|session)|mint-meta.*|task-.*|pipewire|pulseaudio|polkitd?|policykit.*|dbus|"
                     r"cryptsetup|lvm2|ubiquity|casper|initramfs-tools|udev|login|passwd|mount|util-linux|coreutils|python3(\.\d+)?|perl|kernice)$")


def norm(s):
    return re.sub(r"[\W_]+", "", str(s).lower())


def bare(name):
    """The name without its version, its bits or its language: «7-Zip 24.08 (x64)» is «7-Zip»."""
    name = re.sub(r"\((?:[^)]*(?:x64|x86|bit|user|remove|[a-z]{2}[-_][A-Z]{2}|\d+\.\d+)[^)]*)\)", " ", name, flags=re.I)
    name = re.sub(r"\b(?:version|versión|v)?\s*\d+(?:\.\d+)+\S*|\b(?:x64|x86|64-bit|32-bit)\b", " ", name, flags=re.I)
    return re.sub(r"\s+", " ", name).strip(" -–_") or name


# ----------------------------------------------------------------------------------------------------------------- what is installed
UNINSTALL = r"\Software\Microsoft\Windows\CurrentVersion\Uninstall"
VIEWS = (("HKLM", winreg.KEY_WOW64_64KEY), ("HKLM", winreg.KEY_WOW64_32KEY), ("HKCU", winreg.KEY_WOW64_64KEY)) if WIN else ()
NEEDED = re.compile(r"(visual c\+\+|\.net |webview2|directx|windows sdk|update for|driver|chipset|redistributable|runtime|libraries|framework)", re.I)


def _windows_apps():
    out = {}
    for n, (hive, view) in enumerate(VIEWS):
        for k in win.subkeys(hive + UNINSTALL, view):
            v = win.values(f"{hive}{UNINSTALL}\\{k}", view)
            name = str(v.get("DisplayName") or "").strip()
            if not name or v.get("SystemComponent") == 1 or v.get("ParentKeyName") or v.get("ReleaseType") in ("Security Update", "Update Rollup", "Hotfix") or re.fullmatch(r"KB\d+", k):
                continue
            msi = v.get("WindowsInstaller") == 1 and re.fullmatch(r"\{[0-9A-Fa-f-]{36}\}", k)
            cmd = f"msiexec.exe /x {k}" if msi else v.get("UninstallString") or v.get("QuietUninstallString") or ""
            day = re.fullmatch(r"(\d{4})(\d\d)(\d\d)", str(v.get("InstallDate") or ""))
            out.setdefault((norm(name), str(v.get("DisplayVersion"))), {
                "id": f"reg:{n}:{k}", "name": name, "version": str(v.get("DisplayVersion") or ""), "maker": str(v.get("Publisher") or ""), "size": int(v.get("EstimatedSize") or 0) * 1024,
                "date": "-".join(day.groups()) if day else "", "dir": str(v.get("InstallLocation") or "").strip('" '), "cmd": cmd, "icon": str(v.get("DisplayIcon") or ""), "side": "root" if hive == "HKLM" else "user",
                "needed": bool(NEEDED.search(name)), "fixed": v.get("NoRemove") == 1})
    script = """Get-AppxPackage | Where-Object { -not $_.IsFramework -and -not $_.NonRemovable -and $_.SignatureKind -ne 'System' } | ForEach-Object {
$n=$_.Name; $m=$null; try{ $m=($_ | Get-AppxPackageManifest).Package.Properties }catch{}; [pscustomobject]@{Full=$_.PackageFullName; Name=$n; Title="$($m.DisplayName)"; Who="$($m.PublisherDisplayName)"; Ver="$($_.Version)"; Dir=$_.InstallLocation} }"""
    for a in psj(script, 90):
        title = a["Title"] if a.get("Title") and not a["Title"].startswith("ms-resource") else re.sub(r"^[^.]+\.", "", a["Name"])
        maker = a["Who"] if a.get("Who") and not a["Who"].startswith("ms-resource") else a["Name"].split(".")[0]
        out[("appx", a["Full"])] = {"id": f"appx:{a['Full']}", "name": title, "version": a["Ver"], "maker": maker, "size": 0, "date": "", "dir": "", "cmd": "", "icon": "", "side": "user",
                                    "needed": bool(re.search(r"(WindowsStore|DesktopAppInstaller|StorePurchase|SecHealthUI|VCLibs|Extension)", a["Name"])), "fixed": False}
    return list(out.values())


def _entry(f):
    v = dict(re.findall(r"^([\w-]+(?:\[\w+\])?)\s*=\s*(.*)$", read(f).split("\n[Desktop Action")[0], re.M))
    said = {k: v.get(f"{k}[{core.language()}]") or v.get(k, "") for k in ("Name", "Comment")}
    return {**v, "Comment": "", **{k: x for k, x in said.items() if x}, "English": v.get("Name", "")}


def _linux_apps():
    out, files = {}, {}
    for base in ("/usr/share/applications", "/usr/local/share/applications", str(HOME / ".local/share/applications")):
        for f in Path(base).glob("**/*.desktop"):
            v = _entry(f)
            if v.get("Type", "Application") == "Application" and v.get("NoDisplay", "").lower() != "true" and v.get("Hidden", "").lower() != "true" and v.get("Name") and v.get("Exec"):
                files[str(f)] = v
    owned, info = {}, {}
    mine = [f for f in files if f.startswith("/usr/share")]
    if tool("dpkg-query"):
        for line in run(["dpkg-query", "-S", *mine], 60)[1].splitlines():
            pack, _, f = line.partition(": ")
            if f in files:
                owned[f] = pack.split(",")[0]
        rows = run(["dpkg-query", "-W", "-f", "${binary:Package}\t${Version}\t${Installed-Size}\t${Maintainer}\t${Essential}\t${Priority}\n"], 60)[1]
        info = {r[0].split(":")[0]: r for r in (x.split("\t") for x in rows.splitlines()) if len(r) == 6}
        kind = "apt"
    elif tool("rpm"):
        kind = "rpm"
        for f in mine:
            code, text = run(["rpm", "-qf", "--qf", "%{NAME}\t%{VERSION}\t%{SIZE}\t%{VENDOR}\t\t", f], 10)
            if not code:
                r = text.split("\t")
                owned[f], info[r[0]] = r[0], [r[0], r[1], str(int(r[2] or 0) // 1024), r[3], "", ""]
    elif tool("pacman"):
        kind = "pacman"
        for f, line in zip(mine, run(["pacman", "-Qo", *mine], 60)[1].splitlines()):
            if m := re.search(r"is owned by (\S+) (\S+)$", line):
                owned[f], info[m[1]] = m[1], [m[1], m[2], "0", "", "", ""]
    else:
        kind = ""
    for f, v in files.items():
        pack = owned.get(f, "")
        if pack:
            r = info.get(pack.split(":")[0], [pack, "", "0", "", "", ""])
            row = out.setdefault(pack, {"id": f"{kind}:{pack}", "name": v["Name"], "version": r[1], "maker": re.sub(r"\s*<.*", "", r[3]), "size": int(r[2] or 0) * 1024, "date": "", "icon": v.get("Icon", ""), "side": "root",
                                        "names": [], "needed": bool(DESKTOP.match(pack.split(":")[0])), "fixed": r[4] == "yes" or r[5] in ("required", "important"), "dir": "", "cmd": ""})
        elif f.startswith(str(HOME)) and not re.search(r"(steam://|flatpak run|lutris:|chrome-|--app-id=|wine )", v["Exec"]):
            row = out.setdefault(f, {"id": f"file:{f}", "name": v["Name"], "version": "", "maker": "", "size": 0, "date": "", "icon": v.get("Icon", ""), "side": "user", "names": [], "needed": False, "fixed": False, "dir": "", "cmd": ""})
        else:
            continue
        exe = re.sub(r'^(?:env\s+(?:\S+=\S*\s+)*)?"?([^"\s]+).*', r"\1", v["Exec"])
        row.setdefault("said", v["Comment"])
        row.setdefault("also", v["English"])
        row.setdefault("sorts", v.get("Categories", ""))
        row["names"] += [Path(f).stem, os.path.basename(exe), v.get("StartupWMClass", ""), v["Name"], v["English"]]
        if not pack and exe.startswith(str(HOME)):
            row["dir"] = exe
    for line in run(["flatpak", "list", "--app", "--columns=application,name,version,size,installation,origin,description"], 30)[1].splitlines() if tool("flatpak") else []:
        r = (line.split("\t") + [""] * 7)[:7]
        if re.fullmatch(r"[\w.-]+\.[\w.-]+", r[0]):
            m = re.match(r"([\d.,]+)\s*(\w)", r[3])
            size = int(float(m[1].replace(",", ".")) * {"k": 1e3, "M": 1e6, "G": 1e9}.get(m[2], 1)) if m else 0
            out[r[0]] = {"id": f"flatpak:{r[4]}:{r[0]}", "name": r[1], "version": r[2], "maker": r[5], "size": size, "date": "", "icon": r[0], "side": "user" if r[4] == "user" else "root", "names": [r[0]], "needed": False,
                         "said": r[6], "fixed": False, "dir": "", "cmd": ""}
    for line in run(["snap", "list"], 20)[1].splitlines()[1:] if tool("snap") else []:
        r = line.split()
        if len(r) > 5 and r[5] not in ("base", "snapd", "kernel", "gadget") and not re.match(r"(core\d*|snapd|bare|gnome-\d|gtk-|mesa-|kf\d)", r[0]):
            out[f"snap {r[0]}"] = {"id": f"snap:{r[0]}", "name": r[0].replace("-", " ").capitalize(), "version": r[1], "maker": r[4].strip("*"), "size": 0, "date": "", "icon": "", "side": "root", "names": [r[0]], "needed": False,
                                   "fixed": False, "dir": "", "cmd": ""}
    return list(out.values())


def _mac_apps():
    out = []
    for base in (Path("/Applications"), HOME / "Applications"):
        for f in [*base.glob("*.app"), *base.glob("*/*.app")]:
            try:
                with open(f / "Contents/Info.plist", "rb") as h:
                    v = plistlib.load(h)
            except (OSError, ValueError, plistlib.InvalidFileException):
                v = {}
            who_ = str(v.get("CFBundleIdentifier", ""))
            if who_.startswith("com.apple.") or f.is_symlink():
                continue
            out.append({"id": f"app:{f}", "name": f.stem, "version": str(v.get("CFBundleShortVersionString", "")), "maker": ".".join(who_.split(".")[:2]), "size": size_of(f), "date": time.strftime("%Y-%m-%d", time.localtime(f.stat().st_mtime)),
                        "icon": "", "sorts": str(v.get("LSApplicationCategoryType", "")), "side": "user" if os.access(base, os.W_OK) and f.stat().st_uid == os.getuid() else "root", "bundle": who_, "names": [f.stem, str(v.get("CFBundleExecutable", ""))], "needed": False, "fixed": False,
                        "dir": str(f), "cmd": ""})
    return out


def apps():
    rows = _windows_apps() if WIN else _mac_apps() if MAC else _linux_apps()
    return sorted(rows, key=lambda a: a["name"].lower())


def find(aid):
    a = next((a for a in apps() if a["id"] == aid), None)
    if not a:
        raise Refused("err.noapp")
    if a["fixed"]:
        raise Refused("err.needed")
    return a


# ----------------------------------------------------------------------------------------------------------- where a program leaves things
def bases(side):
    """The only folders something can be taken from, and how deep. The administrator's side never works in the folder of a user."""
    _, _, home = who()
    if WIN:
        local, roaming, menu = core.LOCAL, core.ROAMING, r"Microsoft\Windows\Start Menu\Programs"
        found = [(PF, 2), (PF86, 2), (DATA, 2), (Path(DATA, menu), 2), (Path(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop"), 1)] if side == "root" else \
                [(local, 2), (local / "Programs", 2), (local.parent / "LocalLow", 2), (roaming, 2), (roaming / menu, 2), (home / "Desktop", 1), (home, 1)]
    elif MAC:
        lib = [("Application Support", 2), ("Caches", 1), ("Preferences", 1), ("Logs", 1), ("LaunchAgents", 1)]
        found = [("/Applications", 2), ("/Library/LaunchDaemons", 1), ("/Library/PrivilegedHelperTools", 1), *((f"/Library/{n}", d) for n, d in lib)] if side == "root" else \
                [(home / "Applications", 2), ("/Applications", 2), *((home / "Library" / n, d) for n, d in [*lib, ("Containers", 1), ("Saved Application State", 1), ("HTTPStorages", 1), ("WebKit", 1), ("Application Scripts", 1)])]
    else:
        found = [("/opt", 2), ("/usr/local/share/applications", 1), ("/etc/apt/sources.list.d", 1), ("/etc/apt/keyrings", 1), ("/usr/share/keyrings", 1), ("/etc/yum.repos.d", 1), ("/var/snap", 1)] if side == "root" else \
                [(home / ".config", 2), (home / ".cache", 2), (home / ".local/share", 2), (home / ".local/state", 1), (home / ".local/share/applications", 1), (home / ".config/autostart", 1), (home / ".var/app", 1), (home / "snap", 1),
                 (home / ".local/bin", 1), (home / "Applications", 1), (home, 1)]
    return [(os.path.normpath(str(b)), d) for b, d in found if str(b) and os.path.isdir(b)]


def may_take(path, side):
    """Is this a place something can be taken from? Its real place is what counts, not what it says."""
    path = os.path.normpath(str(path))
    parent = os.path.dirname(path)
    if not os.path.isabs(path) or os.path.normcase(os.path.realpath(parent)) != os.path.normcase(parent) or not os.path.lexists(path):
        return False
    everywhere = [os.path.normcase(b) for s in ("root", "user") for b, _ in bases(s)] + [os.path.normcase(p) for p in (str(HOME), str(who()[2]), str(WINDIR), str(core.INSTALLED), str(STATE), str(USER)) if p]
    here = os.path.normcase(path)
    if any(b == here or b.startswith(here + os.sep) for b in everywhere) or any(here == p or here.startswith(p + os.sep) for p in map(os.path.normcase, (str(core.INSTALLED), str(STATE), str(USER)))):
        return False
    for b, deep in bases(side):
        if here.startswith(os.path.normcase(b) + os.sep):
            parts = path[len(b):].strip("\\/").split(os.sep)
            first_hidden = b == os.path.normpath(str(who()[2]))
            if os.path.basename(b) == "Desktop" and not here.endswith((".lnk", ".url")):
                continue     # a folder on the desktop with the name of a program is the user's work, not the program's
            if len(parts) <= deep and norm(os.path.splitext(parts[-1])[0]) not in SHARED and norm(parts[-1]) and (not first_hidden or parts[0].startswith(".")):
                return True
    return False


def names_of(a):
    """The names a folder of this program can have: the exact ones, never pieces."""
    raw = [a["name"], bare(a["name"]), *a.get("names", []), a.get("bundle", "")]
    kind, _, rest = a["id"].partition(":")
    if kind in ("apt", "rpm", "pacman", "snap"):
        raw.append(re.sub(r"(-(stable|bin|desktop|common|gtk|qt|browser|community|ce))?(:\w+)?$", "", rest))
        raw.append(rest.split(":")[0])
    if WIN and a["dir"] and not os.path.normcase(a["dir"]).startswith(os.path.normcase(str(WINDIR))):
        raw.append(os.path.basename(a["dir"].rstrip("\\/")))
    maker = norm(re.sub(r"\b(inc|llc|ltd|gmbh|corp|corporation|co|s\.?a|team|project|foundation|software|limited)\b\.?", "", a["maker"], flags=re.I))
    out = {norm(x) for x in raw if x}
    out |= {x[len(maker):] for x in list(out) if maker and x.startswith(maker) and len(x) - len(maker) > 3}     # «Mozilla Firefox» keeps things in «Firefox»
    return {x for x in out if len(x) > 2 and x not in SHARED and not x.isdigit()}, maker


def precious(path):
    """Does it keep something that nobody can make again (passwords, mail, wallets)? Then it is shown apart and never chosen alone."""
    todo, seen = [str(path)], 0
    while todo and seen < 20000:
        for e in _list(todo.pop()):
            seen += 1
            n = e.name.lower()
            if n in ("wallet.dat", "key4.db", "key3.db", "login data", "wallets", "keystore", "mail", "imapmail", "default_wallet") or n.endswith((".kdbx", ".kdb", ".wallet", ".pst", ".mbox")):
                return True
            with contextlib.suppress(OSError):
                if e.is_dir(follow_symlinks=False):
                    todo.append(e.path)
    return False


def leftovers(a, others=None):
    """What stays after taking a program out: [{kind, at, size, sure, side}]"""
    names, maker = names_of(a)
    others = others if others is not None else [x for x in apps() if x["id"] != a["id"]]
    taken, used = set().union(*(names_of(x)[0] for x in others)) if others else set(), [os.path.normcase(os.path.normpath(x["dir"])) for x in others if x["dir"]]
    names -= taken      # a name another installed program also has does not say whose the folder is
    out, seen = [], set()

    def put(path, side, sure, why="lf.name"):
        path = os.path.normpath(str(path))
        here = os.path.normcase(path)
        if here in seen or not may_take(path, side) or any(u == here or u.startswith(here + os.sep) for u in used):
            return
        seen.add(here)
        own = side == "user" and precious(path)
        out.append({"kind": "file", "at": path, "size": size_of(path, 20000), "sure": sure and not own, "own": own, "side": side, "why": "lf.own" if own else why})
    for side in ("root", "user"):
        if a["dir"] and os.path.lexists(a["dir"]) and not (MAC and a["id"].startswith("app:")):
            put(a["dir"], side, True, "lf.home")
        for b, deep in bases(side):
            for e in _list(b):
                stem = norm(e.name[1:] if e.name.startswith(".") else e.name)
                plain = norm(re.sub(r"\.(desktop|lnk|list|sources|repo|gpg|asc|plist|savedState|binarycookies)$", "", e.name, flags=re.I))
                if stem in names or plain in names:
                    put(e.path, side, True)
                elif MAC and a.get("bundle") and re.match(re.escape(a["bundle"]) + r"[.\-]", e.name):
                    put(e.path, side, True)
                elif deep > 1 and maker and stem == maker and e.is_dir(follow_symlinks=False):
                    inside = _list(e.path)
                    hits = [i for i in inside if norm(i.name) in names]
                    if inside and len(hits) == len(inside) and maker not in SHARED and not any(norm(x["maker"]).startswith(maker) for x in others):
                        put(e.path, side, True)
                    else:
                        for i in hits:
                            put(i.path, side, True)
                elif len(stem) > 5 and any(len(n) > 5 and (stem.startswith(n) or n.startswith(stem)) for n in names) and not any(stem.startswith(t) or t.startswith(stem) for t in taken if len(t) > 3):
                    put(e.path, side, False, "lf.looks")       # it looks like it: it is shown, but not marked
    for p in load(USER / "traces" / f"{norm(a['name'])}.json", []):      # what we saw it write when it was installed
        for side in ("root", "user"):
            put(p, side, True, "lf.traces")
    if WIN:
        out += _registry(a, names, maker)
    return sorted(out, key=lambda x: (not x["sure"], -x["size"]))


def _list(folder):
    try:
        with os.scandir(folder) as it:
            return list(it)
    except OSError:
        return []


KEY = re.compile(r"(?i)HK(?:CU|LM)\\SOFTWARE\\(?:WOW6432Node\\)?([^\\]+)(?:\\([^\\]+))?$")
PATHS = r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
MENU = re.compile(r"(?i)HK(?:CU|LM)\\SOFTWARE\\Classes\\(?:\*|Directory|Folder|Drive|AllFileSystemObjects|Directory\\Background)\\shellex\\ContextMenuHandlers\\[^\\]+$")


def _registry(a, names, maker):
    out = []

    def put(kind, at, side, sure=True, why="lf.points", **more):
        out.append({"kind": kind, "at": at, "size": 0, "sure": sure, "side": side, "why": why, **more})
    for hive, side in ((r"HKCU\SOFTWARE", "user"), (r"HKLM\SOFTWARE", "root"), (r"HKLM\SOFTWARE\WOW6432Node", "root")):
        for k in win.subkeys(hive):
            if norm(k) in names:
                put("key", f"{hive}\\{k}", side, why="lf.name")
            elif norm(k) == maker and maker:
                for sub in win.subkeys(f"{hive}\\{k}"):
                    if norm(sub) in names:
                        put("key", f"{hive}\\{k}\\{sub}", side, why="lf.name")
    folder = os.path.normcase(os.path.normpath(a["dir"])) if a["dir"] else ""
    if len(folder) > 8 and (may_take(a["dir"], "root") or may_take(a["dir"], "user") or not os.path.exists(a["dir"])) and folder.count(os.sep) > 1:
        def inside(command):
            text = os.path.normcase(os.path.expandvars(re.sub(r"^\\\?\?\\", "", str(command or "")))).lstrip('" ')
            return text.startswith(folder + os.sep)
        for k in win.subkeys(PATHS):
            if inside(win.get(f"{PATHS}\\{k}", "")):
                put("key", f"{PATHS}\\{k}", "root")
        for hive, side in (("HKCU", "user"), ("HKLM", "root")):
            for n, v in win.values(hive + r"\SOFTWARE\Microsoft\Windows\CurrentVersion\Run").items():
                if inside(v):
                    put("value", hive + r"\SOFTWARE\Microsoft\Windows\CurrentVersion\Run", side, name=n)
        for s in win.subkeys(win.SERVICES):
            if inside(win.get(f"{win.SERVICES}\\{s}", "ImagePath")):
                put("service", s, "root")
        for t in psj("Get-ScheduledTask | ForEach-Object { $t=$_; $_.Actions | Where-Object Execute | ForEach-Object { [pscustomobject]@{At=$t.TaskPath+$t.TaskName; Do=$_.Execute} } }", 60):
            if inside(t["Do"]):
                put("task", t["At"], "root")
    kind, n, k = (a["id"].split(":", 2) + ["", ""])[:3]
    if kind == "reg" and win.values(f"{VIEWS[int(n)][0]}{UNINSTALL}\\{k}", VIEWS[int(n)][1]):
        put("entry", a["id"], a["side"])
    return out


# ------------------------------------------------------------------------------------------------------------------------- quarantine
def _box():
    return (STATE if is_admin() else USER) / "quarantine"


def _export(key, to, view=""):
    if not ok(["reg", "export", key, str(to), "/y", *([view] if view else [])], 60):
        raise OSError(key)


def quarantine(name, items, side):
    """Takes away what is chosen and writes down where each thing was. (how many, bytes, failed)"""
    qid = f"{time.strftime('%Y%m%d')}-{secrets.token_hex(4)}"
    box, rows, freed, failed = _box() / qid, [], 0, []
    box.mkdir(parents=True, mode=0o700)
    note = journal().add(name, "quarantine", {"at": qid, "size": 0, "n": 0}, "remove")     # first of all: whatever happens, it can come back
    order = {"task": 0, "service": 1, "value": 2, "file": 3, "key": 4, "entry": 5}
    for n, i in enumerate(sorted(items, key=lambda i: order.get(i.get("kind"), 9))):
        at, kind = str(i.get("at", "")), i.get("kind")
        try:
            if kind == "file":
                if not may_take(at, side):
                    raise OSError("not allowed")
                size = size_of(at)
                rows.append({"kind": "file", "at": at, "in": str(n)})
                save(box / "list.json", rows)      # first it is written, then it is moved: a power cut loses nothing
                shutil.move(at, box / str(n))
                freed += size
            elif WIN and kind == "key":
                m = KEY.match(at)
                own_path = at.lower().startswith(PATHS.lower() + "\\") and at.count("\\") == PATHS.count("\\") + 1
                if not own_path and not MENU.match(at) and (not m or norm(m[2] or m[1]) in SHARED) or at[:4] != ("HKLM" if side == "root" else "HKCU"):
                    raise OSError("not allowed")
                _export(at, box / f"{n}.reg", "/reg:64")
                rows.append({"kind": "reg", "at": at, "in": f"{n}.reg"})
                save(box / "list.json", rows)
                win.drop_tree(at)
            elif WIN and kind == "entry":
                _, v, k = at.split(":", 2)
                hive, view = VIEWS[int(v)]
                if not k or "\\" in k or (hive == "HKLM") != (side == "root"):
                    raise OSError("not allowed")
                bits = "/reg:32" if view == winreg.KEY_WOW64_32KEY else "/reg:64"
                _export(f"{hive}{UNINSTALL}\\{k}", box / f"{n}.reg", bits)
                rows.append({"kind": "reg", "at": at, "in": f"{n}.reg", "bits": bits})
                save(box / "list.json", rows)
                win.drop_tree(f"{hive}{UNINSTALL}\\{k}", view)
            elif WIN and kind == "value" and re.fullmatch(r"(?i)HK(CU|LM)\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run", at):
                old = win.get(at, str(i.get("name")))
                if isinstance(old, str):
                    rows.append({"kind": "value", "at": at, "name": i["name"], "old": old})
                    save(box / "list.json", rows)
                    win.drop(at, i["name"])
            elif WIN and kind == "service" and side == "root" and re.fullmatch(r"[^\\/\"]{1,120}", at):
                image = os.path.normcase(os.path.expandvars(str(win.get(f"{win.SERVICES}\\{at}", "ImagePath") or "")))
                if not image or os.path.normcase(str(WINDIR)) in image:
                    raise OSError("not allowed")
                _export(f"{win.SERVICES}\\{at}", box / f"{n}.reg")
                rows.append({"kind": "reg", "at": f"{win.SERVICES}\\{at}", "in": f"{n}.reg"})
                save(box / "list.json", rows)
                run(["sc", "stop", at], 40)
                if not ok(["sc", "delete", at], 40):
                    raise OSError(at)
            elif WIN and kind == "task" and side == "root" and not at.lower().startswith("\\microsoft\\"):
                xml = run(["schtasks", "/query", "/tn", at, "/xml"], 40)[1]
                if "<Task" not in xml:
                    raise OSError(at)
                (box / f"{n}.xml").write_text(xml[xml.index("<"):], "utf-16")
                rows.append({"kind": "task", "at": at, "in": f"{n}.xml"})
                save(box / "list.json", rows)
                run(["schtasks", "/delete", "/tn", at, "/f"], 40)
        except (OSError, ValueError, KeyError, IndexError) as e:
            failed.append({"id": at, "key": "err.failed", "a": {"why": str(e)[:160]}})
    if rows:
        journal().change(note, {"at": qid, "size": freed, "n": len(rows)})
    else:
        journal().drop(note)
        shutil.rmtree(box, ignore_errors=True)
    return len(rows), freed, failed


@undoes("quarantine")
def _bring_back(d):
    if not re.fullmatch(r"\d{8}-[0-9a-f]{8}", d["at"]):
        raise OSError("?")
    box, bad = _box() / d["at"], []
    rows = load(box / "list.json", [])
    for r in reversed(rows):
        try:
            if r["kind"] == "file" and os.path.lexists(box / r["in"]):
                if os.path.lexists(r["at"]):
                    raise OSError(f"{r['at']} exists")
                os.makedirs(os.path.dirname(r["at"]), exist_ok=True)
                shutil.move(str(box / r["in"]), r["at"])
            elif r["kind"] == "reg":
                if not ok(["reg", "import", str(box / r["in"]), r.get("bits", "/reg:64")], 60):
                    raise OSError(r["at"])
            elif r["kind"] == "value":
                win.put(r["at"], r["name"], r["old"], win.SZ)
            elif r["kind"] == "task" and not ok(["schtasks", "/create", "/tn", r["at"], "/xml", str(box / r["in"]), "/f"], 40):
                raise OSError(r["at"])
        except OSError as e:
            bad.append(str(e))
    if bad:
        raise OSError("; ".join(bad)[:200])
    shutil.rmtree(box, ignore_errors=True)


def expire():
    """What has been 30 days in quarantine goes for good. Each side cleans its own."""
    j, limit = journal(), time.time() - KEEP_DAYS * 86400
    old = [r for r in j.all() if r["kind"] == "quarantine" and r["t"] < limit]
    for r in old:
        if re.fullmatch(r"\d{8}-[0-9a-f]{8}", r["data"]["at"]):
            shutil.rmtree(_box() / r["data"]["at"], ignore_errors=True)
    if old:
        gone = {r["id"] for r in old}
        for i in gone:
            j.drop(i)


# ------------------------------------------------------------------------------------------------------------------- taking it out
def _removed(text):
    return re.findall(r"^(?:Remv|Purg) (\S+)", text, re.M)


def plan(a):
    """What would go with it, before touching anything: {"with": [other packages], "orphans": [...]}. It refuses if the system would suffer."""
    kind, _, name = a["id"].partition(":")
    if kind == "apt":
        code, text = run(["apt-get", "-s", "purge", name], 60)
        gone = [p for p in _removed(text) if p.split(":")[0] != name.split(":")[0]]
        if code or not _removed(text):
            raise Refused("err.failed", why=text[-160:])
        if DESKTOP.match(name.split(":")[0]) or any(DESKTOP.match(p.split(":")[0]) for p in gone) or len(set(gone)) > 25:
            raise Refused("err.drags", names=", ".join(sorted(set(gone))[:6]))
        before = set(_removed(run(["apt-get", "-s", "autoremove"], 60)[1]))
        after = set(_removed(run(["apt-get", "-s", "--auto-remove", "purge", name], 60)[1]))
        orphans = sorted(after - before - set(gone) - {name})
        return {"with": sorted(set(gone)), "orphans": [] if any(DESKTOP.match(p.split(":")[0]) for p in orphans) else orphans}
    if kind == "rpm" and tool("dnf"):
        text = run(["dnf", "-q", "remove", "--assumeno", name], 90)[1]
        gone = [m for m in re.findall(r"^ (\S+)\s+(?:x86_64|noarch|aarch64|i686)\s", text, re.M) if m != name]
        if DESKTOP.match(name) or any(DESKTOP.match(p) for p in gone):
            raise Refused("err.drags", names=", ".join(gone[:6]))
        return {"with": gone, "orphans": []}
    if kind == "pacman":
        code, text = run(["pacman", "-Rs", "--print", "--print-format", "%n", name], 30)
        if code or DESKTOP.match(name) or any(DESKTOP.match(p) for p in text.split()):
            raise Refused("err.drags", names=text[-160:])
        return {"with": [], "orphans": [p for p in text.split() if p != name]}
    return {"with": [], "orphans": []}


@action("remove_plan", "user")
def _plan(ctx, args):
    a = find(args.get("id"))
    ctx.say("rm.look", name=a["name"])
    return {"app": a, **plan(a)}


@action("remove", "root")
def _remove_root(ctx, args):
    """The programs of the system. In Windows they bring their own uninstaller: see the user's side."""
    a = find(args.get("id"))
    if a["side"] != "root" or WIN:
        return {}
    kind, _, name = a["id"].partition(":")
    ctx.say("rm.now", name=a["name"])
    p = plan(a)
    if sorted(p["with"]) != sorted(args.get("with", [])):       # what goes with it has to have been seen before
        raise Refused("err.changed")
    quiet = {"DEBIAN_FRONTEND": "noninteractive"}
    if kind == "app":
        n, size, failed = quarantine(a["name"], [{"kind": "file", "at": name}], "root")
        if failed or not n:
            raise Refused("err.failed", why=str(failed)[:160])
        return {"removed": True}
    cmd = {"apt": ["apt-get", "-y", "purge", name, *p["orphans"]], "rpm": ["dnf" if tool("dnf") else "zypper", "-y" if tool("dnf") else "-n", "remove", name], "pacman": ["pacman", "-Rns", "--noconfirm", name],
           "snap": ["snap", "remove", "--purge", name], "flatpak": ["flatpak", "uninstall", "--system", "-y", "--noninteractive", name.partition(":")[2]]}[kind]
    code, text = run(cmd, 1800, env=quiet, line=ctx.line)
    if code:
        raise Refused("err.failed", why=text[-200:])
    return {"removed": True}


@action("remove", "user")
def _remove_user(ctx, args):
    kind, _, name = str(args.get("id", "")).partition(":")
    if kind == "flatpak" and name.startswith("user:"):
        code, text = run(["flatpak", "uninstall", "--user", "-y", "--noninteractive", find(args["id"])["id"].split(":", 2)[2]], 600, line=ctx.line)
        if code:
            raise Refused("err.failed", why=text[-200:])
        return {"removed": True}
    if kind in ("file", "app"):
        a = find(args["id"])
        if a["side"] == "root":
            return {}
        items = [{"kind": "file", "at": p} for p in ([name] if kind == "app" else [name, a["dir"]]) if p]
        _, _, failed = quarantine(a["name"], items, "user")
        if failed:
            raise Refused("err.failed", why=failed[0]["a"]["why"])
        return {"removed": True}
    if not WIN:
        return {}
    a = find(args["id"])
    ctx.say("rm.now", name=a["name"])
    if kind == "appx":
        text = ps("Remove-AppxPackage -Package $env:K_P -ErrorAction Stop; 'gone'", 300, K_P=name)[1]
        if not text.strip().endswith("gone"):
            raise Refused("err.failed", why=text[-200:])
        return {"removed": True}
    m = re.match(r'\s*"([^"]+)"\s*(.*)$', a["cmd"]) or re.match(r"\s*(.+?\.(?:exe|cmd|bat|msi))\b\s*(.*)$", a["cmd"], re.I)
    if not m or not (os.path.isfile(os.path.expandvars(m[1])) or m[1].lower().startswith("msiexec")):
        return {"removed": False, "broken": True}       # its uninstaller is not there any more: what is left is taken by hand
    ctx.say("rm.follow")
    line = re.sub(r"(?i)(^|\s)/I(?=\s*\{)", r"\1/X", m[2]) if "msiexec" in m[1].lower() else m[2]
    ps("$a=@{FilePath=$env:K_EXE;Wait=$true}; if($env:K_ARGS){$a.ArgumentList=$env:K_ARGS}; Start-Process @a", 3600, K_EXE=os.path.expandvars(m[1]), K_ARGS=line)
    _, n, k = a["id"].split(":", 2)
    hive, view = VIEWS[int(n)]
    for _ in range(600):         # many uninstallers copy themselves to another place, go on there and say they have finished
        if not win.values(f"{hive}{UNINSTALL}\\{k}", view):
            return {"removed": True}
        if not any(re.search(r"^(au_|un_|_iu14|unins|uninst|setup|msiexec)", p[2], re.I) and p[5] == win.session() for p in win.processes()):
            break
        time.sleep(1)
    return {"removed": not win.values(f"{hive}{UNINSTALL}\\{k}", view), "broken": False}


REMEMBER = {}      # what an app was before it went: afterwards it is not in the list any more


@action("leftovers", "user")
def _leftovers(ctx, args):
    aid = args.get("id")
    ctx.say("rm.search")
    rows = apps()
    a = next((x for x in rows if x["id"] == aid), None) or REMEMBER.get(aid)
    if not a:
        raise Refused("err.noapp")
    REMEMBER[aid] = a
    return {"app": a, "items": leftovers(a, [x for x in rows if x["id"] != aid])}


def _sweep(side, ctx, args):
    items = [i for i in args.get("items", []) if isinstance(i, dict) and i.get("side") == side][:2000]
    if not items:
        return {}
    ctx.say("rm.sweep")
    n, size, failed = quarantine(str(args.get("name", ""))[:80] or "?", items, side)
    return {"taken": n, "freed": size, "failed": failed}


@action("sweep", "root")
def _sweep_root(ctx, args):
    return _sweep("root", ctx, args)


@action("sweep", "user")
def _sweep_user(ctx, args):
    return _sweep("user", ctx, args)


core.needs_root("sweep", lambda a: any(i.get("side") == "root" for i in a.get("items", [])))
core.needs_root("remove", lambda a: not WIN and not re.match(r"(file:|flatpak:user:)", str(a.get("id"))) and not (MAC and find(a.get("id"))["side"] == "user"))


# ------------------------------------------------------------------------------------------------------- watching an installation
def photo():
    out = set()
    for side in ("root", "user"):
        for b, deep in bases(side):
            for e in _list(b):
                out.add(e.path)
                if deep > 1 and e.is_dir(follow_symlinks=False):
                    out.update(i.path for i in _list(e.path)[:400])
    return out


@action("watch", "user")
def watch(ctx, args):
    """«I am going to install something»: a photo before and another after say exactly what it brought."""
    before = USER / "photo.json"
    if args.get("start"):
        save(before, sorted(photo()) + [f"id:{a['id']}" for a in apps()])
        return {"watching": True}
    old, rows = set(load(before, [])), apps()
    new = [a for a in rows if f"id:{a['id']}" not in old] if old else []
    paths = sorted(photo() - old) if old else []
    paths = [p for p in paths if not any(p.startswith(q + os.sep) for q in paths)]
    if len(new) == 1:         # with several at once it is not known whose is each thing
        save(USER / "traces" / f"{norm(new[0]['name'])}.json", paths)
    with contextlib.suppress(OSError):
        before.unlink()
    return {"new": [a["name"] for a in new], "paths": len(paths)}
