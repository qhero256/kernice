# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""What is done better before the system starts: nothing is open, nothing is in use. One list, one restart, and a report on coming back.

Each system has an official door for this and only that one is used. Linux: the offline updates of systemd (the same way Fedora and GNOME
update), for one single start: the first thing done is to take the order away, so a failure can never leave the PC going round. Windows: its
own work before the session (moving files, checking disks), its memory test and its repair menu, each for one start. In macOS there is no
such door, and what is needed from outside is done from Recovery."""
from __future__ import annotations

import contextlib
import os
import re
import shutil
import sys
import time
from pathlib import Path

import core
from core import APP, LINUX, STATE, WIN, Refused, action, journal, load, needs_root, ok, run, save, tool, undoes

QUEUE, REPORT = STATE / "offline.json", STATE / "offline-report.json"
UNIT, LINK = Path("/etc/systemd/system/kernice-offline.service"), Path("/etc/systemd/system/system-update.target.wants/kernice-offline.service")
DOORS = (Path("/system-update"), Path("/etc/system-update"))
TEXT = """# Kernice: one single start, asked for by the person. It takes itself away as soon as it begins.
[Unit]
Description=Kernice
DefaultDependencies=no
Requires=sysinit.target
After=sysinit.target system-update-pre.target
Before=system-update.target shutdown.target
FailureAction=reboot
SuccessAction=reboot

