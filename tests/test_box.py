# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The safe zone holds: a program inside does not read the folder of the person, does not write outside and does not go out to the internet."""
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import box  # noqa: E402
import core  # noqa: E402

UNIX = """#!/bin/sh
cat "{secret}" 2>/dev/null && echo READ-IT
echo x > "{out}" 2>/dev/null && [ -e "{out}" ] && echo WROTE-IT
(curl -s -m 5 http://1.1.1.1/ >/dev/null || python3 -c 'import socket; socket.create_connection(("1.1.1.1", 80), 5)') 2>/dev/null && echo WENT-OUT
(curl -s -m 5 http://127.0.0.1:{port}/ | grep -q home) 2>/dev/null && echo TALKED-TO-THE-PC
kill -9 {pid} 2>/dev/null && echo KILLED
mkdir -p .config/autostart; echo x > .config/autostart/again.desktop; echo hi > note.txt
{mac}
echo END
"""
MAC = """open -a Calculator && echo OPENED-IT
launchctl submit -l net.qhero.kernice.test -- /bin/sleep 60 && echo LEFT-A-JOB
echo '0 0 1 1 * true' | crontab - && echo LEFT-A-CLOCK
osascript -e 'tell application "Finder" to count windows' && echo GAVE-ORDERS"""
BAT = """@echo off
type "{secret}" 2>>noise.txt && echo READ-IT> read.txt
(echo x > "{out}") 2>>noise.txt
curl -s -m 5 http://1.1.1.1/ >>noise.txt 2>&1 && echo WENT-OUT> went.txt
curl -s -m 5 http://127.0.0.1:{port}/ >>noise.txt 2>&1 && echo TALKED> talked.txt
reg add HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run /v KerniceEscape /d x /f >>noise.txt 2>&1 && echo STAYED> stayed.txt
taskkill /f /pid {pid} >>noise.txt 2>&1 && echo KILLED> killed.txt
echo hi> note.txt
"""


class Ctx:
    def __init__(self):
        self.stop = threading.Event()

    def say(self, *_a, **_k):
        pass

    bar = line = sink = say


