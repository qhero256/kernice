# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""What people read, in the 12 languages.   python3 tests/test_words.py pt fr   says what is wrong in those two."""
import json
import re
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import core  # noqa: E402

LANG = ROOT / "ui/lang"
QUOTED = re.compile(r"“([^”]+)”")
HOLE = re.compile(r"\{\w+\}|<[^>]+>|https?://\S+|\b[\w.-]+\.(?:com|org|net|dev)\b")
# The letters each one is written in: a text without any of them was left in English.
LETTERS = {"ru": "\u0400-\u04ff", "ar": "\u0600-\u06ff", "hi": "\u0900-\u097f", "ja": "\u3040-\u30ff\u4e00-\u9fff", "ko": "\uac00-\ud7af", "zh": "\u4e00-\u9fff"}
# Words only technicians use, and the places where they may be because the text explains them or the person has to read them somewhere else.
HARD = {
    "en": r"registry|kernel|daemon|partitions?|caches?|swap|zram|sandbox\w*|bootloader|heap|pagefile|buffer|codecs?|container|metadata|latency|jitter|bandwidth|throttl\w+|overclock\w*|grub|u?efi|bios|initramfs|"
          r"fstab|systemd|polkit|dependenc\w+|repositor\w+|hash|threads?|clusters?|mft|chkdsk|sfc|dism|tcp|udp|dhcp|dns|proxy|root|cpu|gpu|nvme|trim|firmware|librar\w+|scripts?|backend|protocol|bytes?|snapshots?|encrypt\w*|vpn",
    "es": r"kernel|demonio|partici[oó]n\w*|cach[eé]\w*|swap|zram|sandbox|búfer|codecs?|contenedor|metadatos|latencia|ancho de banda|overclock\w*|grub|u?efi|bios|dependencias?|repositorios?|hash|hilos?|clúster\w*|mft|"
          r"chkdsk|sfc|dism|tcp|udp|dhcp|dns|proxy|root|cpu|gpu|nvme|trim|firmware|bibliotecas?|librer\w+|scripts?|protocolo|bytes?|privilegios|snapshots?|cifrad\w*|vpn"}
EXPLAINED = {"bx.k.script", "cli.h.do", "do.clock", "do.runtime", "ln.public", "nt.names", "nt.proxy", "nt.vpn", "rn.o.snapper", "ud.crypt", "up.boot"}
THEIRS = {"rn.o.back"}        # a button of the system that by chance is called like one of Kernice's


def book(code):
    return json.loads((LANG / f"{code}.json").read_text("utf-8"))


def holes(text):
    return Counter("<…>" if x[0] == "<" else x for x in HOLE.findall(text))        # what goes between < and > is said in each language


def wrong(code, words=None, en=None):
    """Everything that is wrong in a language, as (key, what)."""
    en, words, bad = en or book("en"), book(code) if words is None else words, []
    say = lambda k, what: bad.append((k, what))
    for k in sorted(en.keys() - words.keys()):
        say(k, "is missing")
    for k in sorted(words.keys() - en.keys()):
        say(k, "is not in English")
    labels = {}
    for k, v in en.items():
        labels.setdefault(v.lower(), []).append(k)
    for k in (k for k in en if k in words):
        a, b = en[k], words[k]
        if not isinstance(b, str) or not b.strip():
            say(k, "is empty")
            continue
        if holes(a) != holes(b):
            say(k, f"does not keep {' '.join((holes(a) - holes(b)) or ['(something is left over:)', *(holes(b) - holes(a))])}")
        if a.count("\n") != b.count("\n"):
            say(k, f"has {b.count(chr(10))} line breaks and has to have {a.count(chr(10))}")
        if b != b.strip() and a == a.strip() or "  " in b and "  " not in a:
            say(k, "has a space too many")
        if len(b) > 60 + 2.2 * len(a):
            say(k, "is much longer than in English")
        if code in LETTERS and re.search(r"[a-z]{3}", HOLE.sub("", a)) and not k.endswith(".k") and not re.search(f"[{LETTERS[code]}]", b) and b == a and " " in a and "qhero.net" not in a:
            say(k, "is still in English")
        for name in [] if k in THEIRS else QUOTED.findall(a):         # “the name of a button” has to be what that button says
            keys = labels.get(name.lower())
            if keys and all(x in words for x in keys) and not any(words[x].lower().rstrip(".") in b.lower() for x in keys):
                say(k, f"names “{name}”, which is called {' / '.join(sorted({words[x] for x in keys}))}")
    return bad