[Service]
Type=oneshot
ExecStart={python} -I -B "{app}/kernice.py" offline
ExecStopPost=-/bin/sh -c 'for f in /system-update /etc/system-update; do [ "$$(readlink $$f)" = "{state}" ] && rm -f $$f; done'
StandardInput=tty-force
StandardOutput=tty
StandardError=journal
TTYPath=/dev/tty1
TTYReset=yes
TimeoutStartSec=12h
"""


def can():
    """Whether this PC has the door."""
    if WIN:
        return True
    return LINUX and os.path.isdir("/run/systemd/system") and bool(tool("systemctl")) and (os.path.exists("/usr/lib/systemd/system/system-update.target") or os.path.exists("/lib/systemd/system/system-update.target"))


# --------------------------------------------------------------------------------------------------------------------------- the list
def offers():
    """What can be done before the start in this PC, and if it is worth it now: [{name, now, min}]."""
    out = []
    if WIN:
        out = [{"name": "memory", "min": 20}, {"name": "menu", "min": 5}]
        if (core.PROGRAMS / "Windows Defender").is_dir():
            out.append({"name": "virus", "min": 15})
    elif can():
        import repair
        out = [{"name": n, "min": r["min"] + 1, "now": bool(r["need"] and r["need"]())} for n, r in repair.REPAIRS.items() if n == "packages"]
        out += [{"name": "memory", "min": 15}]
        out += [{"name": "disk", "min": 30, "part": p["id"], "at": p["at"], "size": p["size"]} for p in _loose()]
    waiting = {w["name"] for w in waits()}
    return [{"now": False, **o, "on": o["name"] in waiting} for o in out]


def _loose():
    """The parts with files of Linux that are in use now and before the start can be let go: never the one of the system."""
    import disks
    return [p for d in disks.listing() if d["state"] != "bad" and not d["failing"] for p in d["parts"] if p["fs"].startswith("ext") and p["at"] not in ("", "/", "/usr", "/var", "/boot")]


def waits():
    """What is waiting for the next start: ours and what Windows has to do because Kernice asked for it."""
    out = load(QUEUE, [])
    if WIN and out:
        import disks
        here = disks.boot_id()
        out = [{"name": r["name"]} for r in out if r.get("boot") == here]      # Windows takes its own orders away when it starts: ours is only the note
    if (WIN or (STATE / "stuck.json").exists()) and not any(r["name"] == "stuck" for r in out):
        import stuck
        if stuck.waiting():
            out = [*out, {"name": "stuck"}]
    if (STATE / "disk-boot.json").exists():
        import disks
        out = [*out, *({"name": "check", "part": p} for p in disks.pending())]
    return out


def want(name, **a):
    """Puts a job in the list. False if this PC has no door, or if the system has its own update waiting."""
    if not LINUX or core.ROOT_DIR != core.INSTALLED or not can():       # what starts before the system can only be in a folder that nobody else can write
        return False
    if any(os.path.lexists(d) and not _ours(d) for d in DOORS):
        return False
    rows = [r for r in load(QUEUE, []) if r != {"name": name, **a}]
    save(QUEUE, [*rows, {"name": name, **a}])
    save(STATE / "offline-lang.json", _language())
    if not any(r["kind"] == "offline" for r in journal().all()):
        journal().add("of.waits", "offline", {"at": "start"}, "offline")
    UNIT.write_text(TEXT.format(python=sys.executable, app=APP, state=STATE), "utf-8")
    LINK.parent.mkdir(parents=True, exist_ok=True)
    if not LINK.is_symlink():
        LINK.symlink_to(UNIT)
    run(["systemctl", "daemon-reload"], 60)
    for d in DOORS:
        if _ours(d):
            return True
        with contextlib.suppress(OSError):      # the first one cannot be made where the system is sealed
            d.symlink_to(STATE)
            return True
    forget()
    return False


def _ours(door):
    return door.is_symlink() and os.readlink(door) == str(STATE)


def _language():
    """The one of the person: this runs as administrator, who has not chosen any."""
    try:
        got = load(core.who()[2] / ".local/share/kernice/settings.json", {}).get("lang") if LINUX else None
    except (KeyError, OSError):
        got = None
    said = [got or "", os.environ.get("LANG", ""), *(core.read(f).partition("LANG=")[2].strip('"\n ') for f in ("/etc/default/locale", "/etc/locale.conf"))]
    return next((c for c in (re.split(r"[_.@-]", s)[0] for s in said) if c in core.LANGS), "en")        # «C» is the language of nobody: the next one is asked


def forget(queue=True):
    """Takes the order away: the next start is a normal one."""
    if WIN and waits_for_windows():
        run(["bcdedit", "/deletevalue", "{bootmgr}", "bootsequence"], 30)
    for d in DOORS:
        with contextlib.suppress(OSError):
            if _ours(d):
                d.unlink()
    for f in (LINK, UNIT):
        with contextlib.suppress(OSError):
            f.unlink()
    if queue:
        with contextlib.suppress(OSError):
            QUEUE.unlink()
    for r in journal().all():
        if r["kind"] == "offline":
            journal().drop(r["id"])


def waits_for_windows():
    return any(w["name"] in ("memory", "menu") for w in waits())


def past():
    """The start already happened: the note goes away, and with it the row in what can be undone."""
    if WIN and load(QUEUE, []) and not waits_for_windows():
        forget()


@undoes("offline")
def _undo(_d):
    forget()


@action("offline_want", "root")
def _want(_ctx, args):
    """{names, part}: leaves it ready. Nothing happens until the PC is restarted."""
    good = {o["name"]: o for o in offers()}
    names = [n for n in args.get("names", []) if n in good and n != "virus"]      # that one restarts by itself: offline_virus
    if not names:
        raise Refused("err.unknown")
    if WIN:
        import disks
        for n in names[:1]:      # Windows keeps only one order for the next start
            if n == "memory":      # the memory test of Windows, for one start
                _bcd("{memdiag}")
            elif n == "menu":      # its repair menu, for one start
                code, text = run([str(core.SYS32 / "reagentc.exe"), "/boottore"], 60)
                if code:
                    raise Refused("err.failed", why=text[-160:])
        save(QUEUE, [{"name": names[0], "boot": disks.boot_id()}])
        if not any(r["kind"] == "offline" for r in journal().all()):
            journal().add("of.waits", "offline", {"at": "start"}, "offline")
        return {"waits": names[:1]}
    parts = {o.get("part") for o in offers() if o["name"] == "disk"}
    for n in names:
        a = {"part": args.get("part")} if n == "disk" and args.get("part") in parts else {}
        if n == "disk" and not a:
            raise Refused("err.nodisk")
        if not want(n, **a):
            raise Refused("err.nodoor")
    return {"waits": names}


def _bcd(entry):
    code, text = run(["bcdedit", "/bootsequence", entry], 30)
    if code:
        raise Refused("err.failed", why=text[-160:])


@action("offline_cancel", "root")
def cancel(_ctx, _args):
    import stuck
    stuck.call_off()
    forget()
    return {}


@action("offline_virus", "root")
def _virus(_ctx, _args):
    """Microsoft's own scan before the start. It restarts the PC by itself, a minute later."""
    if not WIN:
        raise Refused("err.nodoor")
    code, text = core.ps("Start-MpWDOScan -ErrorAction Stop", 300)
    if code:
        raise Refused("err.failed", why=text[-160:])
    return {"restart": True}


for _n in ("offline_want", "offline_cancel", "offline_virus"):
    needs_root(_n, lambda _a: True)


