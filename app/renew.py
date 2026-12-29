# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""A system that does not get better: which is this one exactly, and the ways to leave it like new, from the one that touches the least to the one
that touches the most. Only the official ways and only official copies. The licence is not looked at nor touched."""
from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import core
import machine
from core import MAC, SYS32, WIN, Refused, action, checks, needs_root, open_url, ps, psj, run, tool

if WIN:
    import win

NT = r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion"
MAKERS = {10: "https://go.microsoft.com/fwlink/?LinkId=691209", 11: "https://go.microsoft.com/fwlink/?linkid=2156295"}     # Microsoft's own tool for making its official copy
ROOM = 25 << 30
FAMILY = {"Core": "Home", "Professional": "Pro", "CoreSingleLanguage": "Home Single Language", "CoreN": "Home N", "ProfessionalN": "Pro N"}


# ------------------------------------------------------------------------------------------------------------------- which one it is
def _windows():
    build = int(win.get(NT, "CurrentBuildNumber") or 0)
    lcid = int(win.get(r"HKLM\SYSTEM\CurrentControlSet\Control\Nls\Language", "InstallLanguage") or "409", 16)
    name = ctypes.create_unicode_buffer(85)
    ctypes.windll.kernel32.LCIDToLocaleName(lcid, name, 85, 0)
    edition = win.get(NT, "EditionID") or ""
    return {"major": 11 if build >= 22000 else 10, "build": build, "patch": win.get(NT, "UBR") or 0, "version": win.get(NT, "DisplayVersion") or win.get(NT, "ReleaseId") or "",
            "edition": edition, "called": FAMILY.get(edition, edition), "lang": name.value or "en-US", "arch": {"AMD64": "x64", "ARM64": "arm64"}.get(os.environ.get("PROCESSOR_ARCHITEW6432") or os.environ.get("PROCESSOR_ARCHITECTURE"), "x86"),
            "since": win.get(NT, "InstallDate") or 0}


def _locked():
    """Is the disk of the system encrypted? Then the key has to be at hand before anything else."""
    out = ps("(New-Object -ComObject Shell.Application).NameSpace($env:SystemDrive+'\\').Self.ExtendedProperty('System.Volume.BitLockerProtection')", 30)[1].strip()
    return out in ("1", "3", "5")


def _points():
    """Whether there are restore points: the service that keeps them says how much they take without asking for the administrator."""
    return bool(win.values(r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\SystemRestore").get("RPSessionInterval")) if WIN else False


def _back_days():
    """How many days are left to go back to the version there was before the last big update."""
    old = Path(os.environ.get("SystemDrive", "C:") + "\\Windows.old")
    if not old.is_dir():
        return 0
    days = win.get(r"HKLM\SYSTEM\Setup", "UninstallWindow") or 10
    began = win.get(NT, "InstallDate") or 0
    return max(0, int(days - (time.time() - began) / 86400)) if isinstance(days, int) else 0


def _windows_steps(pc):
    days, free = _back_days(), machine.disk()["free"]
    rows = [{"id": "point", "can": _points(), "keeps": "files"}, {"id": "pieces", "can": True, "keeps": "all"}]
    if days:
        rows.append({"id": "back", "can": True, "keeps": "files", "a": {"n": days}})
    rows += [{"id": "again", "can": free > ROOM and pc["arch"] != "x86", "keeps": "all", "a": {"need": ROOM, "have": free}}, {"id": "reset", "can": True, "keeps": "files"}]
    return rows, "back" if days > 0 and time.time() - pc["since"] < 5 * 86400 else "pieces"


def _linux_steps():
    rows = []
    if tool("timeshift") or tool("snapper"):
        rows.append({"id": "point", "can": True, "keeps": "files"})
    if tool("dpkg") and tool("apt-get") or tool("rpm") and tool("dnf"):
        rows.append({"id": "pieces", "can": True, "keeps": "all"})
    if len(list(Path("/boot").glob("vmlinuz-*"))) > 1:
        rows.append({"id": "kernel", "can": True, "keeps": "all"})
    rows.append({"id": "newcopy", "can": True, "keeps": "none", "a": {"name": machine.system_name()}})
    return rows, "pieces"


def _mac_steps():
    chip = "apple" if os.uname().machine == "arm64" else "intel"
    return [{"id": "safe", "can": True, "keeps": "all", "a": {"how": {"key": f"rn.safe.{chip}"}}}, {"id": "again", "can": machine.disk()["free"] > ROOM, "keeps": "all", "a": {"need": ROOM, "have": machine.disk()["free"]}},
            {"id": "recovery", "can": True, "keeps": "files", "a": {"how": {"key": f"rn.rec.{chip}"}}}], "safe"


@action("renew_look", "user")
def look(ctx, _args):
    """{pc, steps: [{id, can, keeps: all|files|none, a}], first, locked}"""
    ctx.say("rn.looking")
    if WIN:
        pc = _windows()
        steps, first = _windows_steps(pc)
    elif MAC:
        pc, (steps, first) = {"called": machine.system_name(), "arch": os.uname().machine}, _mac_steps()
    else:
        pc, (steps, first) = {"called": machine.system_name(), "arch": os.uname().machine}, _linux_steps()
    return {"pc": pc, "steps": steps, "first": first, "locked": WIN and _locked()}


# ------------------------------------------------------------------------------------------------------------- the same pieces again
def _changed_debian(ctx, names=()):
    """The files of the system that are not as they came: (package names). Those of configuration are of the person and do not count."""
    ctx.say("rn.comparing")
    bad = set()
    for line in run(["dpkg", "--verify", *names], 3000)[1].splitlines():
        m = re.match(r"^(?:missing|[?5.]{9})\s+(c\s+)?(/.*?)(?: \(.*\))?$", line)
        if m and not m[1] and not m[2].startswith(("/usr/share/doc/", "/usr/share/man/", "/usr/share/locale/", "/usr/share/info/", "/var/")):
            bad.add(m[2])
    owners = set()
    for f in sorted(bad)[:3000]:
        said = run(["dpkg", "-S", f], 60)[1]
        owners |= {p.strip() for line in said.splitlines() if line.endswith(": " + f) and not line.startswith("diversion") for p in line.rsplit(": ", 1)[0].split(",")}
    return sorted(p for p in owners if re.fullmatch(r"[a-z0-9][a-z0-9+.-]+(:[a-z0-9]+)?", p))


def _changed_rpm(ctx, names=()):
    ctx.say("rn.comparing")
    bad = [m[2] for m in re.finditer(r"^(?:missing  |[S.?][M.?][5?.]\S{6})\s+([cdglr])?\s*(/\S.*)$", run(["rpm", *(["-V", *names] if names else ["-Va"]), "--nomtime", "--noconfig"], 3000)[1], re.M) if not m[1] and ("missing" in m[0] or m[0][2] == "5")]
    return sorted({p for f in bad[:3000] for p in run(["rpm", "-qf", "--qf", "%{NAME}\\n", f], 30)[1].split() if re.fullmatch(r"[\w.+-]+", p)})


def _pieces_linux(ctx):
    """What decides is the files themselves, compared again: apt says that all went well even when it could not bring a piece."""
    import parcels
    changed = _changed_debian if tool("dpkg") else _changed_rpm
    names = changed(ctx)
    ctx.bar(0.6)
    if not names:
        return {"pieces": 0}
    ctx.say("rn.putting", n=len(names))
    quiet = {"DEBIAN_FRONTEND": "noninteractive"}
    if tool("apt-get"):
        base = ["apt-get", *parcels.WAIT, "install", "-y", "--reinstall", "--no-remove", "-o", "Dpkg::Options::=--force-confold"]
        run(["apt-get", *parcels.WAIT, "update", "-qq"], 600, env=quiet, line=ctx.line)
        code, out = run([*base, *names], 3000, env=quiet, line=ctx.line)
        if code:       # one that is no longer in the shop does not stop the rest
            code = all([run([*base, n], 900, env=quiet)[0] for n in names])
    else:
        code, out = run(["dnf", "reinstall", "-y", *names], 3000, line=ctx.line)
    ctx.bar(0.9)
    left = sorted(set(names) & set(changed(ctx, names)))
    if code and len(left) == len(names):
        raise Refused("err.failed", why=out[-160:])
    return {"pieces": len(names) - len(left), "left": left}


# ---------------------------------------------------------------------------------------------------------- the official copy on top
def fits(iso, pc):
    """Would that official copy keep everything of this Windows? iso: {arch, langs, editions, build}. Gives what does not match."""
    if iso["arch"] != pc["arch"]:
        return "arch", iso["arch"], pc["arch"]
    if pc["lang"].lower() not in [x.lower() for x in iso["langs"]]:
        return "lang", ", ".join(iso["langs"]), pc["lang"]
    if pc["edition"] not in iso["editions"]:
        return "edition", ", ".join(FAMILY.get(e, e) for e in iso["editions"][:4]), pc["called"]
    if BASE.get(iso["build"], iso["build"]) < BASE.get(pc["build"], pc["build"]):
        return "old", str(iso["build"]), str(pc["build"])
    return None


BASE = {19042: 19041, 19043: 19041, 19044: 19041, 19045: 19041, 22631: 22621, 26200: 26100}      # the yearly versions that are the same one with a switch on: the copy says the number of the first


def _open_iso(path):
    """Opens the copy as a disk and reads what it says of itself. Gives (letter, what)."""
    letter = ps("$i=Mount-DiskImage -ImagePath $env:K_P -Access ReadOnly -PassThru -ErrorAction Stop; ($i | Get-Volume).DriveLetter", 120, K_P=path)[1].strip()[-1:]
    image = next((p for p in (Path(f"{letter}:\\sources\\install.{x}") for x in ("wim", "esd")) if p.is_file()), None) if letter.isalpha() else None
    if not image or not Path(f"{letter}:\\setup.exe").is_file():
        raise Refused("err.notwindows")
    rows = psj("Get-WindowsImage -ImagePath $env:K_P | ForEach-Object { $x=Get-WindowsImage -ImagePath $env:K_P -Index $_.ImageIndex; [pscustomobject]@{E=$x.EditionId; A=[string]$x.Architecture; V=[string]$x.Version; L=@($x.Languages)} }", 600, K_P=str(image))
    if not rows:
        raise Refused("err.notwindows")
    return letter, {"arch": {"0": "x86", "9": "x64", "12": "arm64"}.get(rows[0]["A"], rows[0]["A"].lower()), "langs": [re.sub(r"\s*\(.*", "", x) for x in rows[0]["L"]], "editions": [r["E"] for r in rows], "build": int(rows[0]["V"].split(".")[2])}


def _signed(path):
    return "good" in ps("$s=Get-AuthenticodeSignature -LiteralPath $env:K_P; if($s.Status -eq 'Valid' -and $s.SignerCertificate.Subject -match 'O=Microsoft Corporation'){'good'}", 120, K_P=str(path))[1]


def _again_windows(ctx, args):
    pc = _windows()
    have = machine.disk()["free"]
    if have < ROOM:
        raise Refused("err.space", need=ROOM, have=have)
    win.restore_point()
    if args.get("path"):
        ctx.say("rn.opening")
        path = str(Path(args["path"]).resolve())
        if not path.lower().endswith(".iso") or not os.path.isfile(path):
            raise Refused("err.nofile")
        try:
            letter, iso = _open_iso(path)
            wrong = fits(iso, pc)
            if wrong:
                raise Refused(f"err.iso.{wrong[0]}", other=wrong[1], mine=wrong[2])
            setup = f"{letter}:\\setup.exe"
            if not _signed(setup):
                raise Refused("err.unsigned")
        except Refused:
            ps("Dismount-DiskImage -ImagePath $env:K_P", 60, K_P=path)
            raise
        # its own window asks everything: the conditions of Microsoft and what is kept are for the person to read and accept
        subprocess.Popen([setup, "/dynamicupdate", "enable"], cwd=f"{letter}:\\")
        return {"opened": "setup"}
    import missing
    ctx.say("ms.down")
    folder = Path(tempfile.mkdtemp(dir=core.STATE))      # where only the administrator writes
    try:
        exe = folder / "MediaCreationTool.exe"
        missing._download(MAKERS[pc["major"]], exe)
        subprocess.Popen([str(exe)], cwd=str(folder))
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return {"opened": "maker"}


def _again_mac(ctx):
    """Apple's own installer of the same version, downloaded by the system itself."""
    ctx.say("rn.apple")
    version = run(["sw_vers", "-productVersion"], 10)[1].strip()
    code, out = run(["softwareupdate", "--fetch-full-installer", "--full-installer-version", version], 7200, line=ctx.line)
    if code:
        code, out = run(["softwareupdate", "--fetch-full-installer"], 7200, line=ctx.line)
    if code:
        raise Refused("err.failed", why=out[-160:])
    return {"opened": "apple"}


