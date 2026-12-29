# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Safe without paying for it in speed. The engine that knows the viruses is the one each system already brings (Microsoft Defender, the
one of Apple, ClamAV): two engines at once is what makes a PC slow. Kernice looks that it is on and up to date, sends it to look, and
adds what engines do not say: what starts by itself and does not smell right, which doors are open to the network, who can come in, and
decoy files that warn if something starts to change your documents."""
from __future__ import annotations

import contextlib
import hashlib
import os
import re
import shlex
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import parcels
from core import HOME, LINUX, MAC, USER, WIN, WINDIR, Refused, action, checks, is_admin, journal, load, needs_root, ok, ps, psj, put_raw, raw, read, run, save, set_file, tool, undoes, who

if WIN:
    import win

DAY = 86400
LEVEL = {"bad": 0, "warn": 1, "info": 2, "good": 3}


def row(rid, level, fix=False, **a):
    return {"id": rid, "level": level, "fix": fix, "a": a}


# --------------------------------------------------------------------------------------------------------- does it smell right?
ODD = [
    (r"(?i)\s-e(?:nc|ncodedcommand|c)?\s+[a-z0-9+/=]{40,}", 3, "secret"), (r"(?i)frombase64string|base64\s+(?:-d|--decode)[^|]*\|\s*(?:ba|z)?sh", 3, "secret"),
    (r"(?i)(?:downloadstring|downloadfile|invoke-webrequest|\biwr\b)[^|]*(?:\||;)\s*(?:iex|invoke-expression)|\biex\b.*(?:https?:|downloadstring)", 3, "fetch"),
    (r"(?i)(?:curl|wget)\b[^|;&]*\|\s*(?:sudo\s+)?(?:ba|z|da)?sh\b", 3, "fetch"), (r"(?i)mshta(?:\.exe)?\"?\s+(?:https?:|javascript:|vbscript:)", 3, "fetch"),
    (r"(?i)regsvr32.*\s/i:https?:|rundll32(?:\.exe)?\"?\s+javascript:", 3, "fetch"), (r"/dev/(?:tcp|udp)/", 3, "door"), (r"(?i)\b(?:nc|ncat|netcat)\b.*\s-(?:\w*e|c)\s", 3, "door"),
    (r"(?i)\b(?:xmrig|xmr-stak|minerd|cpuminer|nbminer|t-rex|phoenixminer|kdevtmpfsi|kinsing)\b|stratum\+(?:tcp|ssl)://", 3, "miner"),
]
TEMP = re.compile(r"(?i)(?:^|[\"' ])(?:/tmp/|/var/tmp/|/dev/shm/)|\\(?:temp|tmp)\\|\\users\\public\\[^\\]+\.(?:exe|dll|bat|cmd|vbs|js|ps1)|\$recycle\.bin|\\windows\\(?:fonts|debug|tasks)\\[^\\]+\.exe")
COPIES = {"svchost.exe", "lsass.exe", "csrss.exe", "winlogon.exe", "services.exe", "smss.exe", "wininit.exe", "spoolsv.exe", "taskhostw.exe", "runtimebroker.exe", "dwm.exe", "conhost.exe", "ctfmon.exe", "sihost.exe"}


def smell(cmd, exe="", signed=None):
    """(points, reasons) of something that starts by itself. From 3 on, it has to go; with 2, it has to be looked at."""
    points, why = 0, []
    for rx, n, name in ODD:
        if re.search(rx, cmd) and name not in why:
            points, why = points + n, [*why, name]
    if TEMP.search(cmd) or exe and TEMP.search(exe):
        points, why = points + 2, [*why, "temp"]
    base = os.path.basename(exe.replace("\\", "/")).lower()
    if base in COPIES and not exe.lower().replace("/", "\\").startswith(str(WINDIR).lower().replace("/", "\\") + "\\"):
        points, why = points + 3, [*why, "copy"]
    if re.search(r"\.(?:pdf|docx?|xlsx?|jpe?g|png|mp[34]|txt|zip)\.(?:exe|scr|com|bat|cmd|js|vbs)$", base):
        points, why = points + 3, [*why, "mask"]
    if signed is False:
        points, why = points + 1, [*why, "unsigned"]
        stem = re.sub(r"\W", "", base.rsplit(".", 1)[0])
        if len(stem) >= 8 and (re.fullmatch(r"[0-9a-f]+", stem) or not re.search(r"[aeiou]", stem) or len(re.findall(r"\d", stem)) > len(stem) / 2):
            points, why = points + 1, [*why, "name"]
    return points, why


def _exe(cmd):
    cmd = os.path.expandvars(cmd.strip())
    if WIN:
        m = re.match(r'"([^"]+)"|(.+?\.(?:exe|com|scr|bat|cmd|vbs|js|ps1))(?=\s|$)|(\S+)', cmd, re.I)
        got = next((g for g in m.groups() if g), "") if m else ""
        return got if ":" in got or not got else tool(got) or got
    with contextlib.suppress(ValueError, IndexError):
        w = next(x for x in shlex.split(cmd) if "=" not in x and x != "env")
        return os.path.realpath(w) if w.startswith("/") else tool(w) or w
    return ""


def _windows_starts():
    """(name, order, place) of everything Windows starts by itself and is not of Microsoft"""
    out = []
    for hive in ("HKLM", "HKCU"):
        for key in (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run", r"SOFTWARE\Microsoft\Windows\CurrentVersion\RunOnce", r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run",
                    r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\Explorer\Run"):
            out += [(n, str(v), f"{hive}\\{key}") for n, v in win.values(f"{hive}\\{key}").items()]
        for n, usual in (("Shell", ("explorer.exe",)), ("Userinit", ("c:\\windows\\system32\\userinit.exe",))):
            v = str(win.get(f"{hive}\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Winlogon", n, "") or "")
            extra = [x.strip() for x in v.split(",") if x.strip() and x.strip().lower() not in (*usual, str(WINDIR / "system32/userinit.exe").lower())]
            out += [(n, x, "Winlogon") for x in extra]
    for k in ("sethc.exe", "utilman.exe", "osk.exe", "magnify.exe", "narrator.exe", "displayswitch.exe", "taskmgr.exe", "msmpeng.exe", "mrt.exe"):
        v = win.get(rf"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options\{k}", "Debugger")
        if v:
            out.append((k, str(v), "IFEO"))
    v = win.get(r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Windows", "AppInit_DLLs", "")
    if v and win.get(r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Windows", "LoadAppInit_DLLs", 0):
        out.append(("AppInit", str(v), "AppInit"))
    more = """Get-ScheduledTask | Where-Object { $_.TaskPath -notlike '\\Microsoft\\*' -and $_.State -ne 'Disabled' } | ForEach-Object { $t=$_; $_.Actions | Where-Object Execute | ForEach-Object { [pscustomobject]@{N=$t.TaskPath+$t.TaskName; C="`"$($_.Execute.Trim('"'))`" $($_.Arguments)"; P='task'} } };
 Get-CimInstance Win32_Service | Where-Object { $_.StartMode -eq 'Auto' -and $_.PathName -and $_.PathName -notlike "$env:SystemRoot\\*" -and $_.PathName -notlike "`"$env:SystemRoot\\*" } | ForEach-Object { [pscustomobject]@{N=$_.Name; C=$_.PathName; P='service'} };
 Get-CimInstance -Namespace root/subscription CommandLineEventConsumer | ForEach-Object { [pscustomobject]@{N=$_.Name; C="$($_.ExecutablePath) $($_.CommandLineTemplate)"; P='wmi'} }"""
    return out + [(r["N"], r["C"], r["P"]) for r in psj("& {" + more + "}", 90) if r.get("C")]


def _linux_starts():
    out = []
    for d in (Path("/etc/xdg/autostart"), HOME / ".config/autostart"):
        for f in d.glob("*.desktop"):
            t = read(f, 20000)
            m = re.search(r"^Exec\s*=\s*(.+)$", t, re.M)
            if m and not re.search(r"^Hidden\s*=\s*true", t, re.M | re.I):
                out.append((f.stem, m[1], str(f)))
    for d in (Path("/etc/systemd/system"), HOME / ".config/systemd/user", Path("/etc/systemd/user")):
        for f in d.glob("*.service"):
            if not f.is_symlink():
                out += [(f.stem, m, str(f)) for m in re.findall(r"^Exec(?:Start|StartPre)\s*=\s*[-@+!:]*(.+)$", read(f, 50000), re.M)]
    crons = [Path("/etc/crontab"), Path("/etc/rc.local"), *Path("/etc/cron.d").glob("*"), HOME / ".profile", HOME / ".bashrc", HOME / ".zshrc", HOME / ".bash_profile"]
    for f in crons:
        for line in read(f, 100000).splitlines():
            if line.strip() and not line.lstrip().startswith("#") and smell(line)[0] >= 2:      # only what is odd: a .bashrc has a thousand good lines
                out.append((f.name, line.strip()[:400], str(f)))
    out += [("crontab", x, "crontab") for x in run(["crontab", "-l"], 10)[1].splitlines() if x.strip() and not x.startswith(("#", "no crontab")) and smell(x)[0] >= 2]
    return out


def _mac_starts():
    import plistlib
    out = []
    for d in ("/Library/LaunchDaemons", "/Library/LaunchAgents", str(HOME / "Library/LaunchAgents")):
        for f in Path(d).glob("*.plist"):
            with contextlib.suppress(Exception), open(f, "rb") as h:
                p = plistlib.load(h)
                out.append((p.get("Label", f.stem), shlex.join(map(str, p.get("ProgramArguments") or [p.get("Program", "")])), str(f)))
    return out


def _signed(exes):
    """{file: True, False or None if it cannot be known}"""
    exes = [e for e in dict.fromkeys(exes) if e and os.path.isfile(e)]
    if WIN:
        got = psj("$env:K_L -split '\\|' | ForEach-Object { $s=Get-AuthenticodeSignature -LiteralPath $_; [pscustomobject]@{F=$_; S=$s.Status.ToString()} }", 120, K_L="|".join(exes[:120])) if exes else []
        return {r["F"]: r["S"] == "Valid" if r["S"] in ("Valid", "NotSigned", "HashMismatch", "NotTrusted") else None for r in got}
    if MAC:
        with ThreadPoolExecutor(6) as pool:
            return dict(zip(exes, pool.map(lambda e: ok(["codesign", "-v", e], 20), exes)))
    return {}


def hunt():
    """What starts by itself and does not smell right: [{id, name, exe, place, points, why}]"""
    starts = _windows_starts() if WIN else _mac_starts() if MAC else _linux_starts()
    exes = {c: _exe(c) for _, c, _ in starts}
    signed, out = _signed(exes.values()), {}
    for name, cmd, place in starts:
        exe = exes[cmd]
        points, why = smell(cmd, exe, signed.get(exe))
        if place in ("Winlogon", "IFEO", "AppInit", "wmi") and not (place == "wmi" and "SCM Event" in name):
            points, why = points + 2, [*why, "hidden"]
        if points >= 2:
            i = hashlib.sha256(f"{place}|{name}|{cmd}".encode()).hexdigest()[:12]
            out[i] = {"id": i, "name": name[-80:], "exe": exe or cmd[:200], "place": place[-120:], "cmd": cmd[:300], "points": points, "why": why}
    if LINUX:
        for p in Path("/proc").glob("[0-9]*"):
            with contextlib.suppress(OSError):
                exe = os.readlink(p / "exe")
                cmd = read(p / "cmdline", 4000).replace("\0", " ")
                points, why = smell(cmd[:400] if re.search(r"(?i)xmrig|stratum\+", cmd) else "", exe)
                if points >= 2 and "appimage" not in exe.lower() and not exe.startswith("/tmp/.mount_") and "kernice" not in exe:
                    i = hashlib.sha256(f"run|{exe}".encode()).hexdigest()[:12]
                    out[i] = {"id": i, "name": os.path.basename(exe.replace(" (deleted)", "")), "exe": exe, "place": "running", "cmd": cmd[:300], "points": points, "why": why}
    return sorted(out.values(), key=lambda r: -r["points"])


# --------------------------------------------------------------------------------------------------------------- doors to the network
KNOWN = {21: "ftp", 22: "ssh", 23: "telnet", 80: "web", 139: "files", 443: "web", 445: "files", 631: "printer", 2049: "files", 3306: "data", 3389: "desk", 5432: "data", 5800: "desk", 5900: "desk", 5938: "desk", 6379: "data", 7070: "desk",
         8080: "web", 27017: "data", 548: "files", 1433: "data", 9200: "data", 11434: "ai"}


def doors():
    """What other devices of the network could reach: [{port, what, by}]"""
    rows = {}
    if WIN:
        for r in psj("Get-NetTCPConnection -State Listen | Where-Object { $_.LocalAddress -notin '127.0.0.1','::1' } | ForEach-Object { [pscustomobject]@{P=$_.LocalPort; N=(Get-Process -Id $_.OwningProcess).ProcessName} }", 40):
            rows[int(r["P"])] = r.get("N") or ""
        rows = {p: n for p, n in rows.items() if p < 49152 and p not in (135, 5040, 5357, 7680, 2869)}      # the ones Windows always has, behind its firewall
    elif LINUX:
        for line in run(["ss", "-tlnpH"], 10)[1].splitlines():
            r = line.split()
            host, _, port = r[3].rpartition(":") if len(r) > 3 else ("", "", "")
            if port.isdigit() and not re.match(r"127\.|\[?::1|\[::ffff:127", host) and "%lo" not in host:
                rows[int(port)] = (re.search(r'\(\("([^"]+)"', line) or ["", ""])[1]
    else:
        for line in run(["lsof", "-nP", "-iTCP", "-sTCP:LISTEN"], 20)[1].splitlines()[1:]:
            r = line.split()
            host, _, port = (r[8] if len(r) > 8 else "").rpartition(":")
            if port.isdigit() and host not in ("127.0.0.1", "[::1]") and int(port) < 49152:
                rows[int(port)] = r[0]
    return [{"port": p, "what": KNOWN.get(p, "other"), "by": n} for p, n in sorted(rows.items())]


# ----------------------------------------------------------------------------------------------------------------------- the engine
def engine():
    """{name, on, fresh, days, last, can}: who watches this PC. can: Kernice can send it to look."""
    if WIN:
        d = (psj("Get-MpComputerStatus | Select-Object AntivirusEnabled,RealTimeProtectionEnabled,AntivirusSignatureAge,QuickScanAge,FullScanAge,AMRunningMode,IsTamperProtected", 40) or [{}])[0]
        others = [r for r in psj("Get-CimInstance -Namespace root/SecurityCenter2 AntiVirusProduct | Select-Object displayName,productState", 30) if "defender" not in r["displayName"].lower() and r["productState"] >> 12 & 1]
        if others:
            return {"name": others[0]["displayName"], "on": True, "fresh": not others[0]["productState"] >> 4 & 1, "days": None, "last": None, "can": False}
        age, last = d.get("AntivirusSignatureAge"), min((x for x in (d.get("QuickScanAge"), d.get("FullScanAge")) if x is not None and x < 4e9), default=None)
        return {"name": "Microsoft Defender", "on": bool(d.get("AntivirusEnabled") and d.get("RealTimeProtectionEnabled")), "fresh": age is not None and age <= 3, "days": age, "last": last, "can": bool(d.get("AntivirusEnabled"))}
    if MAC:
        on = "enabled" in run(["spctl", "--status"], 10)[1]
        base = Path("/Library/Apple/System/Library/CoreServices/XProtect.bundle/Contents/Info.plist")
        days = int((time.time() - base.stat().st_mtime) / DAY) if base.exists() else None
        return {"name": "XProtect", "on": on, "fresh": True, "days": days, "last": None, "can": bool(tool("clamscan"))}
    if not tool("clamscan"):
        return {"name": "", "on": False, "fresh": False, "days": None, "last": None, "can": False}
    ages = [time.time() - f.stat().st_mtime for f in Path("/var/lib/clamav").glob("daily.c?d")] if os.access("/var/lib/clamav", os.R_OK) else []
    days = int(min(ages) / DAY) if ages else None
    last = load(USER / "shield.json", {}).get("last")
    return {"name": "ClamAV", "on": True, "fresh": days is not None and days <= 7, "days": days, "last": int((time.time() - last) / DAY) if last else None, "can": True}


# ----------------------------------------------------------------------------------------------------------------------- the checks
HOSTS = (WINDIR / "System32/drivers/etc/hosts") if WIN else Path("/etc/hosts")
SAFE = re.compile(r"(?i)(?:^|\.)(?:microsoft|windowsupdate|google|gmail|apple|icloud|paypal|facebook|instagram|whatsapp|netflix|amazon|mercadolibre|github|kaspersky|avast|bitdefender|malwarebytes|eset|virustotal|clamav|[\w-]*bank[\w-]*|[\w-]*banco[\w-]*|bbva|santander)\.\w+")


def hijacked():
    """Lines of the hosts file that send a known site to another place: a classic of the viruses."""
    out = []
    for line in read(HOSTS).splitlines():
        r = line.split("#")[0].split()
        if len(r) > 1:
            blocked = r[0] in ("0.0.0.0", "127.0.0.1", "::1", "::")
            out += [n for n in r[1:] if SAFE.search(n) and (not blocked or re.search(r"(?i)windowsupdate|kaspersky|avast|bitdefender|malwarebytes|eset|virustotal|clamav", n))]
    return out


POLICY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System"


def _windows_checks():
    out = []
    pro = {p: win.get(rf"HKLM\SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\{p}", "EnableFirewall", 1) for p in ("StandardProfile", "PublicProfile")}
    out.append(row("firewall", "good" if all(pro.values()) else "bad", not all(pro.values())))
    out.append(row("ask", "good" if win.get(f"HKLM\\{POLICY}", "EnableLUA", 1) else "bad", not win.get(f"HKLM\\{POLICY}", "EnableLUA", 1)))
    smart = str(win.get(r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer", "SmartScreenEnabled", "") or "").lower() != "off" and win.get(r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\AppHost", "EnableWebContentEvaluation", 1) != 0
    out.append(row("smart", "good" if smart else "warn", not smart))
    cfa = (psj("Get-MpPreference | Select-Object EnableControlledFolderAccess,PUAProtection", 30) or [{}])[0]
    if cfa:
        out.append(row("ransom", "good" if cfa.get("EnableControlledFolderAccess") == 1 else "info", cfa.get("EnableControlledFolderAccess") != 1))
        out.append(row("junk", "good" if cfa.get("PUAProtection") == 1 else "info", cfa.get("PUAProtection") != 1))
    if win.get(r"HKLM\SYSTEM\CurrentControlSet\Control\Terminal Server", "fDenyTSConnections", 1) == 0:
        out.append(row("desk", "warn", True))
    if str(win.get(r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon", "AutoAdminLogon", "0")) == "1" and win.get(r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon", "DefaultPassword"):
        out.append(row("autologin", "warn"))
    forced = [f"{b} {i}" for h in ("HKLM", "HKCU") for b, k in (("Chrome", r"SOFTWARE\Policies\Google\Chrome"), ("Edge", r"SOFTWARE\Policies\Microsoft\Edge"), ("Brave", r"SOFTWARE\Policies\BraveSoftware\Brave"))
              for i in win.values(rf"{h}\{k}\ExtensionInstallForcelist").values()]
    if forced:
        out.append(row("forced", "warn", n=len(forced), what=", ".join(str(x)[:40] for x in forced[:4])))
    if int(win.get(r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion", "CurrentBuildNumber", 0) or 0) < 22000:
        out.append(row("oldsystem", "warn"))
    if (psj("Get-LocalUser | Where-Object { $_.SID.Value -like '*-501' -and $_.Enabled } | Select-Object Name", 20)):
        out.append(row("guest", "warn", True))
    return out


def _linux_checks():
    out = []
    on = re.search(r"^ENABLED=yes", read("/etc/ufw/ufw.conf"), re.M) or ok(["systemctl", "is-active", "-q", "firewalld"], 5) or ok(["systemctl", "is-active", "-q", "nftables"], 5)
    out.append(row("firewall", "good" if on else "warn", not on and bool(tool("ufw") or tool("firewall-cmd"))))
    if tool("apt-get"):
        auto = re.search(r'Unattended-Upgrade\s+"[1-9]', " ".join(read(f) for f in Path("/etc/apt/apt.conf.d").glob("*")))
        out.append(row("updates", "good" if auto else "warn", not auto and bool(tool("unattended-upgrade"))))
    if read("/etc/ld.so.preload"):
        out.append(row("preload", "bad", what=read("/etc/ld.so.preload")[:120]))
    masters = [x.split(":")[0] for x in read("/etc/passwd").splitlines() if x.split(":")[2:3] == ["0"] and x.split(":")[0] not in ("root", "toor")]
    if masters:
        out.append(row("masters", "bad", what=", ".join(masters)))
    if any(ok(["systemctl", "is-active", "-q", s], 5) for s in ("ssh", "sshd")):
        text = "\n".join(read(f) for f in [*Path("/etc/ssh/sshd_config.d").glob("*.conf"), Path("/etc/ssh/sshd_config")])
        m = re.search(r"^\s*PasswordAuthentication\s+(\w+)", text, re.M | re.I)
        out.append(row("remote", "warn" if not m or m[1].lower() == "yes" else "info"))
    keys = len([x for x in read(HOME / ".ssh/authorized_keys").splitlines() if x.strip() and not x.startswith("#")])
    if keys:
        out.append(row("keys", "info", n=keys))
    return out


def _mac_checks():
    wall = run(["/usr/libexec/ApplicationFirewall/socketfilterfw", "--getglobalstate"], 10)[1]
    out = [row("firewall", "good" if "enabled" in wall.lower() else "warn", "enabled" not in wall.lower()),
           row("core", "good" if "enabled" in run(["csrutil", "status"], 10)[1] else "bad")]
    out.append(row("lockdisk", "good" if "On" in run(["fdesetup", "status"], 10)[1] else "info"))
    auto = run(["defaults", "read", "/Library/Preferences/com.apple.SoftwareUpdate", "ConfigDataInstall"], 10)[1].strip()
    out.append(row("updates", "good" if auto != "0" else "bad", auto == "0"))
    return out


def decoys():
    d = load(USER / "decoys.json", {})
    return {"on": bool(d), "touched": [f for f, s in d.items() if _print(f) != s]}


@action("guard_look", "user")
def look(ctx, _args):
    """How this PC is, from the worst to the best."""
    ctx.say("sh.looking")
    with ThreadPoolExecutor(5) as pool:
        e, own, h, d = pool.submit(engine), pool.submit(_windows_checks if WIN else _mac_checks if MAC else _linux_checks), pool.submit(hunt), pool.submit(doors)
        got = e.result()
        rows = [row("engine", "good" if got["on"] and got["fresh"] else "warn" if LINUX else "bad", WIN and got["can"] and not got["fresh"], name=got["name"] or "—", days=got["days"] if got["days"] is not None else 0)] if got["name"] or not LINUX \
            else [row("noengine", "info", LINUX and bool(parcels.manager()))]
        ctx.bar(.4)
        rows += own.result()
        ctx.bar(.6)
        bad = hijacked()
        if bad:
            rows.append(row("hosts", "bad", True, what=", ".join(bad[:5])))
        import net
        p = net.proxy()
        if p:
            rows.append(row("proxy", "warn", what=p["at"]))
        found, open_ = h.result(), d.result()
        trap = decoys()
        if trap["touched"]:
            rows.append(row("decoy", "bad", n=len(trap["touched"])))
        else:
            rows.append(row("decoys", "good" if trap["on"] else "info", not trap["on"]))
    rows.sort(key=lambda r: LEVEL[r["level"]])
    left = sum(r["level"] == "bad" for r in rows) + sum(x["points"] >= 3 for x in found)
    return {"rows": rows, "odd": found, "doors": open_, "engine": got, "level": "bad" if left else "warn" if any(r["level"] == "warn" for r in rows) or found else "good"}


ENGINE = {"apt-get": ["clamav", "clamav-freshclam"], "dnf": ["clamav", "clamav-update"], "pacman": ["clamav"], "zypper": ["clamav"]}


# ------------------------------------------------------------------------------------------------------------------------- fixing
@undoes("mp")
def _mp(d):
    name = {"ransom": "EnableControlledFolderAccess", "junk": "PUAProtection"}[d["at"]]
    if ps(f"Set-MpPreference -{name} $env:K_V -ErrorAction Stop; if(!$?){{exit 1}}", 60, K_V=str(int(d["old"] or 0)))[0]:
        raise OSError(name)


RULES = [Path("/etc/ufw", n) for n in ("user.rules", "user6.rules")]


def _knobs():
    """What ufw changes in the kernel when it starts, and does not put back when it stops: {file: (now, what ufw wants)}"""
    rows = re.findall(r"^\s*(net/[\w./-]+)\s*=\s*(\S+)", read("/etc/ufw/sysctl.conf"), re.M)
    return {f"/proc/sys/{n}": (read(f"/proc/sys/{n}"), want) for n, want in rows if ".." not in n and read(f"/proc/sys/{n}")}


def _ufw_on(key):
    if "Status: active" in run(["ufw", "status"], 30)[1]:
        return
    d = {"at": "ufw", "rules": {str(f): raw(f) for f in RULES if f.is_file()}, "sys": {f: now for f, (now, want) in _knobs().items() if now != want}}
    rid = journal().add(key, "ufw", d, "shield")
    if any(ok(["systemctl", "is-active", "-q", s], 5) for s in ("ssh", "sshd")):
        run(["ufw", "allow", "OpenSSH"], 30)        # whoever comes in from afar is not left outside
    code, text = run(["ufw", "--force", "enable"], 60)
    if code:
        journal().undo(ids=[rid] if rid else [])
        raise Refused("err.failed", why=text[-160:])
    if rid:
        journal().change(rid, {**d, "new": {str(f): _print(f) for f in RULES if f.is_file()}})


@undoes("ufw")
def _ufw_off(d):
    code, text = run(["ufw", "disable"], 60)
    if code and tool("ufw"):
        raise OSError(text[-160:])
    for f, old in d["rules"].items():
        if _print(f) == d.get("new", {}).get(f):        # if somebody has written rules since, theirs stay
            put_raw(f, old)
    for f, old in d["sys"].items():
        if f in (now := _knobs()) and now[f][0] == now[f][1]:
            Path(f).write_text(old)
    for t in ("iptables", "ip6tables"):         # what it leaves behind: its chains, empty, and the way to them
        rows = [r.split() for r in run([t, "-S"], 30)[1].splitlines()]
        for r in rows:
            if len(r) == 4 and r[0] == "-A" and r[3].startswith("ufw") and not r[1].startswith("ufw"):
                run([t, "-D", *r[1:]], 10)
        mine = [r[1] for r in rows if r[0] == "-N" and r[1].startswith("ufw")]
        for _ in range(3):
            mine = [c for c in mine if run([t, "-X", c], 10)[0]]


@action("guard_fix", "root")
def _fix_root(ctx, args):
    """{ids}: puts right what can be put right. All of it can be undone."""
    ids, done = set(args.get("ids", [])), []
    key = "sh.{}".format
    if "firewall" in ids:
        if WIN:
            for p in ("DomainProfile", "StandardProfile", "PublicProfile"):
                k = rf"HKLM\SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\{p}"
                if win.get(k, "EnableFirewall", 1) == 0:
                    n = {"DomainProfile": "domainprofile", "StandardProfile": "privateprofile", "PublicProfile": "publicprofile"}[p]
                    journal().add(key("firewall"), "cmd", {"at": p, "back": ["netsh", "advfirewall", "set", n, "state", "off"]}, "shield")
                    run(["netsh", "advfirewall", "set", n, "state", "on"], 60)
        elif MAC:
            f = "/usr/libexec/ApplicationFirewall/socketfilterfw"
            journal().add(key("firewall"), "cmd", {"at": "alf", "back": [f, "--setglobalstate", "off"]}, "shield")
            run([f, "--setglobalstate", "on"], 30)
        elif tool("ufw"):
            _ufw_on(key("firewall"))
        else:
            journal().add(key("firewall"), "cmd", {"at": "firewalld", "back": ["systemctl", "disable", "--now", "firewalld"]}, "shield")
            if run(["systemctl", "enable", "--now", "firewalld"], 60)[0]:
                journal().undo("shield", key("firewall"))
                raise Refused("err.failed", why="firewalld")
        done.append("firewall")
    if WIN:
        if "ask" in ids:
            win.set_reg(key("ask"), f"HKLM\\{POLICY}", "EnableLUA", 1, group="shield")
            done.append("ask")
        if "smart" in ids:
            win.set_reg(key("smart"), r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer", "SmartScreenEnabled", "Warn", win.SZ, "shield")
            done.append("smart")
        for name, prop in (("ransom", "EnableControlledFolderAccess"), ("junk", "PUAProtection")):
            if name in ids:
                old = (psj(f"Get-MpPreference | Select-Object {prop}", 30) or [{}])[0].get(prop, 0)
                journal().add(key(name), "mp", {"at": name, "old": old}, "shield")
                if ps(f"Set-MpPreference -{prop} Enabled -ErrorAction Stop; if(!$?){{exit 1}}", 60)[0] == 0:
                    done.append(name)
        if "engine" in ids:
            ctx.say("sh.fetching")
            code = ps("Update-MpSignature -ErrorAction Stop; if(!$?){exit 1}", 600)[0]
            done += ["engine"] if code == 0 else []
        if "desk" in ids:
            win.set_reg(key("desk"), r"HKLM\SYSTEM\CurrentControlSet\Control\Terminal Server", "fDenyTSConnections", 1, group="shield")
            done.append("desk")
        if "guest" in ids:
            for u in psj("Get-LocalUser | Where-Object { $_.Enabled -and $_.SID.Value -like '*-501' } | Select-Object Name", 30):
                journal().add(key("guest"), "cmd", {"at": "guest", "back": ["net", "user", u["Name"], "/active:yes"]}, "shield")
                run(["net", "user", u["Name"], "/active:no"], 30)
            done.append("guest")
    if "hosts" in ids and hijacked():
        bad = set(hijacked())
        keep = []
        for line in HOSTS.read_bytes().decode("utf-8", "surrogateescape").splitlines(keepends=True):
            r = line.split("#")[0].split()
            keep.append(line if len(r) < 2 or not bad & set(r[1:]) else "# Kernice: " + line)
        set_file(key("hosts"), HOSTS, "".join(keep), "shield")
        done.append("hosts")
    if LINUX and "updates" in ids:
        set_file(key("updates"), "/etc/apt/apt.conf.d/20auto-upgrades", 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n', "shield")
        done.append("updates")
    if MAC and "updates" in ids:
        f = "/Library/Preferences/com.apple.SoftwareUpdate"
        for n in ("ConfigDataInstall", "CriticalUpdateInstall"):
            journal().add(key("updates"), "cmd", {"at": n, "back": ["defaults", "write", f, n, "-bool", "false"]}, "shield")
            run(["defaults", "write", f, n, "-bool", "true"], 20)
        done.append("updates")
    if LINUX and "noengine" in ids and parcels.manager():
        ctx.say("sh.installing")
        parcels.put(ctx, key("noengine"), "shield", ENGINE[parcels.manager()])
        for s in ("clamav-daemon", "clamd@scan", "clamav-freshclam"):       # only when it is asked for: always in memory it takes more than a giga
            run(["systemctl", "disable", "--now", s], 30)
        run(["freshclam"], 900, line=ctx.line)
        done.append("noengine")
    return {"done": done}


@action("guard_fix", "user")
def _fix_user(_ctx, args):
    if "decoys" in args.get("ids", []):
        _plant()
        return {"done": ["decoys"]}
    return {}


needs_root("guard_fix", lambda a: bool(set(a.get("ids", [])) - {"decoys"}))


# ------------------------------------------------------------------------------------------------------------------------- decoys
def _folders():
    out = []
    if LINUX:
        for n in ("DOCUMENTS", "PICTURES", "DESKTOP"):
            p = run(["xdg-user-dir", n], 5)[1].strip()
            out.append(Path(p) if p.startswith("/") else HOME / n.capitalize())
    else:
        out = [HOME / n for n in ("Documents", "Pictures", "Desktop")]
        if WIN:
            base = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
            out = [Path(os.path.expandvars(str(win.get(base, k, "") or HOME / d))) for k, d in (("Personal", "Documents"), ("My Pictures", "Pictures"), ("Desktop", "Desktop"))]
    return [p for p in out if p.is_dir() and p != HOME]


def _print(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read(1 << 16)).hexdigest()
    except OSError:
        return ""


def _plant():
    """A small document of nobody in each folder. Who works on the PC never opens it; what encrypts everything it finds, does."""
    d = load(USER / "decoys.json", {})
    for folder in _folders()[:3]:
        f = folder / ".!kernice-guard.docx"
        if str(f) in d and f.exists():
            continue
        with contextlib.suppress(OSError):
            f.write_bytes(b"Kernice: this file is a guard against programs that kidnap documents. It can be deleted from Kernice.\r\n" * 40)
            if WIN:
                run(["attrib", "+h", str(f)], 10)
            d[str(f)] = _print(f)
    save(USER / "decoys.json", d)
    _watched(d)


def _watched(names):
    """The list the shell of the automatic part goes through in Linux, so that it says so in two minutes and not in an hour."""
    f = USER / "decoys.list"
    if names:
        f.write_text("".join(f"{n}\n" for n in names if "\n" not in n), "utf-8")
    elif f.exists():
        f.unlink()


@action("guard_decoys", "user")
def _decoys(_ctx, args):
    """{on}: puts the decoys or takes them away"""
    if args.get("on"):
        _plant()
        return {"on": True}
    for f in load(USER / "decoys.json", {}):
        if os.path.basename(f) == ".!kernice-guard.docx":
            with contextlib.suppress(OSError):
                if WIN:
                    run(["attrib", "-h", f], 10)
                os.unlink(f)
    with contextlib.suppress(OSError):
        (USER / "decoys.json").unlink()
    _watched(())
    return {"on": False}


def alarm():
    """For the automatic look: did something touch the decoys? It says it once."""
    d = decoys()
    if not d["touched"]:
        return []
    mem = load(USER / "shield.json", {})
    if mem.get("told") == sorted(d["touched"]):
        return []
    save(USER / "shield.json", {**mem, "told": sorted(d["touched"])})
    _watched([f for f in load(USER / "decoys.json", {}) if f not in d["touched"]])
    return d["touched"]


# ------------------------------------------------------------------------------------------------------- sending the engine to look
THREATS = "Get-MpThreatDetection | Sort-Object InitialDetectionTime -Descending | Select-Object -First 50 | ForEach-Object { $t=Get-MpThreat -ThreatID $_.ThreatID; [pscustomobject]@{Name=$t.ThreatName; At=($_.Resources -join ' '); When=([DateTimeOffset]$_.InitialDetectionTime).ToUnixTimeSeconds(); Gone=$_.ActionSuccess} }"


@action("guard_scan", "root")
def _scan_root(ctx, args):
    """{how: quick, full, before or path}. «before» restarts the PC and looks before Windows starts, where nothing can hide."""
    how, t0 = args.get("how", "quick"), time.time()
    e = engine()
    if not e["can"]:
        raise Refused("err.otherengine", name=e["name"])
    ctx.say("sh.fetching")
    ps("Update-MpSignature", 600)
    if how == "before":
        if not ps("(Get-Command Start-MpWDOScan).Name", 20)[1].strip():
            raise Refused("err.notools")
        ctx.say("sh.restarting")
        code, text = ps("Start-MpWDOScan -ErrorAction Stop; if(!$?){exit 1}", 300)
        if code:
            raise Refused("err.failed", why=text[-160:])
        return {"restart": True}
    ctx.say("sh.scanning")
    where = str(args.get("path", ""))
    if how == "path":
        if not os.path.exists(where):
            raise Refused("err.unknown")
        ps("Start-MpScan -ScanType CustomScan -ScanPath $env:K_P", 4 * 3600, K_P=where)
    else:
        ps(f"Start-MpScan -ScanType {'FullScan' if how == 'full' else 'QuickScan'}", 8 * 3600)
    ps("Remove-MpThreat", 600)
    found = [{"name": r["Name"], "at": re.sub(r"\w+:_", "", r["At"])[:200], "gone": bool(r["Gone"])} for r in psj(THREATS, 60) if r["When"] >= t0 - 60]
    return {"found": found, "clean": not found}


@action("guard_scan", "user")
def _scan_user(ctx, args):
    if WIN:
        return {}
    if not tool("clamscan"):
        raise Refused("err.noengine")
    import memory
    m = memory.usage()
    if m["total"] - m["used"] < 1400 << 20:
        raise Refused("err.lowram", need=1400 << 20, have=m["total"] - m["used"])      # its list of viruses needs more than a giga while it looks
    how = args.get("how", "quick")
    places = [args["path"]] if how == "path" and os.path.exists(str(args.get("path", ""))) else [str(HOME)] if how == "full" else [str(p) for p in (HOME / "Downloads", HOME / "Descargas", HOME / "Desktop", HOME / "Escritorio", HOME / ".config/autostart", HOME / ".local/bin", *(f"{d}/tmp" for d in ("", "/var"))) if os.path.isdir(p)]
    ctx.say("sh.scanning")
    found = []

    def line(text):
        m = re.match(r"(.+): (\S+) FOUND$", text)
        if m:
            found.append({"name": m[2], "at": m[1], "gone": False})
            ctx.say("sh.found", name=m[2])
        elif ctx.stop.is_set():
            raise Refused("job.stopped")
    run(["nice", "-n", "19", "clamscan", "-r", "-i", "--no-summary", "--max-filesize=100M", "--max-scansize=300M", "--exclude-dir=^/(proc|sys)", "--exclude-dir=node_modules", *places], 6 * 3600, line=line)
    save(USER / "shield.json", {**load(USER / "shield.json", {}), "last": time.time()})
    return {"found": found, "clean": not found}


needs_root("guard_scan", lambda a: WIN)
checks("guard_scan", lambda a: None)


# --------------------------------------------------------------------------------------------------------------- stopping what is odd
@undoes("asleep")
def _awake(d):
    if os.path.lexists(d["to"]) and not os.path.lexists(d["at"]):
        os.rename(d["to"], d["at"])


def _off(path):
    """The file stays where it is with another name: it cannot start, and it can come back if it was good."""
    to = path + ".kernice-off"
    if not os.path.isfile(path) or os.path.islink(path) or os.path.lexists(to):
        return False
    journal().add(os.path.basename(path), "asleep", {"at": path, "to": to}, "shield")
    os.rename(path, to)
    return True


def _stop(side, args):
    """Only what the search finds now by itself, never what it is told from outside."""
    found = {r["id"]: r for r in hunt()}
    done, failed = [], []
    for i in args.get("ids", []):
        r = found.get(i)
        if not r:
            continue
        exe = r["exe"].replace(" (deleted)", "")
        place = r["place"]
        system = re.match(r"(?i)(/usr/|/bin/|/sbin/|/lib|/System/|" + re.escape(str(WINDIR)) + r"\\(?!temp|tasks|debug|fonts))", exe)
        mine = place if os.path.isfile(place) else exe if not system and os.path.isfile(exe) else ""
        owner = "root" if WIN and place.startswith(("HKLM", "Winlogon", "IFEO", "AppInit", "task", "service", "wmi")) or not WIN and mine and not mine.startswith(str(who()[2])) else "user"
        if owner != side:
            continue
        try:
            if WIN:
                ps("Get-Process | Where-Object { $_.Path -eq $env:K_E } | Stop-Process -Force", 30, K_E=exe) if not system else None
            elif not system:
                run(["pkill", "-f", "-x", re.escape(r["cmd"].strip())], 10)
            hit = False
            if WIN and place.startswith(("HKLM", "HKCU")) and win.get(place, r["name"]) is not None:
                win.del_reg(r["name"], place, r["name"], "shield")
                hit = True
            elif WIN and place == "Winlogon":
                at = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon"
                win.set_reg(r["name"], f"HKLM\\{at}", r["name"], "explorer.exe" if r["name"] == "Shell" else f"{WINDIR}\\system32\\userinit.exe,", win.SZ, "shield")
                win.del_reg(r["name"], f"HKCU\\{at}", r["name"], "shield")
                hit = True
            elif WIN and place == "AppInit":
                win.set_reg("AppInit", r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Windows", "LoadAppInit_DLLs", 0, group="shield")
                hit = True
            elif WIN and place == "IFEO":
                win.set_reg(r["name"], rf"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options\{r['name']}", "Debugger", "", win.SZ, "shield")
                hit = True
            elif WIN and place == "service":
                win.set_service(r["name"], r["name"], 4, "shield")
                hit = True
            elif WIN and place == "task":
                journal().add(r["name"], "cmd", {"at": f"task {r['name']}", "back": ["schtasks", "/change", "/tn", r["name"], "/enable"], "may_fail": True}, "shield")
                hit = ok(["schtasks", "/change", "/tn", r["name"], "/disable"], 30)
            elif mine and mine.endswith((".desktop", ".plist", ".service")):
                if mine.endswith(".service"):
                    run(["systemctl", *([] if side == "root" else ["--user"]), "disable", "--now", os.path.basename(mine)], 30)
                hit = _off(mine)
            if not system and os.path.isfile(exe) and r["points"] >= 3 and not exe.endswith((".desktop", ".plist")):
                hit = _off(exe) or hit
            (done if hit else failed).append(r["name"])
        except (OSError, Refused) as e:
            failed.append(f"{r['name']}: {e}"[:120])
    return {"done": done, "failed": failed}


@action("guard_stop", "root")
def _stop_root(_ctx, args):
    return _stop("root", args)


@action("guard_stop", "user")
def _stop_user(_ctx, args):
    return _stop("user", args)


def fresh():
    """For the weekly look: the engine up to date, without asking for anything."""
    if WIN and is_admin() and engine()["can"]:
        ps("Update-MpSignature", 600)
    elif LINUX and tool("freshclam") and is_admin() and not ok(["systemctl", "is-active", "-q", "clamav-freshclam"], 5):
        run(["freshclam", "--quiet"], 900)
    return True