# ------------------------------------------------------------------------------------------------------------------ before the start
class Screen:
    """What is seen on the screen: big, calm and in the language of the person, with nothing more than what every console knows how to paint."""

    def __init__(self, lang, total):
        self.lang = lang if lang in ("en", "es", "pt", "fr", "it", "de", "ru") else "en"      # the console has no letters for the rest
        self.n, self.total, self.name, self.x, self.last, self.log = 0, total, "", 0.0, 0.0, []
        self.wide, self.high = shutil.get_terminal_size((80, 25))

    def t(self, key, **a):
        return core.text(key, self.lang, **a)

    def step(self, key):
        self.n, self.name, self.x = self.n + 1, self.t(key), 0.0
        self.paint(True)

    def sink(self, e):
        if "p" in e:
            self.x = e["p"]
        if "raw" in e:
            self.log.append(e["raw"])
        self.paint("k" in e)

    def paint(self, now=False):
        if not now and time.time() - self.last < 0.5:
            return
        self.last = time.time()
        bar = min(50, self.wide - 10)
        full = round(bar * self.x)
        rows = ["\x1b[1;36mK E R N I C E\x1b[0;37;44m", "", self.t("of.title"), "", f"{self.n} / {self.total}   \x1b[1;37m{self.name}\x1b[0;37;44m", "", f"\x1b[1;36m{'█' * full}\x1b[0;37;44m{'·' * (bar - full)}", f"{round(self.x * 100)} %", "",
                self.t("of.stay"), self.t("of.keys")]
        top = max(1, (self.high - len(rows)) // 2)
        out = ["\x1b[?25l\x1b[0;37;44m\x1b[2J" if now else "\x1b[0;37;44m"]
        for i, r in enumerate(rows):
            plain = re.sub(r"\x1b\[[\d;]*m", "", r)
            out.append(f"\x1b[{top + i};1H\x1b[2K{' ' * max(0, (self.wide - len(plain)) // 2)}{r}")
        with contextlib.suppress(OSError):
            sys.stdout.write("".join(out))
            sys.stdout.flush()


def main():
    """The part that the system calls before it starts. Whatever happens, the PC ends up starting as always."""
    if not LINUX or not core.is_admin() or not any(_ours(d) for d in DOORS):
        return 0
    rows, lang, began = load(QUEUE, []), load(STATE / "offline-lang.json", "en"), time.time()
    forget()      # first of all: if the light goes now, the next start is a normal one
    run(["sync"], 60)
    run(["plymouth", "quit"], 10)
    run(["chvt", "1"], 5)
    s = Screen(lang, len(rows))
    ctx, out = core.Ctx(s.sink), []
    for r in rows:
        s.log = []
        s.step(f"of.{r['name']}")
        try:
            out.append({**r, "ok": True, **(_do(ctx, r) or {})})
        except Refused as e:
            out.append({**r, "ok": False, "error": e.key, "a": e.args_})
        except Exception as e:      # one that fails does not take the others with it
            out.append({**r, "ok": False, "error": "err.failed", "a": {"why": f"{type(e).__name__}: {e}"[:200]}})
        out[-1]["said"] = "\n".join(s.log)[-1500:]
        save(REPORT, {"t": began, "took": round(time.time() - began), "jobs": out})
    s.name, s.x = s.t("of.end"), 1.0
    s.paint(True)
    run(["sync"], 120)
    return 0


def _do(ctx, r):
    name = r["name"]
    if name == "stuck":
        import stuck
        return {"gone": stuck.at_boot()}
    if name == "packages":
        import repair
        return repair.REPAIRS[name]["do"](ctx)
    if name == "memory":
        import doctor
        return doctor.ram(ctx, 0.85, 3)
    if name == "disk":
        import disks
        _d, p = disks.part(r["part"])
        at = p["at"]
        if at and not ok(["umount", at], 60):
            raise Refused("err.inuse", name=at)
        got = core.door("disk_repair")["root"](ctx, {"part": r["part"], "deep": True, "copied": True})
        return got
    return {}


# ------------------------------------------------------------------------------------------------------------------------- the report
def report():
    """What was done in the last start, until it is seen."""
    out = load(REPORT, {})
    if out.get("t", 0) <= load(core.USER / "seen-offline.json", 0.0):
        out = None
    if WIN and not out:
        rows = core.psj("Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-MemoryDiagnostics-Results';StartTime=(Get-Date).AddDays(-2)} -MaxEvents 1 | ForEach-Object { [pscustomobject]@{I=$_.Id;T=[DateTimeOffset]::new($_.TimeCreated).ToUnixTimeSeconds()} }", 30)
        if rows and rows[0]["T"] > load(core.USER / "seen-memory.json", 0.0):
            out = {"t": rows[0]["T"], "took": 0, "jobs": [{"name": "memory", "ok": True, "bad": 0 if rows[0]["I"] in (1101, 1201) else 1}]}
    if (STATE / "disk-boot-at.json").exists() or (STATE / "disk-said.json").exists():
        import disks
        disk = disks.after_start()
        if disk and disk["t"] > load(core.USER / "seen-disk.json", 0.0):
            out = {"took": 0, **(out or {}), "t": max(disk["t"], (out or {}).get("t", 0)), "jobs": [*(out or {}).get("jobs", []), *({"name": "check", "part": p, "ok": x == "well", "how": x} for p, x in disk["how"].items())]}
    return out


@action("offline_seen", "root")
@action("offline_how", "root")
def _settle(ctx, _args):
    """Looks at how the disks that were checked in the last start are now."""
    import disks
    disks.settle(ctx)
    return {}


@action("offline_seen", "user")
def _seen(_ctx, _args):
    save(core.USER / "seen-disk.json", time.time())
    save(core.USER / "seen-memory.json", time.time())
    save(core.USER / "seen-offline.json", float(load(REPORT, {}).get("t", 0)))
    return {}


def _unsettled(_args):
    import disks
    return (STATE / "disk-boot-at.json").exists() and not disks.settled()


needs_root("offline_seen", _unsettled)
