# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""What stayed behind from programs that are no longer here. Only what can be proved comes marked: something that points to a file that does not exist,
or that carries the exact name of a program the system says was removed. What merely looks abandoned is shown without a mark. Everything goes to the
quarantine of `remove.py` for 30 days, and before taking anything the administrator's side looks again by itself: it does not believe a list it is given."""
from __future__ import annotations

import gzip
import os
import plistlib
import re
import secrets
import shlex
import time
from pathlib import Path

import core
import remove
from core import MAC, WIN, WINDIR, Refused, action, journal, needs_root, psj, read, run, size_of, tool, undoes, who
from remove import norm

QUIET = 30 * 86400          # something removed whose folder is still being written to is not abandoned
ASLEEP = 365 * 86400
PATH_DIRS = ("/usr/bin", "/usr/local/bin", "/usr/sbin", "/usr/games", "/snap/bin", "/opt")


def gone(path):
    """Does it really not exist? What is on a disk that is not plugged in now, or in the network, is not «gone»."""
    p = str(path)
    if not os.path.isabs(p):
        return False
    try:
        os.lstat(p)
        return False
    except (FileNotFoundError, NotADirectoryError):
        pass
    except (OSError, ValueError):      # no permission to look, or a name that cannot be read, is not an answer
        return False
    if WIN:
        import ctypes
        drive = os.path.splitdrive(p)[0]
        return bool(re.fullmatch(r"[A-Za-z]:", drive)) and ctypes.windll.kernel32.GetDriveTypeW(drive + "\\") == 3 and os.path.isdir(drive + "\\")
    return not p.startswith(("/media/", "/mnt/", "/run/media/", "/Volumes/", "/net/", "/app/", "/run/host/"))      # other disks, and paths that only exist inside a Flatpak


def _touched(path, limit=400):
    """The last time anything inside changed."""
    last, todo, seen = 0, [str(path)], 0
    while todo and seen < limit:
        at = todo.pop()
        try:
            last = max(last, os.lstat(at).st_mtime)
        except OSError:
            continue
        for e in remove._list(at) if os.path.isdir(at) and not os.path.islink(at) else ():
            seen += 1
            todo.append(e.path)
    return last


def _title(name):
    """«org.onlyoffice.desktopeditors» says little by its end alone; «com.github.PintaProject.Pinta» says it all."""
    parts = name.split(".")
    return parts[-1] if parts[-1] != parts[-1].lower() or len(parts) < 3 else " ".join(parts[1:])


def _row(kind, at, title, why, side, sure=True, size=None, **more):
    a = more.pop("a", {})
    if kind == "file":
        if not remove.may_take(at, side):
            return None
        own = side == "user" and os.path.isdir(at) and remove.precious(at)
        sure, why = sure and not own, "lf.own" if own else why
        size = size_of(at, 20000)
    return {"id": f"{side}|{kind}|{at}|{more.get('name', '')}", "kind": kind, "at": str(at), "title": title, "why": {"k": why, "a": a}, "side": side, "sure": sure, "size": size or 0, **more}


# ------------------------------------------------------------------------------------------------------------------------------ Linux
def _removed():
    """The packages the system says were taken out, and when: {name: day}. The logs of apt are the witness."""
    out = {}
    for f in sorted(Path("/var/log").glob("dpkg.log*"), key=lambda f: f.stat().st_mtime):
        try:
            text = gzip.open(f, "rt", errors="replace").read() if f.suffix == ".gz" else f.read_text(errors="replace")
        except OSError:
            continue
        for day, what, name in re.findall(r"^(\S+) \S+ (remove|purge|install) ([^\s:]+)", text, re.M):
            if what == "install":
                out.pop(name, None)
            else:
                out[name] = day
    return out


def _order(command):
    try:
        words = shlex.split(command)
    except ValueError:
        return ""
    while words and (words[0] in ("env", "sudo", "pkexec", "nice", "gamemoderun") or "=" in words[0] or words[0].startswith("-")):
        words.pop(0)
    return words[0] if words else ""


