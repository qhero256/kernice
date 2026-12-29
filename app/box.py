# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The safe zone: opens a program or a file nobody trusts in a place with nothing of yours, without internet, and shows what it left there.

What holds it is never a trick of ours but the walls of each system: in Windows its own disposable machine (Windows Sandbox) if the edition
has it, and if not an AppContainer, the wall that Windows puts around the apps of its store; in Linux the namespaces of the kernel through
bubblewrap, with the dangerous orders of the kernel closed; in macOS its sandbox. A machine is stronger than a wall, and it is said which one
there is. Nothing is a hundred per cent: for what is surely a virus, the right place is the bin."""
from __future__ import annotations

import contextlib
import os
import re
import secrets
import shutil
import struct
import subprocess
import threading
import time
from pathlib import Path

import core
import parcels
import reach
from core import HOME, LINUX, MAC, USER, WIN, WINDIR, Refused, action, journal, needs_root, ok, run, set_file, tool
from shred import forbidden

BOXES = USER / "box"
ROOM = 3 << 30           # what it may write before it is stopped
SHOWN = (".txt", ".log", ".csv", ".md", ".rtf", ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".jpg", ".jpeg", ".png", ".gif", ".heic", ".tif", ".tiff", ".bmp", ".webp")      # on a Mac. Not .html nor .svg: they go out to the internet
SEEN = re.compile(r"(?i)(autostart|start menu.programs.startup|\.bashrc|\.zshrc|\.profile|\.bash_profile|\.ssh|systemd.user|cron|launchagents|launchdaemons|\\run\b)")


# ------------------------------------------------------------------------------------------------------------------ what file it is
def kind(path):
    """What it really is, whatever its name says: program, windows, script, java, installer, document"""
    if os.path.isdir(path):
        return "app" if path.endswith(".app") else "folder"
    with open(path, "rb") as f:
        head = f.read(4096)
    low = path.lower()
    if head[:4] == b"\x7fELF":
        return "program" if LINUX else "foreign"
    if head[:2] == b"MZ":
        return "program" if WIN else "windows"
    if head[:4] in (b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe") and not low.endswith(".class"):
        return "program" if MAC else "foreign"
    if low.endswith((".msi", ".msix", ".appx", ".deb", ".rpm", ".pkg", ".dmg")) or head[:7] == b"!<arch>" or head[:4] == b"\xed\xab\xee\xdb":
        return "program" if WIN and low.endswith(".msi") else "installer"
    if low.endswith(".jar"):
        return "java"
    if head[:2] == b"#!" or low.endswith((".sh", ".command") if not WIN else (".bat", ".cmd", ".ps1", ".vbs", ".js", ".jse", ".vbe", ".wsf", ".hta")):
        return "script"
    return "document"


def disguised(path):
    """A name made to deceive: «photo.jpg.exe», letters written backwards, a program that says it is a document."""
    name, what = os.path.basename(path), kind(path)
    if re.search("[\u202a-\u202e\u2066-\u2069]", name):
        return True
    if re.search(r"(?i)\.(jpe?g|png|gif|pdf|docx?|xlsx?|mp[34]|avi|txt|zip)\s*\.(exe|scr|com|pif|bat|cmd|js|vbs|lnk|hta|sh|desktop|jar)$", name):
        return True
    return what in ("program", "windows", "script") and bool(re.search(r"(?i)\.(jpe?g|png|gif|pdf|docx?|xlsx?|pptx?|mp[34]|avi|mkv|txt)$", name))


# ------------------------------------------------------------------------------------------------------------------ which wall there is
def wall():
    """{how, strong, on, can, need}: what this PC has to hold it."""
    if WIN:
        import win
        if (core.SYS32 / "WindowsSandbox.exe").is_file():
            return {"how": "machine", "strong": 3, "on": True, "need": ""}
        edition = str(win.get(r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion", "EditionID", "") or "")
        return {"how": "container", "strong": 2, "on": True, "need": "machine" if re.match(r"(Professional|Enterprise|Education|ServerRdsh)", edition) else ""}
    if MAC:
        return {"how": "sandbox", "strong": 2, "on": bool(tool("sandbox-exec")), "need": ""}
    works = bool(tool("bwrap")) and ok(["bwrap", "--unshare-all", "--ro-bind", "/", "/", "true"], 10)
    screen, net = bool(tool("Xephyr") or os.environ.get("WAYLAND_DISPLAY")), bool(tool("slirp4netns"))
    return {"how": "spaces", "strong": 2, "on": works, "need": "" if works and screen and net else "tools" if not tool("bwrap") or works else "allow", "screen": screen, "net": net}


@action("box_look", "user")
def look(_ctx, args):
    """What it is and how it would be opened, before opening anything."""
    path = _path(args)
    what, has = kind(path), wall()
    out = {"path": path, "name": os.path.basename(path), "kind": what, "size": core.size_of(path), "liar": disguised(path), "wall": has, "signed": None}
    if WIN and what in ("program", "script"):
        r = core.psj("Get-AuthenticodeSignature -LiteralPath $env:K_P | Select-Object @{n='S';e={[int]$_.Status}},@{n='N';e={$_.SignerCertificate.Subject}}", 30, K_P=path)
        if r:
            who = re.search(r"(?:^|,\s*)(?:O|CN)=\"?([^,\"]+)", str(r[0].get("N") or ""))
            out["signed"] = who[1] if r[0].get("S") == 0 and who else ""
    elif MAC and what in ("program", "app"):
        m = re.search(r"Authority=(?:Developer ID Application: )?(.+)", run(["codesign", "-dvv", path], 20)[1])
        out["signed"] = m[1] if m and ok(["codesign", "--verify", path], 60) else ""
    needs = {"windows": "wine", "java": "java"}.get(what)
    out["can"] = has["on"] and (has["how"] == "machine" or _command(path, what, Path(path).parent) is not None and (not needs or bool(tool(needs))))
    if _caged(path, what):
        out.update(can=False, why="err.boxcaged")
    if MAC and what == "document":
        out["wall"] = {**has, "net": False}
    return out


def _caged(path, what):
    """The apps that come with the cage of Apple: it does not let one cage go inside another, and they die when they start."""
    if not MAC or what not in ("app", "program"):
        return False
    import plistlib
    text = run(["codesign", "-d", "--entitlements", "-", "--xml", path], 30)[1]
    with contextlib.suppress(Exception):
        return plistlib.loads(text[text.index("<?xml"):text.index("</plist>") + 8].encode()).get("com.apple.security.app-sandbox") is True
    return False


def _path(args):
    p = args.get("path")
    if not isinstance(p, str) or "\0" in p or not os.path.isabs(p) or not os.path.exists(p):
        raise Refused("err.nofile")
    p = os.path.realpath(p)
    if not os.path.isdir(p) and not os.path.isfile(p):       # a pipe or a device: reading it never ends
        raise Refused("err.nofile")
    if os.path.isdir(p) and not p.endswith(".app") and forbidden(p):
        raise Refused("err.system")
    return p


# ----------------------------------------------------------------------------------------------------------------- Linux: its own world
NO = {      # orders of the kernel that nothing honest inside a box needs: mounting, modules, another namespace, watching the kernel
    0xC000003E: (56, 16, [155, 161, 163, 164, 165, 166, 167, 168, 169, 175, 176, 179, 103, 159, 172, 173, 212, 227, 246, 248, 249, 250, 272, 298, 304, 308, 313, 320, 321, 323, *range(425, 434)]),
    0x40000003: (120, 54, [21, 22, 51, 52, 61, 79, 87, 88, 103, 115, 124, 128, 129, 131, 217, 264, 283, 286, 287, 288, 310, 336, 342, 346, 350, 357, 374, *range(425, 434)]),
    0xC00000B7: (220, 29, [39, 40, 41, 51, 60, 89, 104, 105, 106, 112, 116, 142, 170, 171, 217, 218, 219, 224, 225, 241, 265, 268, 273, 280, 282, 294, 97, *range(425, 434)])}


PTRACE = {0xC000003E: 101, 0x40000003: 26, 0xC00000B7: 117}      # watching another program from inside; only what runs through wine needs it


def filter_(watch=False):
    """The list above in the language the kernel understands (BPF). Any other kind of processor inside is closed whole."""
    no, yes, absent = 0x50001, 0x7FFF0000, 0x50026
    out = []
    for arch, (clone, ioctl, closed) in NO.items():
        body = [(0x20, 0, 0, 0)]                                                                              # which order
        if arch == 0xC000003E:
            body += [(0x35, 0, 1, 0x40000000), (6, 0, 0, no)]                                                  # the other numbering of the same processor
        for n in closed if watch else [*closed, PTRACE[arch]]:
            body += [(0x15, 0, 1, n), (6, 0, 0, no)]
        body += [(0x15, 0, 1, 435), (6, 0, 0, absent)]                                                         # clone3: «I do not have it», and they use the old one
        body += [(0x15, 0, 4, clone), (0x20, 0, 0, 16), (0x45, 0, 1, 0x10000000), (6, 0, 0, no), (6, 0, 0, yes)]    # a new world of users inside
        body += [(0x15, 0, 4, ioctl), (0x20, 0, 0, 24), (0x15, 1, 0, 0x5412), (0x15, 0, 1, 0x541C), (6, 0, 0, no)]  # writing in the terminal of another
        body += [(6, 0, 0, yes)]
        out += [(0x20, 0, 0, 4), (0x15, 1, 0, arch), (5, 0, 0, len(body)), *body]
    return b"".join(struct.pack("<HBBI", *x) for x in [*out, (6, 0, 0, no)])


def _linux(cmd, box, home, net, env, screen):
    """The order that builds the empty world and starts it inside. The internet comes through a network card of its own (slirp4netns): with that of
    the PC, a program could reach the real screen and whatever listens only for this PC."""
    b = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL", "--hostname", "pc", "--clearenv", "--ro-bind", "/usr", "/usr"]
    for d in ("bin", "sbin", "lib", "lib32", "lib64", "libx32"):
        if os.path.islink(f"/{d}"):
            b += ["--symlink", os.readlink(f"/{d}"), f"/{d}"]
        elif os.path.isdir(f"/{d}"):
            b += ["--ro-bind", f"/{d}", f"/{d}"]
    for p in ("ld.so.cache", "ld.so.conf", "ld.so.conf.d", "fonts", "alternatives", "localtime", "gtk-3.0", "gtk-2.0", "xdg", "mime.types", "ssl/certs", "ssl/openssl.cnf", "pki/tls/certs", "pki/ca-trust", "ca-certificates", "java-11-openjdk", "java-17-openjdk", "java-21-openjdk", "wine",
              *(("nsswitch.conf",) if net else ())):
        b += ["--ro-bind-try", os.path.realpath(f"/etc/{p}"), f"/etc/{p}"]
    b += ["--ro-bind-try", "/opt", "/opt", "--ro-bind", str(box / "passwd"), "/etc/passwd", "--ro-bind", str(box / "group"), "/etc/group", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--tmpfs", "/run", "--dir", "/var/tmp", "--bind", str(home), "/home/box", "--chdir", "/home/box"]
    if net:
        (box / "resolv.conf").write_text("nameserver 10.0.2.3\n")
        b += ["--ro-bind", str(box / "resolv.conf"), "/etc/resolv.conf"]
    e = {"HOME": "/home/box", "USER": "box", "LOGNAME": "box", "PATH": "/usr/local/bin:/usr/bin:/bin:/usr/games", "LANG": os.environ.get("LANG", "C.UTF-8"), "TERM": "dumb", "XDG_RUNTIME_DIR": "/run/box", "GDK_BACKEND": "x11", "LIBGL_ALWAYS_SOFTWARE": "1", "NO_AT_BRIDGE": "1", **env}
    b += ["--perms", "0700", "--dir", "/run/box"]
    if screen.startswith(":"):
        b += ["--ro-bind", f"/tmp/.X11-unix/X{screen[1:]}", f"/tmp/.X11-unix/X{screen[1:]}"]
        e["DISPLAY"] = screen
    elif screen:
        b += ["--ro-bind", screen, "/run/box/wayland-0"]
        e.update(WAYLAND_DISPLAY="wayland-0", GDK_BACKEND="wayland", QT_QPA_PLATFORM="wayland")
    for k, v in e.items():
        b += ["--setenv", k, v]
    limit = []
    if tool("systemd-run") and ok(["systemd-run", "--user", "--scope", "-q", "-p", "TasksMax=400", "true"], 10):
        limit = ["systemd-run", "--user", "--scope", "-q", "-p", "MemoryMax=60%", "-p", "MemorySwapMax=0", "-p", "TasksMax=400", "-p", "CPUWeight=20", "--"]
    r, w = os.pipe()
    os.write(w, filter_(cmd[0] == "wine" or "wine" in cmd))
    os.close(w)
    info, tell, wait, free = *os.pipe(), *os.pipe()
    more = ["--info-fd", str(tell), "--block-fd", str(wait)] if net else []
    with open(box / "said.txt", "wb") as said:
        p = subprocess.Popen([*limit, tool("bwrap"), *b[1:], *more, "--seccomp", str(r), "--", *cmd], pass_fds=(r, tell, wait) if net else (r,), stdin=subprocess.DEVNULL, stdout=said, stderr=subprocess.STDOUT, start_new_session=True)
    for fd in (r, tell, wait):
        os.close(fd)
    try:
        if net:
            _card(p, info, free)
    finally:
        os.close(info)
        os.close(free)      # until here it was waiting
    return p


def _card(p, info, free):
    """A network card of its own for the box: it goes out to the internet and does not see what is inside this PC."""
    import fcntl
    said = b""
    while b"}" not in said:
        got = os.read(info, 4096)
        if not got:
            raise Refused("err.nobox")
        said += got
    pid = int(re.search(rb'"child-pid":\s*(\d+)', said)[1])
    n = os.open(f"/proc/{pid}/ns/net", os.O_RDONLY)
    u = fcntl.ioctl(n, 0xB701)      # NS_GET_USERNS: who owns that network
    ready, tell = os.pipe()
    s = subprocess.Popen([tool("slirp4netns"), "--configure", "--mtu=65520", "--disable-host-loopback", "--enable-seccomp", "--ready-fd", str(tell), "--netns-type=path", f"--userns-path=/proc/self/fd/{u}", f"/proc/self/fd/{n}", "tap0"],
                         pass_fds=(n, u, tell), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    p.card = s
    for fd in (n, u, tell):
        os.close(fd)
    import select
    good = bool(select.select([ready], [], [], 10)[0]) and os.read(ready, 1) == b"1"
    os.close(ready)
    if not good:
        s.kill()
        _end(p)
        raise Refused("err.nobox")
    os.write(free, b"1")


def _screen():
    """(display, process): a window with a whole screen of its own inside. With the real one, a program of X can read the keys of the others."""
    if tool("Xephyr") and os.environ.get("DISPLAY"):
        r, w = os.pipe()
        p = subprocess.Popen([tool("Xephyr"), "-displayfd", str(w), "-screen", "1200x760", "-resizeable", "-br", "-no-host-grab", "-title", core.text("bx.title", core.language()), "-nolisten", "tcp"], pass_fds=(w,), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        os.close(w)
        n = b""
        with contextlib.suppress(OSError):
            import select
            while not n.endswith(b"\n") and select.select([r], [], [], 8)[0]:
                got = os.read(r, 16)
                if not got:
                    break
                n += got
        os.close(r)
        if n.strip().isdigit():
            return f":{int(n)}", p
        p.kill()
    at = os.environ.get("WAYLAND_DISPLAY", "")
    if at:
        at = at if at.startswith("/") else os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), at)
        if os.path.exists(at):
            return at, None
    return "", None


def _viewer(path):
    """The order of the program of the system that opens this kind of document; never one that lives in the folder of the person."""
    mime = run(["xdg-mime", "query", "filetype", path], 15)[1].strip().splitlines()
    mime = mime[-1] if mime else ""
    names = [run(["xdg-mime", "query", "default", mime], 15)[1].strip()]
    m = re.search(rf"^{re.escape(mime)}=(.+)$", core.read("/usr/share/applications/mimeinfo.cache"), re.M)
    names += m[1].split(";") if m and mime else []
    for n in filter(None, names):
        m = re.search(r"^Exec=(.+)$", core.read(f"/usr/share/applications/{os.path.basename(n)}"), re.M)
        if m and "flatpak" not in m[1]:
            import shlex
            words = shlex.split(m[1])
            cmd = [w for w in words if not re.fullmatch(r"%\w", w)]
            if cmd and tool(cmd[0]):
                return [cmd[0], *cmd[1:], path]
    return None


# ---------------------------------------------------------------------------------------------------------------- Windows: AppContainer
def _container(cmd, box, home, net):
    """Starts it with the identity of an app that has permission for nothing but its folder: not even reading yours, nor going out."""
    import ctypes
    import msvcrt
    from ctypes import wintypes as w

    import win
    env, adv, k = ctypes.WinDLL("userenv"), ctypes.WinDLL("advapi32", use_last_error=True), win.k32

    class SidAttr(ctypes.Structure):
        _fields_ = [("sid", ctypes.c_void_p), ("attr", w.DWORD)]

    class Caps(ctypes.Structure):
        _fields_ = [("sid", ctypes.c_void_p), ("caps", ctypes.POINTER(SidAttr)), ("count", w.DWORD), ("zero", w.DWORD)]

    class Start(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("a", w.LPWSTR), ("desk", w.LPWSTR), ("title", w.LPWSTR), ("x", w.DWORD * 8), ("show", w.WORD), ("cb2", w.WORD), ("b", ctypes.c_void_p), ("std", w.HANDLE * 3), ("list", ctypes.c_void_p)]

    class Info(ctypes.Structure):
        _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]

    class Basic(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64 * 2), ("flags", w.DWORD), ("min", ctypes.c_size_t), ("max", ctypes.c_size_t), ("many", w.DWORD), ("aff", ctypes.c_size_t), ("prio", w.DWORD), ("sched", w.DWORD)]

    class Limits(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("each", ctypes.c_size_t), ("all", ctypes.c_size_t), ("p1", ctypes.c_size_t), ("p2", ctypes.c_size_t)]
    name, sid = "Kernice.Box", ctypes.c_void_p()
    env.CreateAppContainerProfile.argtypes = [w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, ctypes.c_void_p, w.DWORD, ctypes.POINTER(ctypes.c_void_p)]
    env.DeriveAppContainerSidFromAppContainerName.argtypes = [w.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
    env.CreateAppContainerProfile.restype = env.DeriveAppContainerSidFromAppContainerName.restype = ctypes.c_long
    if env.CreateAppContainerProfile(name, "Kernice", "Kernice", None, 0, ctypes.byref(sid)) and env.DeriveAppContainerSidFromAppContainerName(name, ctypes.byref(sid)):
        raise Refused("err.failed", why="AppContainer")
    text = w.LPWSTR()
    adv.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(w.LPWSTR)]
    adv.ConvertStringSidToSidW.argtypes = [w.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
    adv.ConvertSidToStringSidW(sid, ctypes.byref(text))
    if not ok(["icacls", str(home), "/grant", f"*{text.value}:(OI)(CI)M", "/q"], 60):
        raise Refused("err.failed", why="icacls")
    out = ctypes.c_void_p()
    if net:
        adv.ConvertStringSidToSidW("S-1-15-3-1", ctypes.byref(out))      # going out to the internet, never into the home network
    one = (SidAttr * 1)(SidAttr(out, 4))
    caps = Caps(sid, one if net else None, 1 if net else 0, 0)
    size = ctypes.c_size_t()
    k.InitializeProcThreadAttributeList.argtypes = [ctypes.c_void_p, w.DWORD, w.DWORD, ctypes.POINTER(ctypes.c_size_t)]
    k.UpdateProcThreadAttribute.argtypes = [ctypes.c_void_p, w.DWORD, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p]
    k.InitializeProcThreadAttributeList(None, 2, 0, ctypes.byref(size))
    room, mouth, ear = ctypes.create_string_buffer(size.value), open(box / "said.txt", "wb"), open(os.devnull, "rb")      # noqa: SIM115 — closed as soon as it has started
    hold = (w.HANDLE * 2)(*(msvcrt.get_osfhandle(f.fileno()) for f in (mouth, ear)))      # the only two things of ours it is given
    for h in hold:
        os.set_handle_inheritable(h, True)
    if (not k.InitializeProcThreadAttributeList(room, 2, 0, ctypes.byref(size)) or not k.UpdateProcThreadAttribute(room, 0, 0x20009, ctypes.byref(caps), ctypes.sizeof(caps), None, None)
            or not k.UpdateProcThreadAttribute(room, 0, 0x20002, ctypes.byref(hold), ctypes.sizeof(hold), None, None)):
        raise Refused("err.failed", why=f"attribute {ctypes.get_last_error()}")
    e = {n: os.environ[n] for n in ("SystemRoot", "windir", "SystemDrive", "ComSpec", "PATHEXT", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "OS", "ProgramFiles", "ProgramFiles(x86)", "ProgramData", "CommonProgramFiles") if n in os.environ}
    e.update(PATH=f"{WINDIR}\\System32;{WINDIR};{WINDIR}\\System32\\WindowsPowerShell\\v1.0", USERPROFILE=str(home), HOMEDRIVE=home.drive, HOMEPATH=str(home)[2:], APPDATA=str(home / "AppData\\Roaming"), LOCALAPPDATA=str(home / "AppData\\Local"),
             TEMP=str(home / "Temp"), TMP=str(home / "Temp"), USERNAME="box", COMPUTERNAME="PC", __COMPAT_LAYER="RunAsInvoker")
    for n in ("AppData\\Roaming", "AppData\\Local", "Temp"):
        (home / n).mkdir(parents=True, exist_ok=True)
    block = ctypes.create_unicode_buffer("".join(f"{a}={b}\0" for a, b in sorted(e.items(), key=lambda x: x[0].upper())) + "\0")
    s, p = Start(), Info()
    s.cb, s.list, s.x[7], s.std = ctypes.sizeof(Start), ctypes.addressof(room), 0x100, (w.HANDLE * 3)(hold[1], hold[0], hold[0])
    k.CreateProcessW.argtypes = [w.LPCWSTR, w.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, w.BOOL, w.DWORD, ctypes.c_void_p, w.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p]
    line = ctypes.create_unicode_buffer(subprocess.list2cmdline(cmd) if not cmd[0].endswith("cmd.exe") else f'"{cmd[0]}" /d /s /c ""{cmd[-1]}""')      # cmd reads quotes in its own way
    k.CreateJobObjectW.restype, k.CreateJobObjectW.argtypes = w.HANDLE, [ctypes.c_void_p, w.LPCWSTR]
    k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    job = k.CreateJobObjectW(None, None)
    lim = Limits()
    lim.basic.flags, lim.basic.many, lim.basic.prio = 0x2000 | 0x200 | 0x8 | 0x20, 64, 0x4000      # it dies with us, with a ceiling of memory and of programs, and after everybody else
    lim.all = max(1 << 30, int(win.mem()[0] * 0.6))
    ui = w.DWORD(0x2 | 0x4 | 0x8 | 0x10 | 0x40 | 0x80)      # no clipboard, no settings, no screen, no turning off
    if not k.SetInformationJobObject(job, 9, ctypes.byref(lim), ctypes.sizeof(lim)) or not k.SetInformationJobObject(job, 4, ctypes.byref(ui), 4):
        raise Refused("err.failed", why=f"job {ctypes.get_last_error()}")
    good = k.CreateProcessW(cmd[0], line, None, None, True, 0x80000 | 0x400 | 0x4 | (0x08000000 if cmd[0].lower().endswith("cmd.exe") else 0), block, str(home), ctypes.byref(s), ctypes.byref(p))
    why = ctypes.get_last_error()
    mouth.close()
    ear.close()
    if not good:
        raise Refused("err.failed", why=f"CreateProcess {why}")
    k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    if not k.AssignProcessToJobObject(job, p.process):      # it is still stopped: without its limits it does not start
        k.TerminateProcess(w.HANDLE(p.process), 1)
        raise Refused("err.failed", why="job")
    k.ResumeThread(w.HANDLE(p.thread))
    k.CloseHandle(w.HANDLE(p.thread))
    return Held(k, job, p.process)


class Held:
    """The programs that live in the box in Windows, with the same handles as a normal process."""

    def __init__(self, k, job, first):
        import ctypes
        self.k, self.job, self.first, self.c = k, job, first, ctypes
        k.QueryInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
        self.returncode = None

    def poll(self):
        rows = (self.c.c_uint32 * 12)()      # JobObjectBasicAccountingInformation: how many are alive
        if self.returncode is None and self.k.QueryInformationJobObject(self.job, 1, self.c.byref(rows), 48, None) and rows[10] == 0:
            code = self.c.c_uint32()
            self.k.GetExitCodeProcess(self.c.c_void_p(self.first), self.c.byref(code))
            self.returncode = code.value
        return self.returncode

    def kill(self):
        self.k.TerminateJobObject(self.c.c_void_p(self.job), 1)


def _machine(box, name, net):
    """The disposable machine of Windows: what happens there is gone when its window is closed."""
    esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")      # noqa: E731
    f = box / "box.wsb"
    f.write_text(f"<Configuration><VGpu>Disable</VGpu><Networking>{'Default' if net else 'Disable'}</Networking><AudioInput>Disable</AudioInput><VideoInput>Disable</VideoInput><ProtectedClient>Enable</ProtectedClient><PrinterRedirection>Disable</PrinterRedirection>"
                 f"<ClipboardRedirection>Disable</ClipboardRedirection><MappedFolders><MappedFolder><HostFolder>{esc(box / 'home')}</HostFolder><SandboxFolder>C:\\Kernice</SandboxFolder><ReadOnly>true</ReadOnly></MappedFolder></MappedFolders>"
                 f"<LogonCommand><Command>explorer.exe /select,&quot;C:\\Kernice\\{esc(name)}&quot;</Command></LogonCommand></Configuration>", "utf-8")
    subprocess.Popen([str(core.SYS32 / "WindowsSandbox.exe"), str(f)])


# ------------------------------------------------------------------------------------------------------------------------------- macOS
def _profile(home, net):
    q = lambda s: '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'      # noqa: E731
    return f"""(version 1)(allow default)
