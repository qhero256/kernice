#!/usr/bin/env python3
# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Builds what is downloaded: python3 packaging/build.py deb|rpm|tar|pkg|exe → dist/

Everything comes from this folder. Mac and Windows also carry the Python of python.org / astral-sh, whose sums are in `PYTHONS`."""
import gzip
import hashlib
import io
import math
import os
import plistlib
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile
import zlib
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DIST = ROOT / "dist"
sys.path.insert(0, str(ROOT / "app"))
sys.dont_write_bytecode = True
import core  # noqa: E402
import tray  # noqa: E402

V = core.VERSION
SITE = f"https://github.com/{core.REPO}"
WHEN = int(os.environ.get("SOURCE_DATE_EPOCH") or time.time())
PYTHONS = dict(line.split()[::-1] for line in (HERE / "pythons.txt").read_text("utf-8").splitlines() if line and line[0] != "#")      # address → sum
WHO = "Qhero <25888804+qhero256@users.noreply.github.com>"
WHAT = "Makes your PC fast again, repairs it and keeps it like that"


def program(to):
    """What Kernice is, with nothing of who builds it."""
    shutil.copytree(ROOT / "app", to / "app", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "ui", to / "ui")
    for f in ("LICENSE", "LEGAL.md", "LEGAL.es.md"):
        shutil.copy(ROOT / f, to / f)


def put(path, text, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, "utf-8", newline="\n")
    path.chmod(mode)


def said(key):
    """[(language, text)] of what the system itself shows, English first."""
    return [(code, core.text(key, code)) for code in core.LANGS if code == "en" or core.text(key, code) != core.text(key, "en")]


def fetch(name):
    """One of the Pythons, checked."""
    url = next(u for u in PYTHONS if name in u)
    data = urllib.request.urlopen(url, timeout=120).read()      # noqa: S310 — https, and its sum is checked
    if hashlib.sha256(data).hexdigest() != PYTHONS[url]:
        sys.exit(f"{url}: it is not the one that was checked")
    return data


def even(folder):
    """The same dates and permissions whoever builds it."""
    folder.chmod(0o755)
    for base, folders, files in os.walk(folder):
        for n in folders + files:
            p = Path(base, n)
            if not p.is_symlink():
                p.chmod(0o755 if p.is_dir() or os.access(p, os.X_OK) else 0o644)
                os.utime(p, (WHEN, WHEN))


# --------------------------------------------------------------------------------------------------------------------------- Linux
def linux(to, prefix):
    """The files of Linux as they stay in the PC. `prefix`: /usr in a package, /usr/local if there is no package to look after them."""
    home, share = to / "opt/kernice", to / prefix[1:] / "share"
    program(home)
    put(home / "kernice-root", '#!/bin/sh\n# The administrator\'s part of Kernice: the system asks for permission for this file and for nothing else.\nexec /usr/bin/python3 -I -B /opt/kernice/app/kernice.py root "$@"\n', 0o755)
    put(to / prefix[1:] / "bin/kernice", '#!/bin/sh\nexec /usr/bin/python3 -I -B /opt/kernice/app/kernice.py "$@"\n', 0o755)
    lines = [f"{field}{'' if code == 'en' else f'[{code}]'}={text}" for field, key in (("Comment", "desk.what"), ("Keywords", "desk.words")) for code, text in said(key)]
    put(share / "applications/kernice.desktop", "\n".join(["[Desktop Entry]", "Type=Application", "Name=Kernice", *lines, "Exec=kernice open", "Icon=kernice", "Terminal=false", "Categories=System;Settings;", "StartupNotify=true", "StartupWMClass=kernice", ""]))
    (share / "icons/hicolor/scalable/apps").mkdir(parents=True)
    shutil.copy(ROOT / "ui/kernice.svg", share / "icons/hicolor/scalable/apps/kernice.svg")
    (share / "icons/hicolor/128x128/apps").mkdir(parents=True)      # a PC with the bare minimum may not have what reads an .svg
    (share / "icons/hicolor/128x128/apps/kernice.png").write_bytes(png(128))
    asks = "".join(f"\n    <message{'' if code == 'en' else f' xml:lang={quoteattr(code)}'}>{escape(text)}</message>" for code, text in said("desk.ask"))
    put(to / "usr/share/polkit-1/actions/net.qhero.kernice.policy", f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE policyconfig PUBLIC "-//freedesktop//DTD PolicyKit Policy Configuration 1.0//EN" "http://www.freedesktop.org/standards/PolicyKit/1/policyconfig.dtd">
<policyconfig>
  <vendor>Qhero</vendor>
  <vendor_url>{SITE}</vendor_url>
  <icon_name>kernice</icon_name>
  <action id="net.qhero.kernice">
    <description>Kernice</description>{asks}
    <defaults><allow_any>auth_admin</allow_any><allow_inactive>auth_admin</allow_inactive><allow_active>auth_admin_keep</allow_active></defaults>
    <annotate key="org.freedesktop.policykit.exec.path">/opt/kernice/kernice-root</annotate>
  </action>
</policyconfig>
""")
    at = tray.place()
    put(to / at["at"][1:], at["text"])
    even(to)


