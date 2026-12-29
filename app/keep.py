# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""So that the PC does not get slow again with time. Once a week it does three things:

· If the system was updated since the last look, it does again the improvements that the update took back. If something changed and there was
  no update, it was probably the owner: it is not touched, it is shown, and the owner says.
· It measures the PC (memory at rest, how long it takes to start, free space, programs that start with it) and compares it with how it was.
· It says once that a program has put itself to start with the PC.

Nothing is waiting in memory for this: it is one more rule of the automatic part."""
from __future__ import annotations

import contextlib
import hashlib
import re
import statistics
import time

import machine
import memory
from core import LINUX, MAC, STATE, USER, WIN, Ctx, Journal, Refused, action, is_admin, load, needs_root, psj, raw, read, run, save

if WIN:
    import win

WEEKS = 60      # a bit more than a year
TIMES = {"ram": 1.3, "boot": 1.4}       # from here on it is slower for real, not a bad day
SPACE = 0.10


def _file(side=None):
    return (STATE if (side or ("root" if is_admin() else "user")) == "root" else USER) / "keep.json"


def version():
    """What changes when the system is updated by a big or a monthly update."""
    if WIN:
        at = r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion"
        return f"{win.get(at, 'CurrentBuild', '')}.{win.get(at, 'UBR', '')}"
    if MAC:
        return run(["sw_vers", "-buildVersion"], 10)[1].strip()
    about = read("/etc/os-release")
    return " ".join(m[1].strip('"') for m in re.finditer(r"^(?:ID|VERSION_ID|BUILD_ID)=(.*)$", about, re.M))


# ------------------------------------------------------------------------------------------------------- is it still as it was left?
def differs(row):
    """Is what Kernice put here not there any more? Only what can be told for sure; what is set again at each start does not count."""
    d, kind = row["data"], row["kind"]
    if kind == "file" and "new" in d:
        try:
            return hashlib.sha256(raw(d["at"]).encode("utf-8", "surrogateescape")).hexdigest() != d["new"]
        except FileNotFoundError:
            return True
        except OSError:
            return False        # it cannot be read from here: the administrator's half will say
    if kind == "unit":
        c = ["systemctl", *(["--user"] if d["user"] else [])]
        now = run([*c, "is-enabled", d["at"]], 10)[1].strip().split("\n")[0]
        return now in ("enabled", "static", "disabled") if d.get("mask") else bool(d["enabled"]) and now == "enabled"
    if WIN and kind == "reg":
        now = win.get(d["path"], d["name"])
        return (now.hex() if isinstance(now, bytes) else now) != d.get("new")
    if WIN and kind == "service":
        now = win.service(d["at"])
        return now is not None and now != d["new"]
    if WIN and kind == "cmd" and d["back"][:1] == ["schtasks"] and "/ENABLE" in d["back"]:
        code, xml = run(["schtasks", "/Query", "/TN", d["at"], "/XML"], 20)
        return not code and not re.search(r"<Settings>.*?<Enabled>false</Enabled>", xml, re.S)
    return False


def changed(side):
    """The improvements of that half that are not as they were left: {key: [what]}."""
    import modes
    import tweaks
    if modes.state()["mode"] != "even" or (STATE / "game.on").exists():
        return {}       # a mode or a game has its own values for a while
    out = {}
    for r in Journal((STATE if side == "root" else USER) / "undo.json").all():
        if r["group"] == "boost" and r["key"] in tweaks.TWEAKS and tweaks.TWEAKS[r["key"]]["side"] == side and differs(r):
            out.setdefault(r["key"], []).append(r["data"].get("at", ""))
    return out


# ----------------------------------------------------------------------------------------------------------------------- measuring
def boot_seconds():
    """How long this PC takes to start, or None. Without the time of the maker's logo nor what someone takes to type a password in the menu."""
    if LINUX:
        said = run(["systemd-analyze", "time"], 15)[1]
        parts = re.findall(r"((?:\d+min )?[\d.]+m?s) \((kernel|userspace)\)", said)
        total = sum(int((re.match(r"(\d+)min", t) or [0, 0])[1]) * 60 + float(re.search(r"([\d.]+)(m?)s$", t)[1]) / (1000 if t.endswith("ms") else 1) for t, _ in parts)
        return round(total, 1) or None
    if WIN and is_admin():
        rows = psj("""Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-Diagnostics-Performance/Operational';Id=100} -MaxEvents 5 -ErrorAction SilentlyContinue |
ForEach-Object { $x=[xml]$_.ToXml(); [pscustomobject]@{Ms=[int64](($x.Event.EventData.Data | Where-Object { $_.Name -eq 'BootTime' }).'#text')} }""", 60)
        times = [r["Ms"] / 1000 for r in rows if r.get("Ms")]
        return round(statistics.median(times), 1) if times else None
    return None


