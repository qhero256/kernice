# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The big button: settings, start, cleaning, memory and the automatic part, asking for the administrator once for all of it."""
from __future__ import annotations

import auto
import clean
import memory
import startup
import tweaks
from core import STATE, USER, Ctx, Refused, action, checks, journal, load, needs_root, save


def plan(everything=False):
    """What the button would do on this PC now, to show it before doing it."""
    rows = [t for t in tweaks.listing() if not t["on"] and (t["advised"] or everything and t["level"] < 3)]
    places = [c for c in clean.listing() if c["advised"]]
    slow = [s for s in startup.listing() if s["on"] and not s["needed"] and s["ram"] > 40 << 20]
    return {"boost": [t["id"] for t in rows], "clean": [c["id"] for c in places], "size": sum(c["size"] for c in places), "startup": [{k: s[k] for k in ("id", "name", "ram")} for s in slow],
            "restart": any(t["restart"] for t in rows)}


def _part(ctx, a, b):
    """A piece of the bar for each step."""
    def sink(e):
        ctx.sink({"p": round(a + (b - a) * e["p"], 3)} if "p" in e else e)
    return Ctx(sink, ctx.stop)


def _side(side, ctx, args):
    out = {}
    before = memory.usage()
    got = tweaks._apply(side, _part(ctx, 0, 0.4), {"ids": args.get("boost", [])})
    out.update(got)
    for i in args.get("startup", [])[:100]:
        ctx.say("op.startup")
        try:
            startup._set(side, {"id": i, "on": False})
        except Exception as e:
            out["failed"].append({"id": "startup", "why": str(e)[:160]})
    out["space"] = clean._clean(side, _part(ctx, 0.4, 0.8), {"ids": args.get("clean", [])})["freed"]
    if side == "root":
        try:
            memory.squeeze(_part(ctx, 0.8, 0.98), {"deep": args.get("deep")})
        except Exception as e:     # no room to put anything aside: the rest is done all the same
            ctx.raw(e)
        out["before"], out["after"] = before, memory.usage()
        if args.get("auto"):
            ctx.say("op.auto")
            auto._set(ctx, args["auto"])
    elif args.get("auto"):
        auto._set_user(ctx, args["auto"])
    ctx.bar(1)
    return out


@action("optimize", "root")
def _root(ctx, args):
    return _side("root", ctx, args)


@action("optimize", "user")
def _user(ctx, args):
    return _side("user", ctx, args)


needs_root("optimize", lambda _args: True)


# ------------------------------------------------------------------------------------------------------ turning it off for a while
def _paused(side):
    return (STATE if side == "root" else USER) / "paused.json"


def paused():
    """Is the optimisation waiting to be turned on again?"""
    return any(load(_paused(s), {}).get("ids") for s in ("root", "user"))


def _pause(side, ctx):
    """Everything as it was, remembering what there was so that one click brings it back."""
    ids = list(dict.fromkeys(r["key"] for r in journal().all() if r["group"] == "boost" and r["key"] in tweaks.TWEAKS))
    f, old = _paused(side), load(_paused(side), {})
    on = side == "root" and bool(load(auto.FILE, {}).get("on"))
    if ids or on:
        save(f, {"ids": list(dict.fromkeys([*old.get("ids", []), *ids])), "auto": on or old.get("auto", False)})
    if side == "user" or on:
        (auto._set if side == "root" else auto._set_user)(ctx, {"on": False})
    done, failed = journal().undo("boost")
    return {"done": done, "failed": failed}


def _resume(side, ctx, args):
    f = _paused(side)
    mem = load(f, {})
    out = tweaks._apply(side, _part(ctx, 0, 0.9), {"ids": args.get("ids", [])})
    turn = args.get("auto")
    if isinstance(turn, dict) and turn.get("on"):
        if side == "root" and mem.get("auto"):
            auto._set(ctx, turn)
        elif side == "user" and load(auto.FILE, {}).get("on"):
            auto._set_user(ctx, turn)
    f.unlink() if f.exists() else None
    ctx.bar(1)
    return out


@action("pause", "root")
def _pause_root(ctx, _args):
    return _pause("root", ctx)


@action("pause", "user")
def _pause_user(ctx, _args):
    return _pause("user", ctx)


@action("resume", "root")
def _resume_root(ctx, args):
    return _resume("root", ctx, args)


@action("resume", "user")
def _resume_user(ctx, args):
    return _resume("user", ctx, args)


def _something(args):
    if not paused():
        raise Refused("err.nothing")
    args.setdefault("auto", auto.turn(True))    # who asks for it, for the automatic part
    args["ids"] = [i for s in ("root", "user") for i in load(_paused(s), {}).get("ids", [])]      # each side does its own: where everybody is the administrator, one journal has them all


needs_root("pause", lambda _args: True)
needs_root("resume", lambda _args: True)
checks("resume", _something)
