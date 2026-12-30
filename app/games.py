# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Games: which ones there are, whether this PC can with them, and playing with the whole PC for the game.

While you play, what you are not using sleeps, the processor does not save, and what works behind waits. When the game closes, or if
Kernice itself dies, everything goes back to how it was: two watchers do it, each on its own."""
from __future__ import annotations

import contextlib
import html
import json
import os
import re
import secrets
import shlex
import signal
import sqlite3
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

import machine
import memory
from core import HOME, LINUX, MAC, STATE, USER, WIN, Refused, action, as_root, is_admin, journal, load, ok, open_url, read, run, save, set_sys, settings, tool

if WIN:
    import win

MB, GB = 1 << 20, 1 << 30
TOOLS = re.compile(r"^(proton\b|steam linux runtime|steamworks common|steamvr|steam controller|directx)", re.I)
STEAM_LANG = {"en": "english", "es": "spanish", "pt": "brazilian", "fr": "french", "it": "italian", "de": "german", "ru": "russian", "ar": "arabic", "hi": "english", "ja": "japanese",
              "ko": "koreana", "zh": "schinese"}


# ---------------------------------------------------------------------------------------------------------------- the games of this PC
def steam_roots():
    if WIN:
        found = [win.get(r"HKCU\Software\Valve\Steam", "SteamPath"), win.get(r"HKLM\SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")]
    elif MAC:
        found = [HOME / "Library/Application Support/Steam"]
    else:
        found = [HOME / p for p in (".steam/steam", ".local/share/Steam", ".var/app/com.valvesoftware.Steam/.local/share/Steam", "snap/steam/common/.local/share/Steam")]
    return list({os.path.realpath(p): None for p in found if p and os.path.isdir(p)})


def _steam():
    for root in steam_roots():
        dirs = {os.path.realpath(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', read(f"{root}/steamapps/libraryfolders.vdf"))} | {root}
        for d in dirs:
            for f in Path(d, "steamapps").glob("appmanifest_*.acf"):
                v = dict(re.findall(r'"(\w+)"\s+"([^"]*)"', read(f)))
                if v.get("appid", "").isdigit() and v.get("name") and not TOOLS.match(v["name"]):
                    yield {"id": f"steam:{v['appid']}", "name": v["name"], "dir": str(Path(d, "steamapps/common", v.get("installdir", ""))), "size": int(v.get("SizeOnDisk", 0) or 0),
                           "url": f"steam://rungameid/{v['appid']}", "shop": "Steam"}


def _epic():
    base = Path(os.environ.get("ProgramData", r"C:\ProgramData"), "Epic/EpicGamesLauncher/Data/Manifests") if WIN else HOME / "Library/Application Support/Epic/EpicGamesLauncher/Data/Manifests"
    for f in base.glob("*.item") if WIN or MAC else []:
        v = load(f, {})
        if v.get("AppName") and v.get("InstallLocation") and "games" in [str(c).lower() for c in v.get("AppCategories", ["games"])]:
            app = "%3A".join(urllib.parse.quote(str(v.get(k, "")), "") for k in ("CatalogNamespace", "CatalogItemId", "AppName"))
            yield {"id": f"epic:{v['AppName']}", "name": v.get("DisplayName", v["AppName"]), "dir": v["InstallLocation"], "size": int(v.get("InstallSize", 0) or 0),
                   "url": f"com.epicgames.launcher://apps/{app}?action=launch&silent=true", "shop": "Epic Games"}


def _gog():
    key = r"HKLM\SOFTWARE\WOW6432Node\GOG.com\Games"
    for k in win.subkeys(key) if WIN else []:
        v = win.values(f"{key}\\{k}")
        if v.get("gameName") and v.get("path") and v.get("exe") and not v.get("dependsOn"):
            yield {"id": f"gog:{k}", "name": v["gameName"], "dir": v["path"], "size": 0, "exe": v["exe"], "shop": "GOG"}


def _heroic():
    for base in ([Path(os.environ.get("APPDATA", ""), "heroic")] if WIN else [HOME / "Library/Application Support/heroic"] if MAC else
                 [HOME / ".config/heroic", HOME / ".var/app/com.heroicgameslauncher.hgl/config/heroic"]):
        for app, v in load(base / "legendaryConfig/legendary/installed.json", {}).items():
            if not v.get("is_dlc"):
                yield {"id": f"heroic:{app}", "name": v.get("title", app), "dir": v.get("install_path", ""), "size": int(v.get("install_size", 0) or 0),
                       "url": f"heroic://launch?appName={urllib.parse.quote(app)}&runner=legendary", "shop": "Heroic"}
        titles = {g.get("app_name"): g.get("title") for g in load(base / "store_cache/gog_library.json", {}).get("games", [])}
        for v in load(base / "gog_store/installed.json", {}).get("installed", []):
            app = str(v.get("appName", ""))
            if app and not v.get("is_dlc"):
                yield {"id": f"heroic:{app}", "name": titles.get(app) or os.path.basename(v.get("install_path", app)), "dir": v.get("install_path", ""), "size": 0,
                       "url": f"heroic://launch?appName={urllib.parse.quote(app)}&runner=gog", "shop": "Heroic"}


def _lutris():
    for db in (HOME / ".local/share/lutris/pga.db", HOME / ".var/app/net.lutris.Lutris/data/lutris/pga.db"):
        if LINUX and db.is_file():
            with contextlib.suppress(sqlite3.Error), contextlib.closing(sqlite3.connect(f"file:{urllib.parse.quote(str(db))}?mode=ro", uri=True)) as c:
                for i, name, folder in c.execute("SELECT id, name, directory FROM games WHERE installed = 1"):
                    yield {"id": f"lutris:{int(i)}", "name": name, "dir": folder or "", "size": 0, "url": f"lutris:rungameid/{int(i)}", "shop": "Lutris"}


def _desktop():
    """The ones that came as a program of the system: their file says they are a game."""
    for base in ("/usr/share/applications", "/var/lib/flatpak/exports/share/applications", HOME / ".local/share/applications", HOME / ".local/share/flatpak/exports/share/applications") if LINUX else []:
        for f in Path(base).glob("*.desktop"):
            v = dict(re.findall(r"^([\w-]+)=(.*)$", read(f).split("\n[Desktop Action")[0], re.M))
            cats = set(v.get("Categories", "").split(";"))
            if "Game" in cats and not cats & {"PackageManager", "Utility", "Settings"} and v.get("NoDisplay") != "true" and "steam://" not in v.get("Exec", "") \
                    and not re.match(r"(steam|lutris|heroic|com\.valve|net\.lutris|com\.heroic|net\.davidotek|com\.usebottles)", f.name, re.I) and v.get("Name"):
                yield {"id": f"app:{f.name}", "name": v["Name"], "dir": "", "size": 0, "desktop": str(f), "exec": v.get("Exec", ""), "shop": "app"}


def games():
    out = {}
    for source in (_steam, _epic, _gog, _heroic, _lutris, _desktop):
        with contextlib.suppress(Exception):   # a shop with its files broken does not hide the others
            for g in source():
                out.setdefault(g["id"], g)
    for g in settings().get("games", []):
        if os.path.exists(g.get("exe", "")):
            out[g["id"]] = dict(g, dir=os.path.dirname(g["exe"]), size=0, shop="own")
    return sorted(out.values(), key=lambda g: g["name"].lower())


def find(gid):
    g = next((g for g in games() if g["id"] == gid), None)
    if not g:
        raise Refused("err.nogame")
    return g


def add(path):
    path = os.path.realpath(path)
    if not os.path.isfile(path) and not (MAC and path.endswith(".app")):
        raise Refused("err.nofile")
    if WIN and not path.lower().endswith((".exe", ".bat", ".lnk", ".url")) or LINUX and not os.access(path, os.X_OK):
        raise Refused("err.notprogram")
    mine = [g for g in settings().get("games", []) if g["exe"] != path]
    name = re.sub(r"[-_.]+", " ", Path(path).stem).strip() or Path(path).name
    g = {"id": f"own:{secrets.token_hex(4)}", "name": name, "exe": path}
    settings(games=[*mine, g])
    return g


def forget(gid):
    settings(games=[g for g in settings().get("games", []) if g["id"] != gid])


def cover(gid):
    """The picture Steam already keeps in this PC."""
    kind, _, app = gid.partition(":")
    if kind == "steam" and app.isdigit():
        for root in steam_roots():
            for p in (f"{app}/library_600x900.jpg", f"{app}_library_600x900.jpg", f"{app}/header.jpg", f"{app}_header.jpg", f"{app}/library_header.jpg"):
                f = Path(root, "appcache/librarycache", p)
                if f.is_file():
                    return f
            for f in Path(root, "appcache/librarycache", app).glob("*/library_*.jpg"):
                return f
    return None


# ------------------------------------------------------------------------------------------------------------------ can this PC with it?
def _shop(path):
    try:
        with urllib.request.urlopen(urllib.request.Request(f"https://store.steampowered.com/api/{path}", headers={"User-Agent": "Mozilla/5.0"}), timeout=12) as r:   # noqa: S310
            return json.loads(r.read(1 << 21))
    except (OSError, ValueError):
        return {}


def _plain(text):
    return [re.sub(r"\s+", " ", x).strip() for x in html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>|</li>|</p>", "\n", text))).split("\n") if x.strip()]


def _size(text):
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*([GM])B", text, re.I)
    return int(float(m[1].replace(",", ".")) * (GB if m[2].upper() == "G" else MB)) if m else 0


def needs(g, lang="en"):
    """What its maker asks for, from the public page of the game in Steam. {minimum, recommended} and the lines to read."""
    kind, _, app = g["id"].partition(":")
    if kind != "steam":
        same = re.sub(r"\W", "", g["name"].lower())
        hit = next((x for x in _shop(f"storesearch/?term={urllib.parse.quote(g['name'])}&l=english&cc=US").get("items", []) if re.sub(r"\W", "", x["name"].lower()) == same), None)
        if not hit:
            return None
        app = str(int(hit["id"]))
    field = {"linux": "linux_requirements", "mac": "mac_requirements"}.get("mac" if MAC else "linux" if LINUX else "", "pc_requirements")

    def ask(language):
        d = _shop(f"appdetails?appids={app}&filters=basic,pc_requirements,linux_requirements,mac_requirements&l={language}").get(app, {}).get("data") or {}
        for f in (field, "pc_requirements"):     # some pages have the one of Linux, but empty
            if isinstance(d.get(f), dict) and len(_plain(d[f].get("minimum", ""))) > 1:
                return d[f]
        return {}
    english = ask("english")
    if not isinstance(english, dict) or not english.get("minimum"):
        return None
    local = ask(STEAM_LANG[lang]) if STEAM_LANG.get(lang, "english") != "english" else english
    out = {}
    for level in ("minimum", "recommended"):
        lines = _plain(english.get(level, ""))

        def value(word, lines=lines):
            return _size(next((x for x in lines if re.match(word, x, re.I)), ""))
        if lines:
            out[level] = {"ram": value(r"memory"), "vram": value(r"(graphics|video)"), "disk": value(r"(storage|hard d)"), "lines": _plain((local or english).get(level, ""))[1:12]}
    return out


def study(gid, lang="en"):
    """What it asks for, what this PC has, and what to do about it. The processor and the graphics are shown side by side: whoever
    says how much faster one is than another without testing it is guessing."""
    g, f, u = find(gid), machine.facts(), memory.usage()
    need = needs(g, lang) or {}
    low, high = need.get("minimum", {}), need.get("recommended", {})
    idle = [a for a in memory.apps() if a["can"] and not a["asleep"] and not _of_game(a, g)]
    could = sum(a["mem"] for a in idle)
    free, room = u["total"] - u["used"], machine.disk()["free"]
    vram = max([x["vram"] for x in f["gpus"]] or [0])
    checks = [{"k": "ram", "need": low.get("ram", 0), "best": high.get("ram", 0), "have": f["ram"], "ok": f["ram"] * 1.06 >= low.get("ram", 0)}]
    if low.get("vram") and vram:
        checks.append({"k": "vram", "need": low["vram"], "best": high.get("vram", 0), "have": vram, "ok": vram * 1.06 >= low["vram"]})
    advice = []
    if could > 150 * MB:
        advice.append({"k": "ga.sleep", "a": {"n": len(idle), "size": could}})
    if low.get("ram") and free < low["ram"] <= free + could:
        advice.append({"k": "ga.fits", "a": {}})
    if machine.battery()[1]:
        advice.append({"k": "ga.battery", "a": {}})
    if room < 10 * GB:
        advice.append({"k": "ga.disk", "a": {"size": room}})
    if len(f["gpus"]) > 1:
        advice.append({"k": "ga.gpus", "a": {}})
    if not checks[0]["ok"]:
        advice.append({"k": "ga.lowram", "a": {}})
    verdict = "unknown" if not low.get("ram") else "below" if not all(c["ok"] for c in checks) else "great" if high.get("ram") and f["ram"] * 1.06 >= high["ram"] else "fine"
    return {"game": g, "verdict": verdict, "checks": checks, "advice": advice, "need": {k: v["lines"] for k, v in need.items()}, "pc": f, "free": free,
            "sleep": [{"name": a["name"], "mem": a["mem"], "pick": a["mem"] > 60 * MB and a["name"].lower() not in settings().get("awake", [])} for a in idle]}


# ------------------------------------------------------------------------------------------------------------------------- playing
def _inside(path, folder):
    path, folder = os.path.normcase(path), os.path.normcase(folder).rstrip("\\/")
    return bool(folder) and len(folder) > 6 and path.startswith(folder + os.sep)


def _command(pid):
    return read(f"/proc/{pid}/cmdline").replace("\0", " ") if LINUX else ""


def _of_game(a, g):
    """Is this open program the game itself, or part of it?"""
    return any(p["pid"] in a["pids"] for p in running(g))


def running(g, rows=None):
    """The processes of a game that are open now."""
    out, app = [], g["id"][6:] if g["id"].startswith("steam:") else ""
    exe = os.path.basename(g.get("exe", "") or (shlex.split(g["exec"]) or [""])[0] if g.get("exec", "").count('"') % 2 == 0 and g.get("exec") else g.get("exe", ""))
    flat = re.search(r"([\w-]+\.[\w-]+\.[\w.-]+)", g["exec"]) if "flatpak run" in g.get("exec", "") else None
    for p in rows if rows is not None else memory.processes():
        if p["pid"] == os.getpid() or re.search(r"(crash|redist|unins|setup|launcher_?helper)", p["name"], re.I):
            continue
        if _inside(p["path"], g.get("dir", "")) and g.get("shop") != "own" or g.get("exe") and os.path.normcase(p["path"]) == os.path.normcase(g["exe"]) or g.get("desktop") and exe and not flat and p["name"] == exe[:15]:
            out.append(p)
        elif LINUX and (app or flat or g.get("dir")):
            line = _command(p["pid"])
            if app and f"AppId={app} " in line or flat and flat[1] in line and p["name"].startswith("bwrap") or g.get("exe") and g["exe"] in line \
                    or g.get("dir") and g["shop"] != "own" and re.search(r"\.exe\b", line) and os.path.basename(g["dir"].rstrip("/")) in line:
                out.append(p)
    return out


def _start(g):
    if g.get("url"):
        return open_url(g["url"])
    if g.get("desktop"):
        words = [w for w in shlex.split(g["exec"]) if not re.fullmatch(r"%[a-zA-Z]", w) and w not in ("@@", "@@u")]
        return subprocess.Popen(words, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, cwd=HOME)
    if MAC and g["exe"].endswith(".app"):
        return subprocess.Popen(["open", g["exe"]])
    if WIN:
        return os.startfile(g["exe"], cwd=os.path.dirname(g["exe"])) if os.sys.version_info >= (3, 10) else os.startfile(g["exe"])   # noqa: S606
    return subprocess.Popen([g["exe"]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, cwd=os.path.dirname(g["exe"]))


NOW = {}          # the game being played: {"id", "name", "since", "freed", "stop": Event}
LEASE = USER / "playing"


def _best_card(g):
    """Windows, with two graphics cards: this game uses the powerful one."""
    if WIN and g.get("exe") and len(machine.facts()["gpus"]) > 1:
        win.set_reg(f"gpu:{g['id']}", r"HKCU\Software\Microsoft\DirectX\UserGpuPreferences", g["exe"], "GpuPreference=2;", win.SZ)


@action("play", "user")
def play(ctx, args):
    g = find(args.get("id"))
    if NOW:
        raise Refused("err.playing", name=NOW["name"])
    before, stop = memory.usage(), threading.Event()
    NOW.update(id=g["id"], name=g["name"], since=time.time(), freed=0, stop=stop)
    USER.mkdir(parents=True, exist_ok=True)
    LEASE.write_text(str(os.getpid()))
    pids, helper, ready = [], None, threading.Event()
    try:
        ctx.say("play.sleep")
        pids = memory.sleep([str(n) for n in args.get("sleep", [])][:80], None, not WIN or bool(args.get("whole")))
        (USER / "asleep.json").write_text(json.dumps(pids))
        _best_card(g)
        if args.get("boost", True):
            def note(e):
                if e.get("k") == "play.ready":
                    ready.set()
                ctx.sink(e)
            sub = type(ctx)(note)
            data = {"lease": str(LEASE), "pids": pids, "game": {k: g.get(k, "") for k in ("id", "dir", "exe", "exec", "desktop", "shop")}}

            def work():
                try:
                    _mode(sub, data) if is_admin() else as_root("gamemode", data, sub)
                except Refused as e:   # without the administrator there is still a game, with a little less
                    ctx.say(e.key, **e.args_)
                finally:
                    ready.set()
            helper = threading.Thread(target=work, daemon=True)
            helper.start()
            while not ready.wait(1):
                os.utime(LEASE)
        after = memory.usage()
        NOW["freed"] = max(0, before["used"] - after["used"])
        ctx.say("play.start", name=g["name"], size=NOW["freed"])
        _start(g)
        seen, gone, limit = False, 0, time.time() + 300     # a shop can take minutes: updates, shaders
        while not stop.wait(3):
            os.utime(LEASE)
            alive = bool(running(g))
            if alive and not seen:
                seen = True
                ctx.say("play.on", name=g["name"])
            gone = 0 if alive else gone + 1
            if seen and gone >= 5 or not seen and time.time() > limit:
                break
        return {"freed": NOW["freed"], "played": int(time.time() - NOW["since"]) if seen else 0}
    finally:
        ctx.say("play.back")
        with contextlib.suppress(OSError):
            LEASE.unlink()
        memory.wake(pids)
        with contextlib.suppress(OSError):
            (USER / "asleep.json").unlink()
        if helper:
            helper.join(60)
        NOW.clear()


def rescue():
    """If Kernice died in the middle of a game, what was left asleep wakes up. It is looked at each time Kernice starts."""
    f = USER / "asleep.json"
    if not f.is_file():
        return 0
    with contextlib.suppress(OSError):
        if time.time() - LEASE.stat().st_mtime < 20:
            return 0     # another Kernice is still playing
    pids = [p for p in load(f, []) if isinstance(p, int) and p > 1]
    memory.wake(pids)
    f.unlink()
    return len(pids)


def over():
    """A game cut by a blackout: its values (the processor at full power) go back. The administrator's side does it, as soon as there is one."""
    import auto
    flag = STATE / "game.on"
    if flag.exists() and not auto.root_busy():
        journal().undo("game")
        flag.unlink()


