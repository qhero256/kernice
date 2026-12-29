#!/usr/bin/env python3
# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The pictures of the README (docs/img), taken in the real window with example data: nobody's PC is in them.

KERNICE_CHROME=/usr/bin/google-chrome python tests/pictures.py [--lang en,es] [--to docs/img] [page …]"""
import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pages  # noqa: E402

import know  # noqa: E402 - pages puts app/ within reach

DAY, GB, MB, NOW = 86400, 1 << 30, 1 << 20, int(time.time())
NAMES = ["Google Chrome", "Microsoft Teams", "Steam", "Photoshop", "Spotify", "Visual Studio Code", "Discord", "Mozilla Firefox", "OBS Studio", "LibreOffice", "Zoom", "VLC", "Telegram", "Dropbox", "GIMP", "Audacity", "Blender", "7-Zip"]
SHOTS = {"home": ("home", 800), "faults": ("fix/faults", 940), "state": ("pc/state", 900), "apps": ("clean/apps", 780), "guard": ("net/guard", 800), "undelete": ("files/undelete", 700), "auto": ("auto/rules", 860), "back": ("auto/back", 760)}


def example():
    """The world of the tests without what is there to break the window: names of a line and a half, letters of other alphabets…"""
    pages.EVIL, pages.LONG, pages.ARAB = "Example", "HP LaserJet", "Notes"
    pages.ODD = []
    pages.names = lambda n, more=(): (NAMES * (n // len(NAMES) + 1))[:min(n, len(NAMES))]
    pages.Covers.cover = staticmethod(lambda _name: None)
    old = pages.World.turn.__func__

    def turn(cls, *a, **k):
        old(cls, *a, **k)
        see, act = cls.looks, cls.acts
        hello, plan, live = see["hello"], see["plan"], see["live"]
        hello.update(changes=3)
        plan["startup"] = [{"id": x, "name": x, "ram": r * MB} for x, r in (("Microsoft Teams", 310), ("Spotify", 180), ("Dropbox", 140))]
        plan.update(clean=plan["clean"][:5], size=int(6.4 * GB))
        see["waiting"].update(report=None)
        for n, app in enumerate(see["memory"]["apps"]):
            app.update(mem=int((2.1 * GB) * 0.72 ** n) + 20 * MB, asleep=n == 3)
        see["disks"][1:] = [{**see["disks"][1], "name": "Seagate Expansion", "state": "ok", "why": []}]
        live["temps"] = [{"part": p, "name": n, "c": c, "max": m, "state": "ok"} for p, n, c, m in (("cpu", "Intel Core i5-10400", 52, 100), ("gpu", "NVIDIA GeForce GTX 1650", 47, 90), ("disk", "KINGSTON SA400S37240G", 41, 0))]
        live["fans"] = [{"name": "CPU", "rpm": 1180}]
        live["disks"] = [{"id": d["id"], "read": 2.4e7, "write": 6e6, "busy": 12} for d in see["disks"]]
        live["net"].update(links=live["net"]["links"][:1], up=1.1e7)
        live.update(cpu=18.0, uptime=3 * 3600 + 900, battery=None)
        for n, app in enumerate(see["apps"]):
            name = (NAMES[:3] + ["McAfee", "Candy Crush Saga"] + NAMES[3:])[n]
            app.update(name=name, version=f"{24 - n}.{n % 7}", maker="", size=int(3.1 * GB * 0.8 ** n), about=know.about(name))
        see["auto"]["rules"] = see["auto"]["rules"][:5]
        see["auto"]["said"] = [{"t": NOW - n * 40000, "k": k, "a": a} for n, (k, a) in enumerate((("au.squeezed", {"size": int(1.4 * GB)}), ("au.kept", {"n": 3}), ("au.checked", {"n": 0})))]
        see["history"][:] = [{"group": g, "key": k, "ids": [str(n)], "t": NOW - n * 9000, "n": 1, "size": 0, "side": "root", **more} for n, (g, k, more) in enumerate((("boost", "ads", {}), ("boost", "ai", {}), ("startup", "start:Spotify", {}), ("net", "nt.dns", {}), ("remove", "Zoom", {"size": 240 * MB, "days": 29})))]
        repair = act["scan_repair"][1]
        repair["events"] = [
            {"kind": "screen", "family": "gpu", "when": NOW - DAY, "what": "nvlddmkm.sys", "code": "0x00000116", "name": "VIDEO_TDR_FAILURE", "detail": "", "times": 3, "dates": [NOW - DAY, NOW - 4 * DAY, NOW - 9 * DAY], "weight": 3, "advice": ["go.drivers", "do.heat"]},
            {"kind": "cut", "family": "cut", "when": NOW - 2 * DAY, "what": "", "code": "", "name": "", "detail": "", "times": 1, "dates": [NOW - 2 * DAY], "weight": 2, "advice": ["do.power", "do.heat"]}]
        guard = act["guard_look"][1]
        guard["doors"], guard["odd"] = guard["doors"][:3], []
    pages.World.turn = classmethod(turn)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("--lang", default="en,es")
    p.add_argument("--to", default=str(pages.ROOT / "docs/img"))
    p.add_argument("page", nargs="*")
    o = p.parse_args()
    from playwright.sync_api import sync_playwright
    Path(o.to).mkdir(parents=True, exist_ok=True)
    example()
    web = pages.serve()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("KERNICE_CHROME") or None)
        pages.lock()
        for lang in o.lang.split(","):
            w = pages.Window(browser, web, lang, 1180, "full", "windows")
            for name in o.page or SHOTS:
                page, tall = SHOTS[name]
                w.page.set_viewport_size({"width": 1180, "height": tall})
                w.page.goto("about:blank")
                w.page.goto(f"{web.here}/#{page}", timeout=15000)
                w.page.wait_for_selector("#nav a", timeout=8000)
                w.js("__k.settle()")
                w.js("__k.again()" if name == "state" else "document.querySelector('details.card')?.setAttribute('open', '')" if name == "faults" else "0")
                w.page.wait_for_timeout(400)
                w.page.screenshot(path=str(Path(o.to) / f"{name}-{lang}.png"))
            w.close()
        browser.close()
    web.shutdown()
    return bool(pages.BAD) if hasattr(pages, "BAD") else 0


if __name__ == "__main__":
    sys.exit(main())
