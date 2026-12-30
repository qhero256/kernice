# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""What every module shares: where things live, how orders are run, how a change is written down so it can be undone, and how the
part that needs an administrator is started. Nothing here writes sentences: texts are keys of ui/lang/<code>.json."""
from __future__ import annotations

import base64
import contextlib
import hashlib
import importlib
import json
import os
import re
import secrets
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

NAME, VERSION, REPO = "Kernice", "1.0.1", "qhero256/kernice"
DONATE_URL = "https://www.paypal.com/donate/?hosted_button_id=JKCLBWLEKAQ88"
OS = "windows" if os.name == "nt" else "mac" if sys.platform == "darwin" else "linux"
WIN, MAC, LINUX = OS == "windows", OS == "mac", OS == "linux"
APP = Path(__file__).resolve().parent
ROOT_DIR = APP.parent
UI = ROOT_DIR / "ui"
LANGS = ["en", "es", "pt", "fr", "it", "de", "ru", "ar", "hi", "ja", "ko", "zh"]


def _windows_places():
    """The folders of the system, asked to Windows itself: any program of the user can change the variables, and what the administrator
    does cannot depend on them. The orders Kernice starts get them right too."""
    import ctypes
    import winreg
    buf, e = ctypes.create_unicode_buffer(520), os.environ
    admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
    if ctypes.windll.kernel32.GetSystemWindowsDirectoryW(buf, 520):
        e["SystemRoot"] = e["windir"] = buf.value
        e["SystemDrive"] = buf.value[:2]
    with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion", 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
        for name, values in (("ProgramFilesDir", ("ProgramFiles", "ProgramW6432")), ("ProgramFilesDir (x86)", ("ProgramFiles(x86)",))):
            with contextlib.suppress(OSError):
                for v in values:
                    e[v] = winreg.QueryValueEx(k, name)[0]
    for number, name in ((0x23, "ProgramData"), (0x1C, "LOCALAPPDATA"), (0x1A, "APPDATA"), (0x28, "USERPROFILE")):
        if not ctypes.windll.shell32.SHGetFolderPathW(None, number, None, 0, buf) and buf.value:
            e[name] = buf.value
    if admin:
        for k in [k for k in e if k.upper().startswith(("COR_", "CORECLR_", "COMPLUS_", "DOTNET_", "_NT_", "__COMPAT"))]:
            del e[k]        # with these, PowerShell would load a file chosen by whoever wrote them
        s = e["SystemRoot"] + r"\System32"
        e["PATH"] = os.pathsep.join((s, e["SystemRoot"], s + r"\Wbem", s + r"\WindowsPowerShell\v1.0"))
        e["PSModulePath"] = os.pathsep.join((e["ProgramFiles"] + r"\WindowsPowerShell\Modules", s + r"\WindowsPowerShell\v1.0\Modules"))
        e["ComSpec"] = s + r"\cmd.exe"
        e["TEMP"] = e["TMP"] = e["SystemRoot"] + r"\Temp"


if WIN:
    _windows_places()
WINDIR = Path(os.environ.get("SystemRoot", r"C:\Windows"))
SYS32 = WINDIR / "System32"

if WIN:
    PROGRAMS = Path(os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles") or r"C:\Program Files")
    HOME = Path(os.environ.get("USERPROFILE") or Path.home())
    LOCAL = Path(os.environ.get("LOCALAPPDATA") or HOME / "AppData/Local")
    ROAMING = Path(os.environ.get("APPDATA") or HOME / "AppData/Roaming")
    INSTALLED, STATE, USER = PROGRAMS / "Kernice", PROGRAMS / "Kernice" / "state", LOCAL / "Kernice"
elif MAC:
    HOME = Path.home()
    INSTALLED, STATE, USER = Path("/Library/Application Support/Kernice/program"), Path("/Library/Application Support/Kernice/state"), HOME / "Library/Application Support/Kernice"
else:
    HOME = Path.home()
    INSTALLED, STATE = Path(os.path.realpath("/opt/kernice")), Path("/var/lib/kernice")      # in some Linux /opt is a link
    USER = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share") / "kernice"
if os.environ.get("KERNICE_STATE") and ROOT_DIR != INSTALLED:   # the tests, never an installed Kernice
    STATE = Path(os.environ["KERNICE_STATE"])
    USER = STATE / "user"


class Refused(Exception):
    """Something that is not going to be done. Its text is a key of the languages."""

    def __init__(self, key, **args):
        super().__init__(key)
        self.key, self.args_ = key, args


# ------------------------------------------------------------------------------------------------------------------ running orders
def is_admin():
    if not WIN:
        return os.geteuid() == 0
    import ctypes
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


if not WIN and os.geteuid() == 0:   # an administrator never looks for programs in the folders of a user
    os.environ["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin" if MAC else "/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin:/usr/local/bin"       # in a Mac /usr/local belongs to the user


def tool(name):
    """The full path of a program of the system, or None."""
    if WIN:
        for p in (SYS32 / name, SYS32 / f"{name}.exe", SYS32 / "WindowsPowerShell/v1.0" / f"{name}.exe"):
            if p.is_file():
                return str(p)
    return shutil.which(name) or next((f"{d}/{name}" for d in ("/usr/sbin", "/sbin") if not WIN and os.access(f"{d}/{name}", os.X_OK)), None)


def run(cmd, timeout=60, inp=None, env=None, enc=None, line=None):
    """(code, text) of an order. It never raises: not found is 127 and too slow is 124. `line` gets each line as it comes."""
    cmd = [str(c) for c in cmd]
    exe = tool(cmd[0]) if not os.path.isabs(cmd[0]) else cmd[0]
    if not exe:
        return 127, ""
    full = {**os.environ, **({} if WIN else {"LC_ALL": "C.UTF-8" if LINUX else "en_US.UTF-8", "LANGUAGE": "C"}), **(env or {})}
    kw = {"creationflags": 0x08000000} if WIN else {"start_new_session": bool(line)}
    try:
        p = subprocess.Popen([exe, *cmd[1:]], stdin=subprocess.PIPE if inp is not None else subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, env=full, encoding=enc or ("oem" if WIN else "utf-8"), errors="replace", **kw)
    except OSError as e:
        return 126, str(e)
    if not line:
        try:
            return (p.communicate(inp, timeout)[0] or "", p.returncode)[::-1]
        except subprocess.TimeoutExpired as e:
            p.kill()
            try:
                return 124, p.communicate(timeout=3)[0] or ""
            except subprocess.TimeoutExpired:      # something it started is still alive and keeps the line open: nobody waits for it
                return 124, e.stdout.decode("utf-8", "replace") if isinstance(e.stdout, bytes) else e.stdout or ""
    out, clock = [], threading.Timer(timeout, p.kill)
    clock.start()
    try:
        for text in p.stdout:
            text = text.replace("\0", "").rstrip()   # sfc writes in UTF-16
            if text:
                out.append(text)
                line(text)
        return p.wait(), "\n".join(out)
    finally:
        clock.cancel()


def ok(cmd, timeout=60, **kw):
    return run(cmd, timeout, **kw)[0] == 0


# Which part of PowerShell has each order (by what comes after the «-»). Left to find it by itself, it goes through all its parts, and a
# program as short as these ends before keeping what it learnt: 22 s each time in a new Windows 11, against 0.4–1.5 s (measured).
PS_BASE = "Object Null Command Date Sleep Json Type ChildItem Process Service ItemProperty Item RecycleBin Computer"
PS_PARTS = {
    "CimCmdlets": "CimInstance CimMethod", "Microsoft.PowerShell.Diagnostics": "WinEvent", "Microsoft.PowerShell.Security": "AuthenticodeSignature", "Microsoft.PowerShell.LocalAccounts": "LocalUser",
    "PnpDevice": "PnpDevice PnpDeviceProperty", "Appx": "AppxPackage AppxPackageManifest", "Dism": "WindowsImage WindowsOptionalFeature", "ScheduledTasks": "ScheduledTask ScheduledTaskInfo", "PrintManagement": "Printer PrintJob",
    "Storage": "Volume Disk PhysicalDisk Partition PartitionAccessPath StorageReliabilityCounter DiskImage", "DnsClient": "DnsClientServerAddress DnsClientCache", "NetAdapter": "NetAdapter",
    "NetTCPIP": "NetTCPSetting NetTCPConnection NetRoute NetIPAddress", "NetSecurity": "NetFirewallRule", "NetConnection": "NetConnectionProfile", "MMAgent": "MMAgent",
    "Defender": "MpPreference MpComputerStatus MpThreat MpThreatDetection MpSignature MpScan MpWDOScan"}
PS_ORDER = re.compile(r"(?<![-/\w])(?:Add|Checkpoint|Clear|ConvertFrom|ConvertTo|Disable|Dismount|Enable|Export|ForEach|Format|Get|Group|Import|Invoke|Measure|Mount|Move|New|Optimize|Out|Register|Remove|Rename|Repair|Reset|Restart"
                      r"|Resume|Select|Set|Sort|Start|Stop|Suspend|Test|Unregister|Update|Wait|Where|Write)-([A-Z][A-Za-z]+)")
PS_HEAD = "$ErrorActionPreference='SilentlyContinue';$ProgressPreference='SilentlyContinue';[Console]::OutputEncoding=[Text.Encoding]::UTF8;"


def ps_with(script):
    """The script, saying first which parts of PowerShell it needs. If one is not known, PowerShell looks for them as always."""
    used, base = set(PS_ORDER.findall(script)), set(PS_BASE.split())
    parts = [p for p, has in PS_PARTS.items() if used & set(has.split())]
    if parts and "CimCmdlets" not in parts:
        parts.insert(0, "CimCmdlets")       # many of the others use it inside
    if used - base - {x for has in PS_PARTS.values() for x in has.split()}:
        return script
    return f"$PSModuleAutoLoadingPreference='None';Import-Module {','.join(['Microsoft.PowerShell.Utility', 'Microsoft.PowerShell.Management', *parts])} -ErrorAction SilentlyContinue;{script}"


def ps(script, timeout=120, **env):
    """PowerShell. Whatever comes from outside goes in `env`, never inside the script."""
    return run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", PS_HEAD + ps_with(script)], timeout, env=env, enc="utf-8")


def psj(script, timeout=120, **env):
    """What a PowerShell pipeline gives, as a list."""
    _, out = ps(f"@({script}) | ConvertTo-Json -Compress -Depth 4", timeout, **env)
    for text in (out.strip(), *reversed(out.splitlines())):      # a warning before or after is not a reason to lose the answer
        try:
            data = json.loads(text, object_hook=lambda d: d["value"] if d.keys() == {"value", "Count"} else d)      # that is how PowerShell 5 writes some lists
        except ValueError:
            continue
        return [x for x in (data if isinstance(data, list) else [data]) if x is not None]
    return []


def many(x):
    """What PowerShell gives as a list, as one thing or as nothing, always as a list."""
    return x if isinstance(x, list) else [] if x is None else [x]


# --------------------------------------------------------------------------------------------------------------------------- files
def read(path, limit=1 << 20):
    try:
        with open(path, "rb") as f:
            return f.read(limit).decode("utf-8", "replace").strip()
    except OSError:
        return ""


def load(path, default):
    try:
        data = json.loads(Path(path).read_text("utf-8"))
        return data if isinstance(data, type(default)) else default
    except (OSError, ValueError):
        return default


def written(data, indent=None):
    """As JSON. A name or a text that is not UTF-8 (there are old files like that) goes as it is, with its letters written as numbers."""
    try:
        return json.dumps(data, ensure_ascii=False, indent=indent).encode()
    except UnicodeEncodeError:
        return json.dumps(data, indent=indent).encode()


def save(path, data, sure=True):
    """Whole or not at all: a power cut never leaves half a file."""
    path = Path(path)
    data = data.encode("utf-8", "surrogateescape") if isinstance(data, str) else written(data, 1)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            if sure:
                os.fsync(f.fileno())
        if not WIN:
            os.chmod(tmp, 0o644 if is_admin() else 0o600)
        for n in range(40):
            try:
                return os.replace(tmp, path)
            except PermissionError:         # in Windows, while another program reads it (an antivirus, the other Kernice)
                if not WIN or n == 39:
                    raise
                time.sleep(0.05)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


_held = threading.RLock()


@contextlib.contextmanager
def lock(name, wait=30):
    """One at a time, also between two Kernices (the one of the window and the automatic one)."""
    folder = STATE if is_admin() else USER
    folder.mkdir(parents=True, exist_ok=True)
    fd = os.open(folder / f"{name}.lock", os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0), 0o600)
    if not WIN:
        os.fchmod(fd, 0o600)        # whoever can open it can also hold it
    with _held, open(fd, "r+b") as f:
        limit = time.time() + wait
        while True:
            try:
                f.seek(0)
                if WIN:
                    import msvcrt
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() > limit:
                    raise Refused("err.busy") from None
                time.sleep(0.1)
        try:
            yield
        finally:
            if WIN:
                with contextlib.suppress(OSError):
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def _mine(f):
    """Is this note free? It is held while its owner lives, whatever happens to it."""
    with contextlib.suppress(OSError):
        if WIN:
            import msvcrt
            f.seek(1 << 16)         # past what it says: in Windows nobody can read what is held
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    return False


def litter(path):
    """A big file (or folder) of a test, written down before it is born: without this, a blackout would leave the disk full of it for ever.
    Gives what is called at the end, to delete it."""
    sweep()
    folder = (STATE if is_admin() else USER) / "litter"
    folder.mkdir(parents=True, exist_ok=True)
    note = folder / os.urandom(8).hex()
    f = open(note, "x+b")  # noqa: SIM115 — it is held until the end
    for _ in range(40):
        if _mine(f):
            break
        time.sleep(0.05)        # somebody is sweeping
    f.seek(0)
    f.write(os.fsencode(path))
    f.flush()
    os.fsync(f.fileno())

    def end():
        if f.closed:
            return
        gone = _clear(path)
        f.close()
        if gone:
            with contextlib.suppress(OSError):
                note.unlink()
    return end


def _clear(path):
    """Only what has a name of ours. True if it is not there any more."""
    if not re.fullmatch(r"\.kernice-[0-9a-f]{8,12}(\.tmp)?", os.path.basename(path)):
        return True
    if os.path.lexists(path):
        import reach
        with contextlib.suppress(OSError, Refused):
            reach.scrap(path)
    return not os.path.lexists(path) and os.path.isdir(os.path.dirname(path))       # a disk that is not plugged in now: it waits


def sweep():
    """What is written down and nobody holds: whoever made it did not live to delete it."""
    folder = (STATE if is_admin() else USER) / "litter"
    for note in list(folder.iterdir()) if folder.is_dir() else []:
        with contextlib.suppress(OSError):
            old = time.time() - note.stat().st_mtime
            with open(note, "r+b") as f:
                if not _mine(f):
                    continue
                f.seek(0)
                at = os.fsdecode(f.read(1 << 15))
                gone = _clear(at) if at else old > 60
            if gone or old > 90 * 86400:
                note.unlink()


def leftovers(do=None):
    """What a blackout, or a Kernice closed by force, left halfway: the big files of a test, the values of a game, a driver just put in."""
    def quiet(f):
        with contextlib.suppress(Exception):
            f()
    do = do or quiet
    do(sweep)
    if is_admin():
        for name, module, what in (("game.on", "games", "over"), ("drivers.json", "drivers", "halfway")):
            if (STATE / name).exists():
                do(getattr(importlib.import_module(module), what))


def settings(**change):
    data = load(USER / "settings.json", {})
    if change:
        data.update(change)
        save(USER / "settings.json", data)
    return data


def _real(e):
    """Is this what it says it is, and not a door to another place (a link, a Windows junction, a file of the cloud)?"""
    s = e.stat(follow_symlinks=False)
    return not e.is_symlink() and not getattr(s, "st_file_attributes", 0) & 0x400, s


def size_of(path, limit=60000):
    """Bytes of a file or folder. It does not follow links."""
    try:
        s = os.lstat(path)
        if not stat.S_ISDIR(s.st_mode) or getattr(s, "st_file_attributes", 0) & 0x400:
            return s.st_size
    except OSError:
        return 0
    total, seen, todo = 0, 0, [path]
    while todo and seen < limit:
        try:
            with os.scandir(todo.pop()) as it:
                for e in it:
                    seen += 1
                    with contextlib.suppress(OSError):
                        real, s = _real(e)
                        if real and e.is_dir(follow_symlinks=False):
                            todo.append(e.path)
                        elif real:
                            total += s.st_size
        except OSError:
            continue
    return total


def human(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if abs(n) < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") or n >= 100 else f"{n:.1f} {unit}"
        n /= 1024
    return ""


# ------------------------------------------------------------------------------------------------------------ everything can be undone
BORN = 1796083200     # the first of December of 2026: no true date can be earlier than this program
UNDO = {}     # kind → function(data) that puts it back


def undoes(kind):
    def put(f):
        UNDO[kind] = f
        return f
    return put


def _undoer(kind):
    if kind not in UNDO:        # its module was not needed until now
        importlib.import_module(UNDO_IN[kind])
    return UNDO[kind]


AT_START = {"pagefile", "svchost"}       # the adjustments that Windows only looks at when it starts: to put them, and to take them back


def settled(near):
    """What was just put back is on the disk, and not on its way there: the system takes its time to write it. If the light goes out when its note
    is already gone, the change would be there again and nobody would know."""
    if WIN:
        import win
        return win.flush()
    if LINUX:       # only the disks that matter: waiting for all of them would hang with one that does not answer
        run(["sync", "-f", *(["/etc"] if is_admin() else []), str(near)], 120)
    else:
        import fcntl
        with contextlib.suppress(OSError, AttributeError):
            fd = os.open(near, os.O_RDONLY)
            try:
                fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
            finally:
                os.close(fd)
    return None


class Journal:
    """What Kernice changed, with what was there before. The administrator has one and each user another."""

    def __init__(self, path):
        self.path = Path(path)
        self.twin = self.path.with_suffix(".bak")       # the same again: a disk that is failing may lose one of them
        self.again = False      # whether something of what went back needs the PC to be restarted

    def rows(self):
        """What is written. If it cannot be read, nothing is done: it would be written over, and with it the way back."""
        there = False
        for p in (self.path, self.twin):
            try:
                rows = json.loads(p.read_text("utf-8"))         # an empty one is not «nothing was changed»: it is what a power cut leaves
                if isinstance(rows, list) and all(isinstance(r, dict) and r.keys() >= {"id", "t", "key", "kind", "group", "data"} for r in rows):
                    return rows
                there = True
            except FileNotFoundError:
                continue
            except (OSError, ValueError):
                there = True
        if there:
            raise Refused("err.journal")
        return []

    def _write(self, rows):
        save(self.path, rows)
        with contextlib.suppress(OSError):      # its new name too: some disks (btrfs) would keep what is done after this and, with a power cut, lose this
            fd = os.open(self.path if WIN else self.path.parent, os.O_RDWR if WIN else os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        with contextlib.suppress(OSError):
            save(self.twin, rows, False)

    def all(self):
        """To look at it: what cannot be read is as if there was nothing."""
        try:
            return self.rows()
        except Refused:
            return []

    def add(self, key, kind, data, group="boost"):
        """Writes a change down before it is made. Gives its id, or None if it was already written."""
        with lock("undo"):
            rows = self.rows()
            for r in rows:
                if r["kind"] == kind and r["group"] == group and r["data"].get("at") == data.get("at"):     # the first value is the good one: what was there before Kernice
                    if data.get("new") != r["data"].get("new") and not isinstance(data.get("new"), (list, dict)):
                        r["data"].update({k: data[k] for k in ("new", "now") if k in data})
                        self._write(rows)
                    return None
            rows.append({"id": secrets.token_hex(4), "t": int(time.time()), "key": key, "kind": kind, "group": group, "data": data})
            self._write(rows)
            return rows[-1]["id"]

    def drop(self, rid):
        settled(self.path.parent)
        with lock("undo"):
            self._write([r for r in self.rows() if r["id"] != rid])

    def ripe(self, kind, days):
        """The notes of a kind that have waited those days and can go for good. In a PC with a dead battery on the board the date jumps years: a
        date that cannot be true starts to count today, and nothing goes until the time is still up one day after it was first seen to be so."""
        now, out, new = time.time(), [], []
        if days > 0 and now < BORN:
            return []
        with lock("undo"):
            was = self.rows()
            for r in was:
                if r["kind"] != kind or days <= 0:
                    out += [r] if r["kind"] == kind else []
                    new.append(r)
                    continue
                due = r.get("due", 0)
                x = {k: v for k, v in r.items() if k != "due"}
                if not BORN <= r["t"] <= now + 86400:
                    x["t"] = int(now)
                elif now - r["t"] > days * 86400:
                    x["due"] = due if 0 < due <= now else int(now)
                    out += [x] if now - x["due"] > 86400 else []
                new.append(x)
            if new != was:
                self._write(new)
        return out

    def change(self, rid, data):
        with lock("undo"):
            self._write([dict(r, data=data) if r["id"] == rid else r for r in self.rows()])

    def undo(self, group=None, key=None, ids=None):
        """Puts back, last change first. What cannot be put back stays written down. (done, failed)"""
        done, failed = [], []
        for r in reversed(self.rows()):
            if (group and r["group"] != group) or (key and r["key"] != key) or (ids is not None and r["id"] not in ids):
                continue
            if all(x["id"] != r["id"] for x in self.rows()):        # another window put it back meanwhile
                continue
            try:
                over = self._over(r)
                if over:
                    self.change(over["id"], (_under_file if r["kind"] == "file" else _under)(r["data"], over["data"]))
                else:
                    _undoer(r["kind"])(r["data"])
                self.again |= r["group"] == "drivers" or r["key"] in AT_START
                done.append(r["key"])
                self.drop(r["id"])
            except Refused as e:
                failed.append({"key": r["key"], "group": r["group"], "why": e.key, "a": e.args_})
            except Exception as e:   # one that fails does not stop the rest
                failed.append({"key": r["key"], "group": r["group"], "why": str(e)[:200]})
        return done, failed

    def _over(self, r):
        """Another change of the same thing, made after that one and still in force. What there is now is its value: it stays until its turn."""
        rows = self.rows()
        after = rows[next((n for n, x in enumerate(rows) if x["id"] == r["id"]), len(rows)) + 1:] if r["kind"] in ("file", "sys", "reg", "service", "unit", "cmd", "many") else ()
        return next((x for x in after if x["kind"] == r["kind"] and x["data"].get("at") == r["data"].get("at")), None)


def _under(first, later):
    """The later change, going back to what there was before the first one."""
    return {**later, **first, **({"new": later["new"]} if "new" in later else {})}


def _under_file(first, later):
    if first["old"] is None or later["old"] is None or first.get("link") or later.get("link"):
        return {**later, **{k: first[k] for k in ("old", "made", "link") if k in first}}
    now = merged(later["old"], first["old"], raw(later["at"])) if os.path.isfile(later["at"]) else None
    if now is not None:     # only what the first one wrote goes back now
        put_raw(later["at"], now)
    return {**later, "old": first["old"], **({"now": now, "new": summary(now)} if now is not None else {})}


def journal():
    return Journal((STATE if is_admin() else USER) / "undo.json")


def raw(path):
    """A text exactly as it is, with its line endings and whatever is not UTF-8."""
    return Path(path).read_bytes().decode("utf-8", "surrogateescape")


def summary(text):
    return hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest()


def put_raw(path, text, mode=0o644):
    """Whole or not at all, and it keeps the owner and the permissions it had. A new one gets `mode`."""
    path = os.path.realpath(path)
    data, folder = text.encode("utf-8", "surrogateescape"), os.path.dirname(path)
    try:
        was = os.stat(path)
    except FileNotFoundError:
        was = None
    try:
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=".kernice-")
    except OSError:     # nothing new can be made there, only written in what there is
        Path(path).write_bytes(data)
        return
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if not WIN:
            if was:
                os.chown(tmp, was.st_uid, was.st_gid)
                for name in os.listxattr(path) if LINUX else ():        # what SELinux needs to let its program read it
                    with contextlib.suppress(OSError):
                        os.setxattr(tmp, name, os.getxattr(path, name))
            os.chmod(tmp, stat.S_IMODE(was.st_mode) if was else mode)
        try:
            if WIN and was:         # this one keeps its permissions
                import ctypes
                if not ctypes.windll.kernel32.ReplaceFileW(path, tmp, None, 0, None, None):
                    raise OSError(path)
            else:
                os.replace(tmp, path)
        except OSError:     # another program has it open, or it is a place of its own
            Path(path).write_bytes(data)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tmp)


def set_file(key, path, text, group="boost", mode=0o644):
    """Writes a text file, written down first. Where there was a link there is a file of its own until it goes back: what the link leads to is not touched."""
    path = Path(path)
    link = os.readlink(path) if path.is_symlink() else None
    old = raw(path) if path.is_file() else None
    if old == text:
        return
    was = next((r for r in journal().all() if r["kind"] == "file" and r["group"] == group and r["data"]["at"] == str(path)), None)
    if was and old is not None and None not in (was["data"].get("now"), was["data"]["old"]) and summary(old) != was["data"]["new"]:
        mid = merged(was["data"]["now"], was["data"]["old"], old)
        if mid is not None:         # somebody changed something in it since Kernice wrote it: that is theirs, and it is there too when it goes back
            journal().change(was["id"], {**was["data"], "old": mid})
    made = next((str(d) for d in reversed(path.parents) if not d.exists()), None)       # the first folder that has to be made for it
    journal().add(key, "file", {"at": str(path), "old": None if link else old, "new": summary(text), **({"made": made} if made else {}), **({"link": link} if link else {"now": text} if old is not None else {})}, group)
    path.parent.mkdir(parents=True, exist_ok=True)
    if link:
        path.unlink()
    put_raw(path, text, mode)


def unescaped(text):
    """The names of disks as the system writes them: «My\\040Disk» in one place and «My\\x20Disk» in another."""
    return re.sub(r"(?:\\x[0-9A-Fa-f]{2}|\\[0-3][0-7]{2})+", lambda m: bytes(int(x[2:], 16) if x[1] == "x" else int(x[1:], 8) for x in re.findall(r"\\x..|\\\d{3}", m[0])).decode("utf-8", "replace"), text)


def merged(base, one, two):
    """`base` with both changes, line by line. None if they touch the same place."""
    import difflib
    b, edits, out, at, last = base.splitlines(True), set(), [], 0, None
    for text in (one, two):
        o = text.splitlines(True)
        edits |= {(i, j, "".join(o[m:n])) for tag, i, j, m, n in difflib.SequenceMatcher(None, b, o, False).get_opcodes() if tag != "equal"}
    for i, j, new in sorted(edits):
        if i < at or (i, j) == last:
            return None
        out += [*b[at:i], new]
        at, last = j, (i, j)
    return "".join(out + b[at:])


@undoes("file")
def _file(d):
    try:
        now = raw(d["at"]) if not os.path.islink(d["at"]) else None
    except FileNotFoundError:
        now = None
    if d.get("link"):
        if now is not None and summary(now) != d["new"]:
            raise Refused("err.touched", name=os.path.basename(d["at"]))
        with contextlib.suppress(FileNotFoundError):
            os.unlink(d["at"])
        os.symlink(d["link"], d["at"])
    elif d["old"] is None:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(d["at"])
        no_folders(Path(d["at"]).parent, d.get("made"))
    elif now is None or "now" not in d or summary(now) == d["new"]:
        put_raw(d["at"], d["old"])
    elif now != d["old"]:       # it was changed after Kernice: only what Kernice wrote goes back
        text = merged(d["now"], d["old"], now)
        if text is None:
            raise Refused("err.touched", name=os.path.basename(d["at"]))
        put_raw(d["at"], text)


def no_folders(path, made):
    """Takes out the folders that were made for something of Kernice, from the last one up to `made`, as long as they are empty."""
    with contextlib.suppress(OSError):
        while made and (path == Path(made) or Path(made) in path.parents):
            path.rmdir()
            path = path.parent


def set_sys(key, path, value, group="boost"):
    """A value of /proc or /sys. In a list like «always [madvise] never» the old one is what is between brackets."""
    old = read(path)
    if not os.path.exists(path):
        return False
    chosen = re.search(r"\[([^]]+)\]", old)
    old = chosen[1] if chosen else old
    if old == str(value):
        return True
    wrote = journal().add(key, "sys", {"at": str(path), "old": old, "new": str(value)}, group)
    try:
        Path(path).write_text(str(value))
    except OSError:
        if wrote:
            journal().drop(wrote)
        return False
    return True


@undoes("sys")
def _sys(d):
    if os.path.exists(d["at"]):
        Path(d["at"]).write_text(d["old"])


def wish(schema, name, value):
    """The order that leaves a setting of GNOME and those made from it like this. The value it comes with is not written down: what was never touched goes back to being so."""
    at = ["gsettings", "get", schema, name]
    return ["gsettings", "reset", schema, name] if run(at, 10, env={"GSETTINGS_BACKEND": "memory"}) == (0, value + "\n") else ["gsettings", "set", schema, name, value]


@undoes("cmd")
def _cmd(d):
    code, out = run(d["back"], 120)
    if code and not d.get("may_fail"):
        raise OSError(out[-200:])
    if d.get("then"):       # who has to read it again
        run(d["then"], 10)


@undoes("many")
def _many(d):
    said = [run(c, 120) for c in d["back"]]
    bad = [out for code, out in said if code not in (0, 127)]        # 127: the program that has that setting is not there any more
    if bad and not d.get("may_fail"):
        raise OSError(bad[0][-200:])


# ------------------------------------------------------------------------------------------------------------------- jobs and actions
class Ctx:
    """What a job tells while it works."""

    def __init__(self, sink, stop=None):
        self.sink, self.stop, self.got = sink, stop or threading.Event(), {}      # got: what the first part gave, for the second one

    def say(self, key, **a):
        self.sink({"k": key, "a": a})

    def raw(self, text):
        self.sink({"raw": str(text)[:400]})

    def bar(self, x):
        self.sink({"p": round(max(0, min(1, x)), 3)})

    def line(self, text):
        """The output of a long order: percentages move the bar and the rest goes to the details."""
        m = re.search(r"(\d{1,3})(?:[.,]\d+)?\s?%", text)
        if m and int(m[1]) <= 100:
            self.bar(int(m[1]) / 100)
        else:
            self.raw(text)


ACTIONS = {}  # name → {"root": function, "user": function, "first": "user"|"root"}
# Where each one lives. A module is loaded when something of it is asked for and not before: that is why Kernice weighs so little. A test keeps it true.
ACTIONS_IN = {name: module for module, names in {
    "auto": "auto restore undo", "battery": "battery", "box": "box_burn box_keep box_look box_on box_run", "clean": "clean", "clock": "clock", "debloat": "debloat debloat_look", "devices": "dev_fix dev_look",
    "disks": "disk_cancel disk_check disk_repair disk_scan disk_speed disk_tidy", "doctor": "doctor_cpu doctor_look doctor_ram", "drivers": "drivers scan_drivers", "games": "play",
    "genuine": "genuine_look genuine_size", "hands": "hands", "keep": "keep keep_look", "lan": "lan_look lan_name lan_watch", "memory": "sleep squeeze wake", "mend": "mend mend_look", "missing": "missing_fix missing_look", "modes": "mode",
    "net": "net_back net_better net_check net_speed", "offline": "offline_cancel offline_how offline_seen offline_virus offline_want", "optimize": "optimize pause resume", "orphans": "orphans_clean orphans_look",
    "pack": "pack pack_look shrink unpack", "power": "power power_cancel", "remove": "leftovers remove remove_plan sweep watch", "renew": "renew renew_look", "repair": "dumps repair scan_repair", "setup": "uninstall",
    "shield": "guard_decoys guard_fix guard_look guard_scan guard_stop", "shred": "shred shred_free shred_look", "startup": "startup startup_add", "stuck": "stuck_go stuck_look", "tweaks": "boost unboost",
    "undelete": "undelete undelete_look", "wall": "wall"}.items() for name in names.split()}
UNDO_IN = {kind: module for module, kinds in {
    "battery": "battery", "debloat": "appx", "devices": "device", "disks": "chkdsk", "drivers": "driver", "hands": "hands", "missing": "vc", "modes": "nightshift ramp", "net": "dns nmset", "offline": "offline", "orphans": "conffiles", "pack": "smaller", "parcels": "packages", "remove": "quarantine",
    "shield": "asleep cron mp ufw blind", "stuck": "stuck", "tweaks": "boot none unit zram", "wall": "flat wall", "win": "reg service"}.items() for kind in kinds.split()}


def door(name):
    """What an action needs, or None if there is no such action."""
    if name not in ACTIONS and name in ACTIONS_IN:
        importlib.import_module(ACTIONS_IN[name])
    return ACTIONS.get(name)


def action(name, side, first="root"):
    """An order the interface can give: only these, by name, and each one checks what it is given."""
    def put(f):
        ACTIONS.setdefault(name, {"first": first})[side] = f
        return f
    return put


def perform(name, args, ctx):
    """Does an action: its part as administrator (one question for all of it) and its part as the user."""
    a = door(name)
    if a.get("check"):
        a["check"](args)
    out = ctx.got = {}
    for side in (("root", "user") if a["first"] == "root" else ("user", "root")):
        f = a.get(side)
        if not f:
            continue
        need = a.get("need")
        if side == "root" and need and not need(args):
            continue
        if side == "root" and is_admin() and name != "gamemode":
            leftovers()       # who writes the orders as administrator does not go through the other door
        got = f(ctx, args) if side == "user" or is_admin() else as_root(name, args, ctx)
        for k, v in (got or {}).items():
            out[k] = out[k] + v if isinstance(v, (int, float, list)) and type(out.get(k)) is type(v) else v
    return out


def needs_root(name, test):
    ACTIONS[name]["need"] = test


def checks(name, test):
    """What is looked at before the administrator is asked for."""
    ACTIONS[name]["check"] = test


def who():
    """The user this is for, also when an administrator does the work: (uid, gid, home). In Windows it is always the same one."""
    if WIN:
        return 0, 0, HOME
    import pwd
    uid = int(os.environ.get("KERNICE_UID") or os.environ.get("SUDO_UID") or os.environ.get("PKEXEC_UID") or os.getuid())
    p = pwd.getpwuid(uid)
    return uid, p.pw_gid, Path(p.pw_dir)


def order(action_name, args, jid):
    packed = base64.urlsafe_b64encode(json.dumps(args).encode()).decode()
    if len(packed) > 6000:      # a command line has a limit: a long list goes in a file, and its sum here so nobody can change it on the way
        f = USER / "jobs" / f"{jid}.args"
        save(f, packed)
        packed = f"@{hashlib.sha256(packed.encode()).hexdigest()}{f}"
    helper = "/opt/kernice/kernice-root"          # as the policy of the system names it
    head = [helper] if LINUX and ROOT_DIR == INSTALLED and os.path.isfile(helper) else [sys.executable, "-I", "-B", str(APP / "kernice.py"), "root"]
    return [*head, jid, str(0 if WIN else os.getuid()), action_name, packed]


def as_root(name, args, ctx):
    """Starts the administrator's part and follows what it writes in a file that only an administrator can touch."""
    jid = secrets.token_hex(12)
    log, cmd = STATE / "jobs" / f"{jid}.jsonl", order(name, args, jid)
    ring = _bell(jid, True) if WIN else lambda: os.chmod(log, 0o400)
    ctx.say("job.ask")
    try:
        return _follow(name, ctx, log, _start_windows(cmd) if WIN else _start_unix(cmd), ring)
    finally:
        with contextlib.suppress(OSError):
            (USER / "jobs" / f"{jid}.args").unlink()


