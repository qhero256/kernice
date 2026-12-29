# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The window's server as a page sees it: who can get in, and every page of the app asked for once on this system. Nothing is changed."""
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

TMP = Path(os.path.realpath(tempfile.mkdtemp(prefix="kernice-")))
os.environ["KERNICE_STATE"] = str(TMP / "state")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import core  # noqa: E402
import server  # noqa: E402

ENGLISH = json.loads((core.UI / "lang/en.json").read_text(encoding="utf-8"))
CI = bool(os.environ.get("CI"))
PAGES = ("hello", "memory", "plan", "tweaks", "clean", "disks", "wall", "live", "battery", "clock", "upgrade", "modes", "box", "power", "hands", "history", "auto", "waiting", "net", "apps", "startup", "games", "new", "icon")
LOOKS = ("net_check", "dev_look", "doctor_look", "guard_look", "keep_look", "orphans_look", "renew_look", "missing_look", "scan_drivers", "scan_repair", "debloat_look")
QUIET = {"err.windows", "err.none", "err.nobattery", "err.notools", "err.mac", "err.linux", "err.system", "err.offline", "err.net"}      # a “no” said well


def texts(x, at=""):
    """Every sentence an answer asks for: {"k": key, "a": data}."""
    if isinstance(x, dict):
        for k, a in (("k", "a"), ("key", "a")):
            if isinstance(x.get(k), str) and isinstance(x.get(a, {}), dict) and re.fullmatch(r"[a-z]+\.[\w.]+", x[k]):
                yield at, x[k], x.get(a, {})
        for k, v in x.items():
            yield from texts(v, f"{at}.{k}")
    elif isinstance(x, list):
        for v in x:
            yield from texts(v, at)


class Page:
    """Someone who talks to the server."""

    def __init__(self):
        self.key = ""

    def ask(self, method, path, body=None, **head):
        c = http.client.HTTPConnection("127.0.0.1", WEB.server_port, timeout=300)
        c.request(method, path, body if isinstance(body, (bytes, type(None))) else json.dumps(body), {"X-Kernice": self.key, **{k.replace("_", "-"): v for k, v in head.items()}})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data

    def api(self, name, **a):
        code, data = self.ask("POST", f"/api/{name}", a)
        assert code == 200, (name, code)
        return json.loads(data)

    def do(self, name, **args):
        got = self.api("do", action=name, args=args)
        if "job" not in got:
            return got
        seen, end = 0, time.time() + 420
        while time.time() < end:
            j = self.api("job", id=got["job"], **{"from": seen})
            seen += len(j["events"])
            for e in j["events"]:
                if "end" in e and not isinstance(e["end"], (int, float)):
                    return e if e.get("error") else e["end"]
            time.sleep(0.05)
        raise AssertionError(f"{name} never ended")


def setUpModule():
    global WEB, ME
    WEB = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Web)
    WEB.here = f"http://127.0.0.1:{WEB.server_port}"
    WEB.daemon_threads = True
    threading.Thread(target=WEB.serve_forever, daemon=True).start()
    ME = Page()
    ME.key = server.KEY


def tearDownModule():
    WEB.shutdown()
    WEB.server_close()


class Door(unittest.TestCase):
    def test_nobody_gets_in(self):
        me, here = ME, f"127.0.0.1:{WEB.server_port}"
        other = Page()
        self.assertEqual(other.ask("POST", "/api/hello", {})[0], 403)                                        # without the key
        self.assertEqual(me.ask("POST", "/api/hello", {}, Host="evil.example")[0], 403)                      # a name that points to this PC
        self.assertEqual(me.ask("POST", "/api/hello", {}, Origin="https://evil.example")[0], 403)            # another page
        self.assertEqual(me.ask("POST", "/api/hello", {}, Host=here, Origin=f"http://{here}")[0], 200)
        self.assertEqual(me.ask("GET", "/", Host="evil.example")[0], 403)
        self.assertEqual(me.ask("POST", "/api/hello", b"[1]")[0], 400)
        self.assertEqual(me.ask("POST", "/api/hello", b"{")[0], 400)

    def test_only_its_own_files(self):
        for path in ("/../app/core.py", "/..%2fapp%2fcore.py", "/%2e%2e/app/core.py", "/lang/../../app/core.py", "//etc/passwd", "/..\\app\\core.py", "/C:/Windows/win.ini", "/lang", "/nothing.js"):
            code, data = ME.ask("GET", path)
            self.assertNotEqual(code, 200, path)
            self.assertNotIn(b"import", data)
        self.assertEqual(ME.ask("GET", "/app.js")[0], 200)

    def test_only_orders_that_exist(self):
        self.assertEqual(ME.api("nothing")["error"], "err.unknown")
        self.assertIn("error", ME.do("no_such_order"))
        self.assertIn("error", ME.api("open", url="file:///etc/passwd"))
        self.assertIn("error", ME.api("open", url="https://evil.example/"))

    def test_a_window_of_the_version_before(self):
        """It was updated with the window open: nothing is done with half of each."""
        was, server.MINE = server.MINE, (0, 0, 0)
        try:
            self.assertEqual((ME.api("hello")["error"], ME.api("do", action="wake", args={"names": []})["error"]), ("err.updated", "err.updated"))
            self.assertEqual((ME.api("jobs"), ME.api("nothing")["error"]), ([], "err.unknown"))
        finally:
            server.MINE = was
        self.assertIn("version", ME.api("hello"))

    def test_key_once(self):
        server.ONCE[:] = ["one-time"]
        p = Page()
        self.assertEqual(p.ask("POST", "/api/enter", {"once": "other"})[0], 403)
        self.assertEqual(json.loads(p.ask("POST", "/api/enter", {"once": "one-time"})[1])["key"], server.KEY)
        self.assertEqual(p.ask("POST", "/api/enter", {"once": "one-time"})[0], 403)