(deny file-write*)(allow file-write* (subpath {q(home)}) (subpath "/dev") (regex #"^/private/var/folders/.*/(T|C)/"))
(deny file-read* (subpath "/Users") (subpath "/Volumes") (subpath "/private/var/root"))(allow file-read* (subpath {q(home)}))(allow file-read-metadata)
{'(deny network-outbound (remote ip "localhost:*"))(deny network* (remote unix-socket))(allow network-outbound (literal "/private/var/run/mDNSResponder"))' if net else '(deny network*)'}
(deny lsopen)(deny job-creation)(when (defined? 'file-mount) (deny file-mount))
(deny appleevent-send)(deny process-info* (target others))(deny signal (target others))(deny iokit-set-properties)(deny system-privilege)(deny nvram*)
(deny mach-lookup (global-name "com.apple.pasteboard.1") (global-name "com.apple.pboard") (global-name "com.apple.tccd") (global-name "com.apple.security.agent") (global-name "com.apple.SecurityServer") (global-name "com.apple.securityd.xpc"))
"""


# ---------------------------------------------------------------------------------------------------------------------------- opening it
def _command(path, what, inside):
    """How it is started, as seen from inside."""
    name = os.path.basename(path)
    at = str(inside / name) if not LINUX else f"/home/box/{name}"
    low = path.lower()
    if WIN:
        s = str(core.SYS32)      # by its name alone: many programs look at every folder on the way, and from inside those cannot be seen
        if low.endswith(".msi"):
            return [s + "\\msiexec.exe", "/a", name, "/qb", f"TARGETDIR={inside}\\out"]
        if low.endswith((".bat", ".cmd")):
            return [s + "\\cmd.exe", "/d", "/s", "/c", name]
        if low.endswith(".ps1"):
            return [s + "\\WindowsPowerShell\\v1.0\\powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ".\\" + name]
        if low.endswith((".vbs", ".js", ".jse", ".vbe", ".wsf", ".hta")):      # what opens them wants to write in the settings of the person: here it cannot, and it does not even start
            return None
        return [at] if what == "program" else None
    if what == "app":
        import plistlib
        with contextlib.suppress(Exception):
            exe = plistlib.loads((inside / os.path.basename(path) / "Contents/Info.plist").read_bytes())["CFBundleExecutable"]
            return [str(inside / os.path.basename(path) / "Contents/MacOS" / os.path.basename(exe))]
        return None
    if what in ("program", "script"):
        with open(path, "rb") as f:
            return [at] if what == "program" or f.read(2) == b"#!" else ["/bin/sh", at]
    if what == "windows" and LINUX:
        return ["wine", at]
    if what == "java":
        return ["java", "-jar", at]
    if what == "document" and LINUX:
        cmd = _viewer(path)
        return [*cmd[:-1], at] if cmd else None
    if what == "document" and MAC:
        return ["/usr/bin/qlmanage", "-p", at] if low.endswith(SHOWN) else None
    return None


@action("box_run", "user")
def go(ctx, args):
    path, net = _path(args), args.get("net") is True
    what, has = kind(path), wall()
    if not has["on"]:
        raise Refused("err.nobox")
    if _caged(path, what):
        raise Refused("err.boxcaged")
    if LINUX and net and not tool("slirp4netns"):
        raise Refused("err.nobox")
    size = core.size_of(path)
    if shutil.disk_usage(HOME).free < size + (1 << 30):
        raise Refused("err.space", need=size + (1 << 30), free=shutil.disk_usage(HOME).free)
    empty()
    bid = secrets.token_hex(6)
    try:
        return _go(ctx, args, path, what, net, has, bid)
    except BaseException:       # it did not get to open: a dangerous file is not left there
        _burn(bid)
        raise


def _go(ctx, args, path, what, net, has, bid):
    box = BOXES / bid
    home = box / "home"
    home.mkdir(parents=True, mode=0o700)
    core.save(box / "by", str(os.getpid()))
    ctx.say("bx.building")
    to = home / os.path.basename(path)
    if os.path.isdir(path):
        shutil.copytree(path, to, symlinks=True)
    else:
        shutil.copyfile(path, to)
        if not WIN:
            os.chmod(to, 0o700)
    if ctx.stop.is_set():
        raise Refused("job.stopped")
    if has["how"] == "machine":
        _machine(box, os.path.basename(path), net)
        return {"machine": True, "id": bid}
    cmd = _command(path, what, home)
    if not cmd:
        raise Refused("err.boxkind")
    before, screen, x, p = _walk(home), "", None, None
    try:
        if LINUX:
            (box / "passwd").write_text(f"root:x:0:0::/root:/usr/sbin/nologin\nbox:x:{os.getuid()}:{os.getgid()}:box:/home/box:/bin/sh\n")
            (box / "group").write_text(f"box:x:{os.getgid()}:\n")
            screen, x = ("", None) if args.get("screen") is False else _screen()
            wm = next((n for n in ("openbox", "metacity", "marco", "xfwm4", "twm") if screen.startswith(":") and tool(n)), None)
            if wm:
                cmd = ["/bin/sh", "-c", f'{wm} >/dev/null 2>&1 & exec "$@"', "sh", *cmd]
            p = _linux(cmd, box, home, net, {"APPIMAGE_EXTRACT_AND_RUN": "1", "WINEDLLOVERRIDES": "winemenubuilder.exe=d;mscoree,mshtml="}, screen)
        elif MAC:
            e = {"HOME": str(home), "TMPDIR": str(home / "tmp"), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "USER": "box", "LANG": os.environ.get("LANG", "en_US.UTF-8")}
            (home / "tmp").mkdir()
            cage = [] if what == "document" else [tool("sandbox-exec"), "-p", _profile(os.path.realpath(home), net)]       # the quick look of Apple goes into a cage of its own as soon as it starts
            p = subprocess.Popen([*cage, *cmd], cwd=home, env=e, stdin=subprocess.DEVNULL, stdout=open(box / "said.txt", "wb"), stderr=subprocess.STDOUT, start_new_session=True)
        else:
            p = _container(cmd, box, home, net)
        ctx.say("bx.open", name=os.path.basename(path))
        began, full = time.time(), _follow(ctx, p, home, x)
    finally:
        if p and p.poll() is None:
            _end(p)
        for other in (x, getattr(p, "card", None)):
            if other:
                other.kill()
                other.wait()
    ctx.say("bx.reading")
    said = core.read(box / "said.txt", 1 << 16)[-2000:]
    return {"id": bid, "took": round(time.time() - began), "code": p.returncode, "full": full, "said": said, **_left(home, before)}


def _follow(ctx, p, home, x):
    """Until it ends, the person says so, its window is closed or it writes too much."""
    n, full = 0, False
    while p.poll() is None:
        time.sleep(0.4)
        n += 1
        if n % 10 == 0 and core.size_of(home) > ROOM:
            full = True
        if ctx.stop.is_set() or full or x and x.poll() is not None:
            _end(p)
            break
    for _ in range(50):
        if p.poll() is not None:
            break
        time.sleep(0.1)
    return full


def _end(p):
    if WIN:
        p.kill()
        return
    import signal
    for s in (signal.SIGTERM, signal.SIGKILL):
        with contextlib.suppress(OSError):
            os.killpg(p.pid, s)
        with contextlib.suppress(subprocess.TimeoutExpired):
            p.wait(2)
            return


def _walk(home):
    """{name: (size, time)} of what is in the box, without going through links."""
    out = {}
    for base, folders, names in os.walk(home):
        folders[:] = [f for f in folders if not os.path.islink(os.path.join(base, f))]
        for n in names:
            with contextlib.suppress(OSError):
                s = os.lstat(os.path.join(base, n))
                out[os.path.relpath(os.path.join(base, n), home)] = (s.st_size, s.st_mtime_ns)
        if len(out) > 100000:
            break
    return out


def _left(home, before):
    """What it left: the files, and what it wanted to do so as to come back."""
    now, rows = _walk(home), []
    for n, v in now.items():
        if before.get(n) == v or re.match(r"(\.cache|\.wine|\.local/share/(mime|recently)|Library/Caches)", n) and not SEEN.search(n):
            continue
        with contextlib.suppress(OSError):
            what = None if (home / n).is_symlink() else kind(str(home / n))
            rows.append({"name": n, "size": v[0], "stay": bool(SEEN.search(n)), "program": what in ("program", "windows", "script", "installer", "foreign", "java")})
    keys = set()
    for f in ("user.reg", "system.reg"):
        t = core.read(home / ".wine" / f, 1 << 24)
        for m in re.finditer(r"(?m)^\[Software\\\\(?:Wow6432Node\\\\)?Microsoft\\\\Windows\\\\CurrentVersion\\\\Run(?:Once)?\][^\n]*\n((?:[^\[\n][^\n]*\n)+)", t):
            keys |= {x for x in re.findall(r'(?m)^"([^"]+)"=', m[1]) if x.lower() != "winemenubuilder"}
    rows.sort(key=lambda r: (not r["stay"], not r["program"], -r["size"]))
    return {"left": rows[:300], "many": len(rows), "keys": sorted(keys)[:20]}


def _bid(args):
    b = str(args.get("id", ""))
    if not re.fullmatch(r"[0-9a-f]{12}", b) or not (BOXES / b / "home").is_dir():
        raise Refused("err.nofile")
    return b


@action("box_keep", "user")
def keep(_ctx, args):
    """Takes one thing out of the box, to a folder of the person. What it takes out never gets the permission to run."""
    home, to = BOXES / _bid(args) / "home", args.get("to") or str(next((HOME / n for n in ("Downloads", "Descargas", "Desktop") if (HOME / n).is_dir()), HOME))
    if not isinstance(to, str) or not os.path.isdir(to):
        raise Refused("err.nofile")
    to, done = os.path.abspath(to), []
    for n in (args.get("names") or [])[:300]:
        src = os.path.normpath(os.path.join(home, str(n)))
        if not src.startswith(str(home) + os.sep) or os.path.realpath(src) != os.path.join(os.path.realpath(home), os.path.relpath(src, home)) or not os.path.isfile(src):
            continue
        base, ext = os.path.splitext(os.path.basename(src))
        dst, i = os.path.join(to, base + ext), 1
        while os.path.lexists(dst):
            dst, i = os.path.join(to, f"{base} ({i}){ext}"), i + 1
        shutil.copyfile(src, dst)
        reach.brand(dst)        # Windows and macOS will ask before opening it, as with anything from the internet
        done.append(dst)
    return {"done": done}


def _burn(bid):
    path = BOXES / bid
    for base, folders, _ in os.walk(path):      # a folder closed by the program cannot be emptied
        for f in folders:
            with contextlib.suppress(OSError):
                if not os.path.islink(os.path.join(base, f)):
                    os.chmod(os.path.join(base, f), 0o700)
    shutil.rmtree(path, ignore_errors=True)
    return not path.exists()


@action("box_burn", "user")
def burn(_ctx, args):
    return {"gone": _burn(_bid(args))}


def _lived_in(b):
    """Another Kernice, or the machine of Windows, still has it open."""
    if (b / "box.wsb").exists():
        return "windowssandbox" in run(["tasklist", "/fo", "csv", "/nh"], 30)[1].lower()
    by = core.read(b / "by")
    if not by.isdigit() or int(by) == os.getpid() or time.time() - b.stat().st_mtime > 2 * 86400:       # by then the number is of another one
        return False
    if WIN:
        import win
        return any(p[0] == int(by) for p in win.processes())
    try:
        os.kill(int(by), 0)
    except ProcessLookupError:
        return False
    except OSError:
        pass
    return True


def empty(hours=0):
    """The boxes of before."""
    for b in BOXES.glob("*") if BOXES.is_dir() else ():
        with contextlib.suppress(OSError):
            if re.fullmatch(r"[0-9a-f]{12}", b.name) and (not hours or time.time() - b.stat().st_mtime > hours * 3600) and not any(t.name == b.name for t in threading.enumerate()) and not _lived_in(b):
                _burn(b.name)


# ------------------------------------------------------------------------------------------------------------------- having the wall
ALLOW = """abi <abi/4.0>,
include <tunables/global>
# Kernice: lets bubblewrap build its empty worlds, which is what holds what is opened in the safe zone.
profile kernice-bwrap /usr/bin/bwrap flags=(unconfined) {
  userns,
}
"""


@action("box_on", "root")
def on(ctx, _args):
    """Puts what is missing: the disposable machine of Windows, or bubblewrap and its window in Linux."""
    if WIN:
        ctx.say("bx.installing")
        journal().add("bx.on", "cmd", {"at": "sandbox", "back": ["dism", "/online", "/disable-feature", "/featurename:Containers-DisposableClientVM", "/norestart"], "may_fail": True}, "box")
        code, text = run(["dism", "/online", "/enable-feature", "/featurename:Containers-DisposableClientVM", "/all", "/norestart"], 1800, line=ctx.line)
        if code not in (0, 3010):
            journal().undo("box")
            raise Refused("err.failed", why=text[-160:])
        return {"restart": code == 3010}
    if MAC:
        return {}
    if not tool("bwrap") or not tool("Xephyr") or not tool("slirp4netns"):
        ctx.say("bx.installing")
        names = {"apt-get": ["bubblewrap", "xserver-xephyr", "slirp4netns"], "dnf": ["bubblewrap", "xorg-x11-server-Xephyr", "slirp4netns"], "pacman": ["bubblewrap", "xorg-server-xephyr", "slirp4netns"], "zypper": ["bubblewrap", "xorg-x11-server-extra", "slirp4netns"]}
        parcels.put(ctx, "bx.on", "box", names.get(parcels.manager()) or names["apt-get"])
    if core.read("/proc/sys/kernel/apparmor_restrict_unprivileged_userns") == "1" and not any("bwrap" in core.read(p) for p in Path("/etc/apparmor.d").glob("*bwrap*")) and tool("apparmor_parser"):
        f = "/etc/apparmor.d/kernice-bwrap"
        extra = next((p for p in ("/usr/share/apparmor/extra-profiles/bwrap-userns-restrict",) if os.path.isfile(p)), None)
        set_file("bx.on", f, core.raw(extra) if extra else ALLOW, "box")
        journal().add("bx.on", "cmd", {"at": "bwrap", "back": ["apparmor_parser", "-R", f], "may_fail": True}, "box")        # the last one goes back first: it needs the file
        if not ok(["apparmor_parser", "-r", f], 60):
            journal().undo("box")
            raise Refused("err.failed", why="apparmor")
    return {"restart": False}


needs_root("box_on", lambda _a: not MAC)