# Python writes nothing in the system by itself: what is compiled is made once here (half the memory at every start) and leaves with the rest.
READY = "/usr/bin/python3 -m compileall -q /opt/kernice/app >/dev/null 2>&1 || true; [ ! -f /var/lib/kernice/boot.json ] || /usr/bin/python3 -I -B /opt/kernice/app/kernice.py ready || true"
LEAVE = "[ -f /opt/kernice/app/kernice.py ] && /usr/bin/python3 -I -B /opt/kernice/app/kernice.py farewell || true"
CLEAN = 'find /opt/kernice/app -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null || true'


def deb(tmp):
    linux(tmp, "/usr")
    size = sum(f.stat().st_size for f in tmp.rglob("*") if f.is_file()) // 1024
    put(tmp / "DEBIAN/control", f"""Package: kernice
Version: {V}
Architecture: all
Maintainer: {WHO}
Installed-Size: {size}
Depends: python3 (>= 3.8)
Recommends: pkexec | policykit-1
Suggests: gir1.2-webkit2-4.1 | gir1.2-webkit2-4.0, python3-gi
Section: utils
Priority: optional
Homepage: {SITE}
Description: {WHAT}
 Frees memory, cleans, repairs, removes programs whole, looks after disks,
 battery and internet, and puts everything back as it was if you ask for it.
""")
    put(tmp / "DEBIAN/postinst", f"#!/bin/sh\nset -e\n[ \"$1\" = configure ] || exit 0\n{READY}\n", 0o755)
    put(tmp / "DEBIAN/prerm", f"#!/bin/sh\nif [ \"$1\" = remove ]; then\n  {LEAVE}\nfi\n{CLEAN}\n", 0o755)
    put(tmp / "DEBIAN/postrm", '#!/bin/sh\ncase "$1" in remove|purge) rm -f /opt/kernice/came /opt/kernice/made; [ -e /var/lib/kernice/keep ] || rm -rf /var/lib/kernice ;; esac\nrmdir /opt/kernice 2>/dev/null || true\n', 0o755)
    subprocess.run(["dpkg-deb", "--root-owner-group", "-Zxz", "--build", str(tmp), str(DIST / f"kernice_{V}_all.deb")], check=True)


def rpm(tmp):
    tree = tmp / "tree"
    linux(tree, "/usr")
    folders = [f"%dir /{f.relative_to(tree)}" for f in sorted(tree.rglob("*")) if f.is_dir() and {"hicolor", "polkit-1"} & set(f.parts)]      # a system without them would keep them empty
    files = "\n".join(["%dir /opt/kernice", "/opt/kernice/*", *folders, *(f"/{f.relative_to(tree)}" for f in sorted(tree.rglob("*")) if f.is_file() and f.relative_to(tree).parts[0] != "opt")])
    put(tmp / "kernice.spec", f"""%global __os_install_post %{{nil}}
%global _build_id_links none
Name: kernice
Version: {V}
Release: 1
Summary: {WHAT}
License: GPL-3.0-or-later
URL: {SITE}
BuildArch: noarch
AutoReqProv: no
Requires: python3 >= 3.8
Recommends: polkit
%description
Frees memory, cleans, repairs, removes programs whole, looks after disks, battery and internet, and puts everything back as it was if you ask for it.
%install
cp -a {tree}/. %{{buildroot}}/
%post
{READY}
%preun
if [ "$1" = 0 ]; then
  {LEAVE}
fi
{CLEAN}
%postun
if [ "$1" = 0 ]; then rm -rf /opt/kernice; [ "$KERNICE_LEAVING" = keep ] || [ -e /var/lib/kernice/keep ] || rm -rf /var/lib/kernice; fi
%posttrans
{READY}
%files
%defattr(-,root,root,-)
{files}
""")
    subprocess.run(["rpmbuild", "-bb", "--define", f"_topdir {tmp}/rpm", "--define", "_binary_payload w19.zstdio" if "--zstd" in sys.argv else "_binary_payload w9.xzdio", str(tmp / "kernice.spec")], check=True, stdout=subprocess.DEVNULL)
    shutil.copy(next((tmp / "rpm/RPMS").rglob("*.rpm")), DIST / f"kernice-{V}.noarch.rpm")


