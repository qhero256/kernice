# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The automatic part: «when this happens, do that». Nothing stays in memory waiting: the scheduler of the system starts Kernice for a
moment every two minutes, and in Linux not even that, because a few lines of shell look first at whether there is a reason.

The rules belong to the administrator (STATE/auto.json) and nobody else can change them. The administrator's half does what needs one
and the user's half what is of the user."""
from __future__ import annotations

import contextlib
import json
import os
import re
import shlex
import sys
import time
from pathlib import Path
from xml.sax.saxutils import escape

import clean
import core
import machine
import memory
from core import APP, INSTALLED, LANGS, LINUX, MAC, ROOT_DIR, STATE, USER, WIN, Ctx, Journal, Refused, action, checks, is_admin, journal, language, load, lock, needs_root, ok, ps, read, run, save, text, tool, who

MIN, HOUR, DAY = 60, 3600, 86400
EVERY = 2 * MIN
# condition → what goes with it: a percentage, an hour, the name of a program or nothing
WHEN = {"ram": "percent", "disk": "percent", "game": "", "app": "app", "battery": "", "day": "hour", "week": "hour", "month": "hour"}
# order → who does it and whether it lasts as long as the condition does
DO = {"squeeze": ("root",), "clean": ("root", "user"), "check": ("user",), "drivers": ("user",), "keep": ("root", "user"), "full": ("root", "while"), "save": ("root", "while"), "sleep": ("user", "while")}
STATES = ("game", "app", "battery")
FIRST = [
    {"id": "ram", "on": True, "when": "ram", "value": 15, "do": "squeeze"},
    {"id": "game", "on": True, "when": "game", "do": "full"},
    {"id": "clean", "on": True, "when": "week", "value": 12, "do": "clean"},
    {"id": "disk", "on": True, "when": "disk", "value": 8, "do": "clean"},
    {"id": "check", "on": True, "when": "day", "value": 12, "do": "check"},
    {"id": "drivers", "on": True, "when": "month", "value": 12, "do": "drivers"},
    {"id": "keep", "on": True, "when": "week", "value": 13, "do": "keep"},
    {"id": "battery", "on": False, "when": "battery", "do": "save"},
]
FILE = STATE / "auto.json"


def rule(r):
    """A rule as it has to be, or nothing."""
    if not isinstance(r, dict) or r.get("when") not in WHEN or r.get("do") not in DO or not re.fullmatch(r"[a-z0-9]{1,16}", str(r.get("id"))):
        return None
    kind, lasts = WHEN[r["when"]], "while" in DO[r["do"]]
    if lasts and r["when"] not in STATES:
        return None      # «at full power every day at 12» has no end
    out = {"id": r["id"], "on": bool(r.get("on")), "when": r["when"], "do": r["do"]}
    if kind in ("percent", "hour"):
        top = 23 if kind == "hour" else 60 if r["when"] == "ram" else 50
        out["value"] = max(0 if kind == "hour" else 2, min(top, int(r.get("value") or 0)))
    elif kind == "app":
        out["value"] = str(r.get("value") or "").strip()[:80]
        if not out["value"]:
            return None
    if r["do"] == "sleep":
        out["names"] = [str(n)[:80] for n in r.get("names", []) if isinstance(n, str)][:20]
        if not out["names"]:
            return None
    return out


def state():
    """What the interface shows."""
    data = load(FILE, {})
    return {"on": bool(data.get("on")), "rules": data.get("rules") or FIRST, "can": ROOT_DIR == INSTALLED, "said": load(USER / "auto-state.json", {}).get("said", [])[-30:] + load(STATE / "auto-state.json", {}).get("said", [])[-30:]}


