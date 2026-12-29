# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""A switch of the internet for each program. It is the system who closes the door, not Kernice: nothing stays open in memory, nothing is
slower, and it goes on closed after a restart. In a Mac the system leaves this only to signed extensions, and that is said."""
from __future__ import annotations

import hashlib
import os
import re
import shlex
from pathlib import Path

import core
from core import HOME, LINUX, MAC, WIN, WINDIR, Refused, action, checks, journal, language, needs_root, ok, ps, psj, read, run, tool, undoes

if WIN:
    import win

RULES = r"HKLM\SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy"
BOXES = r"HKCU\Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppContainer\Mappings"
ARMOR = Path("/etc/apparmor.d")
MARK = "Kernice: "
# without internet these would leave the PC worse: they are the ones that keep it safe or let it speak
NEVER = re.compile(r"(?i)(svchost|kernice|msmpeng|securityhealth|smartscreen|clamav|freshclam|networkmanager|nm-applet|systemd|openvpn|wireguard|anydesk\.service)")


def _tag(path):
    return hashlib.sha256(str(path).lower().encode()).hexdigest()[:8]


# --------------------------------------------------------------------------------------------------------------------------- Windows
def _closed():
    """The programs whose door is closed, by our rules: {path or package}"""
    out = {}
    for v in win.values(RULES + r"\FirewallRules").values():
        part = dict(x.split("=", 1) for x in str(v).split("|") if "=" in x)
        if part.get("Name", "").startswith(MARK) and part.get("Active", "TRUE") == "TRUE":
            out[os.path.normcase(os.path.expandvars(part.get("App", "")) or part.get("AppPkgId", ""))] = part["Name"]
    return out


def _doorways():
    """What the start menu opens: [(name, program)]"""
    script = """$s=New-Object -ComObject WScript.Shell; Get-ChildItem "$env:ProgramData\\Microsoft\\Windows\\Start Menu\\Programs","$env:APPDATA\\Microsoft\\Windows\\Start Menu\\Programs","$env:PUBLIC\\Desktop",([Environment]::GetFolderPath('Desktop')) -Recurse -Filter *.lnk |
 ForEach-Object { $l=$s.CreateShortcut($_.FullName); if($l.TargetPath -like '*.exe'){ [pscustomobject]@{Name=$_.BaseName; At=$l.TargetPath; Args=$l.Arguments} } }"""
    return [(r["Name"], _real_exe(r["At"], r.get("Args") or "")) for r in psj(script, 60)]


def _windows():
    shut, rows, seen = _closed(), [], set()
    for name, at in _doorways():
        low = os.path.normcase(at)
        if low in seen or not os.path.isfile(at) or low.startswith(os.path.normcase(str(WINDIR))) or NEVER.search(at) or re.search(r"(?i)\\(unins|uninst|setup|au_)[^\\]*\.exe$", at):
            continue
        seen.add(low)
        rows.append({"id": f"exe:{at}", "name": name, "on": low not in shut})
    for sid in win.subkeys(BOXES):
        name = str(win.get(f"{BOXES}\\{sid}", "DisplayName", ""))
        if name and not name.startswith(("@", "ms-resource")) and "\\" not in name:
            rows.append({"id": f"pack:{sid}", "name": name, "on": sid.lower() not in shut})
    return rows


def _real_exe(at, args):
    """Some shortcuts open the updater, and it opens the program: what counts is the program."""
    m = re.search(r"--processStart[= ]\"?([\w .-]+\.exe)", args)
    if m:
        got = sorted(Path(at).parent.glob(f"app-*/{m[1]}"), key=lambda p: p.stat().st_mtime)
        if got:
            return str(got[-1])
    return at


SHARED = {"downloads", "descargas", "desktop", "escritorio", "documents", "documentos", "temp", "tmp", "bin", "tools", "portable", "portableapps"}


def _family(at, others=()):
    """The program and its helpers, which are the ones that go out many times. Never those of a folder where there is a bit of everything, nor
    «others»: what has its own place in the start menu is another program."""
    top, out = Path(at).parent, [at]
    if len(top.parts) < 3 or core.HOME == top or top.name.lower() in SHARED or str(top).lower() in (str(core.PROGRAMS).lower(), os.environ.get("ProgramFiles(x86)", "").lower()):
        return out
    alone = {os.path.normcase(x) for x in others}
    for n, f in enumerate(p for pattern in ("*.exe", "*/*.exe", "*/*/*.exe") for p in top.glob(pattern)):
        if n > 40:
            break
        if str(f).lower() != at.lower() and os.path.normcase(str(f)) not in alone:
            out.append(str(f))
    return out


# ----------------------------------------------------------------------------------------------------------------------------- Linux
def _exec(desktop):
    v = dict(re.findall(r"^([\w-]+(?:\[\w+\])?)\s*=\s*(.*)$", read(desktop).split("\n[Desktop Action")[0], re.M))
    try:
        exe = next((w for w in shlex.split(v.get("Exec", "")) if "=" not in w and w not in ("env", "sh", "bash", "-c", "pkexec", "sudo", "gapplication", "launch")), "")
    except ValueError:
        exe = ""
    full = exe if exe.startswith("/") else tool(exe) if exe else None
    return v, os.path.realpath(full) if full else ""


def _armor():
    return LINUX and read("/sys/module/apparmor/parameters/enabled") == "Y" and bool(tool("apparmor_parser"))


def _linux():
    rows, seen = [], set()
    if _armor():
        for base in ("/usr/share/applications", "/usr/local/share/applications", str(HOME / ".local/share/applications")):
            for f in sorted(Path(base).glob("*.desktop")):
                v, exe = _exec(f)
                if not exe or exe in seen or v.get("NoDisplay", "").lower() == "true" or v.get("Type", "Application") != "Application" or NEVER.search(exe) or os.path.basename(exe) in ("flatpak", "snap", "wine", "steam", "python3", "bash", "dash", "gjs-console", "java", "env", "xdg-open") \
                        or exe.startswith("/snap/") or re.search(r"/(python3?(\.\d+)?|perl|ruby|node)$", exe):
                    continue
                seen.add(exe)
                rows.append({"id": f"bin:{exe}", "name": v.get(f"Name[{language()}]") or v.get("Name", os.path.basename(exe)), "on": not (ARMOR / f"kernice-{_tag(exe)}").exists()})
    if tool("flatpak"):
        for line in run(["flatpak", "list", "--app", "--columns=application,name"], 30)[1].splitlines():
            i, _, name = line.partition("\t")
            if re.fullmatch(r"[\w.-]+\.[\w.-]+", i):
                rows.append({"id": f"flatpak:{i}", "name": name or i, "on": _flat_open(i)})
    if tool("snap"):
        for line in run(["snap", "connections", "--all"], 30)[1].splitlines()[1:]:
            r = line.split()
            if len(r) >= 3 and r[0] == "network" and re.fullmatch(r"[\w.-]+:[\w-]+", r[1]):
                name = r[1].split(":")[0]
                rows.append({"id": f"snap:{r[1]}", "name": name.replace("-", " ").capitalize(), "on": r[2] != "-"})
    return rows


def listing():
    """Each program and whether it can go out. In a Mac, why not."""
    if MAC:
        return {"can": False, "why": "wl.mac", "rows": []}
    rows = _windows() if WIN else _linux()
    on = not WIN or all(win.get(f"{RULES}\\{p}", "EnableFirewall", 1) for p in ("StandardProfile", "PublicProfile"))
    why = "" if on else "wl.off"
    if LINUX and not _armor():
        why = "wl.some"      # there only the programs of Flatpak and Snap can be closed
    return {"can": True, "why": why, "rows": sorted(rows, key=lambda r: (r["on"], r["name"].lower()))}


PROFILE4 = """# Kernice: {name} without internet. «kernice undo» or the switch in Kernice take this away.
abi <abi/4.0>,
profile kernice-{tag} "{exe}" {{
  allow all,
  deny network inet,
  deny network inet6,
}}
"""
PROFILE3 = """# Kernice: {name} without internet. «kernice undo» or the switch in Kernice take this away.
abi <abi/3.0>,
profile kernice-{tag} "{exe}" flags=(attach_disconnected,mediate_deleted) {{
  capability,
  file,
  network unix,
  network netlink,
  deny network inet,
  deny network inet6,
  mount,
  umount,
  remount,
  pivot_root,
  ptrace,
  signal,
  dbus,
  unix,
  /** pix,
}}
"""


def _close(kind, at, name):
    """Closes the door of a program. What is written down is how to open it."""
    if WIN:
        label = f"{MARK}{re.sub(r'[|=]', ' ', name)[:60]} {_tag(at)}"
        journal().add(f"wall:{name}", "wall", {"at": f"{kind}:{at}", "label": label}, "wall")
        if kind == "pack":
            ps("New-NetFirewallRule -DisplayName $env:K_N -Direction Outbound -Action Block -Package $env:K_P -Profile Any | Out-Null", 60, K_N=label, K_P=at)
        else:
            for exe in _family(at, [x for _, x in _doorways()]):
                run(["netsh", "advfirewall", "firewall", "add", "rule", f"name={label}", "dir=out", "action=block", f"program={exe}", "enable=yes", "profile=any"], 30)
        return os.path.normcase(at) in _closed()
    if kind == "snap":
        journal().add(f"wall:{name}", "wall", {"at": f"{kind}:{at}"}, "wall")
        return ok(["snap", "disconnect", at], 60)
    exe = at
    f, text = ARMOR / f"kernice-{_tag(exe)}", (PROFILE4 if (ARMOR / "abi/4.0").exists() else PROFILE3).format(name=re.sub(r"[^\w .-]", "", name), tag=_tag(exe), exe=exe)
    for other in ARMOR.glob("*"):
        if other.is_file() and other != f and re.search(rf"^\s*(?:profile\s+\S+\s+)?\"?{re.escape(exe)}\"?\s*(?:flags|\{{|xattrs)", read(other), re.M):
            raise Refused("err.wallown")       # it already has rules of its own, and there cannot be two
    journal().add(f"wall:{name}", "wall", {"at": f"{kind}:{at}", "file": str(f), "tag": _tag(exe)}, "wall")
    f.write_text(text)
    code, out = run(["apparmor_parser", "-r", "-W", str(f)], 60)
    if code:
        _open({"at": f"{kind}:{at}", "file": str(f), "tag": _tag(exe)})
        raise Refused("err.failed", why=out[-160:])
    return True


@undoes("wall")
def _open(d):
    kind, _, at = d["at"].partition(":")
    if WIN:
        run(["netsh", "advfirewall", "firewall", "delete", "rule", f"name={d['label']}"], 60)
        if os.path.normcase(at) in _closed():
            raise OSError(d["label"])
    elif kind == "snap":
        code, out = run(["snap", "connect", at], 60)
        if code and tool("snap") and ok(["snap", "list", at.partition(":")[0]]):       # whoever is not there needs no internet
            raise OSError(out[-160:])
    elif kind == "bin":
        f = Path(d["file"])
        if f.parent == ARMOR and f.exists():
            run(["apparmor_parser", "-R", str(f)], 60)
            f.unlink()


@action("wall", "root")
def _root(_ctx, args):
    """{id, on}: on = it can go out"""
    kind, _, at = str(args.get("id", "")).partition(":")
    if kind == "flatpak":
        return {}
    if args.get("on"):
        label = _closed().get(os.path.normcase(at)) if WIN else None      # it may have been closed as the helper of another one
        rows = [r["id"] for r in journal().all() if r["group"] == "wall" and (r["data"]["at"] == args["id"] or label and r["data"].get("label") == label)]
        if not rows:
            raise Refused("err.unknown")
        _, failed = journal().undo(ids=rows)
        if failed:
            raise Refused("err.failed", why=failed[0]["why"])
        return {"on": True}
    name = str(args.get("name", ""))[:60]
    fine = kind == "snap" and re.fullmatch(r"[\w.-]+:[\w-]+", at) or kind == "pack" and re.fullmatch(r"S-1-15-2(-\d+)+", at) or \
        kind == "exe" and WIN and os.path.isfile(at) and not os.path.normcase(at).startswith(os.path.normcase(str(WINDIR))) or kind == "bin" and LINUX and re.fullmatch(r"/[\w./+ -]+", at) and os.path.realpath(at) == at and os.access(at, os.X_OK)
    if not fine or NEVER.search(at):
        raise Refused("err.unknown")
    if not _close(kind, at, name):
        journal().undo("wall", f"wall:{name}")
        raise Refused("err.nochange")
    return {"on": False}


@action("wall", "user")
def _user(_ctx, args):
    kind, _, at = str(args.get("id", "")).partition(":")
    if kind != "flatpak" or not re.fullmatch(r"[\w.-]+", at):
        return {}
    on, key = bool(args.get("on")), f"wall:{at}"
    _, failed = journal().undo("wall", key)
    if failed:
        raise Refused("err.failed", why=failed[0]["why"])
    if _flat_open(at) != on:
        journal().add(key, "flat", {"at": args["id"], "old": _flat_says(FLAT[0] / at)}, "wall")
        if not ok(["flatpak", "override", "--user", f"--{'' if on else 'un'}share=network", at], 30):
            journal().undo("wall", key)
            raise Refused("err.failed", why="flatpak")
    return {"on": on}


FLAT = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share") / "flatpak/overrides", Path("/var/lib/flatpak/overrides")


def _flat_says(f):
    """«network», «!network» or nothing: what this file of Flatpak says of the internet."""
    said = [x.strip() for row in re.findall(r"^shared=(.*)$", read(f), re.M) for x in row.split(";")]
    return next((x for x in reversed(said) if x in ("network", "!network")), "")


def _flat_open(at):
    """Can it go out? The last word is of the person, then of the PC, then of whoever made the program: many come without internet."""
    for f in (FLAT[0] / at, FLAT[1] / at):
        if _flat_says(f):
            return _flat_says(f) == "network"
    made = [d.parent / "app" / at / "current/active/metadata" for d in FLAT]
    return next((_flat_says(f) == "network" for f in made if read(f)), True)


@undoes("flat")
def _unflat(d):
    """To what it said before. If it said nothing, it says nothing again: opening it would give internet to a program that never had it."""
    at = d["at"].partition(":")[2]
    if d["old"]:
        if not ok(["flatpak", "override", "--user", f"--{'un' if d['old'][0] == '!' else ''}share=network", at], 30):
            raise OSError("flatpak")
        return
    f = FLAT[0] / at
    text = read(f)
    new = re.sub(r"^shared=(.*)\n?", lambda m: "".join(f"shared={rest}\n" for rest in [";".join(x for x in m[1].split(";") if x.strip() not in ("network", "!network", ""))] if rest), text, flags=re.M)
    if new.strip() in ("", "[Context]"):
        f.unlink(missing_ok=True)
    elif new != text:
        core.save(f, new.strip() + "\n")


def again():
    """A program that updates itself changes its folder: the door is closed again where it is now. For the weekly look."""
    if not WIN:
        return 0
    n, others = 0, None
    for r in journal().all():
        d = r["data"]
        if r["kind"] == "wall" and d["at"].startswith("exe:"):
            at, shut = d["at"][4:], _closed()
            others = [x for _, x in _doorways()] if others is None else others
            for exe in _family(at, others) if os.path.isfile(at) else []:
                if os.path.normcase(exe) not in shut:
                    n += ok(["netsh", "advfirewall", "firewall", "add", "rule", f"name={d['label']}", "dir=out", "action=block", f"program={exe}", "enable=yes", "profile=any"], 30)
    return n


needs_root("wall", lambda a: not str(a.get("id", "")).startswith("flatpak:"))
checks("wall", lambda a: None if not MAC else (_ for _ in ()).throw(Refused("wl.mac")))
