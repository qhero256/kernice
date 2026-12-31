# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Kernice in the desktops of Linux, for real: a screen that nobody sees, the desktop on it, and what a person would look at and press.

python3 tests/desks.py dist xfce [folder for the photos]      Only in GitHub Actions, or in a virtual machine with KERNICE_REALLY=1.
The icon starts with the session and is drawn, its menu opens, a click opens the window, the notices are seen (and not in reading mode),
the pointer moves with the keys, and everything that was touched in the desktop comes back."""
import contextlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from more import BAD, K, act, fetch, go, right, see, wrong  # noqa: E402
from real import SUDO, install, newest, sh, spent  # noqa: E402

TOOLS = "xvfb x11-utils x11-xserver-utils xdotool imagemagick python3-pil libglib2.0-bin dbus-daemon dconf-cli tesseract-ocr polkitd pkexec"
DESKS = {      # what it calls itself, how it starts and what has to be installed
    "xfce": ("XFCE", ["xfce4-session"], "xfce4-session xfce4-panel xfce4-settings xfce4-notifyd xfdesktop4 xfwm4 xfconf"),
    "kde": ("KDE", ["startplasma-x11"], "plasma-desktop plasma-workspace kwin-x11 breeze kde-cli-tools"),
    "mate": ("MATE", ["mate-session"], "mate-session-manager mate-panel mate-settings-daemon marco mate-notification-daemon mate-control-center dconf-gsettings-backend"),
    "lxqt": ("LXQt", ["startlxqt"], "lxqt-session lxqt-panel lxqt-notificationd lxqt-config openbox pcmanfm-qt"),
    "cinnamon": ("X-Cinnamon", ["cinnamon-session", "--session", "cinnamon"], "cinnamon cinnamon-session xapp-sn-watcher dconf-gsettings-backend"),
    "gnome": ("ubuntu:GNOME", ["gnome-session", "--session=ubuntu"], "ubuntu-session gnome-shell gnome-shell-extension-appindicator gjs librsvg2-common yaru-theme-gnome-shell dconf-gsettings-backend"),
}
TRAY, WATCHER, SCREEN = "net.qhero.Kernice.Tray", "org.kde.StatusNotifierWatcher", ":7"
OURS = ((34, 128, 196), (112, 120, 132), (214, 138, 20), (205, 52, 52))      # the colours of the icon
SHOTS, SHOT = [Path("shots")], [0]


def out(*cmd, timeout=20):
    code, text, _err = sh([str(c) for c in cmd], timeout)
    return text.strip() if code == 0 else ""


def shot(name):
    """A photo of the whole screen."""
    SHOT[0] += 1
    f = SHOTS[0] / f"{SHOT[0]:02d}-{name}.png"
    sh(["import", "-window", "root", str(f)], 30)
    return f


def spots(photo, cell=8):
    """The boxes (left, top, right, bottom) with something in them in a photo of black and white, the biggest first."""
    from PIL import Image
    d = photo.resize((photo.width // cell, photo.height // cell), Image.BOX).point(lambda v: 255 * (v > 0))
    left, boxes = {(i % d.width, i // d.width) for i, v in enumerate(d.getdata()) if v}, []
    while left:
        todo, box = [left.pop()], []
        while todo:
            i, j = todo.pop()
            box.append((i, j))
            near = {(i + p, j + q) for p in (-1, 0, 1) for q in (-1, 0, 1)} & left
            left -= near
            todo += near
        xs, ys = [i for i, _ in box], [j for _, j in box]
        boxes.append((min(xs) * cell, min(ys) * cell, max(xs) * cell + cell, max(ys) * cell + cell))
    return sorted(boxes, key=lambda b: (b[0] - b[2]) * (b[3] - b[1]))


def differs(a, b):
    """Where two photos are not the same."""
    from PIL import Image, ImageChops
    x, y = (Image.open(f).convert("RGB") for f in (a, b))
    return spots(ImageChops.difference(x, y).convert("L").point(lambda v: 255 * (v > 12)))


def ours(photo, box):
    """How many dots of this box have the colour of the icon."""
    from PIL import Image
    return sum(any(max(abs(p - q) for p, q in zip(dot, c)) < 14 for c in OURS) for dot in Image.open(photo).convert("RGB").crop(box).getdata())


def middle(photo, box):
    """The middle of our icon in this box: another one may have come in beside it at the same time."""
    from PIL import Image
    im = Image.open(photo).convert("RGB")
    dots = [(x, y) for x in range(box[0], min(box[2], im.width)) for y in range(box[1], min(box[3], im.height)) if any(max(abs(p - q) for p, q in zip(im.getpixel((x, y)), c)) < 14 for c in OURS)]
    return tuple(sorted(d[n] for d in dots)[len(dots) // 2] for n in (0, 1))


def read(part, how):
    """The words of a piece of a photo and where they are, as a person would read them."""
    from PIL import Image, ImageOps, ImageStat
    if ImageStat.Stat(part).median[0] < 128:
        part = ImageOps.invert(part)
    four = ImageOps.autocontrast(part.resize((part.width * 4, part.height * 4), Image.LANCZOS))
    four.save(f := SHOTS[0] / "read.png")
    rows = [r.split("\t") for r in out("tesseract", f, "-", "--psm", how, "tsv", timeout=60).splitlines()[1:]]
    f.unlink()
    return [(r[11], [int(v) // 4 for v in r[6:10]]) for r in rows if len(r) > 11 and r[11].strip()]


def word(photo, what, box):
    """The middle of a word that is written inside this box of a photo. What is inside a frame, like a button, is only read if the frame is left out."""
    from PIL import Image, ImageStat
    part = Image.open(photo).convert("L").crop(box)
    said = read(part, "11")
    print("  it reads:", " ".join(w for w, _ in said)[:200], flush=True)
    for w, (x, y, wide, tall) in said:
        if what in w:
            return box[0] + x + wide // 2, box[1] + y + tall // 2
    back = ImageStat.Stat(part).median[0]
    for x, y, to, end in spots(part.point(lambda v: 255 * (abs(v - back) > 5)), 4):
        if 40 <= to - x <= 200 and 16 <= end - y <= 60 and any(what in w for w, _ in read(part.crop((x + 7, y + 7, to - 7, end - 7)), "7")):
            return box[0] + (x + to) // 2, box[1] + (y + end) // 2
    return None


def big(boxes, wide=120, tall=40):
    return next((b for b in boxes if b[2] - b[0] >= wide and b[3] - b[1] >= tall), None)


def owner():
    """Who has the name of the icon in the bus: its connection, or nothing."""
    return (re.findall(r"':[\d.]+'", out("gdbus", "call", "--session", "-d", "org.freedesktop.DBus", "-o", "/org/freedesktop/DBus", "-m", "org.freedesktop.DBus.GetNameOwner", TRAY)) or [""])[0].strip("'")


def number():
    return next(iter(re.findall(r"uint32 (\d+)", out("gdbus", "call", "--session", "-d", "org.freedesktop.DBus", "-o", "/org/freedesktop/DBus", "-m", "org.freedesktop.DBus.GetConnectionUnixProcessID", owner() or "x"))), "")


def panel():
    """The icons that the panel says it has."""
    return out("gdbus", "call", "--session", "-d", WATCHER, "-o", "/StatusNotifierWatcher", "-m", "org.freedesktop.DBus.Properties.Get", WATCHER, "RegisteredStatusNotifierItems")


def until(test, limit):
    end = time.time() + limit
    while not (got := test()):
        if time.time() > end:
            return got
        time.sleep(1)
    return got


def there():
    return (o := owner()) and (o in panel() or f"-{number()}-1" in panel())


def wishes():
    """Everything this person likes, as the desktop sees it: a value that is written down and is the one it had from the factory is the same."""
    rows = out("gsettings", "list-recursively", timeout=60).splitlines()
    for channel in out("xfconf-query", "-l").splitlines()[1:] if shutil.which("xfconf-query") else ():
        rows += [f"{channel.strip()} {r}" for r in out("xfconf-query", "-c", channel.strip(), "-lv").splitlines()]
    with contextlib.suppress(OSError):
        rows += (Path.home() / ".config/kwinrc").read_text("utf-8").splitlines()
    return sorted(r for r in rows if r.strip())


def back(before, what):
    """Nothing of the desktop is different from before."""
    now = wishes()
    right(f"after «{what}» the desktop is as it was", before == now)
    print("   ", [r for r in now if r not in before][:6], [r for r in before if r not in now][:6], flush=True)


def icon(desk):
    at = time.time()
    came = until(owner, 120)
    if not until(there, 30):
        shot("no-icon")
        print("  the icon:", came or "it did not start", "· now:", owner() or "it is not running", "· the panel:", panel() or "it does not answer", flush=True)
        if not came:
            wrong("the desktop did not start the icon")
        if not owner():
            sh(["/usr/bin/python3", "-I", "-B", "-c", "import sys; sys.path.insert(0, '/opt/kernice/app'); import tray; tray._start(tray.light(sys.executable, tray.HERE))"])
        if not right("the panel shows the icon", until(there, 60)):
            return None
    print(f"  the panel has the icon {time.time() - at:.0f} s after looking for it: {panel()[:300]}", flush=True)
    time.sleep(15)      # until the desktop has finished appearing
    mb, cpu = spent(number())
    time.sleep(30)
    print(f"SPENDS icon in {desk}: {mb:.2f} MB, {spent(number())[1] - cpu:.2f} s of processor in 30 s", flush=True)
    with_ = shot("icon")
    sh(["/usr/bin/python3", "-I", "-B", "/opt/kernice/app/tray.py", "stop"])
    right("when it is told to go, it goes", until(lambda: not owner(), 10))
    time.sleep(3)
    without = shot("without")
    see("tray", "tray.switch(True)")
    right("and it comes back", until(there, 40))
    time.sleep(3)
    again = shot("again")
    boxes = [b for b in differs(without, again) if ours(again, b) > 40 and b[2] - b[0] <= 96 and b[3] - b[1] <= 96]
    print("  what changed on the screen:", differs(without, again)[:8], "· with the colour of the icon:", boxes, "·", ours(with_, boxes[0]) if boxes else 0, flush=True)
    if not right("the icon is drawn", boxes):
        return None
    return middle(again, max(boxes, key=lambda b: ours(again, b)))


def press(x, y, button=1):
    sh(["xdotool", "mousemove", str(x), str(y), "click", str(button)], 10)


def windows():
    return [r for r in out("pgrep", "-af", r"kernice\.py open").splitlines() if "pgrep" not in r]


def seen():
    """The window of Kernice that is on the screen: its size."""
    found = re.findall(r"Geometry: (\d+)x(\d+)", out("xdotool", "search", "--onlyvisible", "--name", "Kernice", "getwindowgeometry", "%@"))
    return next((f"{w} × {h}" for w, h in found if int(w) > 600 and int(h) > 400), "")


def close():
    sh(["pkill", "-f", r"kernice\.py open"], 10)
    until(lambda: not windows(), 15)
    sh(["pkill", "-f", "user-data-dir.*[Kk]ernice"], 10)
    time.sleep(2)


def menu(at):
    clean = shot("clean")
    press(*at, 3)
    time.sleep(2)
    opened = shot("menu")
    box = big(differs(clean, opened), 100, 100)
    right(f"its menu opens: {box}", box)
    sh(["xdotool", "key", "Escape"], 10)
    time.sleep(1)
    press(*at)
    if not until(windows, 8):      # some panels open the menu with any button: the first thing in it is to open Kernice
        shot("click")
        sh(["xdotool", "key", "Down"], 10)
        sh(["xdotool", "key", "Return"], 10)
    right("a click opens Kernice", until(windows, 10))
    at = time.time()
    size = until(seen, 180)      # it is 14 to 18 s, but there are days when the browser alone needs more than a minute in the cloud
    print(f"  after {time.time() - at:.0f} s: {size or 'nothing'} · {(out('pgrep', '-af', 'user-data-dir|window.py').splitlines() or ['no browser'])[0][:200]}", flush=True)
    if not right("and its window is seen", size):
        for exe in ("google-chrome-stable", "chromium"):
            code, _text, err = sh(["timeout", "20", exe, "--user-data-dir=" + tempfile.mkdtemp(), "--no-first-run", "--app=data:text/html,<title>Kernice</title>"], 40)
            print(f"  {exe}: {code} {(err or '')[:900]}", flush=True)
            shot("browser")
    time.sleep(4)
    shot("window")
    close()


def stir():
    """Somebody is there and moves: until then GNOME keeps the notice that is on the screen, and the next ones wait behind it."""
    sh(["xdotool", "key", "Escape", "mousemove", "300", "500", "sleep", "0.3", "mousemove", "320", "520"], 10)


def notices():
    stir()
    time.sleep(8)
    calm = shot("calm")
    see("auto", "auto.notify('tray.on', 'en')")
    time.sleep(2)
    right(f"a notice is seen: {big(differs(calm, now := shot('notice')))} {now.name}", big(differs(calm, now)))
    stir()
    time.sleep(12)
    calm = shot("calm")
    act("power", {"what": "lock", "when": {"in": 1}})
    box = until(lambda: big(differs(calm, shot("last-minute"))), 20)
    right(f"the notice of the last minute is seen: {box}", box)
    if not box:
        return right("and it can be called off", (act("power_cancel") or {}).get("cancelled"))
    time.sleep(1)
    at = word(shot("last-minute"), "Cancel", box)
    print(f"  its button: {at}", flush=True)
    if right("it has a button to call it off", at):
        press(*at)
        right("and the button calls it off", until(lambda: not (see("power", "power.state()", quiet=True) or {}).get("on"), 10))
    time.sleep(3)
    shot("called-off")
    return None


def reading():
    before = wishes()
    got = act("mode", {"to": "read"}, may=("err.nolight",)) or {}
    print("  ", [r for r in wishes() if r not in before][:8], out("xrandr", "--verbose")[:0], flush=True)
    if "md.noquiet" not in got.get("did", ["md.noquiet"]):
        time.sleep(4)
        calm = shot("reading")
        see("auto", "auto.notify('tray.on', 'en')")
        time.sleep(2)
        right("reading, the notices are not seen", not big(differs(calm, shot("reading-notice"))))
    act("mode", {"to": "even"})
    time.sleep(1)
    back(before, "reading")


def hands():
    can = see("hands", "hands.state()") or {}
    for what in ("mouse", "sticky", "big", "keyboard"):
        if not (can.get(what) or {}).get("can"):      # the page does not offer it in this desktop
            print(f"  {what}: there is no way here", flush=True)
            continue
        before = wishes()
        got = act("hands", {"what": what, "on": True}, may=("hd.install",)) or {}
        time.sleep(3)
        if what in ("mouse", "sticky"):
            print(f"  the screen itself says: {see('hands', f'hands._xkb({what!r})', quiet=True)}", flush=True)
        shot(what)
        if got.get("on"):
            act("hands", {"what": what, "on": False})
        elif got:      # it opened the settings of the desktop
            sh(["pkill", "systemsettings"], 10)
        time.sleep(1)
        back(before, what)


def goodbye():
    print("  ", (sh(["kernice", "uninstall", "--yes"], 200)[1] or "")[-300:], flush=True)
    right("without Kernice there is no icon", until(lambda: not owner(), 90))
    time.sleep(3)
    shot("gone")


def within(desk):
    log = open(SHOTS[0] / "session.txt", "w", encoding="utf-8")      # noqa: SIM115 — it is of the session until the end
    session = subprocess.Popen(DESKS[desk][1], stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
    try:
        at = []
        go("icon", lambda: at.append(icon(desk)))
        if at and at[0]:
            go("menu", menu, at[0])
        for f in (notices, reading, hands, goodbye):
            go(f.__name__, f)
    finally:
        with contextlib.suppress(OSError):
            os.killpg(session.pid, 15)
        if K.p:
            K.p.kill()
    print("\n--- what the desktop said\n" + (SHOTS[0] / "session.txt").read_text("utf-8", errors="replace")[-(3000 if BAD else 300):])
    print(f"\n===== {desk}: " + ("ALL WELL" if not BAD else "WRONG"))
    for b in BAD:
        print("  !", b)
    return 1 if BAD else 0


def main(folder, desk, photos="shots"):
    name, _start, get = DESKS[desk]
    SHOTS[0] = Path(photos).resolve()
    if folder == "within":
        return within(desk)
    SHOTS[0].mkdir(parents=True, exist_ok=True)
    if not fetch(*TOOLS.split(), *get.split()):
        sys.exit("The packages of the desktop did not come.")
    install(newest(folder))
    who = out("id", "-un")      # in this machine nobody can type a password: who asks for permission has it
    rule = 'polkit.addRule(function(action, subject) { if (subject.user == "WHO") return polkit.Result.YES; });'.replace("WHO", who)
    subprocess.run([*SUDO, "tee", "/etc/polkit-1/rules.d/10-test.rules"], input=rule, text=True, stdout=subprocess.DEVNULL, check=True)
    screen = subprocess.Popen(["Xvfb", SCREEN, "-screen", "0", "1280x800x24", "-nolisten", "tcp"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    until(lambda: Path("/tmp/.X11-unix/X" + SCREEN[1:]).exists(), 20)      # noqa: S108 — it is where X puts it
    env = {**os.environ, "DISPLAY": SCREEN, "XDG_CURRENT_DESKTOP": name, "XDG_SESSION_DESKTOP": desk, "XDG_SESSION_TYPE": "x11", "XDG_RUNTIME_DIR": tempfile.mkdtemp(prefix="run-"), "LIBGL_ALWAYS_SOFTWARE": "1"}
    if desk == "gnome":
        env["GNOME_SHELL_SESSION_MODE"] = "ubuntu"      # as its own entry of the log-in screen does: the icons near the clock come with it
    env.pop("DBUS_SESSION_BUS_ADDRESS", None)
    try:
        return subprocess.run(["dbus-run-session", "--", sys.executable, __file__, "within", desk, str(SHOTS[0])], env=env, timeout=1500).returncode
    finally:
        screen.kill()


if __name__ == "__main__":
    if not (os.environ.get("GITHUB_ACTIONS") or os.environ.get("KERNICE_REALLY")):
        sys.exit("This changes the whole system: only in a machine that is thrown away.")
    sys.exit(main(*sys.argv[1:]))