class Words(unittest.TestCase):
    def test_every_language_says_the_same(self):
        for f in sorted(LANG.glob("*.json")):
            with self.subTest(lang=f.stem):
                self.assertIn(f.stem, core.LANGS)
                self.assertEqual([], wrong(f.stem)[:20])

    def test_nobody_needs_to_be_a_technician(self):
        for code, hard in HARD.items():
            words, look = book(code), re.compile(rf"\b({hard})\b", re.I)
            found = [(k, m.group(0)) for k, v in words.items() if not k.endswith(".k") and k not in EXPLAINED for m in [look.search(HOLE.sub("", v))] if m]
            self.assertEqual([], found, code)

    def test_what_the_program_says_exists(self):
        """Every key in the code has its text, and there is no text that nobody says."""
        code = "\n".join(f.read_text("utf-8") for part in ("app/*.py", "ui/*.js", "ui/*.html", "packaging/*") for f in ROOT.glob(part) if f.is_file())
        en = book("en")
        said = set(re.findall(r"[\"'`]([a-z]\w*(?:\.[\w-]+)+)[\"'`]", code)) | {f"{a}.why" for a in re.findall(r"[\"'`]([a-z]\w*(?:\.[\w-]+)+)[\"'`]", code)}
        starts = set(re.findall(r"[\"'`]([a-z]\w*\.(?:[\w-]+\.)*[\w-]*)(?:[\"'`]\s*\+|\$?\{)", code))
        kinds = {k.split(".")[0] for k in en}
        ends = {".ok", ".bad"}                   # net.py puts them after the name of each step
        left = [k for k in en if k not in said and not any(k.startswith(x) for x in starts) and not any(k.endswith(e) and k[:-len(e)] in said for e in ends) and f'"{k}"' not in code]
        self.assertEqual([], left, "nobody says them")
        files = re.compile(r"\.(py|js|json|log|txt|exe|so|cur|lock|dll|conf|service|timer|html|css|svg|jpg|ico|plist|bak|md|pkg)$")
        lost = [k for k in sorted(said) if k not in en and k.split(".")[0] in kinds and not files.search(k) and not k.endswith(".why") and not any(x.startswith(k + ".") for x in en)]
        self.assertEqual([], lost, "they have no text")

    def test_the_readme_calls_things_by_their_name(self):
        """What it says to press is written in the window just like that, and its pictures and files are there."""
        for name, code in (("README.md", "en"), ("README.es.md", "es")):
            text, labels = (ROOT / name).read_text("utf-8"), {v.strip() for v in book(code).values()}
            part = text[text.index("## 🖱️"):text.index("## 📏")]
            told = re.findall(r"\*\*([^*|\n]+)\*\*", part) + re.findall(r"(?<!\*)\*([^*|\n]+)\*(?!\*)", part)
            self.assertEqual([], [x for m in told for x in m.split(" → ") if x not in labels], name)
            links = re.findall(r"(?:src=\"|\]\()(?!https?:|\.\./|#)([^\")]+)", text)
            self.assertEqual([], [x for x in links if not (ROOT / x).exists()], name)

    def test_the_readme_says_how_to_remove_it_next_to_how_to_install_it(self):
        """One line for each system to put it and one to take it away, before anything else, and they are the ones of the scripts."""
        raw = "https://raw.githubusercontent.com/qhero256/kernice/main/"
        for name in ("README.md", "README.es.md"):
            text = (ROOT / name).read_text("utf-8")
            put, away = text[text.index("## 📥"):text.index("## 🗑️")], text[text.index("## 🗑️"):text.index("## 🖱️")]
            for part, word in ((put, "install"), (away, "uninstall")):
                for line in (f"irm {raw}{word}.ps1 | iex", f"curl -fsSL {raw}{word}.sh | sh"):
                    self.assertIn(f"\n{line}\n```", part, name)
                    self.assertIn(f"#   {line}\n", (ROOT / line.split("/")[-1].split(" ")[0]).read_text("utf-8"))

    def test_nothing_is_left_of_the_tool_that_wrote_it(self):
        """Both READMEs were published with the end of a tool call stuck to their last line."""
        junk = re.compile(r"</?(?:antml:)?(?:content|invoke|parameter|function_calls)\b[^>\n]*>\s*$", re.M)
        places = ("app", "ui", "tests", "packaging", "docs", ".github")
        files = [f for d in places for f in (ROOT / d).rglob("*") if f.is_file()] + [f for f in ROOT.iterdir() if f.is_file()]
        for f in files:
            if f.suffix in (".md", ".py", ".js", ".json", ".css", ".html", ".yml", ".sh", ".ps1", ".xml", ".txt"):
                self.assertIsNone(junk.search(f.read_text("utf-8", "replace")), f)
        for name, end in (("README.md", "No warranty."), ("README.es.md", "Sin garantía.")):
            self.assertTrue((ROOT / name).read_text("utf-8").endswith(end + "\n"), name)


if __name__ == "__main__":
    n = 0
    for lang in sys.argv[1:] or sorted(f.stem for f in LANG.glob("*.json")):
        for key, what in wrong(lang):
            n += 1
            print(f"{lang}  {key}  {what}")
    sys.exit(f"{n} wrong" if n else 0)
