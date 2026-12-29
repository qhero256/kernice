# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""«X.dll was not found»: which piece is missing, whose it is, and installing the official package that brings it. Never a loose DLL from a web page:
that is how viruses get in and how the next program breaks. And what makes a PC hang or take ages when it starts."""
from __future__ import annotations

import os
import re
import struct
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import core
import parcels
from core import LINUX, MAC, SYS32, WIN, WINDIR, Refused, action, journal, needs_root, ps, psj, raw, read, run, tool, undoes, unescaped

MS = "https://download.microsoft.com/download/"
VC = {"vc14": "https://aka.ms/vs/17/release/vc_redist.{}.exe", "vc12": "https://aka.ms/highdpimfc2013{}enu", "vc11": MS + "1/6/B/16B06F60-3B20-4FF2-B699-5E9B7962F9AE/VSU_4/vcredist_{}.exe",
      "vc10": MS + "1/6/5/165255E7-1014-4D0A-B094-B6A430A6BFFC/vcredist_{}.exe", "vc9": MS + "5/D/8/5D8C65CB-C849-4025-8E95-C3966CAFD8AE/vcredist_{}.exe", "vc8": MS + "8/B/4/8B42259F-5D70-43F4-AC2E-4B208FD8D66A/vcredist_{}.EXE"}
QUIET = {"vc14": ["/install", "/quiet", "/norestart"], "vc12": ["/install", "/quiet", "/norestart"], "vc11": ["/install", "/quiet", "/norestart"], "vc10": ["/q", "/norestart"], "vc9": ["/q"], "vc8": ["/q"]}
DIRECTX = MS + "1/7/1/1718CCC4-6315-4D8E-9543-8E28A4E18C4C/dxwebsetup.exe"
# whose each piece is: (package, its files)
OWNERS = [(k, re.compile(rf"(?i)^(?:{v})\.dll$")) for k, v in (
    ("vc14", r"(msvcp|vcruntime|concrt|vccorlib|vcomp|vcamp|mfc|mfcm)140\w*|mfc140\w*|ucrtbase|api-ms-win-crt-.*"),
    ("vc12", r"(msvcr|msvcp|vccorlib|vcomp|mfc|mfcm)120\w*"), ("vc11", r"(msvcr|msvcp|vccorlib|vcomp|mfc|mfcm|atl)110\w*"), ("vc10", r"(msvcr|msvcp|vcomp|mfc|mfcm|atl)100\w*"),
    ("vc9", r"(msvcr|msvcp|msvcm|vcomp|mfc|mfcm|atl)90\w*"), ("vc8", r"(msvcr|msvcp|msvcm|vcomp|mfc|mfcm|atl)80\w*"),
    ("directx", r"d3dx9_\d+|d3dx10(_\d+)?|d3dx11_\d+|d3dcompiler_(3\d|4[0-3])|d3dcsx_\d+|xinput1_[1-3]|xinput9_1_0|xaudio2_[0-7]|x3daudio1_\d|xactengine\d_\d+|xapofx1_\d"),
    ("net35", r"mscoree|mscoreei"), ("gpu", r"vulkan-1|opencl|nvapi(64)?|nvcuda|amd_ags\w*|atiadlxx|opengl32"),
    ("own", r"steam_api(64)?|binkw(32|64)|bink2w(32|64)|fmod\w*|physx\w*|unityplayer|openal32|sdl2|lib(gcc|stdc|winpthread)\w*.*|qt[56]\w+|galaxy(64)?|eossdk\S*|zlib1?|lua5\d"))]


def owner(name, ours=()):
    """The package a piece belongs to; «system» if it is of Windows itself (one of `ours`) and «own» if only the program brings it."""
    return next((k for k, words in OWNERS if words.match(name)), "system" if name.lower() in ours else "own")


def of_windows(names):
    """Which of these pieces are of Windows itself: it keeps a copy of all of them. One walk for all, only through the last copy of each part,
    and never a long one: what is not found in time is said to be of the program."""
    names, parts, until = {n.lower() for n in names}, {}, time.monotonic() + 8
    found = {n for n in names if any(os.path.exists(d / n) for d in (SYS32, WINDIR / "SysWOW64"))}
    left = names - found
    if left:
        with os.scandir(WINDIR / "WinSxS") as every:
            for d in every:
                bits = d.name.rsplit("_", 4)      # processor_name, who made it, version, language, number
                if len(bits) == 5 and bits[3] == "none":
                    parts[bits[0]] = d.path

    def inside(at):
        return {n for n in left if time.monotonic() < until and os.path.exists(os.path.join(at, n))}
    with ThreadPoolExecutor(8) as pool:
        return found.union(*pool.map(inside, parts.values()))


# ------------------------------------------------------------------------------------------------------------------ what a program asks for
def needs(path):
    """(bits, [pieces]) a Windows program needs to open, read from the file itself: it is never run."""
    with open(path, "rb") as f:
        head = f.read(4096)
        at = struct.unpack_from("<I", head, 60)[0] if head[:2] == b"MZ" else 1 << 30
        if at > 1 << 20:
            return 0, []
        f.seek(at)
        pe = f.read(4096)
        if pe[:4] != b"PE\0\0":
            return 0, []
        count, opt = struct.unpack_from("<H", pe, 6)[0], struct.unpack_from("<H", pe, 20)[0]
        wide = struct.unpack_from("<H", pe, 24)[0] == 0x20B
        table = struct.unpack_from("<I", pe, 24 + (112 if wide else 96) + 8)[0]
        parts = [struct.unpack_from("<8xIIII", pe, 24 + opt + 40 * i) for i in range(min(count, 60)) if 24 + opt + 40 * i + 24 <= len(pe)]

        def place(rva):
            return next((raw_at + rva - v for size, v, raw_size, raw_at in parts if v <= rva < v + max(size, raw_size)), None)
        names, here = [], place(table) if table else None
        for i in range(512 if here is not None else 0):
            f.seek(here + 20 * i)
            row = f.read(20)
            if len(row) < 20 or not struct.unpack_from("<I", row, 12)[0]:
                break
            where = place(struct.unpack_from("<I", row, 12)[0])
            if where is None:
                break
            f.seek(where)
            names.append(f.read(260).split(b"\0")[0].decode("ascii", "replace"))
        return 64 if wide else 32, names


def needs_elf(path):
    """(bits, [libraries], [folders it says to look in]) of a Linux program, read from the file itself."""
    with open(path, "rb") as f:
        h = f.read(64)
        if h[:4] != b"\x7fELF" or h[5] != 1:
            return 0, [], []
        wide = h[4] == 2
        at, size, n = (struct.unpack_from("<Q", h, 32)[0], *struct.unpack_from("<HH", h, 54)) if wide else (struct.unpack_from("<I", h, 28)[0], *struct.unpack_from("<HH", h, 42))
        f.seek(at)
        table, loads, dyn = f.read(size * min(n, 80)), [], None
        for i in range(min(n, 80)):
            kind = struct.unpack_from("<I", table, size * i)[0]
            off, v, _, long = struct.unpack_from("<4Q", table, size * i + 8) if wide else struct.unpack_from("<4I", table, size * i + 4)
            if kind == 1:
                loads.append((v, long, off))
            elif kind == 2:
                dyn = (off, long)
        if not dyn:
            return 64 if wide else 32, [], []
        f.seek(dyn[0])
        rows = list(struct.iter_unpack("<qQ" if wide else "<iI", f.read(min(dyn[1], 1 << 16) // (16 if wide else 8) * (16 if wide else 8))))
        base = next((v for t, v in rows if t == 5), None)
        text = next((off + base - v for v, long, off in loads if base is not None and v <= base < v + long), None)

        def word(x):
            f.seek(text + x)
            return f.read(1000).split(b"\0")[0].decode("utf-8", "replace")
        if text is None:
            return 64 if wide else 32, [], []
        paths = [p for t, v in rows if t in (15, 29) for p in word(v).split(":")]
        return 64 if wide else 32, [word(v) for t, v in rows if t == 1], paths


def lacking(path):
    """What this program asks for and is not in the PC: [name]."""
    folder = os.path.dirname(os.path.realpath(path))
    if WIN:
        bits, names = needs(path)
        with os.scandir(folder) as near:      # browsers keep theirs in a folder with the number of the version
            under = [d.path for d in near if d.is_dir()][:200]
        places = [folder, *under, *os.environ.get("PATH", "").split(";"), SYS32 if bits == 64 or not (WINDIR / "SysWOW64").is_dir() else WINDIR / "SysWOW64", WINDIR, WINDIR / "System"]
        old = {"vc8": "vc80", "vc9": "vc90"}
        return bits, [n for n in names if not re.match(r"(?i)(api|ext)-ms-", n) and not any(os.path.isfile(os.path.join(p, n)) for p in places)
                      and not (owner(n) in old and list((WINDIR / "WinSxS").glob(f"{'amd64' if bits == 64 else 'x86'}_microsoft.{old[owner(n)]}.*"))[:1])]
    bits, names, paths = needs_elf(path)
    if not names:
        return bits, []
    known = set(re.findall(r"^\s*(\S+) \(", run([tool("ldconfig") or "ldconfig", "-p"], 10)[1], re.M))
    paths = [p.replace("$ORIGIN", folder).replace("${ORIGIN}", folder) for p in paths]
    return bits, [n for n in names if n not in known and not n.startswith(("ld-linux", "linux-vdso")) and not any(os.path.exists(os.path.join(p, n)) for p in paths)] if known else []


def _programs():
    """The programs the person opens: the ones of the menu."""
    if WIN:
        rows = psj("$s=New-Object -ComObject WScript.Shell; @([Environment]::GetFolderPath('CommonPrograms'),[Environment]::GetFolderPath('Programs'),[Environment]::GetFolderPath('Desktop')) | ForEach-Object { Get-ChildItem -LiteralPath $_ -Filter *.lnk -Recurse } | ForEach-Object { [pscustomobject]@{N=$_.BaseName; T=$s.CreateShortcut($_.FullName).TargetPath} }", 60)
        return [(r["N"], r["T"]) for r in rows if str(r.get("T") or "").lower().endswith(".exe") and not str(r["T"]).lower().startswith(str(WINDIR).lower()) and os.path.isfile(r["T"])]
    if MAC:
        return []
    import orphans
    import remove
    out = []
    for a in (core.HOME / ".local/share/applications", Path("/usr/share/applications"), Path("/usr/local/share/applications")):
        for f in a.glob("*.desktop"):
            v = remove._entry(f)
            exe = orphans._order(v.get("Exec", ""))
            exe = exe if os.path.isabs(exe) else core.tool(exe) or ""
            real = os.path.realpath(exe) if exe else ""
            if real.startswith((str(core.HOME), "/opt/", "/usr/local/")) and os.path.isfile(real) and os.path.getsize(real) > 4096:      # those of the system are already watched by its package manager
                out.append((v.get("Name", f.stem), real))
    return out


def libraries(path=None):
    """[{id, name, pack, bits, programs, how}] — how: install | gpu | own | system"""
    out, asked, ours = {}, [], set()

    def put(name, bits, program):
        pack = owner(name, ours) if WIN else "so"
        r = out.setdefault((name.lower(), bits), {"id": (f"{pack}.{'x64' if bits == 64 else 'x86'}" if pack in VC else pack) if WIN else f"so:{name}:{bits}", "name": name, "pack": pack, "bits": bits, "programs": [],
                                                  "how": "install" if pack in VC or pack in ("directx", "net35", "so") else pack})
        if program and program not in r["programs"]:
            r["programs"].append(program)
    for title, exe in [(Path(path).stem, path)] if path else _programs():
        try:
            bits, names = lacking(exe)
        except (OSError, struct.error, ValueError):
            continue
        asked += [(n, bits, title) for n in names]
    if WIN and not path:      # and the windows that came up saying it, which Windows writes down
        for r in psj("Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Application Popup'; StartTime=(Get-Date).AddDays(-30)} -MaxEvents 60 | ForEach-Object { [pscustomobject]@{T=($_.Properties | ForEach-Object { $_.Value }) -join '|'} }", 40):
            m, exe = re.search(r"([\w.+-]+\.dll)", r["T"], re.I), re.match(r"\s*([^|]+?\.exe)", r["T"], re.I)
            if m and not any(os.path.isfile(p / m[1]) for p in (SYS32, WINDIR / "SysWOW64")):
                asked.append((m[1], 32 if (WINDIR / "SysWOW64").is_dir() and exe and "(x86)" in exe[1] else 64, os.path.basename(exe[1]) if exe else ""))
    if WIN:
        ours = of_windows([n for n, *_ in asked if owner(n) == "own"])
    for row in asked:
        put(*row)
    return list(out.values())


# ------------------------------------------------------------------------------------------------------------------------ starting up
def _fstab(text=None):
    """Disks the system waits for at every start and that are no longer there: it is why some PCs take a minute and a half, or never arrive.
    [(number of the line, counted as `fix` counts them, folder)]"""
    rows, names = [], {}
    if text is None:
        text = raw("/etc/fstab") if os.path.isfile("/etc/fstab") else ""
    for n, line in enumerate(text.split("\n")):
        f = line.split()
        if len(f) < 4 or line.lstrip().startswith("#") or not f[1].startswith("/") or f[1] == "/" or {"noauto", "nofail"} & set(f[3].split(",")):
            continue
        kind, _, value = f[0].partition("=")
        at = {"UUID": "uuid", "LABEL": "label", "PARTUUID": "partuuid", "PARTLABEL": "partlabel"}.get(kind)
        if at and at not in names:      # each place writes the spaces of a name its own way
            names[at] = {unescaped(x).lower() for x in os.listdir(f"/dev/disk/by-{at}")} if os.path.isdir(f"/dev/disk/by-{at}") else set()
        there = unescaped(value.strip('"')).lower() in names[at] if at else os.path.exists(f[0]) if f[0].startswith("/dev/") else True
        if not there and os.path.isdir("/dev/disk/by-uuid"):
            rows.append((n, f[1]))
    return rows


def starting():
    """[{id, k, a, how}] what makes this PC not start, or start badly. how: fix | the name of a repair | "" if only the person can."""
    out = []
    if LINUX:
        out += [{"id": f"fstab:{at}", "k": "bo.disk", "a": {"at": at}, "how": "fix"} for _, at in _fstab()]
        if os.path.ismount("/boot"):
            s = os.statvfs("/boot")
            if s.f_bavail * s.f_frsize < 80 << 20:
                out.append({"id": "bootfull", "k": "bo.full", "a": {"size": s.f_bavail * s.f_frsize}, "how": "clean"})
        for v in Path("/boot").glob("vmlinuz-*"):
            ver = v.name[8:]
            if Path("/boot/initrd.img-" + ver).exists() or list(Path("/boot").glob(f"initr*{ver}*")) or not list(Path("/boot").glob("initrd.img-*")):
                continue
            out.append({"id": f"half:{ver}", "k": "bo.half", "a": {"name": ver}, "how": "packages"})
    elif WIN:
        state = re.search(r'InstallState state="(\d)"', read(SYS32 / "Recovery/ReAgent.xml"))
        if state and state[1] == "0":
            out.append({"id": "recovery", "k": "bo.rescue", "a": {}, "how": "fix"})
        try:
            trail = (SYS32 / "LogFiles/Srt/SrtTrail.txt").read_bytes()[-20000:]
            trail = trail.decode("utf-16-le" if b"\0" in trail[:200] else "utf-8", "replace")
        except OSError:
            trail = ""
        if m := re.findall(r"(?i)([a-z]:\\windows\\[\w\\. -]+\.(?:sys|dll|exe))", trail):
            out.append({"id": "bootfile", "k": "bo.file", "a": {"name": os.path.basename(m[-1])}, "how": "files"})
        bad = psj("Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-Kernel-Boot'; Id=20; StartTime=(Get-Date).AddDays(-30)} -MaxEvents 60 | Where-Object { $_.Properties[0].Value -eq $false } | Select-Object @{n='T';e={$_.TimeCreated.Ticks}}", 30)
        if len(bad) > 1:
            out.append({"id": "bootbad", "k": "bo.bad", "a": {"n": len(bad)}, "how": "files"})
    return out


@action("missing_look", "user")
def look(ctx, args):
    path = args.get("path")
    if path and not os.path.isfile(path):
        raise Refused("err.nofile")
    ctx.say("ms.looking")
    return {"libs": libraries(path), "boot": [] if path else starting()}


# ------------------------------------------------------------------------------------------------------------------------- putting it
def _download(url, to):
    """Only from Microsoft, and only if Microsoft signed it."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})  # noqa: S310
    with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310
        host = re.match(r"https://([^/]+)/", r.geturl())
        if not host or not re.search(r"(^|\.)(microsoft\.com|visualstudio\.microsoft\.com|aka\.ms)$", host[1]):
            raise Refused("err.failed", why=r.geturl()[:120])
        data = r.read(300 << 20)
    Path(to).write_bytes(data)
    said = ps("$s=Get-AuthenticodeSignature -LiteralPath $env:K_P; if($s.Status -eq 'Valid' -and $s.SignerCertificate.Subject -match 'O=Microsoft Corporation'){'good'}", 60, K_P=str(to))[1]
    if "good" not in said:
        raise Refused("err.unsigned")