# ------------------------------------------------------------------------------------------------------------------ in the scheduler
LOOK = """#!/bin/sh
# Kernice: is there a reason to start? This costs nothing; Python, a little.
cd "$1" || exit 0
if [ "$2" = user ] && [ -d /run/user ] && [ ! -d "/run/user/$(id -u)" ]; then exit 0; fi
if [ ! -e watch ]; then
  next= low= boot= was=
  read -r boot 2>/dev/null < /proc/sys/kernel/random/boot_id
  read -r was 2>/dev/null < boot
  touched=
  if [ -e decoys.list ]; then
    while IFS= read -r f; do if [ ! -e "$f" ] || [ "$f" -nt decoys.list ]; then touched=1; fi; done < decoys.list
  fi
  read -r next 2>/dev/null < next
  read -r low 2>/dev/null < low
  total=0 free=0
  while read -r k v _; do
    case $k in MemTotal:) total=$v ;; MemAvailable:) free=$v; break ;; esac
  done < /proc/meminfo
  now=$(date +%s)
  [ -n "$touched" ] || [ "$boot" != "$was" ] || [ "$now" -ge "${next:-0}" ] || [ "${next:-0}" -gt $((now + 4000)) ] || [ $((free * 100)) -lt $((total * ${low:-0})) ] || exit 0
fi
"""
UNIT = """[Unit]
Description=Kernice: automatic ({who})

[Service]
Type=oneshot
{user}ExecStart=/bin/sh {look} {folder} {side}
Nice=19
IOSchedulingClass=idle
TimeoutStartSec=30min
"""
TIMER = """[Unit]
Description=Kernice: automatic ({who})

[Timer]
OnBootSec=3min
OnUnitInactiveSec=2min
AccuracySec=30s

[Install]
WantedBy=timers.target
"""
PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>Label</key><string>{label}</string><key>ProgramArguments</key><array>{args}</array>
<key>StartInterval</key><integer>{every}</integer><key>ProcessType</key><string>Background</string><key>LowPriorityIO</key><true/></dict></plist>
"""
TASK = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task"><RegistrationInfo><Author>Kernice</Author></RegistrationInfo>
<Triggers><TimeTrigger><Repetition><Interval>PT{minutes}M</Interval><StopAtDurationEnd>false</StopAtDurationEnd></Repetition><StartBoundary>2026-01-01T00:00:00</StartBoundary><Enabled>true</Enabled></TimeTrigger></Triggers>
<Principals><Principal id="A"><UserId>{sid}</UserId>{how}</Principal></Principals>
<Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries><StopIfGoingOnBatteries>false</StopIfGoingOnBatteries><AllowHardTerminate>true</AllowHardTerminate><StartWhenAvailable>true</StartWhenAvailable><RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable><Enabled>true</Enabled><Hidden>true</Hidden><ExecutionTimeLimit>PT1H</ExecutionTimeLimit><Priority>7</Priority></Settings>
<Actions Context="A"><Exec><Command>{exe}</Command><Arguments>{args}</Arguments></Exec></Actions></Task>"""
UNITS, CRON = Path("/etc/systemd/system"), Path("/etc/cron.d/kernice-auto")
DAEMON, AGENT = Path("/Library/LaunchDaemons/net.qhero.kernice.plist"), Path("/Library/LaunchAgents/net.qhero.kernice.user.plist")


def _command():
    return [sys.executable, "-I", "-B", str(APP / "kernice.py"), "tick"]


def _schedule(uid, folder, sid):
    """Puts both halves in the scheduler of the system."""
    if WIN:
        exe = Path(sys.executable).with_name("pythonw.exe")
        for name, who_, minutes, how in (("system", "S-1-5-18", 2, "<RunLevel>HighestAvailable</RunLevel>"), ("user", sid, 5, "<LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel>")):
            f = STATE / f"{name}.xml"
            f.write_text(TASK.format(minutes=minutes, sid=who_, how=how, exe=escape(str(exe)), args=escape(f'-I -B "{APP / "kernice.py"}" tick')), "utf-16")
            code, out = run(["schtasks", "/create", "/tn", f"\\Kernice\\{name}", "/xml", f, "/f"], 60)
            f.unlink()
            if code:
                raise Refused("err.failed", why=out[-200:])
        return
    if MAC:
        for f, label, args, every in ((DAEMON, "net.qhero.kernice", _command(), EVERY), (AGENT, "net.qhero.kernice.user", _command(), 5 * MIN)):
            f.write_text(PLIST.format(label=label, every=every, args="".join(f"<string>{escape(a)}</string>" for a in args)))
            os.chmod(f, 0o644)
        ok(["launchctl", "bootstrap", "system", DAEMON], 30)
        ok(["launchctl", "bootstrap", f"gui/{uid}", AGENT], 30)
        return
    import pwd
    name = pwd.getpwuid(uid).pw_name
    look = STATE / "look.sh"
    save(look, LOOK + "exec " + " ".join(f"'{c}'" for c in _command()) + "\n")
    data = os.path.dirname(folder) if uid and folder != os.path.join(pwd.getpwuid(uid).pw_dir, ".local/share/kernice") else ""      # somebody who keeps their things elsewhere

    def quote(text):
        return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'
    rows = [("root", "", str(STATE))] + ([("user", f"User={name}\nEnvironment=XDG_RUNTIME_DIR=/run/user/{uid} DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{uid}/bus\n" + (f"Environment={quote('XDG_DATA_HOME=' + data)}\n" if data else ""), folder)] if uid else [])
    if os.path.isdir("/run/systemd/system"):
        for side, user, at in rows:
            quoted = quote(at).replace("$", "$$")
            (UNITS / f"kernice-{side}.service").write_text(UNIT.format(who=side, user=user, look=look, folder=quoted, side=side))
            (UNITS / f"kernice-{side}.timer").write_text(TIMER.format(who=side))
        run(["systemctl", "daemon-reload"], 30)
        for side, _, _ in rows:
            if not ok(["systemctl", "enable", "--now", f"kernice-{side}.timer"], 30):
                raise Refused("err.failed", why="systemctl enable")
    elif CRON.parent.is_dir():
        if any("\n" in at for _, _, at in rows):
            raise Refused("err.nosched")
        CRON.write_text("".join(_cron("root" if side == "root" else name, look, at, side, data if side == "user" else "") for side, _, at in rows))
    else:
        raise Refused("err.nosched")


