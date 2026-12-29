# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""What starts with the PC, and turning it off and on the same way each system does."""
from __future__ import annotations

import html
import os
import plistlib
import re
import shlex
from pathlib import Path

import memory
from core import HOME, MAC, WIN, Refused, action, journal, language, needs_root, ok, raw, read, run, set_file, who
from tweaks import autostart_off

if WIN:
    import win

RUN = [("user", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run", "Run"), ("root", r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Run", "Run"),
       ("root", r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run", "Run32")]
APPROVED = r"{}\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
# The session does not work well without these
NEEDED = re.compile(r"(securityhealth|windows ?defender|realtek|rtk|nvidia|amd|igfx|synaptics|elan|touchpad|kernice|at-spi|gnome-keyring|polkit|pulse|pipewire|xdg-user-dirs|gsettings|"
                    r"nm-applet|csd-|cinnamon-settings|gnome-settings|mate-settings|xfsettingsd|xfce4-power|im-launch|ibus|fcitx|spice-vdagent|vmware|vbox|kde|plasma|kaccess|powerdevil|snap-userd)", re.I)


def _heavy():
    """How much RAM each program open now takes, to say what is worth it."""
    return {g["name"].lower(): g["mem"] + g["swap"] for g in memory.apps(None, 0)}


def _exe(command):
    m = re.match(r'\s*(?:explorer(?:\.exe)?\s+(?="))?"([^"]+)"|\s*(.+?\.exe)\b|\s*(\S+)', command, re.I)
    return re.split(r"[\\/]", next((x for x in m.groups() if x), ""))[-1] if m else ""


def listing():
    ram, out = _heavy(), []

    def put(i, name, exe, on, side, said=""):
        base = re.sub(r"\.exe$", "", exe, flags=re.I).lower()
        out.append({"id": i, "name": name, "on": on, "ram": ram.get(base, 0), "root": side == "root", "said": said, "also": base, "needed": bool(NEEDED.search(f"{name} {exe}"))})
    if WIN:
        for side, key, kind in RUN:
            view = win.winreg.KEY_WOW64_64KEY
            for name, command in win.values(key, view).items():
                state = win.get(f"{APPROVED.format(key[:4])}\\{kind}", name)
                put(f"{key[:4]}|{kind}|{name}", name, _exe(str(command)), not (isinstance(state, bytes) and state[:1] and state[0] & 1), side)
        for side, hive, folder in (("user", "HKCU", os.environ.get("APPDATA", "")), ("root", "HKLM", os.environ.get("ProgramData", ""))):
            for f in sorted(Path(folder, r"Microsoft\Windows\Start Menu\Programs\Startup").glob("*")) if folder else []:
                if f.name.lower() != "desktop.ini":
                    state = win.get(f"{APPROVED.format(hive)}\\StartupFolder", f.name)
                    put(f"{hive}|StartupFolder|{f.name}", f.stem, f.stem + ".exe", not (isinstance(state, bytes) and state[:1] and state[0] & 1), side)
    elif MAC:
        off = {side: run(["launchctl", "print-disabled", where], 10)[1] for side, where in (("user", f"gui/{os.getuid()}"), ("root", "system"))}
        for side, folder in (("user", HOME / "Library/LaunchAgents"), ("user", Path("/Library/LaunchAgents")), ("root", Path("/Library/LaunchDaemons"))):
            for f in sorted(folder.glob("*.plist")):
                try:
                    p = plistlib.loads(f.read_bytes())
                except Exception:   # some are not readable or not a plist
                    continue
                label = str(p.get("Label", f.stem))
                words = [str(x) for x in p.get("ProgramArguments") or [""]]
                prog, name = str(p.get("Program") or words[0]), label
                if prog == "/usr/bin/open" and "-a" in words[:-1]:
                    prog = words[words.index("-a") + 1]
                    name = Path(prog).stem
                if (p.get("RunAtLoad") or p.get("KeepAlive") or p.get("StartInterval")) and re.fullmatch(r"[\w.-]+", label):
                    put(f"{side}|{label}", name, re.sub(r"\.app$", "", os.path.basename(prog.rstrip("/"))), not re.search(rf'"{re.escape(label)}" => (true|disabled)', off[side]), side)
    else:
        seen, desk = set(), {d.lower() for d in os.environ.get("XDG_CURRENT_DESKTOP", "").split(":") if d}
        for folder in (HOME / ".config/autostart", Path("/etc/xdg/autostart")):
            for f in sorted(folder.glob("*.desktop")):
                if f.name in seen:
                    continue
                seen.add(f.name)
                body = f.read_text("utf-8", "replace").split("\n[Desktop Action")[0]
                v = dict(re.findall(r"^([\w-]+(?:\[\w+\])?)\s*=\s*(.*)$", body, re.M))
                only, never = ({x.lower() for x in v.get(k, "").split(";") if x} for k in ("OnlyShowIn", "NotShowIn"))
                if only and not only & desk or never & desk:
                    continue
                try:
                    exe = next((w for w in shlex.split(v.get("Exec", "")) if "=" not in w and w not in ("env", "sh", "-c")), "")
                except ValueError:
                    exe = ""
                if exe:
                    put(f.name, v.get(f"Name[{language()}]") or v.get("Name", f.stem), os.path.basename(exe), v.get("Hidden", "").lower() != "true" and v.get("X-GNOME-Autostart-enabled", "").lower() != "false",
                        "user", v.get(f"Comment[{language()}]") or v.get("Comment", ""))
    return sorted(out, key=lambda x: (x["needed"], not x["on"], -x["ram"], x["name"].lower()))


def _set(side, args):
    item = next((x for x in listing() if x["id"] == args.get("id")), None)
    if not item or item["root"] != (side == "root"):
        return {}
    on, key = bool(args.get("on")), f"start:{item['id']}"
    if WIN:
        hive, kind, name = item["id"].split("|", 2)
        win.set_reg(key, f"{APPROVED.format(hive)}\\{kind}", name, bytes([2 if on else 3]) + bytes(11), win.BINARY, "startup")
    elif MAC:
        side_, label = item["id"].split("|", 1)
        where = "system" if side_ == "root" else f"gui/{who()[0]}"
        journal().add(key, "cmd", {"at": label, "back": ["launchctl", "disable" if not item["on"] else "enable", f"{where}/{label}"]}, "startup")
        if not ok(["launchctl", "enable" if on else "disable", f"{where}/{label}"], 20):
            raise Refused("err.failed", why=label)
    elif not on:
        autostart_off(key, item["id"], "startup")
    else:
        mine = HOME / ".config/autostart" / item["id"]
        source = next((f for f in (mine, Path("/etc/xdg/autostart") / item["id"]) if f.is_file()), None)
        if source:      # that of the whole system can come off too: the copy of the person rules
            set_file(key, mine, re.sub(r"(?mi)^(Hidden|X-GNOME-Autostart-enabled)\s*=.*\n?", "", raw(source)), "startup")
    return {}


def _label(path):
    return re.sub(r"[^\w.-]+", "-", Path(path).stem).strip("-.")[:60] or "app"


def _free(name, other):
    """The same program again is the same entry; another one that is called the same goes with a number."""
    return next((n for n in (name, *(f"{name}-{i}" for i in range(2, 100))) if not other(n)), name)


@action("startup_add", "user")
def add(_ctx, args):
    """{path}: a program that will start with the session from now on. Only for this person, and written down to take it away."""
    path = str(args.get("path", ""))
    ends = (".exe", ".lnk", ".bat", ".cmd") if WIN else (".app",) if MAC else ()
    if not os.path.isabs(path) or not os.path.exists(path) or re.search(r"[\n\r\0\"%]", path) or ends and not path.lower().endswith(ends):
        raise Refused("err.noapp")
    name = _label(path)
    if WIN:
        run_key = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run"
        command = f'"{path}"' if path.lower().endswith(".exe") else f'explorer.exe "{path}"'
        name = _free(name, lambda n: win.get(run_key, n) not in (None, command))
        win.set_reg(f"start:{name}", run_key, name, command, win.winreg.REG_SZ, "startup")
    elif MAC:
        at = lambda n: HOME / f"Library/LaunchAgents/net.qhero.start.{n}.plist"     # noqa: E731
        name = _free(name, lambda n: at(n).exists() and f"<string>{html.escape(path, quote=False)}</string>" not in read(at(n)))
        body = plistlib.dumps({"Label": f"net.qhero.start.{name}", "ProgramArguments": ["/usr/bin/open", "-a", path], "RunAtLoad": True}).decode()
        set_file(f"start:{name}", at(name), body, "startup")
    elif path.endswith(".desktop"):
        body = raw(path)
        if not re.search(r"(?m)^Exec=", body):
            raise Refused("err.noapp")
        set_file(f"start:{name}", HOME / ".config/autostart" / os.path.basename(path), re.sub(r"(?mi)^(Hidden|NoDisplay|X-GNOME-Autostart-enabled)\s*=.*\n?", "", body), "startup")
    elif os.path.isfile(path) and os.access(path, os.X_OK):
        line = 'Exec="' + re.sub(r"([\\`$])", r"\\\1", path).replace("\\", "\\\\") + '"'        # once for the order and once more for the file, as its rules say
        at = lambda n: HOME / f".config/autostart/{n}.desktop"      # noqa: E731
        name = _free(name, lambda n: at(n).exists() and line not in read(at(n)))
        set_file(f"start:{name}", at(name), "[Desktop Entry]\nType=Application\nName=" + Path(path).stem.replace("\\", "\\\\") + "\n" + line + "\n", "startup")
    else:
        raise Refused("err.noapp")
    return {"name": Path(path).stem}


@action("startup", "root")
def _root(_ctx, args):
    return _set("root", args)


@action("startup", "user")
def _user(_ctx, args):
    return _set("user", args)


needs_root("startup", lambda args: any(x["root"] for x in listing() if x["id"] == args.get("id")))