def _vc():
    """The Visual C++ pieces installed that can be seen in the list of programs: {(view, key): how it goes}"""
    import remove
    import win
    out = {}
    for n, (hive, view) in enumerate(remove.VIEWS[:2]):
        for k in win.subkeys(hive + remove.UNINSTALL, view):
            v = win.values(f"{hive}{remove.UNINSTALL}\\{k}", view)
            if str(v.get("DisplayName", "")).lower().startswith("microsoft visual c++") and not v.get("SystemComponent"):
                m = re.fullmatch(r'"([^"]+\.exe)"\s+(.+)', str(v.get("QuietUninstallString", "")))
                out[n, k] = [m[1], *m[2].split()] if m else ["msiexec", "/x", k, "/qn", "/norestart"] if re.fullmatch(r"\{[0-9A-Fa-f-]{36}\}", k) else None
    return out


@undoes("vc")
def _unvc(d):
    """Only what came that day and is still the same: if Windows changed it for a newer one, it is no longer ours."""
    now = _vc()
    for n, k in d["new"]:
        order = now.get((n, k))
        if order:
            code, text = run(order, 900)
            if code not in (0, 1605, 3010):
                raise OSError(text.strip()[-160:] or str(code))


def _install(ctx, one):
    if one == "net35":
        off = "Disabled" in ps("(Get-WindowsOptionalFeature -Online -FeatureName NetFx3).State", 120)[1]
        code, text = run(["dism", "/Online", "/Enable-Feature", "/FeatureName:NetFx3", "/All", "/NoRestart"], 1800, line=ctx.line)
        if code not in (0, 3010):
            raise Refused("err.failed", why=text[-160:])
        if off:
            journal().add("ms.t", "cmd", {"at": "net35", "back": ["dism", "/Online", "/Disable-Feature", "/FeatureName:NetFx3", "/NoRestart"], "may_fail": True}, "repair")
        return
    pack, _, arch = one.partition(".")
    if pack not in VC and pack != "directx" or pack in VC and arch not in ("x64", "x86"):
        raise Refused("err.unknown")
    with tempfile.TemporaryDirectory(dir=core.STATE) as d:      # a folder only the administrator writes in: nobody changes the file between looking at it and opening it
        exe = Path(d) / "setup.exe"
        ctx.say("ms.down")
        _download(VC[pack].format(arch) if pack in VC else DIRECTX, exe)
        ctx.say("ms.putting")
        before = _vc() if pack in VC else {}
        code, _ = run([str(exe), *(QUIET[pack] if pack in VC else ["/Q"])], 1200)
        if code not in (0, 1638, 3010, 5100):      # 1638 and 5100: a newer one is already there
            raise Refused("err.failed", why=str(code))
        now = _vc() if pack in VC else {}
        if set(now) - set(before) and not set(before) - set(now):      # if it took the place of an older one, taking it out would leave none
            journal().add("ms.t", "vc", {"at": one, "new": [list(x) for x in set(now) - set(before)]}, "repair")