# ------------------------------------------------------------------------------------------------------------------------- the action
@action("renew", "root")
def _root(ctx, args):
    if args["id"] == "pieces":
        if WIN:
            import repair
            got = repair._repair("root", ctx, {"ids": ["files"]})
            if got["failed"]:
                raise Refused(got["failed"][0]["key"], **got["failed"][0]["a"])
            return {"pieces": got["pieces"]}
        return _pieces_linux(ctx)
    return _again_windows(ctx, args) if WIN else _again_mac(ctx)


@action("renew", "user")
def _user(ctx, args):
    """What has its own window in the system, opened at the right place. The rest was done by the administrator."""
    one = args["id"]
    if one == "point":
        if WIN:
            open_url(str(SYS32 / "rstrui.exe"))
            return {"opened": "point"}
        if tool("timeshift-launcher"):
            subprocess.Popen(["timeshift-launcher"], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return {"opened": "point"}
        return {"opened": "snapper"}
    if one == "back":
        open_url("ms-settings:recovery")
        return {"opened": "back"}
    if one == "reset":
        os.startfile(str(SYS32 / "systemreset.exe"), "open", "--factoryreset")  # noqa: S606
        return {"opened": "reset"}
    if one == "again" and MAC:
        found = sorted(Path("/Applications").glob("Install macOS*.app"), key=lambda p: -p.stat().st_mtime)
        if found:
            open_url(str(found[0]))
    if one == "newcopy":
        site = next((x.split("=", 1)[1].strip('"') for x in core.read("/etc/os-release").splitlines() if x.startswith("HOME_URL=")), "")
        if site.startswith("https://"):
            open_url(site)
        return {"opened": "site"}
    return {}


def _check(args):
    one = args.get("id")
    known = ("point", "pieces", "back", "again", "reset") if WIN else ("safe", "again", "recovery") if MAC else ("point", "pieces", "kernel", "newcopy")
    if one not in known:
        raise Refused("err.unknown")
    if one in ("again", "reset") and not args.get("copied"):
        raise Refused("err.copyfirst")
    if one in ("again", "reset", "pieces") and machine.battery()[1]:
        raise Refused("err.plug")


checks("renew", _check)
needs_root("renew", lambda a: a.get("id") in ("pieces", "again") and not (a.get("id") == "pieces" and MAC))