def measure(least=None):
    """How the PC is now. «least» is the least memory in use since the last week: that is how it is at rest."""
    use, disk = memory.usage(), machine.disk()
    return {"t": int(time.time()), "total": use["total"], "ram": min(use["used"], least or use["used"]), "boot": boot_seconds(), "free": disk["free"], "disk": disk["total"]}


def slower(weeks):
    """What got worse for real: the last two weeks against the first ones. [{key, a}]"""
    out = []
    if not weeks:
        return out
    now = weeks[-1]
    same = [w for w in weeks if abs(w["total"] - now["total"]) < 0.05 * now["total"]]        # with more memory fitted, it is another PC
    if len(same) >= 5:
        for k, top in TIMES.items():
            first, last = [w[k] for w in same[:3] if w.get(k)], [w[k] for w in same[-2:] if w.get(k)]
            if first and len(last) == 2 and min(last) > statistics.median(first) * top:
                out.append({"key": f"kp.{k}", "a": {"n": round(100 * (statistics.median(last) / statistics.median(first) - 1))}})
    if now["free"] < SPACE * now["disk"]:
        out.append({"key": "kp.disk", "a": {"free": now["free"]}})
    return out


# ------------------------------------------------------------------------------------------------------------------- what starts alone
def newcomers():
    """What began to start with the PC since the last look. The first time everything is known."""
    import startup
    f = USER / "keep.json"
    mem = load(f, {})
    now = {s["id"]: s["name"] for s in startup.listing() if s["on"]}
    old = mem.get("starts")
    save(f, {**mem, "starts": sorted(set(now) | set(old or []))})
    return [] if old is None else sorted({n for i, n in now.items() if i not in old}, key=str.lower)


# --------------------------------------------------------------------------------------------------------------------- the weekly look
def week(least=None):
    """{again: [improvements done again], back: [apps taken out again], worse: [{key, a}]}. Each half does its own."""
    import tweaks
    side, f = "root" if is_admin() else "user", _file()
    mem, v, out = load(f, {}), version(), {"again": [], "back": [], "worse": []}
    updated = bool(mem.get("version")) and v != mem["version"]
    if updated:
        ids = [k for k in changed(side) if k not in mem.get("left", [])]
        if ids:
            got = tweaks._apply(side, Ctx(lambda e: None), {"ids": ids})
            out["again"] = [i for i in ids if i not in {x["id"] for x in got["failed"]}]
    with contextlib.suppress(Refused, OSError):
        import wall
        side == "root" and wall.again()
    if side == "root":
        with contextlib.suppress(Refused, OSError):
            import shield
            shield.fresh()
    elif WIN:
        import debloat
        out["back"] = debloat.again(updated)
    mem = load(f, {})       # «newcomers» writes here too
    mem["version"] = v
    if side == "root":
        mem["weeks"] = [*mem.get("weeks", []), measure(least)][-WEEKS:]
        now = slower(mem["weeks"])
        out["worse"] = [w for w in now if w["key"] not in mem.get("told", [])]      # each thing is said once, until it is well again
        mem["told"] = [w["key"] for w in now]
    save(f, mem)
    return out


# ------------------------------------------------------------------------------------------------------------------------- the actions
@action("keep_look", "user")
def look(ctx, _args):
    """{weeks, first, now, worse, changed: [{id, side}], left}"""
    ctx.say("kp.looking")
    mine, theirs = load(USER / "keep.json", {}), load(STATE / "keep.json", {})
    left, weeks = set(mine.get("left", []) + theirs.get("left", [])), theirs.get("weeks", [])
    rows = [{"id": k, "side": side} for side in ("root", "user") for k in changed(side) if k not in left]
    return {"weeks": weeks, "first": weeks[0] if weeks else None, "now": measure(), "worse": slower(weeks), "changed": rows, "left": sorted(left)}


def _part(side, ctx, args):
    """{again: [ids], leave: [ids]}: to do them again, or to leave them as the owner put them."""
    import tweaks
    mine = [k for k, t in tweaks.TWEAKS.items() if t["side"] == side]
    again, leave = [k for k in args.get("again", []) if k in mine], [k for k in args.get("leave", []) if k in mine]
    out = tweaks._apply(side, ctx, {"ids": again}) if again else {"done": [], "already": [], "failed": []}
    f = _file(side)
    mem = load(f, {})
    kept = (set(mem.get("left", [])) | set(leave)) - set(again)
    if kept or "left" in mem:
        save(f, {**mem, "left": sorted(kept)})
    return {"done": again if not out["failed"] else [k for k in again if k not in {x["id"] for x in out["failed"]}], "failed": out["failed"]}


@action("keep", "root")
def _keep_root(ctx, args):
    return _part("root", ctx, args)


@action("keep", "user")
def _keep_user(ctx, args):
    return _part("user", ctx, args)


def _in_root(args):
    import tweaks
    return any(k in tweaks.TWEAKS and tweaks.TWEAKS[k]["side"] == "root" for w in ("again", "leave") for k in args.get(w, []))


needs_root("keep", _in_root)