def tar(tmp):
    """For the Linux without .deb or .rpm: the same files and the script that puts them in their place."""
    top = tmp / f"kernice-{V}"
    linux(top / "tree", "/usr/local")
    for name in ("install.sh", "uninstall.sh"):
        shutil.copy(ROOT / name, top / name)
    even(top)

    def plain(i):
        i.uid = i.gid = 0
        i.uname = i.gname = "root"
        i.mtime = WHEN
        return i
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as t:
        t.add(top, top.name, filter=plain)
    with open(DIST / f"kernice-{V}-linux.tar.gz", "wb") as f, gzip.GzipFile(filename="", mode="wb", fileobj=f, compresslevel=9, mtime=WHEN) as z:
        z.write(raw.getvalue())


# ----------------------------------------------------------------------------------------------------------------------------- mac
SPARE = ("lib/python3.13/test", "lib/python3.13/idlelib", "lib/python3.13/tkinter", "lib/python3.13/turtledemo", "lib/python3.13/ensurepip", "lib/python3.13/lib2to3", "lib/python3.13/site-packages", "lib/python3.13/turtle.py", "include", "share", "lib/pkgconfig")


def pkg(tmp):
    inside = "Library/Application Support/Kernice/program"
    tree, home = tmp / "tree", tmp / "tree" / inside
    program(home)
    for arch, name in (("arm64", "aarch64-apple-darwin"), ("x86_64", "x86_64-apple-darwin")):
        with tarfile.open(fileobj=io.BytesIO(fetch(name))) as t:
            t.extractall(tmp / arch, **({"filter": "tar"} if hasattr(tarfile, "tar_filter") else {}))      # noqa: S202 — its sum was checked
        py = tmp / arch / "python"
        for s in SPARE:
            shutil.rmtree(py / s) if (py / s).is_dir() else (py / s).unlink() if (py / s).exists() else None
        for f in [*py.glob("lib/libt*"), *py.glob("lib/tcl*"), *py.glob("lib/tk*"), *py.glob("lib/itcl*"), *py.glob("lib/thread*"), *py.glob("lib/python3.13/lib-dynload/_tkinter*"), *(f for f in py.glob("bin/*") if not f.name.startswith("python3"))]:
            shutil.rmtree(f) if f.is_dir() else f.unlink()
        shutil.move(py, home / f"python-{arch}")
    run = f'exec "/{inside}/python/bin/python3" -I -B "/{inside}/app/kernice.py"'
    put(tree / "usr/local/bin/kernice", f'#!/bin/sh\n{run} "$@"\n', 0o755)
    app = tree / "Applications/Kernice.app/Contents"
    put(app / "MacOS/Kernice", f"#!/bin/sh\n{run} open\n", 0o755)
    (app / "Resources").mkdir()
    icns(tmp, app / "Resources/Kernice.icns")
    (app / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleName": "Kernice", "CFBundleIdentifier": "net.qhero.kernice", "CFBundleExecutable": "Kernice", "CFBundleIconFile": "Kernice", "CFBundlePackageType": "APPL", "CFBundleShortVersionString": V, "CFBundleVersion": V,
        "LSMinimumSystemVersion": "11.0", "LSUIElement": True, "LSArchitecturePriority": ["arm64", "x86_64"], "NSHumanReadableCopyright": "© 2026 Qhero · GPL-3.0-or-later"}))
    agent = tray.place()
    text = agent["text"].replace(escape(sys.executable), f"/{inside}/python/bin/python3")
    if f"/{inside}/python/bin/python3" not in text:
        sys.exit("the icon would start with the Python of this machine")
    put(tree / agent["at"][1:], text)
    even(tree)
    put(tmp / "scripts/preinstall", f"""#!/bin/sh
at="/{inside}"
if [ -x "$at/python/bin/python3" ]; then      # an update: the one that is open closes first
  who=$(stat -f %u /dev/console)
  launchctl bootout "gui/$who/net.qhero.kernice.tray" 2>/dev/null
  rm -rf "$at"
fi
exit 0
""", 0o755)
    put(tmp / "scripts/postinstall", f"""#!/bin/sh
cd "/{inside}" || exit 1
arch=x86_64
[ "$(sysctl -n hw.optional.arm64 2>/dev/null)" = 1 ] && arch=arm64
rm -rf python && mv "python-$arch" python && rm -rf python-arm64 python-x86_64
python/bin/python3 -m compileall -q app python/lib >/dev/null 2>&1
who=$(stat -f %u /dev/console)
[ "$who" -gt 500 ] && launchctl bootstrap "gui/$who" "{agent['at']}" 2>/dev/null
exit 0
""", 0o755)
    subprocess.run(["pkgbuild", "--root", str(tree), "--scripts", str(tmp / "scripts"), "--identifier", "net.qhero.kernice", "--version", V, "--install-location", "/", "--ownership", "recommended", "--component-plist", str(still(tmp, tree)), str(tmp / "part.pkg")], check=True)
    put(tmp / "dist.xml", f"""<?xml version="1.0" encoding="utf-8"?>
<installer-gui-script minSpecVersion="2"><title>Kernice</title><options customize="never" require-scripts="false" hostArchitectures="arm64,x86_64"/>
<domains enable_anywhere="false" enable_currentUserHome="false" enable_localSystem="true"/><os-version min="11.0"/><license file="LICENSE"/>
<choices-outline><line choice="all"/></choices-outline><choice id="all" title="Kernice"><pkg-ref id="net.qhero.kernice"/></choice>
<pkg-ref id="net.qhero.kernice" version="{V}">part.pkg</pkg-ref></installer-gui-script>
""")
    (tmp / "res").mkdir()
    shutil.copy(ROOT / "LICENSE", tmp / "res/LICENSE")
    subprocess.run(["productbuild", "--distribution", str(tmp / "dist.xml"), "--package-path", str(tmp), "--resources", str(tmp / "res"), str(DIST / f"Kernice-{V}.pkg")], check=True)