def _bell(jid, mine=False):
    """In Windows, a signal with the name of the job, for the administrator's part to stop: how to ring it, or how to know if it was rung. In the other
    systems the file of the job is of who asked for it, and the signal is that nobody can write in it any more."""
    import ctypes
    from ctypes import wintypes as w
    k = ctypes.WinDLL("kernel32")
    k.CreateEventW.restype = k.OpenEventW.restype = w.HANDLE
    k.CreateEventW.argtypes, k.OpenEventW.argtypes = [ctypes.c_void_p, w.BOOL, w.BOOL, w.LPCWSTR], [w.DWORD, w.BOOL, w.LPCWSTR]
    k.SetEvent.argtypes, k.WaitForSingleObject.argtypes = [w.HANDLE], [w.HANDLE, w.DWORD]
    name = f"Local\\Kernice-{jid}"
    h = k.CreateEventW(None, True, False, name) if mine else k.OpenEventW(0x100000, False, name)
    return (lambda: k.SetEvent(h)) if mine else lambda: bool(h) and k.WaitForSingleObject(h, 0) == 0


def _listen(rung, stop):
    while not stop.wait(0.5):
        if rung():
            stop.set()


def _follow(name, ctx, log, wait, ring):
    pos, end, told = 0, None, False
    while end is None:
        code = wait(0.3)
        if ctx.stop.is_set() and not told:
            with contextlib.suppress(OSError):      # it has not begun: it is told as soon as it does
                ring()
                told = True
        with contextlib.suppress(OSError):
            with open(log, "rb") as f:
                f.seek(pos)
                data = f.read()
            cut = data.rfind(b"\n") + 1
            pos += cut
            for row in data[:cut].splitlines():
                e = json.loads(row)
                if "end" in e:
                    end = e
                else:
                    ctx.sink(e)
        if end is None and code == 0 and name == "uninstall" and not log.exists():
            return {}      # its own notes went with everything else
        if end is None and code is not None and code != 0 or end is None and code == 0 and not log.exists():
            raise Refused("err.denied" if pos == 0 else "err.stopped")
    if end.get("error"):
        raise Refused(end["error"], **end.get("a", {}))
    return end["end"]