def _install_so(ctx, name, bits):
    ctx.say("ms.putting")
    m = re.fullmatch(r"([\w+.-]+?)\.so(?:\.([\d.]+))?", name)
    if not m:
        raise Refused("err.unknown")
    if tool("apt-get"):
        base, ver = m[1].lower().replace("_", "-"), m[2] or ""
        tries = [f"{base}{'-' if base[-1].isdigit() and ver else ''}{ver}", f"{base}-{ver}", f"{base}{ver}t64", f"{base}{ver.split('.')[0]}", base]
        arch = ":i386" if bits == 32 and os.uname().machine == "x86_64" else ""
        for p in dict.fromkeys(t + arch for t in tries):
            code, text = run(["apt-get", "-s", "install", "--no-install-recommends", p], 60)
            if not code and "\nRemv " not in text and "Inst " in text:
                return parcels.put(ctx, "ms.t", "repair", [p])
    elif tool("dnf") or tool("zypper"):
        return parcels.put(ctx, "ms.t", "repair", [name + ("()(64bit)" if bits == 64 else "")])
    raise Refused("err.nopack", name=name)


@action("missing_fix", "root")
def fix(ctx, args):
    """{ids}: official packages for what is missing, and what makes the start hang."""
    done, failed = [], []
    for i in dict.fromkeys(map(str, args.get("ids", []))):
        try:
            if m := re.fullmatch(r"so:([\w+.-]+):(32|64)", i):
                _install_so(ctx, m[1], int(m[2])) if LINUX else None
            elif i.startswith("fstab:") and LINUX:
                now = raw("/etc/fstab")
                rows = dict((at, n) for n, at in _fstab(now))
                if i[6:] in rows:
                    lines = now.split("\n")
                    f = re.match(r"^(\s*\S+\s+\S+\s+\S+\s+)(\S+)(.*)$", lines[rows[i[6:]]], re.S)
                    lines[rows[i[6:]]] = f"{f[1]}{f[2]},nofail,x-systemd.device-timeout=5s{f[3]}"
                    core.set_file("ms.boot", "/etc/fstab", "\n".join(lines), "repair")
                    run(["systemctl", "daemon-reload"], 30)
            elif i == "recovery" and WIN:
                code, text = run(["reagentc", "/enable"], 120)
                if code:
                    raise Refused("err.failed", why=text[-160:])
            elif WIN:
                _install(ctx, i)
            else:
                raise Refused("err.unknown")
            done.append(i)
        except Refused as e:
            failed.append({"id": i, "key": e.key, "a": e.args_})
        except OSError as e:
            failed.append({"id": i, "key": "err.failed", "a": {"why": str(e)[:160]}})
    return {"done": done, "failed": failed}


needs_root("missing_fix", lambda a: bool(a.get("ids")))