CHEAT = re.compile(r"^(easyanticheat|eac|beservice|battleye|vgc|vgk|faceit|ricochet|gameguard)", re.I)


def _mode(ctx, args):
    """The administrator's side: the processor at full power and what is behind, still. It lasts while the lease is fresh."""
    from disks import boot_id
    j, group = journal(), "game"
    g, uid = args.get("game") or {}, int(os.environ.get("KERNICE_UID", 0) or 0)
    lease = str(args.get("lease", ""))
    pids = [p for p in args.get("pids", []) if isinstance(p, int) and p > 1][:4000]

    def fresh():
        try:
            return time.time() - os.path.getmtime(lease) < 30
        except OSError:
            return False
    j.undo(group)     # what an earlier game could have left
    flag = STATE / "game.on"      # the automatic part leaves this game to us
    save(flag, boot_id())
    try:
        full()
        with contextlib.suppress(Refused):
            u = memory.usage()
            if WIN:
                memory.squeeze_windows(ctx)
            elif LINUX and (u["total"] - u["used"]) / u["total"] < 0.5:
                memory.squeeze_linux(ctx, 0.5)
            elif MAC:
                memory.squeeze_mac()
        ctx.say("play.ready")
        shield = any(CHEAT.match(p["name"]) for p in memory.processes())   # a game with a guard is not touched from outside
        pushed = set()
        while fresh():
            time.sleep(3)
            flag.touch()
            if g.get("id") and not shield and len(pushed) < 200:
                for p in running(g) if g.get("shop") else []:
                    if p["pid"] not in pushed and (WIN or p["uid"] == uid):
                        pushed.add(p["pid"])
                        if WIN:
                            win.priority(p["pid"], 0x8000)
                        else:
                            with contextlib.suppress(OSError):
                                os.setpriority(os.PRIO_PROCESS, p["pid"], -5)
        return {}
    finally:
        j.undo(group)
        with contextlib.suppress(OSError):
            flag.unlink()
        live = {p["pid"]: p["uid"] for p in memory.processes()} if not WIN else {}
        for p in pids:
            if WIN:
                win.suspend(p, False)
            elif live.get(p) == uid:
                with contextlib.suppress(OSError):
                    os.kill(p, signal.SIGCONT)


