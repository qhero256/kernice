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

NAME, VERSION, REPO = "Kernice", "1.0.0", "qhero256/kernice"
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
    os.environ["PATH"] = "/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin:/usr/local/bin"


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
    full = dict(os.environ, **({} if WIN else {"LC_ALL": "C.UTF-8" if LINUX else "en_US.UTF-8", "LANGUAGE": "C"}), **(env or {}))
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


PS_HEAD = "$ErrorActionPreference='SilentlyContinue';$ProgressPreference='SilentlyContinue';[Console]::OutputEncoding=[Text.Encoding]::UTF8;"


def ps(script, timeout=120, **env):
    """PowerShell. Whatever comes from outside goes in `env`, never inside the script."""
    return run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", PS_HEAD + script], timeout, env=env, enc="utf-8")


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


def save(path, data):
    """Whole or not at all: a power cut never leaves half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, indent=1))
        f.flush()
        os.fsync(f.fileno())
    if not WIN:
        os.chmod(tmp, 0o644 if is_admin() else 0o600)
    os.replace(tmp, path)


_held = threading.RLock()


@contextlib.contextmanager
def lock(name, wait=30):
    """One at a time, also between two Kernices (the one of the window and the automatic one)."""
    folder = STATE if is_admin() else USER
    folder.mkdir(parents=True, exist_ok=True)
    with _held, open(folder / f"{name}.lock", "a+b") as f:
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


def wipe(path, keep_top=True, older=0, base=None):
    """Empties a folder (or deletes a file) and says how many bytes went. It never goes through a link nor out of the folder; what is
    in use, newer than `older` seconds or not ours is left alone."""
    freed, limit, path = 0, time.time() - older, str(path)
    try:
        s = os.lstat(path)
        if stat.S_ISLNK(s.st_mode) or getattr(s, "st_file_attributes", 0) & 0x400:
            return 0
        if not stat.S_ISDIR(s.st_mode):
            if s.st_mtime > limit:
                return 0
            os.unlink(path)
            return s.st_size
        base = base or os.path.realpath(path)
        here = os.path.realpath(path)
        if here != base and not here.startswith(base + os.sep):
            return 0
        entries = list(os.scandir(path))
    except OSError:
        return 0
    for e in entries:
        with contextlib.suppress(OSError):
            real, s = _real(e)
            if real and e.is_dir(follow_symlinks=False):
                freed += wipe(e.path, False, older, base)
            elif s.st_mtime <= limit and (real or e.is_symlink()) and not (WIN and not real):
                os.unlink(e.path)
                freed += s.st_size if real else 0
    if not keep_top:
        with contextlib.suppress(OSError):
            os.rmdir(path)
    return freed


def human(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if abs(n) < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") or n >= 100 else f"{n:.1f} {unit}"
        n /= 1024
    return ""


# ------------------------------------------------------------------------------------------------------------ everything can be undone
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


class Journal:
    """What Kernice changed, with what was there before. The administrator has one and each user another."""

    def __init__(self, path):
        self.path = Path(path)

    def all(self):
        return load(self.path, [])

    def add(self, key, kind, data, group="boost"):
        """Writes a change down before it is made. Gives its id, or None if it was already written."""
        with lock("undo"):
            rows = self.all()
            if not rows and self.path.is_file() and self.path.read_text("utf-8").strip() not in ("", "[]"):
                raise Refused("err.journal")   # it cannot be read: nothing is changed that could not be put back
            if any(r["kind"] == kind and r["group"] == group and r["data"].get("at") == data.get("at") for r in rows):
                return None     # the first value is the good one: what was there before Kernice
            rows.append({"id": secrets.token_hex(4), "t": int(time.time()), "key": key, "kind": kind, "group": group, "data": data})
            save(self.path, rows)
            return rows[-1]["id"]

    def drop(self, rid):
        with lock("undo"):
            save(self.path, [r for r in self.all() if r["id"] != rid])

    def change(self, rid, data):
        with lock("undo"):
            save(self.path, [dict(r, data=data) if r["id"] == rid else r for r in self.all()])

    def undo(self, group=None, key=None, ids=None):
        """Puts back, last change first. What cannot be put back stays written down. (done, failed)"""
        done, failed = [], []
        for r in reversed(self.all()):
            if (group and r["group"] != group) or (key and r["key"] != key) or (ids is not None and r["id"] not in ids):
                continue
            try:
                _undoer(r["kind"])(r["data"])
                done.append(r["key"])
                self.drop(r["id"])
            except Exception as e:   # one that fails does not stop the rest
                failed.append({"key": r["key"], "why": str(e)[:200]})
        return done, failed


def journal():
    return Journal((STATE if is_admin() else USER) / "undo.json")


def raw(path):
    """A text exactly as it is, with its line endings and whatever is not UTF-8."""
    return Path(path).read_bytes().decode("utf-8", "surrogateescape")


def put_raw(path, text):
    Path(path).write_bytes(text.encode("utf-8", "surrogateescape"))


def set_file(key, path, text, group="boost", mode=0o644):
    path = Path(path)
    old = raw(path) if path.is_file() else None
    if old == text:
        return
    now = hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest()
    made = next((str(d) for d in reversed(path.parents) if not d.exists()), None)       # the first folder that has to be made for it
    if not journal().add(key, "file", {"at": str(path), "old": old, "new": now, **({"made": made} if made else {})}, group):
        for r in journal().all():       # written before: what was there at first stays, and what there is now is this
            if r["kind"] == "file" and r["group"] == group and r["data"]["at"] == str(path):
                journal().change(r["id"], {**r["data"], "new": now})
    path.parent.mkdir(parents=True, exist_ok=True)
    put_raw(path, text)
    if not WIN:
        os.chmod(path, mode)


@undoes("file")
def _file(d):
    if d["old"] is None:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(d["at"])
        no_folders(Path(d["at"]).parent, d.get("made"))
    else:
        put_raw(d["at"], d["old"])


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
    try:
        Path(path).write_text(str(value))
    except OSError:
        return False
    journal().add(key, "sys", {"at": str(path), "old": old, "new": str(value)}, group)
    return True


@undoes("sys")
def _sys(d):
    if os.path.exists(d["at"]):
        Path(d["at"]).write_text(d["old"])


@undoes("cmd")
def _cmd(d):
    code, out = run(d["back"], 120)
    if code and not d.get("may_fail"):
        raise OSError(out[-200:])


@undoes("many")
def _many(d):
    for c in d["back"]:
        run(c, 120)


# ------------------------------------------------------------------------------------------------------------------- jobs and actions
class Ctx:
    """What a job tells while it works."""

    def __init__(self, sink, stop=None):
        self.sink, self.stop = sink, stop or threading.Event()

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
    "disks": "disk_cancel disk_check disk_repair disk_scan disk_seen disk_speed disk_tidy", "doctor": "doctor_cpu doctor_look doctor_ram", "drivers": "drivers scan_drivers", "games": "play",
    "genuine": "genuine_look genuine_size", "hands": "hands", "keep": "keep keep_look", "lan": "lan_look lan_name lan_watch", "memory": "sleep squeeze wake", "mend": "mend mend_look", "missing": "missing_fix missing_look", "modes": "mode",
    "net": "net_back net_better net_check net_speed", "offline": "offline_cancel offline_seen offline_virus offline_want", "optimize": "optimize pause resume", "orphans": "orphans_clean orphans_look",
    "pack": "pack pack_look shrink unpack", "power": "power power_cancel", "remove": "leftovers remove remove_plan sweep watch", "renew": "renew renew_look", "repair": "dumps repair scan_repair", "setup": "uninstall",
    "shield": "guard_decoys guard_fix guard_look guard_scan guard_stop", "shred": "shred shred_free shred_look", "startup": "startup startup_add", "stuck": "stuck_go stuck_look", "tweaks": "boost unboost",
    "undelete": "undelete undelete_look", "wall": "wall"}.items() for name in names.split()}
UNDO_IN = {kind: module for module, kinds in {
    "battery": "battery", "debloat": "appx", "devices": "device", "disks": "chkdsk", "drivers": "driver", "hands": "hands", "modes": "nightshift ramp", "net": "dns nmset", "offline": "offline", "orphans": "conffiles", "pack": "smaller", "parcels": "packages", "remove": "quarantine",
    "shield": "asleep mp ufw", "stuck": "stuck", "tweaks": "boot none unit zram", "wall": "wall", "win": "reg service"}.items() for kind in kinds.split()}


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
    out = {}
    for side in (("root", "user") if a["first"] == "root" else ("user", "root")):
        f = a.get(side)
        if not f:
            continue
        need = a.get("need")
        if side == "root" and need and not need(args):
            continue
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
    ctx.say("job.ask")
    try:
        return _follow(name, ctx, log, _start_windows(cmd) if WIN else _start_unix(cmd))
    finally:
        with contextlib.suppress(OSError):
            (USER / "jobs" / f"{jid}.args").unlink()


def _follow(name, ctx, log, wait):
    pos, end = 0, None
    while end is None:
        code = wait(0.3)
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

    def wait(seconds):
        try:
            return p.wait(seconds)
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
    lock = threading.Lock()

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
        sink({"end": door(name)["root"](Ctx(sink), args) or {}})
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