def _start_unix(cmd):
    text = shlex.join(cmd) if hasattr(shlex, "join") else " ".join(map(shlex.quote, cmd))
    if MAC:
        said = text.replace("\\", "\\\\").replace('"', '\\"')
        cmd = ["osascript", "-e", f'do shell script "{said}" with prompt "Kernice" with administrator privileges']
        if sys.stdin and sys.stdin.isatty() and not os.environ.get("KERNICE_WINDOW") or run(["sudo", "-n", "true"], 5)[0] == 0:      # or it needs no password
            cmd = ["sudo", "--", *shlex.split(text)]
    elif (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")) and tool("pkexec"):
        cmd = ["pkexec", *cmd]
    elif tool("sudo"):
        cmd = ["sudo", "--", *cmd]
    else:
        raise Refused("err.noadmin")
    tty = sys.stdin if sys.stdin and sys.stdin.isatty() else subprocess.DEVNULL
    p = subprocess.Popen(cmd, stdin=tty, stdout=subprocess.DEVNULL, stderr=None if cmd[0] == "sudo" else subprocess.DEVNULL)

    born = time.monotonic()

    def wait(seconds):
        try:
            code = p.wait(seconds)
            if cmd[0] == "pkexec" and code == 127 and time.monotonic() - born < 1.5:      # nobody answers so fast: this desktop has nobody to ask for the password
                raise Refused("err.noagent")
            return code
        except subprocess.TimeoutExpired:
            return None
    return wait


def _start_windows(cmd):
    import ctypes
    from ctypes import wintypes as w

    class Info(ctypes.Structure):
        _fields_ = [("cbSize", w.DWORD), ("fMask", w.ULONG), ("hwnd", w.HWND), ("lpVerb", w.LPCWSTR), ("lpFile", w.LPCWSTR),
                    ("lpParameters", w.LPCWSTR), ("lpDirectory", w.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", w.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", w.LPCWSTR), ("hkeyClass", w.HKEY), ("dwHotKey", w.DWORD),
                    ("hIcon", w.HANDLE), ("hProcess", w.HANDLE)]
    i = Info(cbSize=ctypes.sizeof(Info), fMask=0x40 | 0x400, lpVerb="runas", lpFile=cmd[0], lpParameters=subprocess.list2cmdline(cmd[1:]), nShow=0)
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(i)) or not i.hProcess:
        raise Refused("err.denied")
    k = ctypes.windll.kernel32
    k.WaitForSingleObject.argtypes, k.GetExitCodeProcess.argtypes = [w.HANDLE, w.DWORD], [w.HANDLE, ctypes.POINTER(w.DWORD)]

    def wait(seconds):
        if k.WaitForSingleObject(i.hProcess, int(seconds * 1000)):
            return None
        code = w.DWORD()
        k.GetExitCodeProcess(i.hProcess, ctypes.byref(code))
        return code.value
    return wait