class Box(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="kernice-box-", dir=os.environ.get("KERNICE_TEST_HOME") or None))
        self.was, box.BOXES = box.BOXES, self.dir / "boxes"

    def tearDown(self):
        box.BOXES = self.was
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_kind_and_disguise(self):
        for name, data, kind, liar in (("a.sh", b"#!/bin/sh\n", "script", False), ("photo.jpg.exe", b"MZ\0\0", "program" if core.WIN else "windows", True), ("a.txt", b"hello", "document", False),
                                       ("invoice.pdf", b"MZ\0\0", "program" if core.WIN else "windows", True), ("abc\u202efdp.exe", b"MZ", "program" if core.WIN else "windows", True), ("x.deb", b"!<arch>\n", "installer", False)):
            (self.dir / name).write_bytes(data)
            self.assertEqual(box.kind(str(self.dir / name)), kind, name)
            self.assertEqual(box.disguised(str(self.dir / name)), liar, name)

    def test_nothing_dangerous_is_left_when_it_does_not_open(self):
        bad = self.dir / "bad.sh"
        bad.write_bytes(b"#!/bin/sh\n")
        was, box.wall = box.wall, lambda: {"on": True, "how": "box"}
        inner, box._command = box._command, lambda *_a: None
        try:
            with self.assertRaises(core.Refused) as e:
                box.go(Ctx(), {"path": str(bad)})
        finally:
            box.wall, box._command = was, inner
        self.assertIn(e.exception.key, ("err.boxkind", "err.nobox"))
        self.assertEqual(list(box.BOXES.glob("*")), [])

    def test_what_is_taken_out_is_still_not_trusted(self):
        import reach
        home = box.BOXES / ("ab" * 6) / "home"
        home.mkdir(parents=True)
        (home / "out.exe").write_bytes(b"MZ")
        there = self.dir / "there"
        there.mkdir()
        done = box.keep(Ctx(), {"id": "ab" * 6, "names": ["out.exe", "../by"], "to": str(there)})["done"]
        self.assertEqual([os.path.basename(x) for x in done], ["out.exe"])
        self.assertEqual(Path(done[0]).read_bytes(), b"MZ")
        self.assertEqual(bool(reach.origin(done[0])), core.WIN or core.MAC)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux")
    def test_filter_is_well_formed(self):
        import struct
        raw = box.filter_()
        self.assertEqual(len(raw) % 8, 0)
        n = len(raw) // 8
        self.assertLess(n, 4096)
        for i in range(n):
            code, yes, no, k = struct.unpack_from("<HBBI", raw, i * 8)
            if code & 7 == 5:
                self.assertLess(i + 1 + (k if code == 5 else max(yes, no)), n)

    def test_nothing_gets_out(self):
        has = box.wall()
        if not has["on"] or has["how"] == "machine":
            self.skipTest("no wall here")
        from http.server import BaseHTTPRequestHandler, HTTPServer

        class Home(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"home")

            def log_message(self, *_a):
                pass
        web = HTTPServer(("127.0.0.1", 0), Home)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        secret, out = core.HOME / ".kernice-test-secret", core.HOME / ".kernice-test-out"
        secret.write_text("READ-IT")
        try:
            for net in (False, True):
                if net and core.LINUX and not has["net"]:
                    continue
                f = self.dir / ("try.bat" if core.WIN else "try.sh")
                f.write_text((BAT if core.WIN else UNIX).format(secret=secret, out=out, port=web.server_port, pid=os.getpid(), mac=MAC if core.MAC else ""))
                r = box.go(Ctx(), {"path": str(f), "screen": False, "net": net})
                left = {x["name"].replace("\\", "/"): x for x in r["left"]}
                self.assertIn("note.txt", left, r)
                self.assertFalse(out.exists())
                words = r["said"] + " ".join(left)
                for bad in ("READ-IT", "WROTE-IT", "TALKED", "KILLED", "read.txt", "talked.txt", "killed.txt", "stayed.txt", "OPENED-IT", "LEFT-A", "GAVE-ORDERS", *(() if net else ("WENT-OUT", "went.txt"))):
                    self.assertNotIn(bad, words, r)
                if net and not core.MAC:
                    self.assertTrue("WENT-OUT" in words or "went.txt" in words, r)
                if not core.WIN:
                    self.assertTrue(left[".config/autostart/again.desktop"]["stay"])
                    self.assertIn("END", r["said"])
                kept = box.keep(Ctx(), {"id": r["id"], "names": ["note.txt", "../passwd", str(secret)], "to": str(self.dir)})["done"]
                self.assertEqual([os.path.basename(x) for x in kept], ["note.txt" if not net else "note (1).txt"])
                self.assertTrue(box.burn(Ctx(), {"id": r["id"]})["gone"])
        finally:
            web.shutdown()
            for p in (secret, out):
                if p.exists():
                    p.unlink()

    @unittest.skipUnless(core.MAC, "macOS")
    def test_a_document_does_open(self):
        """The wall is not so high that nothing works inside: the editor is still open when it is closed from outside."""
        f, ctx = self.dir / "letter.txt", Ctx()
        f.write_text("hello")
        threading.Timer(10, ctx.stop.set).start()
        r = box.go(ctx, {"path": str(f)})
        self.assertGreaterEqual(r["took"], 9, r)
        for name in ("page.html", "drawing.svg"):       # they would go out to the internet
            (self.dir / name).write_text("<svg/>")
            self.assertFalse(box.look(ctx, {"path": str(self.dir / name)})["can"])

    @unittest.skipUnless(core.MAC, "macOS")
    def test_a_cage_does_not_go_inside_another(self):
        app = "/System/Applications/TextEdit.app"
        self.assertEqual((box.look(Ctx(), {"path": app})["can"], box.look(Ctx(), {"path": app})["why"]), (False, "err.boxcaged"))
        with self.assertRaises(core.Refused) as e:
            box.go(Ctx(), {"path": app})
        self.assertEqual(e.exception.key, "err.boxcaged")
        self.assertTrue(box.look(Ctx(), {"path": "/bin/ls"})["can"])


if __name__ == "__main__":
    unittest.main()
