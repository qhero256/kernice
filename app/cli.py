# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Kernice in the terminal: the same as in the window, with orders or with a menu of numbers for the PCs without a screen or almost
without memory."""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import sys

import memory
from core import DONATE_URL, LANGS, LINUX, REPO, USER, VERSION, Ctx, Refused, human, language, perform, settings, text

LANG = ["en"]
YES, JSON, LOUD = [False], [False], [False]
SMALL = 700 << 20      # with less memory than this, a window costs too much
ORDERS = ("open", "menu", "status", "boost", "squeeze", "clean", "games", "play", "drivers", "repair", "apps", "remove", "mode", "power", "net", "speed", "guard", "doctor", "disks", "pack", "unpack", "mend", "undelete", "shred",
          "auto", "history", "undo", "restore", "tray", "do", "lang", "uninstall", "version", "help")


def t(key, **a):
    return text(key, LANG[0], **{k: say(k, v) for k, v in a.items()})


def say(name, v):
    """What goes inside a sentence: another key, bytes or just a word."""
    if isinstance(v, dict) and "key" in v:
        return t(v["key"], **v.get("a", {}))
    if name in ("size", "free", "need", "have", "best") and isinstance(v, (int, float)):
        return human(v)
    return ", ".join(map(str, v)) if isinstance(v, list) else round(v, 1) if isinstance(v, float) else v


def out(line=""):
    print(line, flush=True)


def title(line):
    out(f"\n\033[1m{line}\033[0m" if sys.stdout.isatty() and os.environ.get("TERM") != "dumb" else f"\n{line}")


def do(name, args):
    """An order, telling what it does."""
    live, width = sys.stdout.isatty(), max(20, min(100, shutil.get_terminal_size().columns - 1))

    def sink(e):
        if JSON[0]:
            return
        if "k" in e:
            out(("\r\033[K" if live else "") + "· " + t(e["k"], **e.get("a", {})))
        elif "raw" in e and LOUD[0]:
            out(("\r\033[K" if live else "") + "  " + e["raw"])
        elif "p" in e and live:
            n = int(e["p"] * (width - 8))
            print(f"\r\033[K{'█' * n}{'░' * (width - 8 - n)} {e['p'] * 100:3.0f} %", end="", flush=True)
    try:
        return perform(name, args, Ctx(sink))
    finally:
        if live and not JSON[0]:
            print("\r\033[K", end="", flush=True)


def sure(question):
    if YES[0]:
        return True
    if not sys.stdin or not sys.stdin.isatty():
        raise Refused("cli.yes")
    return input(f"{question} [{t('cli.y')}/N] ").strip().lower() in (t("cli.y").lower(), "y", "yes")


def show(data):
    """--json: for other programs."""
    if JSON[0]:
        out(json.dumps(data, ensure_ascii=False, indent=1))
    return JSON[0]


def table(rows, start=1):
    """Numbered lines: name on the left, the rest on the right."""
    wide = min(56, max([len(str(r[0])) for r in rows] or [0]))
    for n, r in enumerate(rows, start):
        out(f"{n:>4}. {str(r[0])[:wide]:<{wide}}  {'  '.join(str(x) for x in r[1:])}".rstrip())


def pick(rows, words, name="name"):
    """The one that was written, by its number or by a part of its name. Never a guess: if there are two, it asks to be clearer."""
    what = " ".join(words).strip()
    if what.isdigit() and 1 <= int(what) <= len(rows):
        return rows[int(what) - 1]
    same = [r for r in rows if r[name].lower() == what.lower()] or [r for r in rows if what and what.lower() in r[name].lower()]
    if len(same) == 1:
        return same[0]
    if same:
        raise Refused("cli.many", names=[r[name] for r in same[:8]])
    raise Refused("cli.none", name=what)


# ---------------------------------------------------------------------------------------------------------------------------- orders
def status(_a):
    import auto
    import machine
    u, d, apps, changes = memory.usage(), machine.disk(), memory.apps()[:10], auto.history()
    if show({"memory": u, "disk": d, "apps": [{k: g[k] for k in ("name", "mem", "asleep")} for g in apps], "changes": len(changes), "auto": auto.state()["on"]}):
        return
    title("Kernice " + VERSION)
    out(t("cli.ram", have=u["used"], size=u["total"], n=round(u["used"] * 100 / u["total"])))
    out(t("cli.disk", free=d["free"], size=d["total"]))
    out(t("cli.auto.on" if auto.state()["on"] else "cli.auto.off"))
    out(t("cli.changes", n=len(changes)))
    title(t("cli.biggest"))
    table([(g["name"], human(g["mem"]), t("mem.asleep") if g["asleep"] else "") for g in apps])


def boost(a):
    import optimize
    everything = "--max" in a
    p = optimize.plan(everything)
    title(t("cli.plan"))
    for i in p["boost"]:
        out("  + " + t(f"tw.{i}"))
    for s in p["startup"]:
        out("  + " + t("cli.nostart", name=s["name"]))
    for i in p["clean"]:
        out("  + " + t(f"cl.{i}"))
    out("  + " + t("mem.squeezing"))
    out(t("cli.back"))
    if not sure(t("cli.go")):
        return
    got = do("optimize", {"boost": p["boost"], "clean": p["clean"], "startup": [s["id"] for s in p["startup"]], "deep": everything})
    if show(got):
        return
    if got.get("before") and got.get("after"):
        out(t("cli.freed", size=max(0, got["before"]["used"] - got["after"]["used"]), free=got["after"]["total"] - got["after"]["used"]))
    out(t("cli.space", size=got.get("space", 0)))
    for f in got.get("failed", []):
        out("  ! " + t(f"tw.{f['id']}" if f["id"] != "startup" else "cli.start") + ": " + (t(f["key"]) if f.get("key") else f.get("why", "")))
    if p["restart"]:
        out(t("cli.restart"))


def squeeze(a):
    got = do("squeeze", {"deep": "--max" in a})
    show(got) or out(t("cli.freed", size=got["freed"], free=got["after"]["total"] - got["after"]["used"]))


def clean_(a):
    import clean
    rows, names = clean.listing(), [x for x in a if not x.startswith("-")]
    chosen = [r for r in rows if (r["id"] in names if names else r["advised"])]
    if not names and show(rows):
        return
    table([(t(f"cl.{r['id']}"), human(r["size"]), r["id"], "" if r["advised"] else t("cli.byhand")) for r in rows])
    if not chosen:
        out(t("cli.nothing"))
    elif sure(t("cli.clean", size=sum(r["size"] for r in chosen))):
        out(t("cli.space", size=do("clean", {"ids": [r["id"] for r in chosen]})["freed"]))


def games_(_a):
    import games
    rows = games.games()
    if show([{k: g.get(k) for k in ("id", "name", "shop", "size")} for g in rows]):
        return
    table([(g["name"], t("shop." + g["shop"]) if g.get("shop") in ("app", "own") else g.get("shop", ""), human(g["size"]) if g.get("size") else "") for g in rows])
    out(t("cli.play" if rows else "err.nogame"))


def play(a):
    import games
    words = [x for x in a if not x.startswith("-")]
    if words and os.path.exists(" ".join(words)):
        words = [games.add(os.path.abspath(" ".join(words)))["name"]]
    s = games.study(pick(games.games(), words)["id"], LANG[0])
    out(t("ga.v." + s["verdict"]))
    for x in s["advice"]:
        out("· " + t(x["k"], **x["a"]))
    do("play", {"id": s["game"]["id"], "sleep": [x["name"] for x in s["sleep"] if x["pick"]], "boost": "--gentle" not in a, "whole": False})


def drivers_(a):
    got = do("scan_drivers", {})
    rows = [d for d in got["devices"] if d.get("state") != "ok"]
    if "--yes" not in a and not YES[0] and show(got):
        return
    if not rows:
        return out(t("dr.fine", n=len(got["devices"])))
    table([(d.get("name", ""), t(f"dr.{d['state']}")) for d in rows])
    items = [{k: d["found"][k] for k in ("id", "from", "name")} for d in rows if d.get("found")]
    if not items:
        return out(t("err.nodriver"))
    if sure(t("cli.drivers", n=len(items))):
        done = do("drivers", {"items": items})
        out(t("cli.driven", n=len(done["done"])))
        for f in done["failed"]:
            out("  ! " + next((i["name"] for i in items if i["id"] == f["id"]), "") + ": " + t(f["key"], **f.get("a", {})))
        if done.get("restart"):
            out(t("cli.restart"))


def repair_(a):
    names = [x for x in a if not x.startswith("-")]
    if not names:
        got = do("scan_repair", {})
        if show(got):
            return
        title(t("rp.events"))
        for e in got["events"][:20]:
            name = " · ".join(str(x) for x in (e.get("code"), e.get("what"), e.get("name")) if x)
            out(f"  {e['times']:>3} × {t('ev.' + e['kind'])}: {name}\n        {t('fam.' + e['family'])}")
        for d in got["disks"]:
            out(f"  {d['name']}: " + t("rp.bad" if d["bad"] else "rp.warn" if d["warn"] else "rp.good"))
        title(t("rp.list"))
        for r in got["repairs"]:
            out(f"{'→' if r['state'] == 'needed' else ' '} {r['id']:<10} {t('rp.' + r['id'])}")
        return out(t("cli.repair"))
    if sure(t("cli.sure")):
        got = do("repair", {"ids": names})
        if show(got):
            return
        for f in got["failed"]:
            out(f"  ! {t('rp.' + f['id'])}: " + t(f["key"], **f.get("a", {})))
        out(t("cli.restart" if got["restart"] else "cli.done"))


def apps(a):
    import remove
    word = " ".join(x for x in a if not x.startswith("-")).lower()
    rows = [x for x in remove.apps() if word in x["name"].lower()]
    show([{k: x.get(k) for k in ("id", "name", "version", "maker", "size")} for x in rows]) or table([(x["name"], x.get("version", ""), human(x["size"]) if x.get("size") else "") for x in rows])


def remove_(a):
    import remove
    x = pick(remove.apps(), [w for w in a if not w.startswith("-")])
    p = do("remove_plan", {"id": x["id"]})
    out(t("cli.remove", name=x["name"]))
    for n in p["with"] + p["orphans"]:
        out("  - " + n)
    if not sure(t("cli.sure")):
        return
    do("leftovers", {"id": x["id"]})      # what it is has to be known before it goes
    got = do("remove", {"id": x["id"], "with": p["with"], "orphans": p["orphans"]})
    if not got.get("removed") and not got.get("broken"):      # broken: its own uninstaller is gone, and only the leftovers can be taken
        out(t("cli.stays", name=x["name"]))
        return
    if got.get("stays"):
        out(t("remove.stays", at=got["stays"]))
    left = do("leftovers", {"id": x["id"]})["items"]
    mine = [i for i in left if i["sure"]]
    for i in left:
        if not i["sure"]:
            out("  ? " + i["at"] + ("  · " + t("rm.own") if i.get("own") else ""))
    if mine:
        title(t("cli.left", n=len(mine), size=sum(i.get("size") or 0 for i in mine)))
        for i in mine[:60]:
            out("  - " + i["at"])
        if sure(t("cli.sweep")):
            do("sweep", {"name": x["name"], "items": mine})
    out(t("cli.done"))


def auto_(a):
    import auto
    if a and a[0] in ("on", "off"):
        do("auto", auto.turn(a[0] == "on"))
    s = auto.state()
    if show(s):
        return
    out(t("cli.auto.on" if s["on"] else "cli.auto.off"))
    for r in s["rules"]:
        out(f"  [{'x' if r['on'] else ' '}] " + t(f"when.{r['when']}", n=r.get("value", ""), name=r.get("value", "")) + " → " + t(f"do.{r['do']}"))


def history(_a):
    import auto
    rows = auto.history()
    if show(rows):
        return
    table([(called(r), t(f"hi.{r['group']}")) for r in rows])
    out(t("cli.undo" if rows else "cli.nochange"))


def called(r):
    """The name of a change, as the window says it (`called` in ui/app.js)."""
    key, group = str(r["key"]), r.get("group")
    if group == "boost" and key.startswith("gpu:"):
        return t("ga.gpu.fast")
    for k in (f"tw.{key}" if group == "boost" else f"hi.{group}" if group in ("mode", "battery") else key, f"rp.{key}"):
        if t(k) != k:
            return t(k)
    return re.sub(r"\.desktop$", "", key[6:].split("|")[-1]) if key.startswith("start:") else re.sub("^wall:", "", key)


def undo(a):
    import auto
    rows = auto.history()
    x = pick([dict(r, name=called(r)) for r in rows], a)
    got = do("undo", {"ids": x["ids"]})
    if got["failed"]:
        raise Refused("err.undo", n=len(got["failed"]))
    out(t("cli.restart" if got.get("restart") else "cli.done"))


def restore(a):
    out(t("un.what"))
    if sure(t("cli.sure")):
        got = do("restore", {"remove": "--removed" in a})
        out(t("un.done", n=got["undone"]))
        for f in got["failed"]:
            out(f"  ! {called({'group': '', **f})}: {t(f['why'], **f.get('a', {}))}")
        if got.get("restart"):
            out(t("ui.restart"))


def mode(a):
    import modes
    if a and a[0] in modes.MODES:
        do("mode", {"to": a[0]})
    now = modes.state()
    show(now) or out("  ".join(f"[{x} · {t('md.' + x)}]" if x == now["mode"] else f"{x} · {t('md.' + x)}" for x in modes.MODES))


def power(a):
    """power off in 30 · power sleep at 23:30 · power cancel"""
    import power as p
    if a[:1] == ["cancel"]:
        do("power_cancel", {})
    elif a:
        how = a[1] if len(a) > 1 else "in"
        value = " ".join(a[2:]) if len(a) > 2 else "1"
        do("power", {"what": a[0], "when": {how: int(value) if value.isdigit() else value}})
    now = p.state()
    if show(now):
        return
    if now["on"]:
        out(t("pw.what." + now["what"]) + ("" if now["left"] is None else " · " + t("cli.left.time", n=max(1, round(now["left"] / 60)))))
    else:
        out(t("pw.none"))
        out("  kernice power " + "|".join(p.can()["what"]) + " in 30 | at 23:30")


def net(a):
    got = do("net_check", {})
    if show(got):
        return
    for s in got["steps"]:
        out(f"  {'✓' if s['ok'] else '✕'} {t(s['k'], **s['a'])}" + ("" if s["ok"] or not s["k"] == got["fail"] else "\n    " + t(s["k"] + ".bad", **s["a"])))
    if "--better" in a and sure(t("cli.sure")):
        for d in do("net_better", {})["did"]:
            out("  " + t(d["key"]) + ": " + t("nt.kept" if d["on"] else "nt.same"))


def speed(_a):
    got = do("net_speed", {})
    show(got) or out(t("nt.speed", down=round(got["down"] / 1e6, 1), up=round(got["up"] / 1e6, 1) if got["up"] else "?", ms=got["ms"], busy=got["busy"]))


def guard(_a):
    got = do("guard_look", {})
    if show(got):
        return
    for r in got["rows"]:
        out(f"  {'✓' if r['level'] == 'good' else '·' if r['level'] == 'info' else '✕'} {t('sh.' + r['id'], **r['a'])}")
    for x in got["odd"]:
        out(f"  ✕ {x['name']}: " + ", ".join(t("sh.y." + w) for w in x["why"]))


def doctor(_a):
    got = do("doctor_look", {})
    if show(got):
        return
    for r in got["rows"]:
        out(f"  {t('part.' + r['part']):<24} {t('is.' + r['state'])}")
        for w in r["why"]:
            out("      " + t(w["k"], **w["a"]))


def disks_(_a):
    import disks
    rows = disks.listing()
    if show(rows):
        return
    for d in rows:
        out(f"  {d['name']} · {human(d['size'])} · {t('dk.' + d['state'])}")
        for w in d["why"]:
            out("      " + t(w["k"], **w["a"]))


def here(words):
    rows = [os.path.abspath(x) for x in words if not x.startswith("-")]
    lost = [x for x in rows if not os.path.lexists(x)]
    if lost or not rows:
        raise Refused("cli.none", name=lost[0] if lost else "")
    return rows


def pack(a):
    got = do("pack", {"paths": here(a), "power": "max" if "--max" in a else "good"})
    show(got) or out(t("pk.done", size=got["size"], free=got["left"], n=got["ratio"], name=got["to"]))
    if got.get("skipped"):
        out("  " + t("pk.skipped", names=", ".join(got["skipped"])))


def unpack(a):
    got = do("unpack", {"path": here(a)[0]})
    show(got) or out(got.get("to", ""))
    if got.get("left"):
        out("  " + t("pk.out", names=", ".join(got["left"])))


def mend(a):
    got = do("mend", {"paths": here(a)})
    if show(got):
        return
    for r in got["rows"]:
        out(f"  {os.path.basename(r['path'])}: " + (t("md.at", path=r["out"]) + " · " + t("md.saved", n=r["saved"]) if r["out"] else t("md.nothing") if r["saved"] < 100 else t("md.is.ok")))
        for x in r["notes"]:
            out("      " + t(x["k"], **x["a"]))


def undelete(a):
    """kernice undelete <part> [words of the name] [--deep] [--to folder]: without a folder, it only shows what there is."""
    import disks
    deep, to = "--deep" in a, None
    if "--to" in a:
        i = a.index("--to")
        to = here(a[i + 1:i + 2])[0]
        a = a[:i] + a[i + 2:]
    a = [x for x in a if x != "--deep"]
    parts = [{"id": p["id"], "name": p["id"], "at": p["at"] or "", "size": p["size"] or 0, "disk": d["name"]} for d in disks.listing() for p in d["parts"]]
    if not a:
        table([(p["id"], human(p["size"]), p["at"], p["disk"]) for p in parts])
        return out("  kernice undelete <" + t("ud.where") + "> [--deep] [--to …]")
    got = do("undelete_look", {"part": pick(parts, a[:1])["id"], "name": " ".join(a[1:]), "deep": deep})
    if to is None:
        if show(got):
            return
        for x in got["note"]:
            out("  ! " + t(x["k"], **x["a"]))
        for r in got["rows"][:400]:
            out(f"  {t('ud.whole.' + r['whole']):<18} {human(r['size']):>10}  {r['path'] + '/' if r['path'] else ''}{r['name']}")
        more = got["more"] + max(0, len(got["rows"]) - 400)
        return out(t("ud.more", n=more) if more else t("ud.none") if not got["rows"] else "")
    done = do("undelete", {"scan": got["scan"], "ids": [r["id"] for r in got["rows"] if r["whole"] != "no"], "to": to}) if any(r["whole"] != "no" for r in got["rows"]) else {}
    show(done) or out(t("ud.done", n=done["n"], to=done["to"]) if done else t("ud.none"))


def shred(a):
    rows = here(a)
    for x in rows:
        out("  - " + x)
    if sure(t("sd.sure")):
        got = do("shred", {"paths": rows, "sure": True})
        show(got) or out(t("cli.done"))


def tray(a):
    import tray as icon
    if a and a[0] in ("on", "off"):
        icon.switch(a[0] == "on")
    out(t("ic.on" if icon.shown() else "ic.off"))


def anything(a):
    """Everything Kernice knows how to do, for scripts: «kernice do net_check», «kernice do wall '{"id": …}'». Without a name, the list."""
    from core import ACTIONS_IN, door
    if not a:
        return out("\n".join(f"{m:<10} {' '.join(n for n, x in ACTIONS_IN.items() if x == m)}" for m in sorted(set(ACTIONS_IN.values()))))
    if not door(a[0]):
        raise Refused("err.unknown")
    try:
        args = json.loads(a[1]) if len(a) > 1 else {}
    except ValueError:
        args = None
    if not isinstance(args, dict):
        raise Refused("cli.json")
    if "root" in door(a[0]) and not sure(t("cli.sure")):
        return None
    return out(json.dumps(do(a[0], args), ensure_ascii=False, indent=1))


def lang(a):
    if a and a[0] in LANGS:
        settings(lang=a[0])
        LANG[0] = a[0]
    out(" ".join(f"[{x}]" if x == LANG[0] else x for x in LANGS))


def uninstall(a):
    import setup
    keep = "--keep" in a
    out(t("un.kernice.keep" if keep else "un.kernice"))
    if not sure(t("cli.sure")):
        return
    kind = setup.how()
    try:
        do("uninstall", {"keep": keep, "pid": os.getpid(), "anyway": "--anyway" in a})
    except Refused as e:
        if e.key == "err.undo":
            out(t("un.anyway") + "\n  kernice uninstall --anyway")
        raise
    if not keep:
        setup.last_trace()
    out(t("un.folder" if kind == "folder" else "un.bye.keep" if keep else "un.bye"))


def version(_a):
    out(f"Kernice {VERSION} · © 2026 Qhero (https://qhero.net) · GPL-3.0-or-later\nhttps://github.com/{REPO}")


def help_(_a):
    title("Kernice " + VERSION)
    for o in ORDERS:
        out(f"  kernice {o:<10} {t('cli.h.' + o)}")
    out("\n  -y, --yes     " + t("cli.h.yes") + "\n      --max     " + t("cli.h.max") + "\n      --json    " + t("cli.h.json") + "\n  -v            " + t("cli.h.loud"))
    out("\n❤ " + t("cli.donate") + " " + DONATE_URL)


def window(a):
    import server
    server.serve(page=a[0] if a else "")


# ------------------------------------------------------------------------------------------------------------------------------ menu
def menu(_a=()):
    """The same with numbers, for when there is no window."""
    rows = [("boost", boost, ""), ("squeeze", squeeze, ""), ("clean", clean_, ""), ("play", play, "games"), ("drivers", drivers_, ""), ("repair", repair_, "word"), ("remove", remove_, "apps"), ("mode", mode, "word"), ("net", net, ""), ("guard", guard, ""), ("doctor", doctor, ""), ("auto", auto_, "onoff"), ("history", undo, "history"),
            ("restore", restore, ""), ("lang", lang, "word")]
    while True:
        u = memory.usage()
        title("Kernice · " + t("cli.ram", have=u["used"], size=u["total"], n=round(u["used"] * 100 / u["total"])))
        table([(t(f"cli.h.{r[0]}"),) for r in rows])
        out("   0. " + t("cli.exit"))
        got = input("> ").strip()
        if got in ("0", "q"):
            return
        if not got.isdigit() or not 1 <= int(got) <= len(rows):
            continue
        _, f, first = rows[int(got) - 1]
        try:
            words = []
            if first:
                {"games": games_, "apps": apps, "history": history, "onoff": auto_, "word": f}[first]([])
                said = input(t("cli.which") + " ").strip()
                if not said:
                    continue
                words = [said]
            f(words)
        except Refused as e:
            out("! " + t(e.key, **e.args_))
        except KeyboardInterrupt:
            out()


RUN = {"open": window, "menu": menu, "status": status, "boost": boost, "squeeze": squeeze, "clean": clean_, "games": games_, "play": play, "drivers": drivers_, "repair": repair_, "apps": apps, "remove": remove_, "auto": auto_, "history": history, "mode": mode, "power": power, "net": net, "speed": speed, "guard": guard,
       "doctor": doctor, "disks": disks_, "pack": pack, "unpack": unpack, "mend": mend, "undelete": undelete, "shred": shred, "tray": tray, "do": anything,
       "undo": undo, "restore": restore, "lang": lang, "uninstall": uninstall, "version": version, "help": help_, "--version": version, "-V": version, "--help": help_, "-h": help_}


def main(argv):
    flags = {"-y", "--yes", "--json", "-v"}
    YES[0], JSON[0], LOUD[0] = bool({"-y", "--yes"} & set(argv)), "--json" in argv, "-v" in argv
    argv = [a for a in argv if a not in flags]
    LANG[0] = language()
    if not argv:
        screen = not LINUX or os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
        big = memory.usage()["total"] >= SMALL
        argv = ["open"] if screen and (big or not sys.stdin.isatty()) else ["menu"] if sys.stdin.isatty() else ["help"]
    f = RUN.get(argv[0])
    if not f:
        out(t("cli.what", name=argv[0]))
        help_([])
        return 2
    if (USER / "asleep.json").is_file():      # what a game left asleep if Kernice was cut in the middle
        import games
        with contextlib.suppress(Exception):
            games.rescue()
    try:
        f(argv[1:])
        return 0
    except Refused as e:
        print("! " + t(e.key, **e.args_), file=sys.stderr)
        return 1
    except EOFError:
        return 1