action("gamemode", "root")(_mode)


def full(group="game"):
    """The PC at full power. What changes is written in the group, which is put back at the end."""
    if LINUX:
        _full_linux(journal(), group)
    elif WIN:
        _full_windows(journal(), group)


def _full_linux(j, group):
    if tool("powerprofilesctl") and ok(["systemctl", "is-active", "-q", "power-profiles-daemon"], 5):
        old = run(["powerprofilesctl", "get"], 10)[1].strip()
        if old and old != "performance" and "performance" in run(["powerprofilesctl", "list"], 10)[1]:
            j.add(group, "cmd", {"at": "profile", "back": ["powerprofilesctl", "set", old], "may_fail": True}, group)
            run(["powerprofilesctl", "set", "performance"], 10)
    else:
        for p in Path("/sys/devices/system/cpu/cpufreq").glob("policy*"):
            if "performance" in read(p / "scaling_available_governors").split():
                set_sys(group, str(p / "scaling_governor"), "performance", group)
    if group != "game":
        return        # what follows is for a while, not for a whole day
    for name, value in (("/proc/sys/kernel/split_lock_mitigate", 0), ("/proc/sys/vm/compaction_proactiveness", 0)):
        set_sys("game", name, value, "game")
    if os.path.isdir("/run/systemd/system"):
        for unit in ("packagekit.service", "fwupd.service", "man-db.service", "plocate-updatedb.service", "updatedb.service", "fstrim.service"):
            if ok(["systemctl", "is-active", "-q", unit], 5) and ok(["systemctl", "stop", "--no-block", unit], 10) and unit == "packagekit.service":
                j.add("game", "cmd", {"at": unit, "back": ["systemctl", "start", "--no-block", unit], "may_fail": True}, "game")


HIGH = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"


def _full_windows(j, group):
    now = re.search(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", run(["powercfg", "/getactivescheme"], 15)[1], re.I)
    if now and now[0].lower() != HIGH and HIGH in run(["powercfg", "/list"], 15)[1].lower() and not machine.battery()[1]:
        j.add(group, "cmd", {"at": "plan", "back": ["powercfg", "/setactive", now[0]]}, group)
        run(["powercfg", "/setactive", HIGH], 15)
    if group != "game":
        return
    for s in ("WSearch", "DiagTrack", "MapsBroker"):
        if win.running(s):
            j.add("game", "cmd", {"at": s, "back": ["sc", "start", s], "may_fail": True}, "game")
            run(["sc", "stop", s], 20)
