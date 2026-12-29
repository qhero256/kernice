# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The whole life of Kernice in a machine that is thrown away afterwards: installed, everything changed, everything put back, removed.

python3 tests/real.py dist            It changes the system for real: only in GitHub Actions, or in a virtual machine with KERNICE_REALLY=1.
It takes pictures of the system (settings, services, files, what starts by itself) and compares them: what Kernice changed has to
come back, and after removing it nothing of it can stay."""
import contextlib
import hashlib
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

WIN, MAC = os.name == "nt", sys.platform == "darwin"
HERE = Path(__file__).resolve()
HOME = Path.home()
SUDO = [] if WIN else ["sudo", "-n"]


def sh(cmd, timeout=300, env=None):
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", env={**os.environ, **(env or {})}, stdin=subprocess.DEVNULL)
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        if not WIN:       # who is waiting for whom
            print(f"IT DID NOT END in {timeout} s: {cmd}\n" + subprocess.run([*SUDO, "ps", "-eo", "pid,ppid,stat,etimes,wchan:24,args", *([] if MAC else ["--forest"])], capture_output=True, text=True, errors="replace").stdout[-9000:], flush=True)
        p.kill()
        try:
            out, err = p.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            out = err = ""
        return 124, out, f"{err}\nIT DID NOT END in {timeout} s"
    return p.returncode, out, err


def lines(cmd, name, out, cut=r"\s*[=:]\s*"):
    """What an order says, line by line: «name = value»."""
    with contextlib.suppress(OSError, subprocess.TimeoutExpired):
        for row in sh(cmd, 120)[1].splitlines():
            row = re.sub(r"counter packets \d+ bytes \d+", "counter", row.strip())
            key, _, value = re.sub(cut, "\0", row, count=1).partition("\0")
            if key:
                out[f"{name}|{key}"] = value


def files(top, out, deep=True, depth=12):
    top = str(top)
    for base, folders, names in os.walk(top):
        if base.count(os.sep) - top.count(os.sep) >= depth:
            folders[:] = []
        out[f"dir|{base}"] = ""
        for n in names:
            p = os.path.join(base, n)
            with contextlib.suppress(OSError):
                if os.path.islink(p):
                    out[f"file|{p}"] = "→ " + os.readlink(p)
                elif deep and os.path.getsize(p) < 4 << 20:
                    with open(p, "rb") as f:
                        out[f"file|{p}"] = hashlib.sha256(f.read()).hexdigest()[:16]
                else:
                    out[f"file|{p}"] = str(os.path.getsize(p))


# --------------------------------------------------------------------------------------------------------------------- the pictures
def linux(out, root):
    if not root:
        for d in (".config", ".local", ".cache"):
            files(HOME / d, out, depth=4)
        lines(["gsettings", "list-recursively"], "gsettings", out, r"(?<=\S)\s+(?=\S+\s)")
        lines(["systemctl", "--user", "list-unit-files", "--no-legend", "--plain"], "userunit", out, r"\s+")
        return
    for d in ("/etc", "/opt/kernice", "/usr/local/bin", "/usr/local/sbin", "/usr/local/etc", "/usr/local/share/applications", "/usr/local/share/icons", "/var/lib/kernice", "/usr/share/applications", "/usr/share/polkit-1", "/usr/share/icons/hicolor/scalable/apps", "/boot/loader", "/usr/lib/systemd/system"):
        files(d, out)
    lines(["sysctl", "-a"], "sysctl", out)
    lines(["systemctl", "list-unit-files", "--no-legend", "--plain"], "unit", out, r"\s+")
    lines(["systemctl", "list-units", "--state=active", "--type=service,timer,mount,swap", "--no-legend", "--plain"], "active", out, r"\s+")
    lines(["nft", "list", "ruleset"], "nft", out, "$")
    for d, what in (("/sys/kernel/mm", "**/*"), ("/sys/module/zswap/parameters", "*"), ("/sys/block", "*/queue/*"), ("/sys/devices/system/cpu", "cpu*/cpufreq/scaling_governor")):
        for f in Path(d).glob(what):
            with contextlib.suppress(OSError):
                if f.is_file() and f.stat().st_mode & 0o222:
                    out[f"sys|{f}"] = f.read_text().strip()[:200]


def mac(out, root):
    folders = ("/Library/LaunchAgents", "/Library/LaunchDaemons", "/Library/Application Support/Kernice", "/usr/local/bin", "/etc", "/Library/StartupItems") if root else (HOME / "Library/LaunchAgents", HOME / "Library/Application Support/Kernice")
    for d in folders:
        files(d, out)
    out.update({f"app|{p.name}": "" for p in Path("/Applications").glob("*")})
    names = [n.strip() for n in sh(["defaults", "domains"])[1].split(",")] + ["NSGlobalDomain"]
    names += [str(p)[:-6] for p in Path("/Library/Preferences").glob("*.plist")] if root else []
    for n in names:
        with contextlib.suppress(Exception):
            for k, v in plistlib.loads(subprocess.run(["defaults", "export", n, "-"], capture_output=True, timeout=30).stdout).items():
                out[f"default|{n}|{k}"] = str(v)[:200]
    lines(["launchctl", "print-disabled", "system" if root else f"user/{os.getuid()}"], "disabled", out, r"\s*=>\s*")
    lines(["launchctl", "list"], "job", out, r"$")
    if root:
        lines(["pmset", "-g", "custom"], "pmset", out, r"\s+(?=\S+$)")
        lines(["sysctl", "-a"], "sysctl", out)
        lines(["pkgutil", "--pkgs"], "pkg", out, "$")


KEYS = r"""HKLM\SYSTEM\CurrentControlSet\Control
HKLM\SYSTEM\CurrentControlSet\Services
HKLM\SOFTWARE\Policies
HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion
HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion
HKLM\SOFTWARE\Microsoft\PolicyManager
HKLM\SOFTWARE\Microsoft\WindowsUpdate
HKLM\SOFTWARE\Microsoft\Dfrg
HKLM\SOFTWARE\Microsoft\Windows Search
HKLM\SOFTWARE\Classes\AppUserModelId
HKCU\Software
HKCU\Control Panel
HKCU\Environment
HKCU\System""".splitlines()
DULL = r"\\(Component Based Servicing|SideBySide|Installer\\UserData|AppModel|Appx|AppxAllUserStore|Enum|WMI|Perflib|Notifications\\(Data|Settings)|bam|Diagnostics|Schedule\\TaskCache|EventLog|EventSystem|CloudStore|ActivityDataModel|Windows Store|Session Info|ProfileList|DeviceClasses|DeviceContainers|WinEvt|Update\\TargetingInfo|OneSettings|Kernice-none)(\\|$)"


def windows(out, _root):
    import winreg
    hives = {"HKLM": winreg.HKEY_LOCAL_MACHINE, "HKCU": winreg.HKEY_CURRENT_USER}

    def walk(hive, path, name):
        if re.search(DULL, name):
            return
        try:
            k = winreg.OpenKey(hives[hive], path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY)
        except OSError:
            return
        with k:
            many, values, _ = winreg.QueryInfoKey(k)
            out[f"key|{name}"] = ""
            for i in range(values):
                with contextlib.suppress(OSError):
                    n, v, kind = winreg.EnumValue(k, i)
                    out[f"reg|{name}|{n}"] = f"{kind}:{v!r}"[:300]
            subs = []
            for i in range(many):
                with contextlib.suppress(OSError):
                    subs.append(winreg.EnumKey(k, i))
        for s in subs:
            walk(hive, f"{path}\\{s}", f"{name}\\{s}")
    for key in KEYS:
        hive, _, path = key.partition("\\")
        walk(hive, path, key)
    ps = """$ErrorActionPreference='SilentlyContinue'
