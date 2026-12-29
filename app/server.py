# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The server of the window. Only this PC (127.0.0.1), only who has the key, and only the orders of the list. It closes by itself when
the window closes, so nothing of Kernice stays in memory."""
from __future__ import annotations

import contextlib
import hmac
import importlib
import json
import mimetypes
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import core
from core import ACTIONS, APP, HOME, INSTALLED, LANGS, LINUX, MAC, ROOT_DIR, UI, USER, VERSION, WIN, Ctx, Refused, door, language, open_url, perform, ps, read, run, settings, tool, written

KEY, ONCE = secrets.token_urlsafe(32), [secrets.token_urlsafe(24)]
CSP = "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
JOBS = {}


class Late:
    """A module that is loaded the first time something of it is used: opening the window loads almost nothing."""
    def __init__(self, name):
        self._name = name

    def __getattr__(self, what):
        return getattr(importlib.import_module(self.__dict__["_name"]), what)


auto, clean, games, memory, optimize, remove, setup, startup, tweaks, know = map(Late, "auto clean games memory optimize remove setup startup tweaks know".split())
last = [time.time()]        # when the page last asked for something
leaving = [0.0]             # when it said it was going
gone = [0.0]                # when Kernice was uninstalled from its own window


def _which():
    """Which Kernice is in the disk. An update leaves this window half with the old one and half with the new one: each piece is read when it is needed."""
    try:
        s = os.stat(APP / "core.py")
        return s.st_ino, s.st_size, s.st_mtime_ns
    except OSError:
        return None     # it is not there any more: that is not an update


MINE = _which()


# ----------------------------------------------------------------------------------------------------------------------------- jobs
class Job:
    def __init__(self, name, args):
        self.id, self.name, self.events, self.more = secrets.token_hex(8), name, [], threading.Condition()
        self.stop, self.over = threading.Event(), False
        self.ctx = Ctx(self.put, self.stop)
        threading.Thread(target=self.work, args=(args,), daemon=True).start()

    def put(self, e):
        with self.more:
            self.events.append(e)
            self.more.notify_all()

    def work(self, args):
        try:
            end = {"end": perform(self.name, args, self.ctx)}
            if self.name == "uninstall":
                end["end"], gone[0] = {"how": args["how"]}, time.time()
        except Refused as e:
            end = {"end": None, "error": e.key, "a": e.args_}
        except Exception as e:     # it is told, and Kernice goes on
            end = {"end": None, "error": "err.failed", "a": {"why": f"{type(e).__name__}: {e}"[:200]}}
        self.over = True
        self.put(end)

    def since(self, n, wait=20):
        with self.more:
            self.more.wait_for(lambda: len(self.events) > n, wait)
            return self.events[n:]


def begin(name, args):
    if not door(name):
        raise Refused("err.unknown")
    for i in [i for i, j in JOBS.items() if j.over and j.events and len(JOBS) > 40]:
        del JOBS[i]
    looks = "root" not in ACTIONS[name]
    if not looks and any(not j.over and "root" in ACTIONS[j.name] for j in JOBS.values()):
        raise Refused("err.busy")
    if name == "uninstall":
        args.update(how=setup.how(), pid=os.getpid())      # the uninstaller of Windows waits for this process to close
    job = Job(name, args)
    JOBS[job.id] = job
    return {"job": job.id}


# --------------------------------------------------------------------------------------------------------------- what can be looked at
def _memory(_a):
    return {"mem": memory.usage(), "apps": [{k: g[k] for k in ("name", "mem", "swap", "asleep", "can")} for g in memory.apps(least=12 << 20)][:60]}


def _game(what=None, no=None):
    """The game that is on, without loading that module if nobody has played."""
    now = getattr(sys.modules.get("games"), "NOW", {})
    return now.get(what, no) if what else now


def _hello(_a):
    s = settings()
    return {"version": VERSION, "os": "windows" if WIN else "mac" if MAC else "linux", "lang": language(), "langs": LANGS, "theme": s.get("theme", ""), "hide_donate": s.get("hide_donate", False),
            "donate_seen": s.get("donate_seen", 0), "uses": s.get("uses", 0), "now": time.time(), "playing": _game("name", ""),
            "changes": len(auto.history())}


KINDS = {"app": "*.exe;*.lnk;*.bat", "iso": "*.iso", "file": "*.*", "files": "*.*", "folder": ""}


def _choose(a):
    """The «open» window of the system. {"paths": […]}, or {"type": true} if there is none: then it is written by hand."""
    kind = a.get("kind") if a.get("kind") in KINDS else "app"
    many = kind == "files"
    if WIN:
        top = "Add-Type -AssemblyName System.Windows.Forms; $o=New-Object System.Windows.Forms.Form -Property @{TopMost=$true}; "
        text = ps(top + ("$d=New-Object System.Windows.Forms.FolderBrowserDialog; if($d.ShowDialog($o) -eq 'OK'){$d.SelectedPath}" if kind == "folder" else
                         "$d=New-Object System.Windows.Forms.OpenFileDialog -Property @{Filter=($env:K_KIND+'|'+$env:K_KIND);Multiselect=($env:K_MANY -eq '1')}; if($d.ShowDialog($o) -eq 'OK'){$d.FileNames}"),
                  600, K_KIND=KINDS[kind], K_MANY=str(int(many)))[1]
    elif MAC:
        what = 'choose folder with prompt "Kernice"' if kind == "folder" else 'choose file with prompt "Kernice"' + (" with multiple selections allowed" if many else "")
        text = run(["osascript", "-e", f"set r to {what}", "-e", "if class of r is not list then set r to {r}", "-e", 'set o to ""', "-e", "repeat with f in r", "-e", "set o to o & POSIX path of f & linefeed", "-e", "end repeat", "-e", "o"], 600)[1]
    elif tool("zenity"):
        text = run(["zenity", "--file-selection", "--title=Kernice", *(["--directory"] if kind == "folder" else ["--multiple", "--separator=\n"] if many else [])], 600,
                   env={"LC_ALL": os.environ.get("LC_ALL", os.environ.get("LANG", "C.UTF-8"))})[1]
    elif tool("kdialog"):
        text = run(["kdialog", *(["--getexistingdirectory"] if kind == "folder" else ["--getopenfilename", str(HOME), *(["--multiple", "--separate-output"] if many else [])])], 600)[1]
    else:
        return {"paths": [], "type": True}
    paths = [x.strip() for x in text.splitlines()]
    return {"paths": [x.rstrip("/") if MAC and len(x) > 1 else x for x in paths if os.path.isabs(x) and os.path.exists(x)]}


SAVED = {"lang": lambda v: v if v in LANGS else None, "theme": lambda v: v if v in ("light", "dark", "") else None, "hide_donate": bool, "donate_seen": lambda v: int(v), "uses": lambda v: int(v),
         "battery_tell": bool, "awake": lambda v: [str(x).lower()[:80] for x in v][:300]}


def _keep(a):
    change = {k: SAVED[k](v) for k, v in a.items() if k in SAVED}
    settings(**{k: v for k, v in change.items() if v is not None})
    return {}


def _open(a):
    """The browser of the user, only for these places."""
    url = str(a.get("url", ""))
    if not re.fullmatch(r"https://(www\.paypal\.com|qhero\.net|github\.com|www\.microsoft\.com|support\.microsoft\.com|learn\.microsoft\.com|catalog\.update\.microsoft\.com|linux-hardware\.org)/[\w\-./?=&%#:+]*", url) and not (MAC and re.fullmatch(r"x-apple\.systempreferences:com\.apple\.[\w.\-]+", url)) and not (WIN and re.fullmatch(r"ms-settings:[a-z\-]+", url)):
        raise Refused("err.unknown")
    open_url(url)
    return {}


def _new(_a):
    """Is there a newer Kernice? Only when the user asks."""
    from urllib.request import Request, urlopen

    from core import REPO
    try:
        with urlopen(Request(f"https://api.github.com/repos/{REPO}/releases/latest", headers={"User-Agent": "Kernice"}), timeout=15) as r:
            tag = str(json.loads(r.read(1 << 20)).get("tag_name", "")).lstrip("v")
    except (OSError, ValueError):
        raise Refused("err.net") from None

    def parts(v):
        return [int(x) for x in re.findall(r"\d+", v)]
    return {"new": tag if parts(tag) > parts(VERSION) else ""}


def _known(rows):
    """Each program with what it is for, in words: that is how somebody can decide without looking for it on the internet."""
    for x in rows:
        x["about"] = know.about(f"{x['name']} {x.pop('also', '')}", x.get("maker") or "", bool(x.get("needed")), x.get("sorts") or "", x.get("said") or "")
    return rows


def _apps(_a):
    return _known([{k: x.get(k) for k in ("id", "name", "version", "maker", "size", "date", "side", "needed", "said", "sorts", "also")} for x in remove.apps()])


def _icon(a):
    import tray
    return {**(tray.switch(bool(a["on"])) if "on" in a else {"on": tray.shown()}), "can": ROOT_DIR == INSTALLED}


def _ask(module, *names):
    """What a page shows when it opens: a function of its module that only looks."""
    return lambda _a: getattr(importlib.import_module(module), names[0])() if len(names) == 1 else {n: getattr(importlib.import_module(module), n)() for n in names}


LOOK = {
    "hello": _hello, "memory": _memory, "new": _new, "choose": _choose, "keep": _keep, "open": _open, "icon": _icon,
    "plan": lambda a: {**optimize.plan(bool(a.get("all"))), "paused": optimize.paused()},
    "tweaks": _ask("tweaks", "listing"), "clean": _ask("clean", "listing"), "disks": _ask("disks", "listing"), "wall": _ask("wall", "listing"), "live": _ask("sensors", "live"), "battery": _ask("battery", "state"),
    "clock": _ask("clock", "state"), "upgrade": _ask("upgrade", "report"), "modes": _ask("modes", "state"), "box": _ask("box", "wall"), "power": _ask("power", "state", "can"), "hands": _ask("hands", "state", "help"),
    "history": _ask("auto", "history"), "auto": _ask("auto", "state"), "waiting": _ask("offline", "can", "offers", "waits", "report"), "net": _ask("net", "state"), "apps": _apps,
    "startup": lambda _a: _known(startup.listing()),
    "games": lambda _a: [{k: g.get(k) for k in ("id", "name", "shop", "size")} for g in games.games()],
    "study": lambda a: games.study(str(a.get("id")), a.get("lang") if a.get("lang") in LANGS else "en"),
    "add": lambda a: games.add(str(a.get("path", ""))),
    "forget": lambda a: games.forget(str(a.get("id"))) or {},
    "turn": lambda a: auto.turn(a.get("on"), a.get("rules")),
}


# --------------------------------------------------------------------------------------------------------------------------- the wire
class Web(BaseHTTPRequestHandler):
    protocol_version, server_version, sys_version = "HTTP/1.1", "Kernice", ""
    timeout = 60
    disable_nagle_algorithm = True

    def log_message(self, *_a):
        pass

    def answer(self, code, body=b"", kind="application/json; charset=utf-8", extra=None):
        self.send_response(code)
        for k, v in {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": CSP, "Referrer-Policy": "no-referrer",
                     "Cross-Origin-Resource-Policy": "same-origin", **(extra or {})}.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, data, code=200):
        self.answer(code, written(data))

    def ours(self):
        """Another page of the browser cannot get here even if it makes its name point to this PC."""
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}" and self.headers.get("Origin", self.server.here) == self.server.here

    def known(self):
        return self.ours() and hmac.compare_digest(self.headers.get("X-Kernice", "").encode(), KEY.encode())

    def do_GET(self):
        if not self.ours():
            return self.answer(403)
        at = urlsplit(self.path)
        if at.path == "/api/cover":
            f = games.cover(parse_qs(at.query).get("id", [""])[0]) if self.known() else None
            return self.answer(200, f.read_bytes(), "image/jpeg") if f else self.answer(404)
        name = "index.html" if at.path == "/" else at.path.lstrip("/")
        f = UI / name
        if not re.fullmatch(r"(?:lang/)?[\w-]+\.(?:html|css|js|json|svg|png|jpg|ico|woff2)", name) or not f.is_file():
            return self.answer(404)
        kind = mimetypes.guess_type(name)[0] or "application/octet-stream"
        kind = {"js": "text/javascript", "css": "text/css", "json": "application/json", "html": "text/html", "svg": "image/svg+xml"}.get(name.rsplit(".", 1)[1], kind)   # the registry of Windows can say anything
        return self.answer(200, f.read_bytes(), kind + ("; charset=utf-8" if "image" not in kind else ""))

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0) if (self.headers.get("Content-Length") or "0").isdigit() else -1
        if not 0 <= size <= 1 << 20 or not self.ours():
            self.close_connection = True
            return self.answer(403)
        body = self.rfile.read(size)
        try:
            a = json.loads(body or b"{}")
            if not isinstance(a, dict):
                raise ValueError
        except ValueError:
            return self.answer(400)
        if self.path == "/api/enter":       # the key of the address works once: after that, whoever sees it cannot use it
            if ONCE and hmac.compare_digest(str(a.get("once", "")).encode(), ONCE[0].encode()) and not _stranger(self.client_address[1], self.server.server_port):
                ONCE.clear()
                last[0] = time.time()
                return self.json({"key": KEY})
            return self.answer(403)
        if not self.known():
            return self.answer(403)
        last[0], leaving[0] = time.time(), 0.0
        try:
            return self.json(self.route(self.path, a))
        except Refused as e:
            return self.json({"error": e.key, "a": e.args_})
        except (ConnectionError, TimeoutError):
            raise
        except Exception as e:
            return self.json({"error": "err.failed", "a": {"why": f"{type(e).__name__}: {e}"[:200]}})

    def same(self):
        if _which() not in (MINE, None):
            raise Refused("err.updated")

    def route(self, path, a):
        if path == "/api/do":
            self.same()
            return begin(str(a.get("action")), a.get("args") if isinstance(a.get("args"), dict) else {})
        if path in ("/api/job", "/api/stop"):
            job = JOBS.get(str(a.get("id")))
            if not job:
                raise Refused("err.unknown")
            if path == "/api/stop":
                job.stop.set()
                if job.name == "play" and _game():
                    _game("stop").set()
                return {}
            return {"events": job.since(int(a.get("from", 0))), "over": job.over}
        if path == "/api/jobs":
            return [{"id": j.id, "name": j.name} for j in JOBS.values() if not j.over]
        if path == "/api/bye":
            leaving[0] = time.time()
            return {}
        look = LOOK.get(path[5:]) if path.startswith("/api/") else None
        if not look:
            raise Refused("err.unknown")
        self.same()
        return look(a)


def _stranger(theirs, ours):
    """Is it another person of this PC who calls? The address of the window goes in the arguments of the browser, and in Linux and macOS all can read
    those. What does not say whose it is, is let in: the key is still needed."""
    if LINUX:
        for f in ("/proc/net/tcp", "/proc/net/tcp6"):
            for line in read(f, 1 << 24).splitlines()[1:]:
                r = line.split()
                if len(r) > 7 and r[1].endswith(f":{theirs:04X}") and r[2].endswith(f":{ours:04X}"):
                    return int(r[7]) not in (os.getuid(), 0)
    elif MAC:       # it only shows what is of this person: our end is there, and theirs has to be too
        rows = run(["/usr/sbin/lsof", "-nP", f"-iTCP:{theirs}", "-sTCP:ESTABLISHED", "-Fn"], 10)[1]
        return f":{ours}->" in rows and f":{theirs}->" not in rows
    return False


# ------------------------------------------------------------------------------------------------------------------------ the window
def _snapped(exe):
    """The Chromium of snap, which cannot use our folder: it, or the little file that calls it."""
    with contextlib.suppress(OSError), open(exe, "rb") as f:
        start = f.read(4096)
        return os.path.realpath(exe).startswith("/usr/bin/snap") or start.startswith(b"#!") and b"/snap/" in start
    return True


def _browsers():
    """Those of this PC that can show a window without tabs, the one that takes less first. Edge comes with Windows."""
    if WIN:
        found = [Path(os.environ.get(v, ""), p) for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA") for p in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe",
                 r"BraveSoftware\Brave-Browser\Application\brave.exe")]
    elif MAC:
        found = [Path("/Applications", p) for p in ("Google Chrome.app/Contents/MacOS/Google Chrome", "Microsoft Edge.app/Contents/MacOS/Microsoft Edge", "Brave Browser.app/Contents/MacOS/Brave Browser")]
    else:
        there = map(shutil.which, ("chromium", "chromium-browser", "google-chrome-stable", "google-chrome", "microsoft-edge-stable", "brave-browser", "vivaldi-stable"))
        return list({os.path.realpath(x): x for x in there if x and not _snapped(x)}.values())
    return [str(p) for p in found if p.is_file()]


def _browser(url, left):
    """The next one of those that are left. With none, whatever the user has for a page."""
    while left:
        with contextlib.suppress(OSError):
            return subprocess.Popen([left.pop(0), f"--app={url}", f"--user-data-dir={USER / 'window'}", "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-background-networking",
                                     "--disable-sync", "--disable-features=Translate,msEdgeSidebarV2", "--window-size=1180,780", *["--password-store=basic"][:LINUX]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    open_url(url)
    return None


def _own(url):
    """Linux: a window of our own with the WebKitGTK of the system, which takes less than a browser. None if it is not there."""
    python = next((p for p in ("/usr/bin/python3", sys.executable) if os.access(p, os.X_OK)), None)
    if not python or subprocess.run([python, "-I", "-c", "import gi;gi.require_version('Gtk','3.0');\ntry: gi.require_version('WebKit2','4.1')\nexcept ValueError: gi.require_version('WebKit2','4.0')"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False).returncode:
        return None
    p = subprocess.Popen([python, "-I", "-B", str(APP / "window.py"), str(UI / "kernice.svg"), str(USER / "window")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    p.stdin.write(url + "\n")
    p.stdin.close()
    return p if p.stdout.readline().strip() == "ready" else None


def serve(show=True, page=""):
    """Opens the window, at that page if one is given, and lasts as long as it does."""
    web = ThreadingHTTPServer(("127.0.0.1", 0), Web)
    web.daemon_threads = True
    web.here = f"http://127.0.0.1:{web.server_port}"
    url = f"{web.here}/#{ONCE[0]}" + (f"/{page}" if re.fullmatch(r"[a-z]+(?:/[a-z]+)?", page) else "")
    threading.Thread(target=web.serve_forever, args=(0.5,), daemon=True).start()
    threading.Thread(target=core.leftovers, daemon=True).start()
    if (USER / "asleep.json").is_file():       # a game was cut in the middle
        with contextlib.suppress(Exception):
            games.rescue()
    window, mine, left, since = None, False, [], time.time()
    settings(uses=int(settings().get("uses", 0)) + 1)
    if not show or os.environ.get("KERNICE_URL"):
        print(url, flush=True)
    elif LINUX and (window := _own(url)):
        mine = True
    else:
        left = _browsers()
        window = _browser(url, left)
    start = time.time()
    try:
        while True:
            time.sleep(0.5)
            if any(not j.over for j in JOBS.values()):
                continue      # it never leaves something half done, even with the window closed
            now = time.time()
            if ONCE and window and not mine and window.poll() and now - since > (1 if window.returncode < 0 else 8):      # it fell before showing anything
                window, since = _browser(url, left), now
            if gone[0]:
                if window and window.poll() is None and now - gone[0] < 12:     # time to read the goodbye
                    continue
                break
            if mine and window.poll() is not None or window and not mine and window.poll() is not None and now - start > 20 and now - last[0] > 5:
                break
            if leaving[0] and now - leaving[0] > 4 or now - last[0] > (300 if last[0] > start else 120):
                break
    except KeyboardInterrupt:
        pass
    if _game():
        _game("stop").set()
    if window and window.poll() is None and (gone[0] or not mine):
        with contextlib.suppress(OSError):
            window.terminate()
    web.shutdown()
    if gone[0]:
        for _ in range(20):       # the browser takes a moment to let go of its files
            if not setup.last_trace() or not USER.exists():
                break
            time.sleep(0.5)


