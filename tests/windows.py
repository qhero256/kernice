# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""What Kernice leaves for the next start in a real Windows that really restarts, with its disk encrypted (K20, K21, K26). Only inside a
virtual machine that is thrown away: tests/windows.sh makes it.

It is a task of the system that wakes up at each start, does its next step, looks at what came of the one before, and restarts."""
import ctypes
import json
import re
import struct
import subprocess
import sys
import time
import traceback
import winreg
from ctypes import wintypes as w
from pathlib import Path

HERE = Path(__file__).resolve().parent
NOTES, KERNICE = HERE / "notes.json", r"C:\Program Files\Kernice\app"
SESSION = r"SYSTEM\CurrentControlSet\Control\Session Manager"
OLD = Path(r"C:\old\page.txt")
BAD = []


def say(*a):
    text = " ".join(map(str, ("SMALL", *a)))
    with open(HERE / "said.txt", "a", encoding="utf-8") as f:
        f.write(text + "\n")
    for n in range(60):      # when Windows has just started, the port may not be there yet
        try:
            with open(r"\\.\COM1", "wb", 0) as f:
                f.write((text + "\r\n").encode("ascii", "backslashreplace"))
            return
        except OSError:
            if n == 59:
                raise
            time.sleep(1)


def sh(*cmd, timeout=900):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=timeout, stdin=subprocess.DEVNULL)
    return r.returncode, r.stdout + r.stderr


def ps(code, timeout=900):
    return sh("powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", code, timeout=timeout)[1].strip()


def do(name, args=None):
    t = time.time()
    code, text = sh(sys.executable, "-I", "-B", KERNICE + r"\kernice.py", "do", name, json.dumps(args or {}), "--yes", "--json", timeout=3600)
    say(f"[{time.time() - t:.0f} s]", name, json.dumps(args or {}), code, text[-900:])
    if code:
        BAD.append(f"{name}: {text[-300:]}")


def see(code):
    got = sh(sys.executable, "-I", "-B", "-X", "utf8", "-c", f"import json, sys; sys.path.insert(0, sys.argv[1]); import core, disks, memory, offline; print(json.dumps({code}))", KERNICE)[1]
    say("  ", code, "→", got[-1500:].strip())
    return json.loads(got.strip().splitlines()[-1])


def right(what, well):
    say("  ", "well " if well else "WRONG", what)
    if not well:
        BAD.append(what)


class Start(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("a", w.LPWSTR), ("desk", w.LPWSTR), ("title", w.LPWSTR), ("x", w.DWORD * 8), ("show", w.WORD), ("cb2", w.WORD), ("b", ctypes.c_void_p), ("std", w.HANDLE * 3)]


class Info(ctypes.Structure):
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


def front(line):
    """Starts something in the session that is on the screen, with the key that Windows gave to that person: the one without permissions."""
    ts, adv, env, k = (ctypes.WinDLL(x, use_last_error=True) for x in ("wtsapi32", "advapi32", "userenv", "kernel32"))
    key, block, info, ref = w.HANDLE(), ctypes.c_void_p(), Info(), ctypes.byref
    k.WTSGetActiveConsoleSessionId.restype = w.DWORD
    n = k.WTSGetActiveConsoleSessionId()
    if not ts.WTSQueryUserToken(n, ref(key)):
        return f"nobody is in session {n}: {ctypes.get_last_error()}"
    env.CreateEnvironmentBlock(ref(block), key, False)
    start = Start(cb=ctypes.sizeof(Start), desk="winsta0\\default")
    done = adv.CreateProcessAsUserW(key, None, ctypes.create_unicode_buffer(line), None, None, False, 0x08000400, block, r"C:\Users\Public", ref(start), ref(info))
    return f"session {n}, process {info.pid}" if done else f"it did not start: {ctypes.get_last_error()}"


def person(name, line, minutes=0):
    """As whoever is in front of the screen does it: in their session, and with no more permissions than what they grant. With `minutes`,
    it is waited for; meanwhile, who looks from outside answers «Yes» when Windows asks."""
    at = HERE / f"{name}.cmd"
    end, out = (Path(rf"C:\Users\Public\{name}.{x}") for x in ("end", "txt"))
    end.unlink(missing_ok=True)
    at.write_text(f"@{line} > {out} 2>&1\n@echo %errorlevel% > {end}\n")
    say("Ana:", line, front(f'cmd.exe /c "{at}"'))
    if minutes:
        say("YES?")
    t = time.time()
    while time.time() - t < minutes * 60 and not end.exists():
        time.sleep(3)
    if minutes:
        text = out.read_text("utf-8", "replace") if out.exists() else ""
        say(f"[{time.time() - t:.0f} s]", text[-2500:])
        return end.exists() and end.read_text().strip() == "0"
    return None


def mine(word):
    """The programs of Kernice that are running with that word: (megabytes of their own, seconds of processor, session)."""
    got = ps("Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -like '*" + word + "*' } | ForEach-Object {"
             " \"$($_.PrivatePageCount / 1MB) $(($_.KernelModeTime + $_.UserModeTime) / 1e7) $($_.SessionId)\" }")
    return [tuple(float(x.replace(",", ".")) for x in row.split()) for row in got.splitlines() if row.strip()]


def used(when):
    """How much memory is in use, five minutes after starting: always at the same time, so that it can be compared."""
    time.sleep(max(0, 300 - ctypes.windll.kernel32.GetTickCount64() / 1000))
    u = see("memory.usage()")
    say(f"MEMORY {when}: {u['used'] / 2 ** 20:.0f} of {u['total'] / 2 ** 20:.0f} MB")


def screen():
    """What is seen: the icon next to the clock, the window, and the question of Windows before anything is changed."""
    icon = mine("import tray")
    right(f"the icon is there, once: {icon}", len(icon) == 1 and icon[0][2] > 0)
    link = next(Path("C:/Users").glob("*/Desktop/Kernice.lnk"))
    person("window", f'start "" "{link}"')
    time.sleep(60)
    say("the window:", mine("kernice.py"), mine("import tray"))
    right("the window is open", "127.0.0.1" in ps("(Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\").CommandLine"))
    sh("taskkill", "/f", "/im", "msedge.exe")
    ok = person("boost", f'"{sys.executable}" -I -B -X utf8 "{KERNICE}\\kernice.py" boost --yes', 15)
    right("Windows asked, somebody said yes, and it was done", ok and see("len(core.journal().all())") > 5)
    end = time.time() + 400
    while mine("kernice.py") and time.time() < end:
        time.sleep(15)
    right("with its window closed, Kernice ends on its own", not mine("kernice.py"))


def value(name):
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, SESSION) as k:
        try:
            return winreg.QueryValueEx(k, name)[0]
        except FileNotFoundError:
            return []


def once():
    """What the start-up menu has been told to do only once."""
    return re.findall(r"^(?:bootsequence|toolsdisplayorder.*once).*", sh("bcdedit", "/enum", "{bootmgr}")[1], re.M)


def lock():
    """The state of the encryption of the disk of the system: 1 is encrypted and guarded."""
    return ps("(Get-BitLockerVolume -MountPoint C:).ProtectionStatus.value__")


def settled(letter, how, limit=2400):
    end = time.time() + limit
    while time.time() < end and ps(f"(Get-BitLockerVolume -MountPoint {letter}:).VolumeStatus.ToString()") != how:
        time.sleep(10)


def encrypted():
    """As a new laptop comes: the key is kept by its chip, and if the start changes too much it asks for 48 digits that nobody has at hand."""
    say(ps("Get-Tpm | Select-Object TpmPresent, TpmReady | Format-List | Out-String; 'secure start: ' + (Confirm-SecureBootUEFI)"))
    say(sh("manage-bde", "-on", "C:", "-UsedSpaceOnly", "-SkipHardwareTest")[1][-700:])      # Windows 11 may have started on its own
    settled("C", "FullyEncrypted")
    for key in ("-RecoveryPassword", "-tpm"):
        say(sh("manage-bde", "-protectors", "-add", "C:", key)[1][-900:])
    say(sh("manage-bde", "-protectors", "-enable", "C:")[1][-300:])
    say(sh("manage-bde", "-status", "C:")[1])
    right("the disk is encrypted and guarded", lock() == "1")


def broken():
    """The disk of 1 GB, with twenty files and with its map of what is taken gone bad: what a cut in the power leaves."""
    n = ps("$d = Get-Disk | Where-Object Size -eq 1GB; Initialize-Disk $d.Number -PartitionStyle GPT; $p = New-Partition $d.Number -UseMaximumSize -DriveLetter S;"
           " $null = Format-Volume -DriveLetter S -FileSystem NTFS -NewFileSystemLabel SPARE -Confirm:$false; \"$($d.Number) $($p.Offset)\"").split()
    say("spare", n, sh("manage-bde", "-status", "S:")[1][-500:])
    sh("manage-bde", "-off", "S:")      # Windows 11 encrypts the new disks too, and what is to be broken here is what is inside
    settled("S", "FullyDecrypted", 600)
    for i in range(20):
        Path(f"S:/{i}.txt").write_text(f"paper {i}\n" * 500)
    ps(f"Set-Disk {n[0]} -IsOffline $true")
    with open(rf"\\.\PhysicalDrive{n[0]}", "r+b", 0) as f:
        def take(at, size):
            f.seek(int(n[1]) + at)
            return bytearray(f.read(size))
        boot = take(0, 512)
        say("its first bytes", bytes(boot[:16]))
        cluster = 512 * boot[13]
        row = take(struct.unpack_from("<Q", boot, 48)[0] * cluster + 6 * 1024, 1024)       # the sixth one is the map
        at = struct.unpack_from("<H", row, 20)[0]
        while struct.unpack_from("<I", row, at)[0] != 0x80:
            at += struct.unpack_from("<I", row, at + 4)[0]
        run = at + struct.unpack_from("<H", row, at + 32)[0]
        size, start = row[run] & 15, row[run] >> 4
        where = int.from_bytes(row[run + 1 + size:run + 1 + size + start], "little") * cluster
        page = take(where, 4096)
        page[2048:4096] = bytes(b ^ 255 for b in page[2048:4096])
        f.seek(int(n[1]) + where)
        f.write(page)
    ps(f"Set-Disk {n[0]} -IsOffline $false; Set-Disk {n[0]} -IsReadOnly $false")
    time.sleep(5)
    text = sh("chkdsk", "S:")[1]
    right("the disk has faults", "found problems" in text or "errors" in text.lower())
    say(text[-600:])


def orders():
    """A file that is in use, and the two disks that are in use, for the next start."""
    OLD.parent.mkdir(exist_ok=True)
    OLD.write_text("x" * 5000)
    held = [OLD.open("rb"), open("S:/3.txt", "rb")]
    do("stuck_go", {"paths": [str(OLD)]})
    do("disk_repair", {"part": "S"})
    do("disk_repair", {"part": "C"})
    right("the file is still there", OLD.exists())
    right("it goes at the next start", any("page.txt" in x for x in value("PendingFileRenameOperations")))
    right("Windows has the two disks in its list", len([x for x in value("BootExecute") if re.search(r"autochk.*[CS]:", x, re.I)]) == 2)
    right("Kernice says what waits", {w["name"] for w in see("offline.waits()")} == {"stuck", "check"})
    say(value("BootExecute"))
    return held


def done():
    right("the file is gone", not OLD.exists())
    right("nothing else waits", not any("page.txt" in x for x in value("PendingFileRenameOperations")) and value("BootExecute") == ["autocheck autochk *"])
    say(ps("Get-Volume | Where-Object DriveLetter | ForEach-Object { \"$($_.DriveLetter) $($_.HealthStatus)\" }; Get-Date; Get-WinEvent -FilterHashtable @{LogName='Application';"
           "ProviderName='Microsoft-Windows-Wininit','Chkdsk'} -MaxEvents 6 | ForEach-Object { \"$($_.TimeCreated) $($_.ProviderName) $($_.Id)\"; $_.Message }")[:6000])
    checks = lambda: {j["part"]: j["how"] for j in (see("offline.report()") or {}).get("jobs", []) if j["name"] == "check"}
    right("Kernice knows that both disks were checked", checks() == {"C": "done", "S": "done"})
    do("offline_how")
    right("Kernice tells that both disks are well", checks() == {"C": "well", "S": "well"})
    code, text = sh("chkdsk", "S:")
    say(re.sub(r"Progress:.*|\s*\n\s*", "\n", text)[:3000])
    right("the disk is well", code == 0)
    right("everything in the disk is still there", all(Path(f"S:/{i}.txt").read_text() == f"paper {i}\n" * 500 for i in range(20)))
    do("offline_seen")
    right("it is not told twice", not see("offline.report()"))


def free():
    right("no order is left: the next start is a normal one", not once() and not see("offline.waits()"))


def memory():
    end = time.time() + 300
    while time.time() < end and not (got := see("offline.report()") or {}).get("jobs"):
        time.sleep(20)
    right("Kernice tells how the memory is", [(j["name"], j["bad"]) for j in got.get("jobs", [])] == [("memory", 0)])
    do("offline_seen")
    free()


def step(n, notes):
    """What is looked at in this start and what is left for the next one. Something, if there is a next one."""
    if n:
        right("the disk of the system is still guarded", lock() == "1")
    if n == 0:
        say(ps("(Get-CimInstance Win32_OperatingSystem | Select-Object Caption, BuildNumber | Format-List | Out-String).Trim()"))
        say(sh("reagentc", "/info")[1])
        used("before Kernice")
        screen()
        used("just after")
        encrypted()
        broken()
        return orders()
    if n == 1:
        done()
        used("after starting again")
        say("the icon, five minutes later:", mine("import tray"))
        do("offline_want", {"names": ["memory"]})
        right("the memory test is next", bool(once()))
    if n == 2:
        memory()
        do("offline_want", {"names": ["menu"]})
        return "KEYS"       # for who looks from outside: it will be at a menu until somebody chooses
    if n == 3:
        free()
        do("offline_want", {"names": ["memory"]})
        right("the memory test is next", bool(once()))
        do("offline_cancel")
        free()
    if n == 4:
        right(f"called off, it started straight away: {time.time() - notes['t']:.0f} s", time.time() - notes["t"] < 240)
        ok = person("restore", f'"{sys.executable}" -I -B -X utf8 "{KERNICE}\\kernice.py" do restore "{{\\"remove\\": true}}" --yes --json', 15)
        right("everything is as it was", ok and not see("core.journal().all()"))
        free()
        used("as it was")
        right("the file is back", OLD.exists() and OLD.read_text() == "x" * 5000)
        do("offline_virus")
        return "VIRUS"
    if n == 5:
        log = Path(r"C:\Windows\Microsoft Antimalware\Support\msssWrapper.log")
        say("looked for viruses:", log.read_bytes().decode("utf-16" if log.read_bytes()[:2] == b"\xff\xfe" else "utf-8", "replace")[-1500:] if log.exists() else "no log")
        right("it looked for viruses with nothing else on", log.exists() and log.stat().st_mtime > notes["t"])
        free()
        return "POWER"
    if n == 6:
        after = time.time() - ctypes.windll.kernel32.GetTickCount64() / 1000 - notes["t"]
        right(f"Kernice restarted the PC at its hour: {after:.0f} s later", 115 < after < 420)
        return None
    return True


def main():
    notes = json.loads(NOTES.read_text()) if NOTES.exists() else {"n": 0}
    n = notes["n"]
    NOTES.write_text(json.dumps({**notes, "n": n + 1}))
    say("START", n, time.strftime("%H:%M:%S"))
    time.sleep(60)
    more = None
    try:
        more = step(n, notes)
    except Exception as e:      # noqa: BLE001 — whatever it is, it has to be read outside
        BAD.append(f"{type(e).__name__}: {e}")
        say(traceback.format_exc()[-1500:])
    if BAD:
        say(f"WRONG {BAD}")
    BAD[:] = [*notes.get("bad", []), *BAD]
    if not more:
        say("ALL WELL" if not BAD else f"WRONG {BAD}")
        sh("shutdown", "/s", "/t", "3")
        return
    NOTES.write_text(json.dumps({"n": n + 1, "t": time.time(), "bad": BAD}))
    say(more if isinstance(more, str) else "RESTART")
    if more == "POWER":         # whoever is in front of the screen has asked for it, and Kernice does it by itself
        person("power", f'"{sys.executable}" -I -B -X utf8 "{KERNICE}\\kernice.py" do power "{{\\"what\\": \\"restart\\", \\"when\\": {{\\"in\\": 2}}}}" --yes --json', 1)
    if more in ("VIRUS", "POWER"):         # it restarts by itself in a minute or two
        time.sleep(400)
        say("   WRONG it does not restart by itself")
        NOTES.write_text(json.dumps({"n": n + 1, "t": time.time(), "bad": [*BAD, f"{more}: it does not restart by itself"]}))
    sh("shutdown", "/r", "/t", "3")
    time.sleep(600)


if __name__ == "__main__":
    main()