Get-ScheduledTask | ForEach-Object { "task|$($_.TaskPath)$($_.TaskName)=$($_.State)" }
(Get-MMAgent).PSObject.Properties | Where-Object { $_.Name -notlike 'Cim*' -and $_.Name -notlike 'PS*' } | ForEach-Object { "mmagent|$($_.Name)=$($_.Value)" }
Get-AppxPackage | ForEach-Object { "appx|$($_.Name)=" }
Get-NetFirewallRule | ForEach-Object { "rule|$($_.Name)=$($_.Enabled) $($_.Action)" }
$p = Get-MpPreference; $p.PSObject.Properties | Where-Object { $_.Name -notlike 'Cim*' -and $_.Name -notlike 'PS*' } | ForEach-Object { "defender|$($_.Name)=$($_.Value)" }
Get-DnsClientServerAddress | ForEach-Object { "dns|$($_.InterfaceAlias) $($_.AddressFamily)=$($_.ServerAddresses)" }"""
    for row in sh(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], 240)[1].splitlines():
        key, _, value = row.partition("=")
        out[key] = value
    lines(["powercfg", "/query"], "powercfg", out, "$")
    lines(["bcdedit", "/enum", "all"], "bcd", out, r"\s{2,}")
    for d in (r"C:\Program Files\Kernice", r"C:\ProgramData\Microsoft\Windows\Start Menu", r"C:\Users\Public\Desktop", HOME / "AppData/Local/Kernice", HOME / "Desktop", HOME / "AppData/Roaming/Microsoft/Windows/Start Menu"):
        files(d, out)


def picture():
    """Everything at once, as the person and as the administrator."""
    out, t = {}, time.time()
    if WIN:
        windows(out, True)
        print(f"[{time.time() - t:6.1f} s] a picture of {len(out)} things", flush=True)
        return out
    (mac if MAC else linux)(out, False)
    code, text, err = sh([*SUDO, sys.executable, "-B", str(HERE), "--picture"])
    if code:
        sys.exit(f"no picture: {err[-600:]}")
    out.update({f"{k}": v for k, v in json.loads(text).items() if k not in out or not k.startswith("default|")})
    print(f"[{time.time() - t:6.1f} s] a picture of {len(out)} things", flush=True)
    return out


def differ(a, b):
    return {k for k in a.keys() | b.keys() if a.get(k) != b.get(k)}


# What moves by itself in any system, with or without Kernice.
ALONE = [re.compile(x) for x in (
    r"^sysctl\|(fs\.(dentry|inode|file-nr|quota)|kernel\.(random|ns_last_pid|pty\.nr|perf_|tainted)|kern\.(proc|num|timer|monotonic|tty|memorystatus|bootsig|sleep|wake|.*count|.*time|ipc)|vm\.(stats|swapusage|page|.*_count|loadavg|compressor)|net\.(netfilter|inet|link|necp|soflow|mptcp|qos|cfil|.*stat)|debug|machdep|dev\.|hw\.)",
    r"^sys\|.*(/pages_|/usage|/stat|/nr_|/swapin|hwpoison|/ksm/(full|general)|khugepaged/(full|pages)|/damon)",
    r"^file\|.*(/\.cache/|ld\.so\.cache|/etc/(resolv|mtab|adjtime|cups)|\.log$|/etc/ssl/|/etc/(group|passwd|shadow|gshadow|subuid|subgid)-?$)",
    r"^(active|job)\|", r"^dir\|.*/\.cache", r"/\.config/dconf",      # that file is a box: what it holds is compared one by one in «gsettings»
    r"\\(Explorer\\(UserAssist|RecentDocs|SessionInfo|FeatureUsage|StartupApproved\\None)|W32Time|Dhcp|Tcpip\\Parameters\\Interfaces|Lsa\\|Session Manager\\PendingFile|Prefetcher|Winlogon\\(GPExt|Notif)|WindowsUpdate\\(Auto|Orch)|DeliveryOptimization\\(State|Usage)|BITS|hivelist|Watchdog|ShellCompat|Group Policy|IrisService|ContentDeliveryManager\\(Cre|Hea|Ren)|UsoSvc|RADAR|Multimedia\\Audio|AppReadiness|SPP|SoftwareProtection|Usage|Telemetry|DiagTrack|Superfetch|Cryptography|SystemCertificates|DirectInput|Windows Error Reporting|RunMRU|DeviceAccess|Security and Maintenance|Action Center|BitBucket\\Volume|Census|AppCompatFlags|InstalledWin32AppsRevision)|\\(MuiCache|RestartManager|IconLayouts|UIOrderList|AppsConstraintIndex)|Winlogon\|ParseAutoexec",
    r"^task\|", r"^defender\|(Computer|Quick)", r"^unit\|swapfile\.swap", r"^nft\|(#|table ip6? filter|chain (INPUT|FORWARD|OUTPUT) |type filter hook \w+ priority filter; policy accept)", r"^sysctl\|net\.ipv4\.tcp_(available|allowed)_congestion_control",
    r"^(appx|rule)\|.*StartExperiencesApp", r"\\Services\\(IsolationSession|DoSvc)\|Start$", r"SystemRestore\|(LastIndex|SRInitDone)$", r"VSS\\Diag\\SystemRestore")]


OWN = re.compile(r"(?i)[/\\]kernice[/\\](state([/\\]|$)|undo\.|known\.json|.*\.lock$|power\.run$|tray|$)|[/\\]kernice$|/var/lib/kernice|RunNotification\|(StartupTNoti)?Kernice")      # its own notes: they go when it is removed


def own(k, pic):
    """Its own notes, and the folders that are only there because of them."""
    return OWN.search(k) or k.startswith("dir|") and any(OWN.search(x) and x.startswith((k + "/", k + "\\")) for x in pic)


def noise(k):
    return any(x.search(k) for x in ALONE)


# ------------------------------------------------------------------------------------------------------------------------ Kernice
def kernice(*words, data=True, may=()):
    """An order of the console, as a person would give it. `may`: what it is allowed to refuse."""
    exe = [r"C:\Program Files\Kernice\python\python.exe", "-I", "-B", r"C:\Program Files\Kernice\app\kernice.py"] if WIN else ["kernice"]
    t = time.time()
    code, text, err = sh([*exe, *words, "--yes", *(["--json"] if data else [])], 400)
    print(f"[{time.time() - t:6.1f} s] kernice {' '.join(words)[:150]} → {code} {'' if not code else (text + err)[-700:]}", flush=True)
    if code and not any(m in text + err for m in may):
        BAD.append(f"kernice {words[0]} {words[1:2]}: {(text + err)[-300:]}")
    if code or not data:
        return None
    with contextlib.suppress(ValueError):
        return json.loads(text)
    BAD.append(f"kernice {words[0]}: it does not speak JSON: {text[:300]}")


def do(name, args=None, **k):
    return kernice("do", name, json.dumps(args or {}), **k)


BAD = []


def newest(folder):
    """The package for this system."""
    end = "-setup.exe" if WIN else ".pkg" if MAC else ".deb" if shutil.which("apt-get") else ".rpm" if shutil.which("dnf") or shutil.which("zypper") else "-linux.tar.gz"
    return next(f for f in sorted(Path(folder).resolve().iterdir()) if f.name.endswith(os.environ.get("KERNICE_KIND") or end))


def install(package):
    t = time.time()
    if WIN:
        log = package.with_suffix(".txt")
        got = sh([str(package), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/LOG={log}"])
        text = log.read_text("utf-8-sig", errors="replace") if log.exists() else ""
    else:
        script = HERE.parent.parent / "install.sh"
        if package.name.endswith(".tar.gz"):        # the one that is inside
            sh(["tar", "-xzf", str(package), "-C", str(package.parent)])
            script = package.parent / package.name.replace("-linux.tar.gz", "") / "install.sh"
        got = sh(["sh", str(script)], env={"KERNICE_FROM": str(package.parent)})
        text = got[1] + got[2]
    print(f"[{time.time() - t:6.1f} s] installed {package.name} → {got[0]}\n" + text[-3000 if got[0] else -400:], flush=True)
    if got[0]:
        sys.exit("it did not install")


def everything():
    """All that changes something, one after another."""
    rows = kernice("status")
    code = "import json,sys; sys.path.insert(0, sys.argv[1]); import optimize, tweaks, auto; print(json.dumps([optimize.plan(True), tweaks.listing(), auto.turn(True)]))"
    at = r"C:\Program Files\Kernice" if WIN else "/Library/Application Support/Kernice/program" if MAC else "/opt/kernice"
    python = at + r"\python\python.exe" if WIN else at + "/python/bin/python3" if MAC else "/usr/bin/python3"
    got = sh([python, "-I", "-B", "-c", code, os.path.join(at, "app")])
    if got[0]:
        sys.exit(got[2])
    plan, tweaks, auto = json.loads(got[1])
    print("PLAN", json.dumps(plan)[:1500], "\nALL", [t["id"] for t in tweaks], flush=True)
    out = do("optimize", {"boost": [t["id"] for t in tweaks], "clean": plan["clean"], "startup": [s["id"] for s in plan["startup"]], "auto": auto, "deep": True})
    print("DONE", json.dumps(out)[:3000], flush=True)
    for f in (out or {}).get("failed", []):
        BAD.append(f"optimize: {f}")
    for to in ("read", "save", "max"):
        do("mode", {"to": to}, may=("does not let",))
    look = do("guard_look") or {}
    ids = [r["id"] for r in look.get("rows", []) if r.get("fix")] if isinstance(look, dict) else []
    print("GUARD", json.dumps(look)[:1200], flush=True)
    if ids:
        do("guard_fix", {"ids": ids})
    do("guard_decoys", {"on": True})
    do("net_better", may=("net", "nothing"))
    do("startup_add", {"path": sys.executable})
    do("power", {"what": "off", "when": {"in": 300}}, may=("does not let",))
    if WIN:
        apps = do("debloat_look") or {}
        one = [r["id"] for r in apps.get("rows", []) if r.get("advised") and r.get("back") == "here"][:2]
        print("APPS", one, len(apps.get("rows", [])), flush=True)
        if one:
            print(json.dumps(do("debloat", {"ids": one}))[:500])
    return rows


# Windows is never still: its store, its menus and its search write at any time. Only a change where Kernice writes is one of Kernice.
OURS = re.compile(r"""(?i)kernice|^(mmagent|dns|rule|powercfg|bcd|file|dir|appx)\||^defender\|(Enable|PUA|Disable)|\\Policies\\|\\Services\\[^\\|]+\|Start$|\\Run\||StartupApproved|\|(SvcHostSplit|PagingFiles|HibernateEnabled|fDenyTS|EnableLUA)
|ContentDeliveryManager\||Explorer\\Advanced\||GameBar|GameDVR|GameConfigStore|Themes\\Personalize|WindowMetrics|Notifications\\Settings\||PushNotifications\|ToastEnabled|BackgroundAccessApplications\||\\Cursors|SystemRestore(\|.*)?$|Internet Settings\|""".replace("\n", ""))


def report(title, keys, *pics):
    keys = sorted(k for k in keys if not noise(k))
    ours = [k for k in keys if not WIN or OURS.search(k)]
    print(f"\n===== {title}: {len(ours)}, and {len(keys) - len(ours)} of Windows itself", flush=True)
    for k in ours[:200]:
        print("  ", k[:170], " | ".join(str(p.get(k))[:60] for p in pics))
    for k in [k for k in keys if k not in ours][:40]:
        print("   ·", k[:150], " | ".join(str(p.get(k))[:40] for p in pics))
    return ours


def main(folder):
    package = newest(folder)
    picture()                    # the first look of all wakes some services up
    zero = picture()
    time.sleep(5)
    before = picture()
    alone = differ(zero, before)
    install(package)
    if not WIN and shutil.which("kernice") is None:
        sys.exit("the word «kernice» does not work")
    kernice("version", data=False)
    time.sleep(8)                # the icon next to the clock
    ready = picture()
    new = differ(before, ready) - alone
    report("what the installer puts", {k for k in new if not re.search(r"(?i)[/\\]kernice[/\\](app|ui|python|program)", k)}, before, ready)
    # The installer only puts things with the name of Kernice. What else moved while it worked was the system waking up.
    alone |= {k for k in new if not re.search("(?i)kernice", f"{k} {ready.get(k)}")} if WIN else set()
    everything()
    after = picture()
    changed = differ(ready, after) - alone
    if len(report("what it changed", changed, ready, after)) < 8:
        BAD.append("it changed nothing")
    again = kernice("history")
    print("HISTORY", len(again or []))
    got = do("restore")
    print("RESTORE", json.dumps(got)[:1500])
    for f in (got or {}).get("failed", []):
        BAD.append(f"restore: {f}")
    back = picture()
    left = report("what did not come back", {k for k in changed if back.get(k) != ready.get(k) and not own(k, back)}, ready, after, back)
    if left:
        BAD.append(f"{len(left)} settings did not come back")
    if WIN:
        un = next(Path(r"C:\Program Files\Kernice").glob("unins*.exe"))
        print("UNINSTALL", sh([str(un), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"])[0])
        for _ in range(60):      # it goes on in a copy of itself
            if not un.exists():
                break
            time.sleep(1)
        time.sleep(2)
    else:
        kernice("uninstall", data=False)
    end = picture()
    left = report("what stays after removing it", {k for k in differ(before, end) - alone if ready.get(k) != before.get(k) or after.get(k) != before.get(k) or "kernice" in k.lower()}, before, end)
    if left:
        BAD.append(f"{len(left)} things stay after removing it")
    print("\n===== " + ("ALL WELL" if not BAD else "WRONG"))
    for b in BAD:
        print("  !", b)
    return 1 if BAD else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--picture"]:
        data = {}
        (mac if MAC else linux)(data, True)
        print(json.dumps(data))
        sys.exit(0)
    if not (os.environ.get("GITHUB_ACTIONS") or os.environ.get("KERNICE_REALLY")):
        sys.exit("This changes the whole system: only in a machine that is thrown away.")
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "dist"))