def _cron(who, look, at, side, data=""):
    return f"*/2 * * * * {who} {f'XDG_DATA_HOME={shlex.quote(data)} ' if data else ''}/bin/sh {look} {shlex.quote(at)} {side}\n".replace("%", "\\%")       # for cron, a % is the end of the line


def _unschedule():
    if WIN:
        for name in ("system", "user"):
            run(["schtasks", "/delete", "/tn", f"\\Kernice\\{name}", "/f"], 30)
        return
    if MAC:
        run(["launchctl", "bootout", "system/net.qhero.kernice"], 30)
        run(["launchctl", "bootout", f"gui/{who()[0]}/net.qhero.kernice.user"], 30)
        files = [DAEMON, AGENT]
    else:
        files = [CRON, STATE / "look.sh"]
        for side in ("root", "user"):
            if (UNITS / f"kernice-{side}.timer").exists():
                run(["systemctl", "disable", "--now", f"kernice-{side}.timer"], 30)
            files += [UNITS / f"kernice-{side}.timer", UNITS / f"kernice-{side}.service"]
    for f in files:
        with contextlib.suppress(OSError):
            f.unlink()
    if LINUX and os.path.isdir("/run/systemd/system"):
        run(["systemctl", "daemon-reload"], 30)


def _me():
    """What the administrator has to know of the user: where their folder is and, in Windows, who they are."""
    sid = re.search(r"S-1-[\d-]+", run(["whoami", "/user", "/fo", "csv", "/nh"], 15)[1]) if WIN else None
    return {"folder": str(USER), "sid": sid[0] if sid else "", "lang": language()}


@action("auto", "root")
def _set(_ctx, args):
    """Turns it on or off, with these rules."""
    rules = [r for r in map(rule, args.get("rules") or load(FILE, {}).get("rules") or FIRST) if r][:40]
    old, uid = load(FILE, {}), who()[0]
    if not args.get("on"):
        stop()
        if rules != FIRST:
            save(FILE, {"on": False, "rules": rules})
        return {"on": False}
    if ROOT_DIR != INSTALLED:
        raise Refused("err.install")     # an administrator's task must not run a program that anybody could change
    folder, sid = str(args.get("folder", "")), str(args.get("sid", ""))
    if WIN and not re.fullmatch(r"S-1-[\d-]{5,180}", sid) or not os.path.isabs(folder) or re.search(r"[\n\r\0]", folder):
        raise Refused("err.failed", why="user")
    data = {"on": True, "rules": rules, "folder": folder, "sid": sid, "uid": uid, "lang": args.get("lang") if args.get("lang") in LANGS else "en"}
    save(FILE, data)
    _wake_up(STATE, rules, "root")
    if not old.get("on") or any(old.get(k) != data[k] for k in ("folder", "sid", "uid")):
        _unschedule()
        try:
            _schedule(uid, folder, sid)
        except Refused:
            stop()
            raise
    return {"on": True}