def _linux(side):
    _, _, home = who()
    if side == "root":
        rows = []
        if tool("dpkg-query"):
            for line in run(["dpkg-query", "-W", "-f", "${db:Status-Abbrev}\t${binary:Package}\t${Conffiles}\\n"], 60)[1].splitlines():
                if line.startswith("rc"):
                    name = line.split("\t")[1]
                    if _harmless(name):
                        rows.append(_row("package", name, name.split(":")[0], "or.package", "root", size=0))
        return rows
    rows, apps = [], remove.apps()
    names = set().union(*(remove.names_of(a)[0] for a in apps)) if apps else set()
    shortcuts = [*(home / ".local/share/applications").glob("*.desktop"), *(home / ".config/autostart").glob("*.desktop")]
    for f in shortcuts:
        v = remove._entry(f)
        exe = _order(v.get("Exec", ""))
        if exe and (gone(exe) if os.path.isabs(exe) else False):
            rows.append(_row("file", f, v.get("Name", f.stem), "or.target", "user", a={"at": exe}))
    for e in remove._list(home / ".local/bin"):
        if e.is_symlink() and gone(os.path.join(home / ".local/bin", os.readlink(e.path))):
            rows.append(_row("file", e.path, e.name, "or.target", "user", a={"at": os.readlink(e.path)}))
    if tool("flatpak"):
        code, text = run(["flatpak", "list", "--columns=application"], 30)
        here = set(text.split())
        for e in remove._list(home / ".var/app") if not code and here else ():
            if e.name not in here and re.fullmatch(r"[\w-]+(\.[\w-]+)+", e.name):
                rows.append(_row("file", e.path, _title(e.name), "or.left", "user"))
    if tool("snap"):
        code, text = run(["snap", "list"], 20)
        here = {x.split()[0] for x in text.splitlines()[1:] if x.split()}
        for e in remove._list(home / "snap") if not code and here else ():
            if e.name not in here and e.is_dir(follow_symlinks=False) and not e.name.startswith("."):
                rows.append(_row("file", e.path, e.name, "or.left", "user"))
    lost = {norm(re.sub(r"-(stable|bin|desktop|common|gtk|qt|browser|community|ce)$", "", n)): (n, day) for n, day in _removed().items()}
    packs = {norm(x) for x in run(["dpkg-query", "-W", "-f", "${Package}\\n"], 60)[1].split()} if tool("dpkg-query") else set()
    orders = {norm(e.name) for d in (*PATH_DIRS, home / ".local/bin", home / "bin", home / "Applications", home / "Downloads") for e in remove._list(d)}
    images = " ".join(orders)
    for folder in (home / ".config", home / ".cache", home / ".local/share", home):
        for e in remove._list(folder):
            if folder == home and not e.name.startswith("."):
                continue
            stem = norm(e.name.lstrip("."))
            if not e.is_dir(follow_symlinks=False) or len(stem) < 4 or stem in names or stem in packs or stem in orders or stem in remove.SHARED or stem in images:
                continue
            quiet = time.time() - _touched(e.path)
            if stem in lost and quiet > QUIET:
                rows.append(_row("file", e.path, lost[stem][0], "or.uninstalled", "user", a={"day": lost[stem][1]}))
            elif quiet > ASLEEP:
                rows.append(_row("file", e.path, e.name.lstrip("."), "or.asleep", "user", sure=False, a={"days": int(quiet // 86400)}))
    return rows


def _harmless(name):
    """The last script of a package runs when it is purged: only if it does not touch data, folders of people nor users."""
    base = Path("/var/lib/dpkg/info")
    text = read(base / f"{name}.postrm") or read(base / f"{name.split(':')[0]}.postrm")
    return not re.search(r"/var/(lib|www|mail|spool|backups)|/srv|/home|/root|deluser|userdel|delgroup|groupdel|rm\s+-\w*r|grub|initramfs|\bboot\b", text)


def _purge(names):
    """The settings the package left are kept in the quarantine, where nobody else can read them: some have passwords. Only then does the system forget it."""
    done, failed = 0, []
    for n in names:
        files = [x.split()[0] for x in run(["dpkg-query", "-W", "-f", "${Conffiles}", n], 20)[1].splitlines() if x.strip().startswith("/etc/")]
        kept, rid, left = [], None, ""
        for f in files:
            if os.path.islink(f):
                kept.append({"at": f, "link": os.readlink(f)})
            elif os.path.isfile(f) and os.path.getsize(f) <= 16 << 20:
                s = os.stat(f)
                kept.append({"at": f, "text": core.raw(f), "mode": s.st_mode & 0o7777, "own": [s.st_uid, s.st_gid]})
            elif os.path.lexists(f):
                left = f
        if left:        # what cannot be kept is not thrown away
            failed.append({"id": n, "key": "err.failed", "a": {"why": left}})
            continue
        if kept:
            qid = f"{time.strftime('%Y%m%d')}-{secrets.token_hex(4)}"
            (remove._box() / qid).mkdir(parents=True, mode=0o700)
            core.save(remove._box() / qid / "kept.json", kept)
            rid = journal().add(n, "conffiles", {"at": qid, "name": n}, "remove")
        code, text = run(["dpkg", "--purge", n], 120, env={"DEBIAN_FRONTEND": "noninteractive"})
        if code:
            journal().undo(ids=[rid] if rid else [])
            failed.append({"id": n, "key": "err.failed", "a": {"why": text[-160:]}})
        else:
            done += 1
    return done, failed


@undoes("conffiles")
def _settings_back(d):
    box = remove._box() / d["at"]
    kept = core.load(box / "kept.json", [])
    if not kept:        # it is not there, or it cannot be read: what there is in the box is not thrown away
        raise Refused("err.lost")
    there = ""
    for k in kept:
        f = k["at"]
        if not f.startswith("/etc/") or ".." in f:
            continue
        if os.path.lexists(f):
            same = os.path.islink(f) and os.readlink(f) == k["link"] if "link" in k else os.path.isfile(f) and not os.path.islink(f) and core.raw(f) == k["text"]
            there = there if same else f
            continue
        os.makedirs(os.path.dirname(f), exist_ok=True)
        if "link" in k:
            os.symlink(k["link"], f)
            continue
        core.put_raw(f, k["text"], 0o600)
        os.chown(f, *k["own"])
        os.chmod(f, k["mode"])
    if there:       # the program was installed again and has others: the ones that were kept are not burnt without saying it
        raise Refused("err.there", name=there)
    remove._burn(box)


# ---------------------------------------------------------------------------------------------------------------------------- Windows
def _file_in(command):
    """The program an order starts, or "" if it is not clear: with spaces and without quotes there is more than one reading, and all have to be missing."""
    text = os.path.expandvars(re.sub(r"^\\\?\?\\", "", str(command or "").strip()))
    text = re.sub(r"(?i)^\\?systemroot\\", lambda _: str(WINDIR) + "\\", text)
    if m := re.match(r'"([^"]+)"', text):
        return m[1]
    if m := re.match(r"(?i)([a-z]:\\.+?\.(?:exe|dll|sys|bat|cmd|vbs|ps1|scr|com))(?=$|[\s,])", text):
        return m[1]
    return ""


def _windows(side):
    import win
    rows, hive = [], "HKLM" if side == "root" else "HKCU"
    system = os.path.normcase(str(WINDIR)) + os.sep

    def dead(command):
        f = _file_in(command)
        return f if f and gone(f) and not os.path.normcase(f).startswith(system) else ""
    key = rf"{hive}\SOFTWARE\Microsoft\Windows\CurrentVersion\Run"
    for n, v in win.values(key).items():
        if f := dead(v):
            rows.append(_row("value", key, n, "or.target", side, a={"at": f}, name=n))
    for n, (h, view) in enumerate(remove.VIEWS):
        for k in win.subkeys(h + remove.UNINSTALL, view) if h == hive else ():
            v = win.values(f"{h}{remove.UNINSTALL}\\{k}", view)
            name, order, folder = str(v.get("DisplayName") or ""), v.get("UninstallString") or "", str(v.get("InstallLocation") or "").strip('" ')
            if name and not re.match(r"(?i)msiexec", str(order)) and (f := dead(order)) and (not folder or gone(folder)):
                rows.append(_row("entry", f"reg:{n}:{k}", name, "or.target", side, a={"at": f}))
    for root in ("*", "Directory", "Folder", "Drive", "AllFileSystemObjects", r"Directory\Background"):
        at = rf"{hive}\SOFTWARE\Classes\{root}\shellex\ContextMenuHandlers"
        for k in win.subkeys(at):
            who_ = win.get(f"{at}\\{k}", "") or k
            if re.fullmatch(r"\{[0-9A-Fa-f-]{36}\}", str(who_)):
                dll = next((d for h in ("HKCU", "HKLM") if (d := win.get(rf"{h}\SOFTWARE\Classes\CLSID\{who_}\InprocServer32", ""))), "")
                if dll and (f := dead(dll)):
                    rows.append(_row("key", f"{at}\\{k}", k, "or.menu", side, a={"at": f}))
    if side == "root":
        for k in win.subkeys(remove.PATHS):
            if f := dead(win.get(f"{remove.PATHS}\\{k}", "")):
                rows.append(_row("key", f"{remove.PATHS}\\{k}", k, "or.target", side, a={"at": f}))
        for s in win.subkeys(win.SERVICES):
            v = win.values(f"{win.SERVICES}\\{s}")
            if v.get("Type") in (16, 32, 272, 288) and (f := dead(v.get("ImagePath"))):      # only programs: a driver that is missing can be needed by another
                rows.append(_row("service", s, str(v.get("DisplayName") or s) if not str(v.get("DisplayName", "")).startswith("@") else s, "or.target", side, a={"at": f}))
        for t in psj(r"Get-ScheduledTask | Where-Object { $_.TaskPath -notlike '\Microsoft\*' } | ForEach-Object { $t=$_; $a=@($t.Actions | Where-Object Execute); if($a.Count -eq 1){ [pscustomobject]@{At=$t.TaskPath+$t.TaskName; N=$t.TaskName; Do=$a[0].Execute} } }", 60):
            f = os.path.expandvars(str(t["Do"]).strip('" '))
            if gone(f) and not os.path.normcase(f).startswith(system):
                rows.append(_row("task", t["At"], t["N"], "or.target", side, a={"at": f}))
    folders = [b for b, _ in remove.bases(side) if b.endswith(("Programs", "Desktop"))]
    for r in psj("$s=New-Object -ComObject WScript.Shell; $env:K_D -split '\\|' | ForEach-Object { Get-ChildItem -LiteralPath $_ -Filter *.lnk -Recurse -Depth 1 } | ForEach-Object { [pscustomobject]@{F=$_.FullName; N=$_.BaseName; T=$s.CreateShortcut($_.FullName).TargetPath} }", 60, K_D="|".join(folders)):
        if r.get("T") and gone(r["T"]) and not os.path.normcase(r["T"]).startswith(system):
            rows.append(_row("file", r["F"], r["N"], "or.target", side, a={"at": r["T"]}))
    if side == "user":
        apps = remove.apps()
        names, makers = set(), set()
        for a in apps:
            n, m = remove.names_of(a)
            names |= n
            makers.add(m)
        text = " ".join(names | makers) + " " + " ".join(norm(e.name) for d in (remove.PF, remove.PF86, core.LOCAL / "Programs") if d for e in remove._list(d))
        for folder in (core.LOCAL, core.ROAMING, core.LOCAL.parent / "LocalLow"):
            for e in remove._list(folder):
                stem = norm(e.name)
                if e.is_dir(follow_symlinks=False) and len(stem) > 3 and stem not in remove.SHARED and stem not in text and (q := time.time() - _touched(e.path)) > ASLEEP:
                    rows.append(_row("file", e.path, e.name, "or.asleep", side, sure=False, a={"days": int(q // 86400)}))
    return rows


# -------------------------------------------------------------------------------------------------------------------------------- mac
def _mac(side):
    _, _, home = who()
    rows, lib = [], Path("/Library") if side == "root" else home / "Library"
    for d in ("LaunchAgents", "LaunchDaemons"):
        for f in (lib / d).glob("*.plist"):
            try:
                v = plistlib.loads(f.read_bytes())
            except Exception:  # noqa: S112 — some are not readable or not a plist
                continue
            exe = str(v.get("Program") or (v.get("ProgramArguments") or [""])[0])
            if exe and gone(exe) and not f.name.startswith("com.apple."):
                rows.append(_row("file", f, str(v.get("Label", f.stem)), "or.target", side, a={"at": exe}))
    if side == "root":
        return rows
    ids = {a.get("bundle", "") for a in remove.apps()} - {""}
    makers = {".".join(i.split(".")[:2]) for i in ids}
    seen = {}
    for d in ("Containers", "Caches", "Preferences", "Saved Application State", "HTTPStorages", "WebKit", "Application Scripts"):
        for e in remove._list(lib / d):
            i = re.sub(r"\.(plist|savedState|binarycookies)$", "", e.name)
            if not re.fullmatch(r"[A-Za-z][\w-]*(\.[\w-]+){2,}", i) or i.startswith(("com.apple.", "group.", "systemgroup.", "org.cups.")) or ".".join(i.split(".")[:2]) in makers:
                continue
            if i not in seen:      # Spotlight knows whether that program is anywhere else in the disk
                code, text = run(["mdfind", f"kMDItemCFBundleIdentifier == '{i}'"], 15)
                seen[i] = not code and not text.strip() and "Indexing enabled" in run(["mdutil", "-s", "/"], 10)[1]
            if seen[i]:
                rows.append(_row("file", e.path, _title(i), "or.left", side, sure=time.time() - _touched(e.path) > QUIET))
    return rows


def scan(side):
    rows = [r for r in (_windows if WIN else _mac if MAC else _linux)(side) if r]
    out = {}
    for r in rows:
        out.setdefault(r["id"], r)
    return sorted(out.values(), key=lambda r: (not r["sure"], -r["size"], r["title"].lower()))


@action("orphans_look", "user")
def look(ctx, _args):
    """Both sides are looked at without being an administrator: what cannot be read does not come."""
    ctx.say("or.looking")
    rows = []
    for n, side in enumerate(("user", "root")):
        ctx.bar(n / 2)
        rows += scan(side)
    return {"rows": rows, "size": sum(r["size"] for r in rows), "sure": sum(r["sure"] for r in rows)}


def _clean(side, ctx, args):
    wanted = {str(i) for i in args.get("ids", [])}
    if not wanted:
        raise Refused("err.pick")
    ctx.say("or.cleaning")
    rows = [r for r in scan(side) if r["id"] in wanted]
    packs = [r["at"] for r in rows if r["kind"] == "package"]
    done, failed = _purge(packs) if packs and side == "root" else (0, [])
    rest = [r for r in rows if r["kind"] != "package"]
    n, size, bad = remove.quarantine("or.name", rest, side) if rest else (0, 0, [])
    return {"n": n + done, "size": size, "failed": failed + bad}


@action("orphans_clean", "root")
def _root(ctx, args):
    return _clean("root", ctx, {"ids": [i for i in args.get("ids", []) if str(i).startswith("root|")]})


@action("orphans_clean", "user")
def _user(ctx, args):
    mine = [i for i in args.get("ids", []) if str(i).startswith("user|")]
    return _clean("user", ctx, {"ids": mine}) if mine else {}


needs_root("orphans_clean", lambda a: any(str(i).startswith("root|") for i in a.get("ids", [])))