def still(tmp, tree):
    """The app stays where it is put: without this the installer looks for another copy in the Mac and updates that one."""
    subprocess.run(["pkgbuild", "--analyze", "--root", str(tree), str(tmp / "parts.plist")], check=True, stdout=subprocess.DEVNULL)
    parts = plistlib.loads((tmp / "parts.plist").read_bytes())
    for p in parts:
        p["BundleIsRelocatable"] = False
    (tmp / "parts.plist").write_bytes(plistlib.dumps(parts))
    return tmp / "parts.plist"


def icns(tmp, to):
    """The icon of Mac, with what macOS brings."""
    one, folder = tmp / "kernice.png", tmp / "Kernice.iconset"
    one.write_bytes(png(1024))
    folder.mkdir()
    for n in (16, 32, 128, 256, 512):
        for name, px in ((f"icon_{n}x{n}.png", n), (f"icon_{n}x{n}@2x.png", n * 2)):
            subprocess.run(["sips", "-z", str(px), str(px), str(one), "--out", str(folder / name)], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["iconutil", "-c", "icns", str(folder), "-o", str(to)], check=True)


# ------------------------------------------------------------------------------------------------------------------------- Windows
def exe(tmp):
    program(tmp / "program")
    (tmp / "program/ui/kernice.ico").write_bytes(ico())
    (tmp / "program/ui/kernice.png").write_bytes(png(128))
    (tmp / "bin").mkdir()
    (tmp / "bin/kernice.cmd").write_bytes(b'@"%~dp0..\\python\\python.exe" -I -B "%~dp0..\\app\\kernice.py" %*\r\n')
    for arch in ("amd64", "win32", "arm64"):
        with zipfile.ZipFile(io.BytesIO(fetch(f"embed-{arch}.zip"))) as z:
            z.extractall(tmp / f"python-{arch}")      # noqa: S202 — its sum was checked
    words = tray.place()["text"]
    for here, there in ((str(Path(sys.executable).with_name("pythonw.exe")), r"{app}\python\pythonw.exe"), (repr(str(core.INSTALLED / "app"))[1:-1], r"{code:Twice|{app}\app}")):
        if here not in words:
            sys.exit(f"the icon would not start: {words}")
        words = words.replace(here, there)
    words = words.replace('"', '""')
    text = (HERE / "kernice.iss").read_text("utf-8")
    for name, value in {"FROM": tmp, "OUT": DIST, "V": V, "SITE": SITE, "RUN": words, "ARGS": words.partition(" ")[2]}.items():
        text = text.replace(f"@@{name}@@", str(value))
    (tmp / "kernice.iss").write_text(text, "utf-8-sig")
    subprocess.run([shutil.which("iscc") or r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe", "/Qp", str(tmp / "kernice.iss")], check=True)


# --------------------------------------------------------------------------------------------------------------------- the icon
def picture(n):
    """The drawing of ui/kernice.svg, n×n: red, green, blue and how solid each dot is. Neither Windows nor Mac bring what reads an .svg, nor does every Linux."""
    def tile(x, y, left, top, w, h, r):          # how far is the edge of a rectangle with round corners (inside, below zero)
        a, b = abs(x - left - w / 2) - w / 2 + r, abs(y - top - h / 2) - h / 2 + r
        return math.hypot(max(a, 0), max(b, 0)) + min(max(a, b), 0) - r

    def stroke(x, y, x1, y1, x2, y2, r):
        dx, dy = x2 - x1, y2 - y1
        t = max(0, min(1, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)))
        return math.hypot(x - x1 - t * dx, y - y1 - t * dy) - r
    shapes = ((tile, (6, 6, 116, 116, 28), 0x0A1628), (tile, (26, 26, 15, 76, 5), 0x8FDCFF), (stroke, (100, 33, 62, 64, 7.5), 0x4DB4EC),
              (stroke, (62, 64, 100, 95, 7.5), 0x2280C4), (stroke, (62, 64, 62.01, 64, 11), 0xEAF7FF))
    step, out = 128 / n, bytearray()
    for j in range(n):
        for i in range(n):
            x, y, red, green, blue, solid = (i + 0.5) * step, (j + 0.5) * step, 0.0, 0.0, 0.0, 0.0
            for far, where, colour in shapes:
                ink = max(0.0, min(1.0, 0.5 - far(x, y, *where) / step))
                if ink:
                    whole = ink + solid * (1 - ink)
                    red, green, blue = ((c * ink + old * solid * (1 - ink)) / whole for c, old in ((colour >> 16, red), (colour >> 8 & 255, green), (colour & 255, blue)))
                    solid = whole
            out += bytes((round(red), round(green), round(blue), round(solid * 255)))
    return bytes(out)


def png(n):
    def part(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    dots = picture(n)
    rows = b"".join(b"\0" + dots[y * n * 4:(y + 1) * n * 4] for y in range(n))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0)) + part(b"IDAT", zlib.compress(rows, 9)) + part(b"IEND", b"")