def stop():
    """No rule does anything any more, and what one was doing ends."""
    _unschedule()
    with contextlib.suppress(OSError):
        FILE.unlink()
    with lock("tick", 120):
        _finish(load(STATE / "auto-state.json", {}))
    for name in ("auto-state.json", "next", "low", "watch", "boot"):
        with contextlib.suppress(OSError):
            (STATE / name).unlink()


@action("auto", "user")
def _set_user(_ctx, args):
    USER.mkdir(parents=True, exist_ok=True)
    if args.get("on"):
        _wake_up(USER, load(FILE, {}).get("rules", []), "user")
        known(True)
        return {}
    with lock("tick", 60):
        _finish(load(USER / "auto-state.json", {}))
    for name in ("auto-state.json", "next", "low", "watch", "boot"):
        with contextlib.suppress(OSError):
            (USER / name).unlink()
    return {}


def turn(on, rules=None):
    """The arguments of the action, with who asks for it."""
    return {"on": bool(on), "rules": rules, **(_me() if on else {})}


# ------------------------------------------------------------------------------------------------------------------- every two minutes
def _wake_up(folder, rules, side):
    """The three notes the shell reads: below what memory, from what moment, and whether programs have to be looked at."""
    mine = [r for r in rules if r["on"] and side in DO[r["do"]]]
    low = max([r["value"] for r in mine if r["when"] == "ram"] or [0])
    (folder / "low").write_text(f"{low}\n")
    (folder / "next").write_text("0\n")
    _flag(folder / "watch", any(r["when"] in STATES for r in mine))


def _flag(path, on):
    if on:
        path.touch()
    else:
        with contextlib.suppress(OSError):
            path.unlink()


def known(fresh=False):
    """The games of this user, written down so that the administrator's half knows them without looking in anybody's folder."""
    f = USER / "known.json"
    with contextlib.suppress(OSError):
        if not fresh and time.time() - f.stat().st_mtime < DAY:
            return
    import games
    save(f, [{k: g.get(k, "") for k in ("id", "name", "dir", "exe", "exec", "desktop", "shop")} for g in games.games()][:2000])