def root_main(jid, uid, name, packed):
    """The administrator's side: one action, by name, and out."""
    if not is_admin() or not re.fullmatch(r"[0-9a-f]{24}", jid) or not uid.isdigit() or "root" not in (door(name) or {}):
        return 2
    caller = os.environ.get("PKEXEC_UID") or os.environ.get("SUDO_UID")
    if caller and caller != uid:
        return 2
    os.environ["KERNICE_UID"] = uid
    folder = STATE / "jobs"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.jsonl"):
        with contextlib.suppress(OSError):
            if time.time() - old.stat().st_mtime > 86400:
                old.unlink()
    fd = os.open(folder / f"{jid}.jsonl", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    if not WIN:
        os.fchown(fd, int(uid), -1)
    lock, stop = threading.Lock(), threading.Event()
    threading.Thread(target=_listen, args=(_bell(jid) if WIN else lambda: not os.fstat(fd).st_mode & 0o200, stop), daemon=True).start()

    def sink(e):
        with lock:
            os.write(fd, (json.dumps(e) + "\n").encode())
    try:
        if packed.startswith("@"):
            with open(packed[65:], "rb") as f:
                data = f.read(1 << 24)
            if hashlib.sha256(data).hexdigest() != packed[1:65]:
                raise Refused("err.changed")
            packed = data
        args = json.loads(base64.urlsafe_b64decode(packed))
        if name != "gamemode":
            leftovers()
        sink({"end": door(name)["root"](Ctx(sink, stop), args) or {}})
        return 0
    except Refused as e:
        sink({"end": {}, "error": e.key, "a": e.args_})
    except Exception as e:
        sink({"raw": f"{type(e).__name__}: {e}"})
        sink({"end": {}, "error": "err.failed", "a": {"why": f"{type(e).__name__}: {e}"[:200]}})
    return 0


def open_url(url):
    """Opens an address with what the user has for it."""
    if WIN:
        os.startfile(url)  # noqa: S606 — only https:, steam: and the like: see games.py
    else:
        subprocess.Popen(["open" if MAC else "xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def text(key, lang="en", **a):
    """A sentence, for the terminal and the notifications."""
    book = _book(lang)
    s = book.get(key) or _book("en").get(key) or key
    return re.sub(r"\{(\w+)\}", lambda m: str(a.get(m[1], m[0])), s)


_books = {}


def _book(lang):
    if lang not in _books:
        _books[lang] = load(UI / "lang" / f"{lang}.json", {}) if lang in LANGS else {}
    return _books[lang]


def language():
    """The one chosen in the app; if none, the one of the system; if we do not have it, English."""
    chosen = settings().get("lang")
    if chosen in LANGS:
        return chosen
    if WIN:
        import ctypes
        import locale
        code = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "en")
    elif MAC:
        code = re.sub(r'[\s()"]', "", run(["defaults", "read", "-g", "AppleLanguages"], 5)[1]) or "en"
    else:
        code = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "en"
    code = re.split(r"[_.@,-]", code)[0].lower()
    return code if code in LANGS else "en"