def ico():
    """The icon of Windows: dots for the small ones, as every version of Windows reads them, and .png for the big one."""
    sizes, head, body = (16, 20, 24, 32, 40, 48, 64, 256), b"", b""
    for n in sizes:
        if n == 256:
            data = png(n)
        else:
            dots = picture(n)
            rows = [b"".join(dots[i + 2:i + 3] + dots[i + 1:i + 2] + dots[i:i + 1] + dots[i + 3:i + 4] for i in range(y * n * 4, (y + 1) * n * 4, 4)) for y in reversed(range(n))]
            data = struct.pack("<IiiHHIIiiII", 40, n, n * 2, 1, 32, 0, 0, 0, 0, 0, 0) + b"".join(rows) + bytes((n + 31) // 32 * 4 * n)
        head += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(data), 6 + 16 * len(sizes) + len(body))
        body += data
    return struct.pack("<HHH", 0, 1, len(sizes)) + head + body


if __name__ == "__main__":
    DIST.mkdir(exist_ok=True)
    for kind in sys.argv[1:]:
        if kind.startswith("--"):
            continue
        with tempfile.TemporaryDirectory(prefix="kernice-build-") as t:
            {"deb": deb, "rpm": rpm, "tar": tar, "pkg": pkg, "exe": exe}[kind](Path(t).resolve())
    for f in sorted(DIST.iterdir()):
        print(f"{f.stat().st_size / 1e6:7.2f} MB  {f.name}")