def _games(folder):
    """Reads that list. It is of the user: only as data, never through a link, and with a limit."""
    try:
        fd = os.open(os.path.join(folder, "known.json"), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
        with os.fdopen(fd, "rb") as f:
            rows = json.loads(f.read(4 << 20))
        keys = ("id", "name", "dir", "exe", "exec", "desktop", "shop")
        return [{k: str(g.get(k) or "") for k in keys} for g in rows if isinstance(g, dict)][:2000]
    except (OSError, ValueError, TypeError):
        return []


def true(r, now, data):
    """Does the condition of a rule hold now? What several rules look at is looked at once."""
    w = r["when"]
    if w == "ram":
        u = now.setdefault("ram", memory.usage())
        return (u["total"] - u["used"]) * 100 < u["total"] * r["value"]
    if w == "disk":
        d = now.setdefault("disk", machine.disk())
        return d["free"] * 100 < d["total"] * r["value"]
    if w == "battery":
        return machine.battery()[1]
    if "rows" not in now:
        now["rows"] = memory.processes()
    if w == "app":
        name = r["value"].lower()
        return any(memory.app_name(p).lower() == name for p in now["rows"])
    import games
    uid = data.get("uid", 0)
    mine = [p for p in now["rows"] if WIN or p["uid"] == uid]
    return any(games.running(g, mine) for g in _games(data.get("folder", "")) if len(g["dir"]) > 3 or g["exe"] or g["exec"])


def due(r, last, t):
    """An hour of the day, once: and if the PC was off at that hour, when it is turned on."""
    every = {"day": DAY, "week": 7 * DAY, "month": 30 * DAY}[r["when"]]
    here = time.localtime(t)
    at = time.mktime((here.tm_year, here.tm_mon, here.tm_mday, r["value"], 0, 0, 0, 0, -1))
    if t < at:
        at -= DAY
    return last < at and t - last >= every - 12 * HOUR


def learn(mem, gain, total):
    """When putting memory aside gives little, there is less and less to put aside: it waits twice as long each time, up to 4 hours."""
    mem["wait"] = 4 * MIN if gain > total * 0.04 else min(4 * HOUR, max(4 * MIN, mem.get("wait", 4 * MIN)) * 2)


def tick():
    """One look, and out."""
    data, root = load(FILE, {}), is_admin()
    if not data.get("on"):
        return
    side, folder = ("root", STATE) if root else ("user", USER)
    if root and not WIN:
        os.environ.setdefault("KERNICE_UID", str(data.get("uid", 0)))
    try:
        with lock("tick", 0):
            _tick(data, side, folder)
    except Refused:
        return      # another one is at it


def _tick(data, side, folder):
    f = folder / "auto-state.json"
    mem, t, now = load(f, {}), time.time(), {}
    rules = [r for r in map(rule, data.get("rules", [])) if r and r["on"] and side in DO[r["do"]]]
    marks, lasting = mem.setdefault("rules", {}), mem.setdefault("lasting", {})
    for m, k in [(m, "last") for m in marks.values()] + [(mem, k) for k in ("hour", "tidy")]:
        if m.get(k, 0) > t + MIN:
            m[k] = 0        # written with the hour wrong: nothing waits for a day that is years away
    if not root_busy():
        for r in rules:
            m = marks.setdefault(r["id"], {})
            try:
                if r["when"] in ("day", "week", "month"):
                    if t < core.BORN:
                        continue        # the PC does not know what day it is yet
                    if "last" not in m:
                        m["last"] = t - {"day": DAY, "week": 7 * DAY, "month": 30 * DAY}[r["when"]] + 13 * HOUR   # the first time, in an hour: not while the PC is starting
                    if due(r, m["last"], t):
                        m["last"] = t
                        save(f, mem)       # written before: if something hangs, it does not come back every two minutes
                        _do(r, mem, data)
                    continue
                holds = true(r, now, data)
                if "while" in DO[r["do"]]:
                    if holds and r["id"] not in lasting:
                        lasting[r["id"]] = {"do": r["do"], "pids": []}
                        save(f, mem)
                        lasting[r["id"]]["pids"] = _begin(r, mem)
                    elif not holds and r["id"] in lasting:
                        _end(lasting.pop(r["id"]))
                elif holds and t - m.get("last", 0) >= m.get("wait", 4 * MIN if r["when"] == "ram" else 6 * HOUR):
                    m["last"] = t
                    save(f, mem)
                    gain = _do(r, mem, data)
                    if r["when"] == "ram":
                        learn(m, gain, memory.usage()["total"])
                    else:
                        m["wait"] = min(7 * DAY, m.get("wait", 6 * HOUR) * 2) if gain < 1 << 28 else 6 * HOUR
                elif not holds:
                    m.pop("wait", None)
            except Refused as e:
                m["wait"] = min(DAY, m.get("wait", 4 * MIN) * 2)
                said(mem, r["id"], e.key)
            except Exception as e:
                m["wait"] = min(DAY, m.get("wait", 4 * MIN) * 2)
                said(mem, r["id"], "err.failed", why=f"{type(e).__name__}: {e}"[:160])
        ids = {r["id"] for r in rules}
        for k in [k for k in lasting if k not in ids]:     # a rule that was turned off in the middle
            _end(lasting.pop(k))
        _chores(side, mem, data, t)
        if t - mem.get("tidy", 0) > DAY:
            mem["tidy"] = t
            _tidy(side, mem, data)
    save(f, mem)
    _flag(folder / "watch", any(r["when"] in STATES for r in rules) or side == "root" and load(STATE / "mode.json", {}).get("mode") == "max")
    if LINUX:
        (folder / "boot").write_text(core.read("/proc/sys/kernel/random/boot_id") + "\n")
        waits = [m["last"] + m["wait"] for m in marks.values() if m.get("wait") and m.get("last")]
        low = [r for r in rules if r["when"] == "ram"]
        still = [r["value"] for r in low if marks.get(r["id"], {}).get("last", 0) + marks.get(r["id"], {}).get("wait", 0) <= time.time()]       # the ones that are not waiting
        (folder / "low").write_text(f"{max(still or [0])}\n")
        (folder / "next").write_text(f"{int(min([time.time() + (10 * MIN if side == 'user' and core.settings().get('battery_tell') else HOUR), *[w for w in waits if w > time.time()]]))}\n")


def _chores(side, mem, data, t):
    """What does not need a rule because the owner asked for it somewhere else: the care of the battery, the hour, the mode, the decoys and who
    is in the network. Each one looks at a small file first, and does nothing if it was never asked for."""
    from disks import boot_id
    lang, here = data.get("lang", "en"), boot_id()
    hour = t - mem.get("hour", 0) >= HOUR - MIN
    if hour:
        mem["hour"] = t

    def one(f):
        try:
            return f()
        except Refused:
            return None
        except Exception as e:      # one that fails does not stop the others, and it is written down
            said(mem, "chores", "err.failed", why=f"{type(e).__name__}: {e}"[:160])
            return None
    core.leftovers(one)
    early = False
    if WIN and side == "root":       # it can come back from the disk («fast startup») or from sleep, and for Windows it is still the same start
        import clock
        import win
        woke = (one(win.asleep) or (0, 0))[1]
        here, early = f"{here}.{woke:.0f}", woke > 0 and clock.uptime() - woke < 300        # the first minutes, Windows may not have written how it came back
    new, mem["boot"] = early or mem.get("boot") != here, here
    if side == "root":
        mem["least"] = min(mem.get("least") or 1 << 60, memory.usage()["used"])
        if new or hour:
            import clock
            one(clock.tick)
        if (STATE / "disk-boot-at.json").exists():
            import disks
            one(disks.settle)
        if new and WIN and (STATE / "offline.json").exists():
            import offline
            one(offline.past)
        limit = load(STATE / "battery.json", {})
        if limit.get("back") or (new or hour) and limit.get("limit", 100) < 100:
            import battery
            one(battery.tick)
        if load(STATE / "mode.json", {}).get("mode") == "max":
            import modes
            why = one(modes.tick)
            if why:
                said(mem, "chores", why)
                notify(why, lang)
        return
    if load(USER / "mode.json", {}).get("mode") == "read":
        import modes
        one(modes.again)
    if load(USER / "decoys.json", {}):
        import shield
        for f in one(shield.alarm) or []:
            said(mem, "chores", "au.decoy", name=os.path.basename(os.path.dirname(f)) or f)
            notify("au.decoy", lang, name=os.path.basename(os.path.dirname(f)) or f)
    if core.settings().get("battery_tell"):
        import battery
        why = one(battery.nudge)
        if why:
            notify(why, lang)
    if not hour:
        return
    if machine.battery()[0]:
        import battery
        one(battery.note)
    if core.settings().get("lan"):
        import lan
        for g in one(lan.guests) or []:
            said(mem, "chores", "au.guest", name=g["said"] or g["name"] or g["maker"] or g["ip"])
            notify("au.guest", lang, name=g["said"] or g["name"] or g["maker"] or g["ip"])


def _tidy(side, mem, data):
    """Once a day: what had a date to go, goes."""
    import games
    import remove
    import stuck
    with contextlib.suppress(Exception):
        remove.expire()
    with contextlib.suppress(Exception):
        stuck.old()
    if side == "user":
        with contextlib.suppress(Exception):
            games.rescue()
            known()
        with contextlib.suppress(Exception):
            import box
            box.empty(72)
        with contextlib.suppress(Exception):
            import keep
            for name in keep.newcomers()[:3]:
                said(mem, "chores", "au.newstart", name=name)
                notify("au.newstart", data.get("lang", "en"), name=name)


def root_busy():
    """A game started from Kernice is being played: that one is in charge."""
    f = STATE / "game.on"
    with contextlib.suppress(OSError):
        if time.time() - f.stat().st_mtime < 30:
            from disks import boot_id
            return read(f) == boot_id()       # a PC that starts again in twenty seconds: that game is over. The light can also leave it empty
    return False


def said(mem, rid, key, **a):
    """What it did, for the page of the automatic part."""
    rows = mem.setdefault("said", [])
    if rows and rows[-1]["rule"] == rid and rows[-1]["k"] == key and key.startswith("err."):
        rows[-1]["t"] = int(time.time())
        return
    rows.append({"t": int(time.time()), "rule": rid, "k": key, "a": a})
    del rows[:-60]


def _do(r, mem, data):
    """An order that is done once. Gives the bytes it won."""
    quiet, lang = Ctx(lambda e: None), data.get("lang", "en")
    if r["do"] == "squeeze":
        if memory.mac_asks():
            return 0        # saying it again frees nothing, and what is being opened takes longer: Safari, 48 s instead of 38 (measured, 1.5 GB)
        got = memory.squeeze(quiet, {})
        said(mem, r["id"], "au.squeezed", size=got["freed"])
        return got["freed"]
    if r["do"] == "clean":
        side = "root" if is_admin() else "user"
        ids = [k for k, p in clean.PLACES.items() if p["side"] == side and p["advised"]]
        freed = clean._clean(side, quiet, {"ids": ids})["freed"]
        said(mem, r["id"], "au.cleaned", size=freed)
        return freed
    if r["do"] == "check":
        import repair
        got = repair.scan(quiet, {})
        old, seen = mem.get("seen"), {f"{e['kind']}|{e.get('code', '')}|{e.get('what', '')}": e["when"] for e in got["events"] if e["family"] not in ("app", "service", "update", "nomem")}
        new = [k for k, when in seen.items() if when > (old or {}).get(k, 0)] if old is not None else []
        bad = [d for d in got["disks"] if d["bad"]]
        mem["seen"] = seen
        said(mem, r["id"], "au.checked", n=len(new) + len(bad))
        if bad and not mem.get("warned"):
            mem["warned"] = True
            notify("au.disk", lang)
        elif new:
            notify("au.new", lang, n=len(new))
        return 0
    if r["do"] == "keep":
        import keep
        got = keep.week(mem.pop("least", None))
        said(mem, r["id"], "au.kept", n=len(got["again"]) + len(got["back"]))
        if got["again"] or got["back"]:
            notify("au.keptnew", lang, n=len(got["again"]) + len(got["back"]))
        for w in got["worse"]:
            notify(w["key"], lang, **{k: core.human(v) if k == "free" else v for k, v in w["a"].items()})
        return 0
    import drivers
    got = drivers.scan(quiet, {})
    n = sum(d.get("state") in ("missing", "wrong", "update") for d in got["devices"])
    said(mem, r["id"], "au.drivers", n=n)
    if n and n != mem.get("drivers"):
        notify("au.newdrivers", lang, n=n)
    mem["drivers"] = n
    return 0


def _begin(r, mem):
    """An order that lasts. Gives the programs it put to sleep, if that is what it does."""
    import games
    said(mem, r["id"], f"au.{r['do']}")
    if r["do"] == "full":
        games.full()
    elif r["do"] == "save":
        saver()
    elif r["do"] == "sleep":
        pids = memory.sleep(r["names"], None, True)
        return pids
    return []


def _end(what):
    if what["do"] == "sleep":
        memory.wake([p for p in what.get("pids", []) if isinstance(p, int) and p > 1])
    elif what["do"] == "full":
        journal().undo("game")
    elif what["do"] == "save":
        journal().undo("save")


def _finish(mem):
    for what in mem.get("lasting", {}).values():
        with contextlib.suppress(Exception):
            _end(what)


def saver(group="save"):
    """On battery: the way of saving that the system itself has."""
    j = journal()
    if LINUX and tool("powerprofilesctl"):
        old = run(["powerprofilesctl", "get"], 10)[1].strip()
        if old and old != "power-saver" and "power-saver" in run(["powerprofilesctl", "list"], 10)[1]:
            j.add(group, "cmd", {"at": "profile", "back": ["powerprofilesctl", "set", old], "may_fail": True}, group)
            run(["powerprofilesctl", "set", "power-saver"], 10)
    elif MAC:
        from tweaks import pmset
        pmset(group, group, [("powermode", "1"), ("lowpowermode", "1")], "b")
    elif WIN:
        plan = "a1841308-3541-4fab-bc81-f71556f20b4a"
        now = re.search(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", run(["powercfg", "/getactivescheme"], 15)[1], re.I)
        if now and now[0].lower() != plan and plan in run(["powercfg", "/list"], 15)[1].lower():
            j.add(group, "cmd", {"at": "plan", "back": ["powercfg", "/setactive", now[0]]}, group)
            run(["powercfg", "/setactive", plan], 15)


def notify(key, lang, **a):
    """A notice of the system. If it cannot be shown, it is in the page all the same."""
    words = text(key, lang, **a)
    if MAC:
        run(["osascript", "-e", "on run a", "-e", 'display notification (item 1 of a) with title "Kernice"', "-e", "end run", words], 15)
    elif WIN:
        ps("""[void][Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]
$x=[Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$t=$x.GetElementsByTagName('text'); [void]$t.Item(0).AppendChild($x.CreateTextNode('Kernice')); [void]$t.Item(1).AppendChild($x.CreateTextNode($env:K_WORDS))
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('Qhero.Kernice').Show([Windows.UI.Notifications.ToastNotification]::new($x))""", 30, K_WORDS=words)
    else:
        _tell(words)


def _tell(words):
    """A notice in Linux, asked to the desktop itself: «notify-send» is not in every PC. Without a session there is nobody to tell."""
    import bus
    notes = "org.freedesktop.Notifications"
    with contextlib.suppress(OSError):
        b = bus.Bus(timeout=3)
        with contextlib.closing(b.sock):
            ask = lambda member, sig="", args=(): b.call(member, sig, args, notes, "/" + notes.replace(".", "/"), notes)
            if "body-markup" in ask("GetCapabilities")[0]:
                words = escape(words)      # «Tom & Jerry»
            ask("Notify", "susssasa{sv}i", ["Kernice", 0, "kernice", "Kernice", words, [], {}, -1])


# --------------------------------------------------------------------------------------------------- what was changed, and putting it back
def history():
    """Each change once, the newest first, with what is needed to say it in words."""
    out = {}
    for side, path in (("root", STATE), ("user", USER)):
        for r in Journal(path / "undo.json").all():
            if r["kind"] == "none" or r["group"] in ("game", "save", "point"):
                continue
            x = out.setdefault((r["group"], r["key"] if r["group"] != "remove" else r["id"]), {"group": r["group"], "key": r["key"], "ids": [], "t": 0, "n": 0, "size": 0, "side": side})
            x["ids"].append(r["id"])
            x["n"] += 1
            x["t"] = max(x["t"], r["t"])
            x["size"] += r["data"].get("size", 0)
            x["side"] = side if x["side"] == side else "both"
            if r["kind"] == "quarantine":
                x["days"] = max(0, 30 - int((time.time() - r["t"]) / DAY))
    return sorted(out.values(), key=lambda x: -x["t"])


def _undo(args):
    ids = [str(i) for i in args.get("ids", [])]
    j = journal()
    was = {r["group"] for r in j.rows() if r["id"] in ids}
    done, failed = j.undo(ids=ids) if ids else ([], [])
    for group in was - {r["group"] for r in j.rows()}:
        _forget(f"{group}.json" for group in {group} & {"mode", "battery"})     # nothing of it is left: it is not put again by itself
    return {"undone": len(done), "failed": failed, "restart": j.again}


@action("undo", "root")
def _undo_root(_ctx, args):
    return _undo(args)


@action("undo", "user")
def _undo_user(_ctx, args):
    return _undo(args)


def _in_root(args):
    ids = set(args.get("ids", []))
    return any(r["id"] in ids for r in Journal(STATE / "undo.json").all())


needs_root("undo", _in_root)


def _forget(names=("mode.json", "battery.json", "paused.json", "keep.json")):
    """The notes of what was on. The journal has already put back what they did."""
    folder = STATE if is_admin() else USER
    for name in names:
        with contextlib.suppress(OSError):
            (folder / name).unlink()


def _restore(ctx, args):
    """Everything as it was before Kernice, the last change first. What the person asked to take out of the PC comes back only if they say so."""
    core.leftovers()
    j = journal()
    rows = [r["id"] for r in j.rows() if args.get("remove") or r["group"] not in ("remove", "stuck")]
    if any(r["kind"] == "appx" for r in j.rows()):
        import debloat
        debloat.SHOP = False
    done, failed = [], []
    for n, i in enumerate(reversed(rows)):
        a, b = j.undo(ids=[i])
        done, failed = done + a, failed + b
        ctx.bar((n + 1) / len(rows))
    _forget()
    return {"undone": len(done), "failed": failed, "restart": j.again}


@action("restore", "root")
def _restore_root(ctx, args):
    ctx.say("un.auto")
    stop()
    ctx.say("un.back")
    r = _restore(ctx, args)
    if not any(f["group"] == "disk" for f in r["failed"]):
        _forget(("disk-boot.json", "disk-boot-at.json", "disk-said.json"))
    return r


@action("restore", "user")
def _restore_user(ctx, args):
    import games
    _set_user(ctx, {"on": False})
    games.rescue()
    memory.awake_all()
    import power
    import shield
    ctx.say("un.back")
    for f in (lambda: shield._decoys(ctx, {"on": False}), power.cancel):      # what is not in the journal: the guard documents and the time to turn off
        with contextlib.suppress(OSError, Refused):
            f()
    return _restore(ctx, args)


def _something(_args):
    return FILE.exists() or bool(Journal(STATE / "undo.json").all())


needs_root("restore", _something)


def _not_playing(_args):
    import games
    if games.NOW:
        raise Refused("err.playing", name=games.NOW["name"])


checks("restore", _not_playing)
