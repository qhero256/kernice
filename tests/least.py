# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""With how little memory a real Windows still works, and how much each program takes (K4, K67). Only inside a virtual machine that is
thrown away: tests/windows.sh makes it, and then starts the same Windows once and again in a PC with less memory.

A task of the system prepares it all and counts; what opens the programs is this same file in the session of the person, as their hands."""
import ctypes
import json
import os
import subprocess
import sys
import time
import traceback
from ctypes import wintypes as w
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import windows  # noqa: E402
from windows import BAD, HERE, NOTES, front, person, right, say, sh  # noqa: E402

PUBLIC, MB = Path(r"C:\Users\Public"), 1 << 20
SAID = PUBLIC / "hands.json"
KERNICE = Path(r"C:\Program Files\Kernice")
FILES = os.environ.get("ProgramFiles", r"C:\Program Files")
# name, what opens it, what the title of its window says when it is ready
APPS = [
    ("Notepad", ["notepad.exe", str(PUBLIC / "note.txt")], "note"),
    ("Calculator", ["calc.exe"], "Calculator"),
    ("Explorer", ["explorer.exe", str(PUBLIC / "Zorb")], "Zorb"),
    ("Paint", ["mspaint.exe"], "Paint"),
    ("Edge", [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", "--new-window", (PUBLIC / "page.html").as_uri()], "Page of Ana"),
    ("Firefox", [FILES + r"\Mozilla Firefox\firefox.exe", (PUBLIC / "page.html").as_uri()], "Page of Ana"),
    ("LibreOffice Writer", [FILES + r"\LibreOffice\program\soffice.exe", "--nologo", str(PUBLIC / "letter.rtf")], "letter"),
    ("VLC", [FILES + r"\VideoLAN\VLC\vlc.exe", "--no-qt-privacy-ask", "--no-one-instance"], "VLC"),
]


# ------------------------------------------------------------------------------------------------------------------------------ counting
def running():
    """{pid: (name, bytes that are only of it in memory, bytes it has asked for, session)}, in one question that spends nothing."""
    nt, size, need = ctypes.WinDLL("ntdll"), 1 << 20, w.ULONG()
    while True:
        buf = ctypes.create_string_buffer(size)
        if nt.NtQuerySystemInformation(5, buf, size, ctypes.byref(need)) & 0xFFFFFFFF != 0xC0000004:
            break
        size *= 2
    out, at = {}, 0
    num = lambda off, n: int.from_bytes(buf[at + off:at + off + n], "little")
    while True:
        name = ctypes.wstring_at(num(64, 8), num(56, 2) // 2) if num(64, 8) else "Idle"
        out[num(80, 8)] = (name, num(8, 8), num(200, 8), num(100, 4))
        if not num(0, 4):
            return out
        at += num(0, 4)


class Mem(ctypes.Structure):
    _fields_ = [("len", w.DWORD), ("load", w.DWORD), *((x, ctypes.c_uint64) for x in ("total", "free", "page_total", "page_free", "a", "b", "c"))]


def mem():
    """MB: what the PC has, what is in use, and what has been asked for."""
    m = Mem(len=ctypes.sizeof(Mem))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return {"has": m.total // MB, "used": (m.total - m.free) // MB, "asked": (m.page_total - m.page_free) // MB}


def up():
    return ctypes.windll.kernel32.GetTickCount64() / 1000


def heaviest(n=30):
    by = {}
    for name, own, asked, _ in running().values():
        k = by.setdefault(name, [0, 0, 0])
        k[0], k[1], k[2] = k[0] + 1, k[1] + own, k[2] + asked
    return [f"{name} ×{k[0]} {k[1] // MB}/{k[2] // MB}" for name, k in sorted(by.items(), key=lambda x: -x[1][1])[:n]]


# ------------------------------------------------------------------------------------------------------------------------------ the hands
def windows_open():
    """{window: title} of what a person sees as a window."""
    u, dwm, out = ctypes.WinDLL("user32"), ctypes.WinDLL("dwmapi"), {}
    u.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
    u.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]
    dwm.DwmGetWindowAttribute.argtypes = [w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD]

    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def each(h, _):
        text, hidden = ctypes.create_unicode_buffer(300), w.DWORD()
        dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(hidden), 4)
        if u.IsWindowVisible(w.HWND(h)) and not hidden.value and u.GetWindowLongW(h, -16) & 0xC00000 == 0xC00000 and u.GetWindowTextW(h, text, 300):
            out[h] = text.value
        return True
    u.EnumWindows(each, 0)
    return out


def answers(h, most=30):
    """Seconds until that window listens; None if it does not."""
    u, got, t = ctypes.WinDLL("user32"), ctypes.c_size_t(), time.time()
    u.SendMessageTimeoutW.argtypes = [w.HWND, w.UINT, ctypes.c_size_t, ctypes.c_ssize_t, w.UINT, w.UINT, ctypes.c_void_p]
    while time.time() - t < most:
        if u.SendMessageTimeoutW(h, 0, 0, 0, 2, 2000, ctypes.byref(got)):
            return round(time.time() - t, 2)
        time.sleep(0.2)
    return None


def hands(warm):
    """Opens each program and leaves it open, as anybody does; then goes back to each one."""
    u, rows, out = ctypes.WinDLL("user32"), [], {}
    u.SwitchToThisWindow.argtypes = [w.HWND, w.BOOL]
    u.PostMessageW.argtypes = [w.HWND, w.UINT, ctypes.c_size_t, ctypes.c_ssize_t]

    def tell(**k):
        out.update(k)
        new = SAID.with_suffix(".new")
        new.write_text(json.dumps(out), "utf-8")
        os.replace(new, SAID)
    while not u.GetShellWindow():
        time.sleep(1)
    tell(desk=round(up()))
    if not warm:
        time.sleep(max(0, 300 - up()))
    tell(quiet=mem(), top=heaviest())
    for name, cmd, title in APPS:
        old, before, was, t, found = windows_open(), running(), mem(), time.time(), None
        row = {"app": name, "opens": None}
        rows.append(row)
        try:
            subprocess.Popen(cmd, cwd=str(PUBLIC), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            tell(apps=[*rows[:-1], dict(row, error=str(e)[:100])])
            continue
        while time.time() - t < 180:
            found = next((h for h, x in windows_open().items() if h not in old and title in x), None)
            if found and answers(found, 5) is not None:
                row["opens"] = round(time.time() - t, 1)
                break
            time.sleep(0.25)
        time.sleep(20)
        now, after = mem(), running()
        new = [v for p, v in after.items() if p not in before and v[3]]
        if name == "Explorer":      # it opens inside the one that draws the desktop
            new += [(v[0], v[1] - before[p][1], v[2] - before[p][2], 1) for p, v in after.items() if v[0].lower() == "explorer.exe" and p in before]
        row.update(window=found, own=sum(v[1] for v in new) // MB, asked=sum(v[2] for v in new) // MB, parts=len(new), more=now["used"] - was["used"], used=now["used"])
        tell(apps=rows)
        if not row["opens"]:
            row["seen"] = [x[:60] for h, x in windows_open().items() if h not in old]
    tell(all=mem(), apps=rows, top_all=heaviest(15))
    for row in rows:
        if row.get("window"):
            if warm:
                u.PostMessageW(row["window"], 16, 0, 0)
                time.sleep(3)
                continue
            u.SwitchToThisWindow(row["window"], True)
            row["back"] = answers(row["window"])
            time.sleep(8)       # whoever looks from outside takes a photo of it
            row["hung"] = bool(u.IsHungAppWindow(w.HWND(row["window"])))
    tell(apps=rows, end=mem(), done=True)


def work(warm, most):
    """Whoever is in front of the screen opens it all. What came of it, even if it was left halfway."""
    SAID.unlink(missing_ok=True)
    t = time.time()
    while not any(n.lower() == "explorer.exe" and s for n, _, _, s in running().values()) and time.time() - t < 900:
        time.sleep(2)
    said = front(f'"{sys.executable}" -I -B "{HERE / "least.py"}" hands {"warm" if warm else "real"}')
    got = {}
    while time.time() - t < most and not got.get("done"):
        time.sleep(5)
        if SAID.exists():
            try:
                got = json.loads(SAID.read_text("utf-8"))
            except (OSError, ValueError):
                continue
    return {"hands": said, **got}


# ------------------------------------------------------------------------------------------------------------------------------ each start
def prepare():
    """The programs, their papers, and everything opened once: what a program does only the first time does not count."""
    say(windows.ps("(Get-CimInstance Win32_OperatingSystem | Select-Object Caption, BuildNumber | Format-List | Out-String).Trim()"))
    for line in (r"reg add HKLM\SYSTEM\CurrentControlSet\Control\BitLocker /v PreventDeviceEncryption /t REG_DWORD /d 1 /f",
                 r"reg add HKLM\SOFTWARE\Policies\Microsoft\Edge /v HideFirstRunExperience /t REG_DWORD /d 1 /f",
                 "powercfg /change monitor-timeout-ac 0", "powercfg /change standby-timeout-ac 0",
                 r"C:\t\firefox.exe /S", r"msiexec /i C:\t\office.msi /qn /norestart", r"C:\t\video.exe /S /L=1033"):
        t = time.time()
        say(f"{line} → {sh(*line.split(), timeout=1800)[0]} [{time.time() - t:.0f} s]")
    if (HERE / "what.txt").read_text().strip() == "plain":
        un = next(KERNICE.glob("unins*.exe"))
        say("without Kernice:", sh(str(un), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART")[0])
        time.sleep(40)
        right("Kernice is not here", not (KERNICE / "app").exists())
    own = Path(FILES, r"Mozilla Firefox\distribution")
    own.mkdir(parents=True, exist_ok=True)
    (own / "policies.json").write_text(json.dumps({"policies": {"DontCheckDefaultBrowser": True, "OverrideFirstRunPage": "", "SkipTermsOfUse": True}}))
    (PUBLIC / "Zorb").mkdir(exist_ok=True)
    text = "What Ana wrote one afternoon, with nothing in particular to say. " * 12
    (PUBLIC / "note.txt").write_text(f"{text}\n" * 40)
    (PUBLIC / "letter.rtf").write_text("{\\rtf1\\ansi " + f"{text}\\par\n" * 40 + "}")
    (PUBLIC / "page.html").write_text("<!doctype html><title>Page of Ana</title><style>div{padding:1em;background:linear-gradient(#fff,#cde)}</style>" + f"<div><h2>Zorb</h2><p>{text}</p></div>" * 80)
    say("the first time:", json.dumps(work(True, 1500)))


def settle():
    """What Windows does on its own after so many changes is done now, and not while it is being counted."""
    time.sleep(max(0, 600 - up()))
    t = time.time()
    try:
        sh("rundll32.exe", "advapi32.dll,ProcessIdleTasks", timeout=1500)
    except subprocess.TimeoutExpired:
        say("   it still had things to do")
    say(f"its own work: {time.time() - t:.0f} s", json.dumps(mem()), heaviest(12))
    time.sleep(120)


# What each start is of, and what is changed at its end. In the same PC and back again: what does not come back with the way back was not of Kernice
TURNS = [("as it comes", ""), ("as it comes", ""), ("as it comes", "boost"), ("Kernice", ""), ("Kernice", ""), ("Kernice", "web"), ("no web in the search", ""), ("no web in the search", "web2"),
         ("no suggestions either", ""), ("no suggestions either", "back"), ("given back", ""), ("given back", "")]
WEB = r"HKLM\SOFTWARE\Policies\Microsoft\Windows\Windows Search"


def turn():
    """One start of `turns`: what is in use five minutes after starting with nobody touching anything, and what is changed for the next one."""
    at = PUBLIC / "turn.txt"
    n = int(at.read_text()) if at.exists() else 0
    what, then = TURNS[n]
    time.sleep(max(0, 300 - up()))
    say("LEAST", "turn", n, what, json.dumps({"quiet": mem(), "top": heaviest(14)}, separators=(",", ":")))
    say("  ", windows.ps("$m = Get-CimInstance Win32_PerfFormattedData_PerfOS_Memory; 'PoolNonpagedBytes','PoolPagedBytes','PoolPagedResidentBytes','SystemDriverResidentBytes','SystemCacheResidentBytes',"
                         "'ModifiedPageListBytes','StandbyCacheNormalPriorityBytes','StandbyCacheReserveBytes','StandbyCacheCoreBytes','CommittedBytes' | ForEach-Object { $_ + ' ' + [int]($m.$_ / 1MB) }").replace("\n", " · "))
    say("  ", windows.ps("$a = Get-CimInstance Win32_Process; $a | Where-Object Name -match 'webview|Search|Widget' | ForEach-Object { $x = $_; $x.Name + ' < ' + "
                         "($a | Where-Object ProcessId -eq $x.ParentProcessId).Name + ' ' + [regex]::Match($x.CommandLine, 'webview-exe-name=\\S+').Value }").replace("\n", " · ")[:900])
    python = f'"{KERNICE}\\python\\python.exe" -I -B -X utf8 "{KERNICE}\\app\\kernice.py"'
    if then == "boost":
        right("Kernice did it", person("boost", f"{python} boost --yes --max", 25))
    elif then == "web":
        for k, v in (("ConnectedSearchUseWeb", 0), ("DisableWebSearch", 1), ("EnableDynamicContentInWSB", 0)):
            sh("reg", "add", WEB, "/v", k, "/t", "REG_DWORD", "/d", str(v), "/f")
    elif then == "web2":
        say(windows.ps(r"Get-ChildItem Registry::HKEY_USERS | Where-Object Name -match 'S-1-5-21-[\d-]+$' | ForEach-Object { reg add ($_.Name + '\Software\Policies\Microsoft\Windows\Explorer') /v DisableSearchBoxSuggestions /t REG_DWORD /d 1 /f }"))
    elif then == "back":
        sh("reg", "delete", WEB, "/f")
        windows.ps(r"Get-ChildItem Registry::HKEY_USERS | Where-Object Name -match 'S-1-5-21-[\d-]+$' | ForEach-Object { reg delete ($_.Name + '\Software\Policies\Microsoft\Windows\Explorer') /v DisableSearchBoxSuggestions /f }")
        right("Kernice gave it back", person("restore", f"{python} restore --yes", 25))
    if then:
        time.sleep(90)
    at.write_text(str(n + 1))
    sh("shutdown", "/r" if n + 1 < len(TURNS) else "/s", "/t", "3")
    time.sleep(600)


def main():
    notes = json.loads(NOTES.read_text()) if NOTES.exists() else {"n": 0}
    n, what = notes["n"], (HERE / "what.txt").read_text().strip()
    if n < 3:
        NOTES.write_text(json.dumps({"n": n + 1, "bad": notes.get("bad", [])}))
    say("START", n, what, json.dumps(mem()), f"{up():.0f} s")
    try:
        if n == 0:
            time.sleep(60)
            prepare()
        elif n == 1 and what == "kernice":
            time.sleep(120)
            python = KERNICE / "python/python.exe"
            right("Kernice did it", person("boost", f'"{python}" -I -B -X utf8 "{KERNICE}\\app\\kernice.py" boost --yes --max', 25))
            say(sh(str(python), "-I", "-B", "-X", "utf8", str(KERNICE / "app/kernice.py"), "history")[1][-3500:])
        elif n == 2:
            settle()
        elif n >= 3 and what == "turns":
            turn()
        elif n >= 3:
            got = work(False, 2200)
            if got.get("quiet", {}).get("has", 0) > 3500:       # who is who among the services: it only has to be asked once
                say(sh("tasklist", "/svc", "/fo", "csv", "/nh")[1][:9000])
            say("LEAST", what, json.dumps(got, separators=(",", ":")))
            sh("shutdown", "/s", "/t", "1")
            time.sleep(600)
    except Exception as e:      # noqa: BLE001 — whatever it is, it has to be read outside
        BAD.append(f"{type(e).__name__}: {e}")
        say(traceback.format_exc()[-1500:])
    BAD[:] = [*notes.get("bad", []), *BAD]
    NOTES.write_text(json.dumps({"n": n + 1, "bad": BAD}))
    if n >= 2:
        say("ALL WELL" if not BAD else f"WRONG {BAD}")
    sh("shutdown", "/s" if n >= 2 else "/r", "/t", "3")
    time.sleep(600)


if __name__ == "__main__":
    if sys.argv[1:2] == ["hands"]:
        hands(sys.argv[2] == "warm")
    else:
        main()