class Order(unittest.TestCase):
    """That nobody gets lost: every page is in one module, no module is a long list, and each page says what it is for."""
    def test_every_page_has_its_place(self):
        main = (core.UI / "app.js").read_text(encoding="utf-8")
        block = re.search(r"^const MODULES = \{(.*?)^\};", main, re.S | re.M).group(1)
        modules = {m: re.findall(r'"(\w+)"', x) for m, x in re.findall(r"(\w+): \[(.*?)\]", block)}
        inside = [x for some in modules.values() for x in some]
        made = [x for f in core.UI.glob("*.js") for x in re.findall(r"^PAGES\.(\w+) =", f.read_text(encoding="utf-8"), re.M)]
        self.assertEqual(sorted([*inside, "home", "guide"]), sorted(made))
        self.assertLessEqual(len(modules), 7)
        self.assertLessEqual(max(map(len, modules.values())), 6)
        wanted = [f"nav.{m}" for m in modules] + [f"m.{m}.s" for m in modules] + [f"p.{x}{y}" for x in inside for y in ("", ".s", ".k")]
        self.assertEqual([k for k in wanted if not ENGLISH.get(k)], [])
        draws = re.search(r"^const ICONS = \{(.*?)^\};", main, re.S | re.M).group(1)
        self.assertEqual([x for x in [*modules, *inside] if not re.search(rf"\b{x}: \"", draws)], [])
        doors = re.findall(r': "(\w+)"', re.search(r"^const TROUBLES = \{(.*?)\};", main, re.M).group(1))
        self.assertEqual([x for x in doors if x not in inside and x not in modules], [])

    @unittest.skipUnless(shutil.which("node"), "it needs Node")
    def test_no_name_twice(self):
        """All the files of the window share their names: the second `const` with the same one stops its whole file."""
        whole = "\n".join(f.read_text("utf-8") for f in sorted(core.UI.glob("*.js")))
        got = subprocess.run([shutil.which("node"), "--check", "-"], input=whole, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(got.returncode, 0, got.stderr[-600:])
        names = re.findall(r"(?m)^(?:async )?function\*? (\w+)", whole)
        self.assertEqual(sorted({n for n in names if names.count(n) > 1}), [])

    @unittest.skipUnless((core.ROOT_DIR / "AGENTS.md").exists(), "it is only in the author's PC")
    def test_the_guide_for_who_follows(self):
        """AGENTS.md names every module of the program, and none that is not there."""
        text = (core.ROOT_DIR / "AGENTS.md").read_text(encoding="utf-8").split("## Módulos")[1].split("\n## ")[0]
        self.assertEqual(sorted(re.findall(r"`(\w+\.py)`", text)), sorted(f.name for f in core.APP.glob("*.py")))


class Everything(unittest.TestCase):
    """No page fails, and every sentence that comes exists."""

    def check(self, name, got, took):
        said = sorted({(k, *sorted(a)) for _, k, a in texts(got)})
        if CI:
            print(f"  {name}: {took:.1f} s, {len(json.dumps(got))} bytes")
        if isinstance(got, dict) and got.get("error"):
            self.assertIn(got["error"], QUIET, f"{name}: {got}")
        for k, *has in said:
            self.assertIn(k, ENGLISH, f"{name} says a sentence that does not exist")
            self.assertLessEqual(set(re.findall(r"\{(\w+)\}", ENGLISH[k])), set(has), f"{name}: {k} lacks data")

    def run_all(self, names, ask):
        for name in names:
            with self.subTest(name):
                start = time.time()
                got = ask(name)
                self.check(name, got, time.time() - start)

    def test_pages(self):
        self.run_all(PAGES, ME.api)

    def test_looks(self):
        self.run_all(LOOKS, ME.do)

    def test_files(self):
        f = TMP / "some.txt"
        f.write_text("hello " * 5000, encoding="utf-8")
        for name in ("pack_look", "shred_look", "stuck_look", "mend_look"):
            with self.subTest(name):
                self.check(name, ME.do(name, paths=[str(f)]), 0)
        self.check("box_look", ME.do("box_look", path=str(f)), 0)

    def test_first_of_each(self):
        apps = ME.api("apps")
        self.assertGreater(len(apps), 0)
        own = [a for a in apps if a.get("can", True)][:2]
        for a in own:
            with self.subTest(a["name"]):
                self.check("remove_plan", ME.do("remove_plan", id=a["id"]), 0)
        for d in ME.api("disks")[:1]:
            self.check("genuine_look", ME.do("genuine_look", id=d["id"]), 0)


if __name__ == "__main__":
    unittest.main()
