# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The parts that the PCs of the cloud do not have, in a real Windows (K66, K68): a card without its driver, a battery, a disk that lies, one
that is dying, the light that goes out in the middle of something, a board that forgets the hour, and what Windows says of a program that
nobody has signed.      sh tests/windows.sh dist 11|10 gear|trust        Only in a virtual machine that is thrown away.

Outside, tests/windows.sh asks it for the steps (`plan`), for the pieces of each one (`with`), and for what came of it (`verdict`); meanwhile it is
the hand (`hands`) that pulls the plug, presses keys and knows what time it is. Inside, it does the step that comes written in the serial number."""
import contextlib
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
H = 3600
WEB = ["-netdev", "user,id=n0", "-device", "e1000e,netdev=n0"]
# Two pieces that Windows does not know what they are until it has their driver. The network of the first one is another one: that is how it is told apart
NEW = ["-netdev", "user,id=n1,net=10.0.3.0/24", "-device", "virtio-net-pci,netdev=n1,disable-legacy=off,disable-modern=off", "-device", "virtio-balloon-pci,disable-legacy=off,disable-modern=off"]
SOUND = ["-device", "intel-hda", "-device", "hda-duplex,audiodev=snd"]
# cut: the light goes out in the middle. after: seconds that go by with the PC off. off: how wrong the clock of the board is. near: how wrong the hour can be at the end
GEAR = [
    {"step": "first"}, {"step": "calm"},
    {"step": "driver", "web": True, "new": True, "most": 5400},
    {"step": "driver_cut", "web": True, "new": True, "cut": True, "most": 3600}, {"step": "driver_after", "web": True, "new": True}, {"step": "driver_end", "web": True, "new": True},
    {"step": "battery_in", "power": (1, 29750)}, {"step": "battery_out", "power": (0, 7700)},
    {"step": "speed", "cut": True, "slow": 12000000}, {"step": "speed_after"},
    {"step": "game", "cut": True}, {"step": "game_after"},
    {"step": "boost-1", "cut": True}, {"step": "boost_after"},
    {"step": "boost-12", "cut": True}, {"step": "boost_after"},
    {"step": "boost-20", "cut": True}, {"step": "boost_after"},
    {"step": "back-3", "cut": True}, {"step": "boost_after"},
    {"step": "back-8", "cut": True}, {"step": "boost_after"},
    {"step": "back-14", "cut": True}, {"step": "boost_after"},
    {"step": "waits", "cut": True}, {"step": "waits_after"},
    {"step": "nvme", "nvme": 4}, {"step": "nvme_hot", "nvme": 2},
    {"step": "liar", "liar": True},
    {"step": "hands", "sound": True, "usb": True},
    {"step": "hour_first", "web": True, "near": 3},
    {"step": "hour_night", "web": True, "after": 9 * H, "near": 3},
    {"step": "hour_zone", "web": True, "after": H, "off": 5 * H, "near": 3},              # a Linux on the same PC wrote the hour in the board its way
    {"step": "hour_dead", "web": True, "after": 10 * H, "dead": True, "near": 3},
    {"step": "hour_alone", "after": 9 * H, "dead": True, "near": 2 * H},
    {"step": "hour_dead_again", "web": True, "after": 9 * H, "dead": True, "near": 3},
    {"step": "end", "after": H},
]
TRUST = [{"step": "trust", "web": True}, {"step": "guard_on", "web": True}, {"step": "guard", "web": True, "most": 3000}]
FAST = [p for how in ("fast", "nap") for p in ({"step": f"{how}-rested", "web": True}, {"step": "rested", "web": True, "after": 9 * H, "near": 3})]
SPENT = [p for how in ("fast", "nap") for p in ({"step": f"{how}-spent"}, {"step": "spent", "after": 9 * H, "dead": True, "near": 2 * H})]
HOURS = [p for p in GEAR if p["step"].startswith("hour_") and p["step"] != "hour_zone"]
QUICK = [{"step": "fast-quick"}, {"step": "quick", "near": 10}]      # turned off and on again at once
FEW = [HOURS[0], *FAST, *QUICK, HOURS[1], HOURS[2], *SPENT, {"step": "end", "after": H}]      # what is being looked at
CUTS = [*GEAR[:2], {"step": "dark", "cut": True}, {"step": "dark_after"}, {"step": "whole"}, *[p for how in ("back-3", "back-2", "back-3", "boost-22", "back-5", "back-3", "back-14") for p in ({"step": how, "cut": True}, {"step": "boost_after"})],
        {"step": "waits", "cut": True}, {"step": "waits_after"}]
PLANS = {"gear": GEAR, "trust": TRUST, "few": FEW, "cuts": CUTS}
ZONE = -5 * H       # that of the PC: Windows keeps the hour of the place in the board
LIAR = ("Samsung SSD 870 EVO 2TB", 3907029168, 16777216)      # what it says it is, the sectors it says it has, and the ones there are


# ------------------------------------------------------------------------------------------------------------------------------ outside
def power(at, plugged, left):
    """What a laptop tells of its battery: 50 Wh when it was new, 35 now."""
    Path(at, "power.asl").write_text(f"""DefinitionBlock ("", "SSDT", 2, "QHERO", "POWER", 1) {{
  Scope (\\_SB) {{
    Device (ADP1) {{ Name (_HID, "ACPI0003") Method (_PSR) {{ Return ({plugged}) }} Method (_PCL) {{ Return (Package () {{ \\_SB }}) }} Method (_STA) {{ Return (0x0F) }} }}
    Device (LID0) {{ Name (_HID, EisaId ("PNP0C0D")) Method (_LID) {{ Return (1) }} }}
    Device (BAT0) {{
      Name (_HID, EisaId ("PNP0C0A")) Name (_UID, 1) Method (_STA) {{ Return (0x1F) }} Method (_PCL) {{ Return (Package () {{ \\_SB }}) }}
      Method (_BIF) {{ Return (Package () {{ 0, 50000, 35000, 1, 11400, 2500, 1000, 100, 100, "KB50", "1234", "LION", "QHERO" }}) }}
      Method (_BIX) {{ Return (Package () {{ 0, 0, 50000, 35000, 1, 11400, 2500, 1000, 312, 95000, 100, 50, 0, 0, 100, 100, "KB50", "1234", "LION", "QHERO" }}) }}
      Method (_BST) {{ Return (Package () {{ {2 if plugged else 1}, {12000 if plugged else 9000}, {left}, 11700 }}) }}
    }}
  }}
}}
""")
    subprocess.run(["iasl", "-p", f"{at}/power", f"{at}/power.asl"], check=True, stdout=subprocess.DEVNULL)
    return ["-acpitable", f"file={at}/power.aml"]


def lying(at):
    """A disk that says two terabytes and has eight gigabytes: what is written further on goes on top of what was before."""
    _, says, has = LIAR
    if not Path("/dev/mapper/liar").exists():
        with open(f"{at}/liar.img", "wb") as f:
            f.truncate(has * 512)
        loop = subprocess.run(["sudo", "losetup", "-f", "--show", f"{at}/liar.img"], check=True, capture_output=True, text=True).stdout.strip()
        table = "".join(f"{x} {min(has, says - x)} linear {loop} 0\n" for x in range(0, says, has))
        subprocess.run(["sudo", "dmsetup", "create", "liar"], input=table, text=True, check=True)
        subprocess.run(["sudo", "chmod", "666", os.path.realpath("/dev/mapper/liar")], check=True)
    return ["-drive", "if=none,id=l,file=/dev/mapper/liar,format=raw,cache=none,throttling.iops-total=1500,throttling.bps-total=300000000",
            "-device", f"ide-hd,drive=l,bus=ide.1,model={LIAR[0]},serial=0123456789ABCDEF,wwn=0x5000000000000001,rotation_rate=1"]


def pieces(at, what, n):
    """What windows.sh needs to start the machine for that step: its pieces, one in each line, and `now.sh`."""
    p, f = PLANS[what][n], Path(at, "shift")
    shift = (float(f.read_text()) if f.exists() else 0) + p.get("after", 0)
    f.write_text(str(shift))
    Path(at, "step.json").write_text(json.dumps(p))
    args = ["-smbios", f"type=1,serial={p['step']}", "-chardev", f"socket,id=mon2,path={at}/hand,server=on,wait=off", "-mon", "chardev=mon2"]
    args += (WEB if p.get("web") else []) + (NEW if p.get("new") else []) + (power(at, *p["power"]) if p.get("power") else []) + (lying(at) if p.get("liar") else [])
    if p.get("nvme"):
        with open(f"{at}/dying.img", "ab") as d:
            d.truncate(1 << 30)
        args += ["-drive", f"file={at}/dying.img,if=none,id=n,format=raw", "-device", f"nvme,serial=K1,drive=n,smart_critical_warning={p['nvme']}"]
    if p.get("usb"):       # Windows itself repeats the key that is held down in one of these; the other kind does it by itself, and the one that is played here does not
        args += ["-device", "qemu-xhci", "-device", "usb-kbd"]
    if p.get("sound"):
        args += ["-audiodev", f"wav,id=snd,path={at}/sound.wav", *SOUND]
    Path(at, "args").write_text("\n".join(args) + "\n")
    board = 978307200 if p.get("dead") else time.time() + shift + ZONE + p.get("off", 0)      # 2001
    slow = f",throttling.bps-total={p['slow']}" if p.get("slow") else ""
    Path(at, "now.sh").write_text(f"step={p['step']} most={p.get('most', 2700)} slow='{slow}' clock={time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(board))}\n")
    with open(f"{at}/said", "a") as s:
        s.write(f"\n===== {p['step']} · there it is {time.strftime('%d-%m %H:%M', time.gmtime(time.time() + shift + ZONE))}, the board says {time.strftime('%d-%m-%Y %H:%M', time.gmtime(board))}\n")


def hands(at):
    """The plug, the keys and the good hour."""
    import cuts
    subprocess.run(["sudo", "sysctl", "-q", "net.ipv4.ip_unprivileged_port_start=0"], check=True)
    world, seen = cuts.World(), 0
    threading.Thread(target=world.serve, daemon=True).start()

    def order(text):
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(3)
            try:
                s.connect(f"{at}/hand")
                s.recv(4096)
                s.sendall(text.encode() + b"\n")
                time.sleep(0.2)
                s.recv(4096)
            except OSError as e:
                print(f"[{text}: {e}]", flush=True)

    while True:
        time.sleep(0.1)
        if Path(at, "shift").exists():
            world.shift = float(Path(at, "shift").read_text() or 0)
        with open(f"{at}/said", "rb") as f:
            f.seek(seen)
            new = f.read()
        new = new[:new.rfind(b"\n") + 1]
        seen += len(new)
        for m in re.finditer(r"^SMALL (CUT|TAP|PHOTO|HOUR) ?(.*?)\r?$", new.decode("ascii", "replace"), re.M):
            if m[1] == "CUT":
                order("quit")       # it does not tell the Windows in there; what the disk had been told to keep is not lost by the file that plays the disk
            elif m[1] == "TAP":
                order(f"sendkey {m[2]}")
            elif m[1] == "PHOTO":
                order(f"screendump {os.getcwd()}/shots/{m[2]}.png -f png")
            else:
                p, off = json.loads(Path(at, "step.json").read_text()), float(m[2]) - world.now()
                with open(f"{at}/said", "a") as s:
                    s.write(f"SMALL    {'WRONG' if abs(off) > p.get('near', 1e9) else 'well '} the hour of that PC is {off:+.1f} s from the good one\n")


def heard(at):
    """How loud each note is in what came out of the speakers."""
    import array
    import cmath
    raw = Path(at, "sound.wav").read_bytes()
    rate, ways = int.from_bytes(raw[24:28], "little"), int.from_bytes(raw[22:24], "little")
    a = array.array("h", raw[44:44 + (len(raw) - 44) // 2 * 2])[::ways]
    step, most = rate // 10, {}
    for note in NOTES:
        turn = [cmath.exp(-2j * cmath.pi * note * i / rate) for i in range(step)]
        most[note] = max((abs(sum(x * y for x, y in zip(a[i:i + step], turn))) / step for i in range(0, len(a) - step, step)), default=0)
    return len(a) / max(rate, 1), most


def verdict(at, what):
    bad, text = [], Path(at, "said").read_text("ascii", "replace").replace("\r", "")
    parts = re.split(r"^===== (\S+) .*$", text, flags=re.M)
    came = list(zip(parts[1::2], parts[2::2]))
    for p, (step, said) in zip(PLANS[what], came):
        bad += [f"{step}: {x}" for x in re.findall(r"^SMALL\s+WRONG (.*)", said, re.M)]
        if f"SMALL START {step}" not in said:
            bad.append(f"{step}: it did not start")
        elif f"SMALL {'CUT' if p.get('cut') else 'DONE'}" not in said:
            bad.append(f"{step}: it never came to the end")
    if len(came) < len(PLANS[what]):
        bad.append(f"only {len(came)} steps of {len(PLANS[what])}")
    if Path(at, "sound.wav").exists():
        long, most = heard(at)
        print(f"what came out of the speakers: {long:.0f} s, {most}")
        if not most[NOTES[0]] * 20 < most[NOTES[1]] > 300:
            bad.append("hands: what is heard is not only what sounds after Kernice")
    print("\nSMALL ALL WELL" if not bad else "\nSMALL WRONG\n  " + "\n  ".join(bad), flush=True)
    return bool(bad)


NOTES = (700, 900, 1200)      # with the service stopped, put right, and with the sound off. The last one is heard: the card that is played here does not obey that

# ------------------------------------------------------------------------------------------------------------------------------- inside
if os.name == "nt":
    import windows as w
    from windows import front, person, ps, say, sh
    HERE, APP = w.HERE, Path(w.KERNICE)
    STATE = APP.parent / "state"
    UNDO, OWN = STATE / "undo.json", str(APP.parent / "python" / "python.exe")
    SETUP = Path(r"C:\Users\Public\Downloads\Kernice-setup.exe")


def right(what, well):
    say("  ", "well " if well else "WRONG", str(what).replace("\n", " ")[:600])
    return well


def do(name, args=None, no="", quiet=False):
    """An order of Kernice, by the system: both halves are its own. `no`: it has to refuse, saying this."""
    t = time.time()
    code, text = sh(OWN, "-I", "-B", "-X", "utf8", str(APP / "kernice.py"), "do", name, json.dumps(args or {}), "--yes", "--json", timeout=3600)
    no = no and json.loads((APP.parent / "ui/lang/en.json").read_text("utf-8"))[no].partition("{")[0]
    say(f"[{time.time() - t:.0f} s]", name, code, text[-900:].strip().replace("\n", " "))
    right(f"{name}: {'it refuses' if no else 'done'}", no in text and code == 1 if no else code == 0)
    try:
        return json.loads(text)
    except ValueError:
        return {}


def ask(code):
    """Some Python with what Kernice knows. It has to end giving something in `out`."""
    text = sh(OWN, "-I", "-B", "-X", "utf8", "-c", f"import json, sys; sys.path.insert(0, {str(APP)!r})\n{code}\nprint(json.dumps(out))")[1]
    try:
        return json.loads(text.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise OSError(text[-900:]) from None


def ana(name, args):
    """An order given by whoever is in front of the screen, without permissions."""
    line = json.dumps(args).replace('"', '\\"')
    person(name, f'"{OWN}" -I -B -X utf8 "{APP}\\kernice.py" do {name} "{line}" --yes --json', 6)
    text = Path(rf"C:\Users\Public\{name}.txt").read_text("utf-8", "replace")
    try:
        return json.loads(text)
    except ValueError:
        return {}


def hers(name, code):
    """Some Python in her session: what the system cannot see from its own."""
    at = HERE / f"{name}.py"
    at.write_text(code)
    person(name, f'"{OWN}" -I -B "{at}"', 2)
    return Path(rf"C:\Users\Public\{name}.txt").read_text("utf-8", "replace").strip()


def knows(name, code):
    """The same as `ask`, in her session and without permissions."""
    text = hers(name, f"import json, sys\nsys.path.insert(0, {str(APP)!r})\n{code}\nprint(json.dumps(out))")
    try:
        return json.loads(text.splitlines()[-1])
    except (ValueError, IndexError):
        raise OSError(text[-900:]) from None


def turned():
    """What the window sends to switch on the automatic part: it is hers, not of the system."""
    return knows("me", "import auto\nout = auto.turn(True)")


def cut():
    say("CUT")
    time.sleep(120)


def journal():
    try:
        return json.loads(UNDO.read_text("utf-8"))
    except (OSError, ValueError):
        return []


def keep(name, data=None):
    f = HERE / f"{name}.json"
    if data is not None:
        with open(f, "w") as x:
            x.write(json.dumps(data))
            x.flush()
            os.fsync(x.fileno())      # the light goes out right after some of them
    return json.loads(f.read_text())


def picture():
    """That of real.py. Some services have one for each time that somebody comes in, with another number at the end."""
    import real
    return {re.sub(r"(\\Services\\\w+_)[0-9a-f]{4,8}(?=[\\|]|$)", r"\1#", k): v for k, v in real.picture().items()}


# What Windows writes by itself each time that it starts, or after the light goes out: how many times it has, the drivers of disks that this PC does not
# need (StartOverride), how far its searcher has read, how long the board took (POSTTime), what it reads ahead when it starts (rdyboost), that its bin
# was looked at, how long nobody touched it before coming in (LogonUI), how its first drawing fades (BGFX), and a number of its own that is another each time (7746D80F). Kernice touches none of it: `test_app.py` looks for these names in it.
STARTS = re.compile(r"\\StartOverride\||\\ClipSVC\\Parameters\|LastHw|\\Control\|(LastBootShutdown|DirtyShutdownCount)$|\|DirtyShutdownTime$|\\IntegrityServices\||\\Wosc\\|\\VFUProvider\||"
                    r"\\Windows Search\\Gather\\|\\mssmbios\\Data\||\\Lsa\|LsaPid$|\\VolatileNotifications\||\\DeviceGuard\\Scenarios\\\w+\\Status\||\\Winresume\|ResumeContext$|\\ProductOptions\|ProductPolicy$|"
                    r"\\Session Manager\\Power\|POSTTime$|\\rdyboost\\Parameters\|(ReadyBootPlanAge|EffectivePends)$|\\Windows Search\\Tracing\\EventThrottleState\||\\Explorer\\BitBucket(\|LastEnum)?( |$)|\\LogonUI\|IdleTime$|\\Control\\BGFX\||\\Control\\\{7746D80F-97E0-4E26-9543-26B41FC22F79\}\\")


def touched(new=False):
    """Where Kernice has written, as its own notes say: values, services, and the folders of the registry that it had to make. It is kept, because the notes go when all goes back."""
    names = set() if new or not (HERE / "touched.json").exists() else set(keep("touched"))
    for d in (r["data"] for r in journal()):
        names.add(str(d.get("at")).lower())
        names |= {rf"hklm\system\currentcontrolset\services\{d.get('at')}|{x}".lower() for x in ("start", "delayedautostart")}
        path, made = str(d.get("path")).lower(), str(d.get("made") or "-").lower()
        while (path + "\\").startswith(made + "\\"):
            names.add(path)
            path = path.rpartition("\\")[0]
    return keep("touched", sorted(names))


def written(k):
    """When something was last written in that folder of the registry."""
    import winreg
    hive, _, sub = k.split("|")[1].partition("\\")
    try:
        with winreg.OpenKey({"HKLM": winreg.HKEY_LOCAL_MACHINE, "HKCU": winreg.HKEY_CURRENT_USER}[hive], sub, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as f:
            return winreg.QueryInfoKey(f)[2] / 1e7 - 11644473600
    except (OSError, KeyError):
        return None


def compared(name):
    """Where Kernice writes, everything has to be as it was. What moves anywhere else is of Windows, which is never still: it is told, to be looked at."""
    import real
    was, now, alone, its = keep("was"), picture(), set(keep("alone")), set(touched())
    odd = sorted(k for k in real.differ(was, now) if k not in alone and not real.noise(k) and not STARTS.search(k) and not real.own(k, now))
    bad = [k for k in odd if real.OURS.search(k) or k.partition("|")[2].lower() in its]
    for k in bad[:40] + [k for k in odd if k not in bad][:40]:
        say("    KERNICE" if k in bad else "    windows", k[:170], str(was.get(k))[:60], "|", str(now.get(k))[:60], "| written at", time.strftime("%H:%M:%S", time.localtime(written(k) or 0)))
    right(f"{name}: everything is as it was ({len(now)} things, {len(its)} where it writes, {len(bad)} are not, {len(odd) - len(bad)} moved by Windows)", not bad)


def ready():
    """What makes each start like the one before: nothing arrives by itself, nothing falls asleep, and the hour is that of a place."""
    policy = r"HKLM\SOFTWARE\Policies\Microsoft\Windows"
    for key, name, value in ((r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\DriverSearching", "SearchOrderConfig", 0), (policy + r"\WindowsUpdate\AU", "NoAutoUpdate", 1),
                             (r"HKLM\SYSTEM\CurrentControlSet\Control\BitLocker", "PreventDeviceEncryption", 1)):
        say(sh("reg", "add", key, "/v", name, "/t", "REG_DWORD", "/d", str(value), "/f")[1].strip())
    for order in (["powercfg", "/h", "off"], *(["powercfg", "/change", x, "0"] for x in ("standby-timeout-ac", "standby-timeout-dc", "monitor-timeout-ac", "monitor-timeout-dc")), ["tzutil", "/s", "SA Pacific Standard Time"]):
        say(*order, sh(*order))
    with open(r"C:\Windows\System32\drivers\etc\hosts", "a", encoding="ascii") as f:       # its hour is the one outside
        f.write("\n" + "".join(f"10.0.2.2 {n}\n" for n in ("time.cloudflare.com", "time.google.com", "pool.ntp.org", "time.windows.com", "time.apple.com")))
    # Windows also takes the hour from the certificates of the pages: that one is of the real internet
    say(sh("reg", "add", r"HKLM\SYSTEM\CurrentControlSet\Services\W32Time\Config", "/v", "UtilizeSslTimeData", "/t", "REG_DWORD", "/d", "0", "/f")[1].strip())
    # What starts this file each time, also on a battery, with no end and from no hour on: that hour was of another place, and Windows waited for it to come
    was = sh("schtasks", "/query", "/tn", "kernice-test", "/xml")[1]
    if "<BootTrigger>" not in was:
        return right(f"what starts it is not what was expected: {was}", False)
    new = re.sub(r"<(DisallowStartIfOnBatteries|StopIfGoingOnBatteries)>true<", r"<\1>false<", was[was.index("<Task"):])
    new = re.sub(r"<ExecutionTimeLimit>[^<]*<", "<ExecutionTimeLimit>PT0S<", re.sub(r"<URI>[^<]*</URI>", "", new))
    new = re.sub(r"<StartBoundary>[^<]*</StartBoundary>\s*", "", new)
    new = new.replace("</Triggers>", "<LogonTrigger><Enabled>true</Enabled></LogonTrigger></Triggers>")      # once in some seventy, Windows started and this did not: a second chance, when she comes in
    (HERE / "task.xml").write_text('<?xml version="1.0" encoding="UTF-16"?>\n' + new, "utf-16")
    say(new.replace("\n", " ").replace("\r", ""))
    right("it starts each time", sh("schtasks", "/create", "/f", "/tn", "kernice-parts", "/xml", str(HERE / "task.xml"))[0] == 0)
    sh("schtasks", "/change", "/tn", "kernice-test", "/disable")
    if (HERE / "what.txt").read_text().strip() == "trust":
        say(sh("robocopy", str(APP.parent), r"C:\t\copy", "/e", "/xd", "state", "/njh", "/njs", "/nfl", "/ndl"))
        end = next(APP.parent.glob("unins*.exe"))
        say("removed", sh(str(end), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"))
        time.sleep(20)
        right("Kernice is not here any more", not APP.exists())
    time.sleep(240)       # what a new Windows still has to do


# ------------------------------------------------------------------------------------------------------------- pictures, before anything
def first():
    keep("was", picture())


def calm():
    """The same, and nobody has touched anything: what is not equal moves by itself."""
    import real
    now = picture()
    keep("alone", sorted(real.differ(keep("was"), now)))
    say(len(keep("alone")), "things move by themselves", [k for k in keep("alone") if not real.noise(k)][:40])
    keep("was", now)


# -------------------------------------------------------------------------------------------------------------- a card without its driver
VIRTIO = {"net": "VEN_1AF4&DEV_1000", "balloon": "VEN_1AF4&DEV_1002"}


def infs():
    return sorted(x.name for x in Path(r"C:\Windows\INF").glob("oem*.inf"))


def lost():
    """What Windows says of the two pieces: 28 is «there is no driver for this»."""
    rows = json.loads(ps("ConvertTo-Json @(Get-CimInstance Win32_PnPEntity | Where-Object { $_.DeviceID -like 'PCI\\VEN_1AF4*' } | Select-Object DeviceID,Name,ConfigManagerErrorCode,HardwareID,CompatibleID)") or "[]")
    say([(r["DeviceID"][:60], r["Name"], r["ConfigManagerErrorCode"]) for r in rows])
    return {k: next((r for r in rows if v in r["DeviceID"]), None) for k, v in VIRTIO.items()}


def codes():
    return {k: (r or {}).get("ConfigManagerErrorCode") for k, r in lost().items()}


def works():
    return "10.0.3." in ps("(Get-NetIPAddress -AddressFamily IPv4).IPAddress")


def told():
    """What Kernice says of the two pieces, which is what a person sees, and all that Windows knows of them."""
    ids = [r["DeviceID"] for r in lost().values() if r]
    for x in ids:
        say(re.sub(r"\s+", " ", sh("reg", "query", "HKLM\\SYSTEM\\CurrentControlSet\\Enum\\" + x)[1])[:900])
        say(re.sub(r"\s+", " ", sh("pnputil", "/enum-devices", "/instanceid", x, "/drivers")[1])[:900])
    say(ask("import core, drivers\nout = [x for x in core.psj(drivers.INSTALLED, 180) if 'VEN_1AF4' in x['DeviceID']]"))
    rows = [r for r in do("scan_drivers").get("devices", []) if any(v in r["id"] for v in VIRTIO.values())]
    say([(r["id"][:40], r["state"], r["code"], bool(r["found"])) for r in rows])
    return [r["state"] for r in rows]


def undone(rows, before):
    """What came in goes away. Windows leaves the piece as it is until it starts again, and that has to be said."""
    got = do("undo", {"ids": [r["id"] for r in rows]})
    right(f"put back: nothing is left of them, and it says that the PC has to start again: {got}", infs() == before and bool(got.get("restart")))
    right("Kernice says again that both lack their driver", told() == ["missing", "missing"])


def driver():
    before = infs()
    if not right(f"two pieces without a driver: {codes()}", codes() == {"net": 28, "balloon": 28}):
        return
    rows = [r for r in do("scan_drivers").get("devices", []) if any(v in r["id"] for v in VIRTIO.values())]
    say(rows)
    right("Kernice sees both, and has something for both", len(rows) == 2 and all(r["state"] == "missing" and r["found"] for r in rows))
    items = [r["found"] for r in rows if r["found"]]
    keep("items", items)
    got = do("drivers", {"items": items})
    right(f"they are in: {got.get('failed')}", len(got.get("done", [])) == len(items))
    time.sleep(15)
    right("the two pieces work", codes() == {"net": 0, "balloon": 0})
    right("the new card is on its network", works())
    say(sh("curl.exe", "-sS", "-m", "30", "-o", "NUL", "-w", "%{http_code} by %{local_ip}", "--interface", "10.0.3.15", "https://www.microsoft.com/"))
    mine = [r for r in journal() if r["group"] == "drivers"]
    say([(r["key"], r["data"]) for r in mine])
    undone(mine, before)
    # And now by the other door: the catalogue, by the exact name of the piece, which is how the old ones are found
    ids = {k: [*(r["HardwareID"] or []), *(r["CompatibleID"] or [])] for k, r in lost().items()}
    found = [ask(f"import drivers\nout = drivers.find_old({x!r})") for x in ids.values()]
    say(found)
    if right("the catalogue of Microsoft has them too", all(found)):
        got = do("drivers", {"items": found})
        time.sleep(15)
        right(f"they are in, and they work: {got.get('failed')}", codes() == {"net": 0, "balloon": 0} and works())
        undone([r for r in journal() if r["group"] == "drivers"], before)


def bare():
    right("after starting again, the two pieces lack their driver, as at the beginning", told() == ["missing", "missing"])
    if codes() != {"net": 28, "balloon": 28}:
        say(*(sh("pnputil", "/remove-device", r["DeviceID"]) for r in lost().values() if r), sh("pnputil", "/scan-devices"))
        time.sleep(10)
        say("found anew:", codes())


def driver_cut():
    """The driver is already in its place, Kernice has not written it down yet, and the light goes out."""
    bare()
    before = keep("infs", infs())
    subprocess.Popen([OWN, "-I", "-B", str(APP / "kernice.py"), "do", "drivers", json.dumps({"items": keep("items")}), "--yes", "--json"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    t = time.time()
    while time.time() - t < 1500:
        if infs() != before:
            time.sleep(0.5)
            say(f"[{time.time() - t:.0f} s]", infs(), "written down:", len([r for r in journal() if r["group"] == "drivers"]), (STATE / "drivers.json").exists())
            return cut()
        time.sleep(0.05)
    return right("no driver ever came in", False)


def driver_after():
    before = keep("infs")
    say("left there:", infs(), [r["key"] for r in journal()], (STATE / "drivers.json").exists(), codes())
    do("clock")
    mine = [r for r in journal() if r["group"] == "drivers"]
    right("with the next order, what came in is written down", infs() == before or bool(mine))
    undone(mine, before)
    right("and nothing is waiting", not (STATE / "drivers.json").exists())


def driver_end():
    bare()
    right("nothing of the drivers is left written", not any(r["group"] == "drivers" for r in journal()))


# ----------------------------------------------------------------------------------------------------------------------------- the battery
def battery(pct, away, why):
    b, told, again = ask("import battery, core, sensors\nsensors.live()\ncore.settings(battery_tell=True)\nout = [battery.state(), battery.nudge(), battery.nudge()]\ncore.settings(battery_tell=False)")
    say(b, told, again)
    right("there is a battery, and it says if it is plugged in", b.get("there") and b.get("away") is away)
    right(f"how full it is: {b.get('pct')}", b.get("pct") == pct)
    right(f"what is left of what it was: {b.get('health')} %, {b.get('cycles')} times charged, {b.get('watts')} W", (b.get("health"), b.get("cycles"), b.get("watts")) == (70, 312, 9 if away else 12))
    hers_ = knows("battery", "import battery, sensors\nsensors.live()\nout = battery.state()")
    right(f"and she sees the same without permissions: {hers_}", all(hers_.get(k) == b.get(k) for k in ("there", "away", "pct", "health", "cycles", "watts")))
    right("it tells what to do, and only once", told == why and again is None)


def battery_in():
    battery(85, False, "au.unplug")


def battery_out():
    battery(22, True, "au.plug")


# ------------------------------------------------------------------------------------------------------------------- the light goes out
def big():
    return [p for d in ("C:/", str(Path.home()), "C:/Windows/Temp") for p in Path(d).glob(".kernice-*")]


def speed():
    p = subprocess.Popen([OWN, "-I", "-B", str(APP / "kernice.py"), "do", "disk_speed", json.dumps({"part": ask("import disks\nout = next(p['id'] for d in disks.listing() for p in d['parts'] if str(p['at']).upper().startswith('C:'))")}), "--yes", "--json"])
    import ctypes
    t = time.time()
    while time.time() - t < 300 and p.poll() is None:
        if any(x.stat().st_size > 1 << 20 for x in big()):
            say("still:", ctypes.windll.ntdll.NtSuspendProcess(ctypes.c_void_p(int(p._handle))))      # so that it does not end while the disk writes it down
            say([(str(x), x.stat().st_size) for x in big()], ps("Write-VolumeCache C"))       # it did get to the disk: that is the case that matters
            return cut()
        time.sleep(0.02)
    return right(f"the file was never seen ({p.poll()})", False)


def speed_after():
    say("left there:", [(str(p), p.stat().st_size) for p in big()], [p.name for p in (STATE / "litter").glob("*")])
    right("the light did leave a file", bool(big()))
    do("clock")
    right("with the next order, the file is gone", not big() and not list((STATE / "litter").glob("*")))


def game():
    keep("was", picture())
    lease = HERE / "lease"
    lease.write_text("1")
    say("before", sh("powercfg", "/getactivescheme")[1].strip())
    subprocess.Popen([OWN, "-I", "-B", "-c", f"import sys; sys.path.insert(0, {str(APP)!r})\nimport core, games\ngames._mode(core.Ctx(print), {{'lease': {str(lease)!r}}})"])
    for _ in range(300):
        time.sleep(0.2)
        os.utime(lease)
        if (STATE / "game.on").exists() and any(r["group"] == "game" for r in journal()):
            time.sleep(4)
            say("in the game", sh("powercfg", "/getactivescheme")[1].strip(), [(r["key"], r["data"].get("at")) for r in journal()])
            return cut()
    return right("the game never came", False)


def game_after():
    say("left there:", (STATE / "game.on").exists(), [r["group"] for r in journal()])
    right("the light left the game on", (STATE / "game.on").exists() and any(r["group"] == "game" for r in journal()))
    do("clock")
    right("with the next order, nothing of the game is left", not (STATE / "game.on").exists() and not any(r["group"] == "game" for r in journal()))
    compared("after a game that was cut")


def plan(deep):
    keep("was", picture())
    return {**ask("import optimize, tweaks\np = optimize.plan(True)\nout = {'boost': [t['id'] for t in tweaks.listing()], 'clean': p['clean'], 'startup': [s['id'] for s in p['startup']]}"),
            **({} if deep else {"clean": []}), "auto": turned(), "deep": deep}


def dies(name, args, times):
    """The light goes out when its notes have been written so many times. They are looked at from outside, without opening them: that would be in the way."""
    p = subprocess.Popen([OWN, "-I", "-B", str(APP / "kernice.py"), "do", name, json.dumps(args), "--yes", "--json"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def look():
        try:
            s = os.stat(UNDO)
            return s.st_size, s.st_mtime_ns
        except OSError:
            return None
    was, n = look(), 0
    while p.poll() is None:
        now = look()
        if now and now != was:
            was, n = now, n + 1
            if n >= times:
                say(f"its notes were written {n} times")
                return cut()
        time.sleep(0.002)
    return right(f"it ended before ({p.returncode}, {n} times, {len(journal())} changes)", False)


def boost(times):
    touched(True)
    return dies("optimize", plan(True), int(times))


def back(times):
    do("optimize", plan(False))
    say(len(journal()), "changes,", len(touched(True)), "places")
    return dies("restore", {}, int(times))


def dark():
    """The light goes out, and Kernice has done nothing: what is not as it was afterwards is not of Kernice."""
    keep("was", picture())
    touched(True)
    return cut()


def dark_after():
    compared("after the light went out, without Kernice")


def whole():
    """All that Kernice does at its most, and all back, with nobody cutting anything: what is left then is not of the cut."""
    do("optimize", plan(False))
    touched(True)
    made = sorted({r["data"]["made"] for r in journal() if r["data"].get("made")})
    say("folders that it made:", made)
    do("restore")
    right("no change is left written", not journal())
    compared("without a cut")
    for m in made:
        left(m)


def left(made):
    """A folder of the registry that had to go and is still there: what is in it, and what Windows says when it is taken out."""
    import winreg
    hive, _, sub = made.partition("\\")
    hive = {"HKLM": winreg.HKEY_LOCAL_MACHINE, "HKCU": winreg.HKEY_CURRENT_USER}[hive]
    try:
        with winreg.OpenKey(hive, sub, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            many, values, _ = winreg.QueryInfoKey(k)
            say("still there:", made, [winreg.EnumKey(k, i) for i in range(many)], [winreg.EnumValue(k, i) for i in range(values)])
        winreg.DeleteKeyEx(hive, sub, winreg.KEY_WOW64_64KEY)
        say("and now it went")
    except FileNotFoundError:
        pass
    except OSError as e:
        say("Windows does not let it go:", e)


def boost_after():
    say("what it had written:", len(journal()), [r["key"] for r in journal()][-12:])
    right("its notes can be read", bool(journal()))
    touched()
    made = sorted({r["data"]["made"] for r in journal() if r["data"].get("made")})
    say("folders that it made:", made)
    do("restore")
    right("no change is left written", not journal())
    compared("after the light went out")
    for m in made:
        left(m)


WAITS = r"HKLM\SYSTEM\kernice-test"


def waits():
    """Is what goes back to the registry there when its note goes, if the light goes out at that moment? And without asking Windows to write it?"""
    ask(f"""import core, win
from pathlib import Path
for n in ('asked', 'alone'):
    win.put({WAITS!r}, n, 1, 4)
win.flush()
j = core.Journal(Path({str(HERE / "waits.json")!r}))
j.add('x', 'reg', {{'at': 'x', 'path': {WAITS!r}, 'name': 'asked', 'old': 0, 'type': 4, 'new': 1}})
j.undo()
win.put({WAITS!r}, 'alone', 0, 4)
out = 1""")
    return cut()


def waits_after():
    got, note = ask(f"import win\nout = [win.get({WAITS!r}, n) for n in ('asked', 'alone')]"), json.loads((HERE / "waits.json").read_text("utf-8"))
    say(f"WAITS: asked {got[0]}, without asking {got[1]} (0 is that it went back), notes left {len(note)}")
    right("what went back to the registry is there, and its note is not", got[0] == 0 and not note)
    sh("reg", "delete", WAITS, "/f")


# ------------------------------------------------------------------------------------------------------------------------------- disks
def opened(letter, kind="NTFS"):
    """The new disk, with one partition for all of it."""
    say(ps(f"Get-Disk | Where-Object PartitionStyle -eq RAW | Initialize-Disk -PartitionStyle GPT -PassThru | New-Partition -DriveLetter {letter} -UseMaximumSize | Format-Volume -FileSystem {kind} -Confirm:$false | Out-String"))
    d = next((d for d in ask("import disks\nout = disks.listing()") if any(str(p["at"]).upper().startswith(letter + ":") for p in d["parts"])), None)
    say({k: v for k, v in (d or {}).items() if k != "parts"})
    if not right("there is the new disk", d):
        raise OSError("no disk")
    return d, next(p["id"] for p in d["parts"] if str(p["at"]).upper().startswith(letter + ":"))


def nvme(hot=False):
    d, part = opened("N")
    say(ps("Get-PhysicalDisk | Select-Object FriendlyName,HealthStatus,OperationalStatus | Out-String"))
    look = do("scan_repair").get("disks")
    if hot:
        right("being hot is not being about to die", d["state"] != "bad" and not any(x["bad"] for x in look))
        return
    right("Kernice says that disk is dying", d["state"] == "bad" and [x["k"] for x in d["why"]][:1] == ["dk.failing"])
    right("and «Repair» says it too", any(x["bad"] for x in look))
    seen = knows("dying", "import disks\nout = [[x['name'], x['state']] for x in disks.listing()]")
    right(f"and she sees it without permissions: {seen}", any(x[1] == "bad" for x in seen))
    for name, args in (("disk_repair", {"part": part}), ("disk_repair", {"part": part, "deep": True}), ("disk_scan", {"id": d["id"], "whole": True}), ("disk_speed", {"part": part}), ("genuine_size", {"part": part})):
        do(name, args, "err.copyfirst")


def sums(at):
    import hashlib
    ps("Get-Disk | Where-Object { $_.Number -ne 0 } | ForEach-Object { Set-Disk -Number $_.Number -IsOffline $true; Set-Disk -Number $_.Number -IsOffline $false }")      # nothing is read from the memory
    time.sleep(5)
    out = {}
    for f in sorted(Path(at).glob("photo*")):
        try:
            with open(f, "rb") as x:
                h = hashlib.sha256()
                while b := x.read(1 << 20):
                    h.update(b)
            out[f.name] = h.hexdigest()
        except OSError as e:
            out[f.name] = str(e)
    return out


def liar():
    d, part = opened("L")
    right(f"it says it is {d['name']} of {d['size']}", d["name"] == LIAR[0] and d["size"] == LIAR[1] * 512)
    for n in range(6):
        Path(f"L:/photo {n}").write_bytes(os.urandom(200 << 20))
    was = sums("L:/")
    got = do("genuine_look", {"id": d["id"]})
    right(f"it does not believe it: {got.get('verdict')} {[s.get('k') for s in got.get('signs', [])]}", got.get("verdict") in ("fake", "doubt"))
    got = do("genuine_size", {"part": part})
    right(f"it says how much there really is: {got}", got.get("verdict") == "fake" and got.get("holds") == LIAR[2] * 512)
    now = sums("L:/")
    right(f"and the files that were in it are still whole ({len(was)})", len(was) == 6 and now == was)


# ------------------------------------------------------------------------------------------------------------------ sound, mouse, keyboard
def ails(kind):
    rows = ana("dev_look", {"ids": [kind]}).get("rows") or [{}]
    return [x["k"] for x in rows[0].get("why", [])]


def beep(note):
    hers("beep", f"import winsound\nwinsound.Beep({note}, 4000)")


# What happens in her screen for some seconds: where the pointer is, which keys of the keypad are down (6, 2 and their arrows), «Num Lock», and the numbers of Windows
WATCH = """import ctypes, sys, time
from ctypes import wintypes as w
u, p, m, was, t = ctypes.WinDLL("user32"), w.POINT(), (ctypes.c_uint32 * 7)(28), None, time.time()
u.SystemParametersInfoW(0x36, 28, m, 0)
print(*m, "a mouse:", u.GetSystemMetrics(19))
u.SetCursorPos(400, 400)
if len(sys.argv) > 2:
    u.keybd_event(int(sys.argv[2], 0), 0x4D, 0, 0)
while time.time() - t < float(sys.argv[1]):
    u.GetCursorPos(ctypes.byref(p)); u.SystemParametersInfoW(0x36, 28, m, 0)
    now = (p.x, p.y, [k for k in (0x66, 0x62, 0x27, 0x28) if u.GetAsyncKeyState(k) & 0x8000], u.GetKeyState(0x90) & 1, hex(m[1]))
    if now != was:
        print(f"{time.time() - t:.2f}", *now, flush=True)
        was = now
    time.sleep(0.03)
if len(sys.argv) > 2:
    u.keybd_event(int(sys.argv[2], 0), 0x4D, 2, 0)
"""


def watched(name, *keys, press=""):
    """The pointer goes to the middle, somebody presses those keys, and this is where it ends."""
    (HERE / "watch.py").write_text(WATCH)
    out = Path(rf"C:\Users\Public\{name}.txt")
    person(name, f'"{OWN}" -I -B "{HERE / "watch.py"}" {4 + 4 * len(keys)} {press}')
    time.sleep(3)
    for key in keys:
        say("TAP", key)
        time.sleep(4)
    time.sleep(5)
    text = out.read_text("utf-8", "replace").strip()
    say(name, text.replace("\n", " / ")[:1500])
    went = re.findall(r"^[\d.]+ (-?\d+) (-?\d+) \[", text, re.M)
    return (int(went[-1][0]) - 400, int(went[-1][1]) - 400) if went else (0, 0)


def pointer():
    ana("hands", {"what": "mouse", "on": True})
    x, y = watched("moves", "kp_6 3000", "kp_2 3000")      # held: it goes faster and faster, as Windows has it set
    if not right(f"the pointer moves with the keys: {x}, {y}", x > 20 and y > 20):
        say(watched("taps", "kp_6 100", "kp_6 100"), watched("locked", "num_lock", "kp_6 3000"), watched("unlocked", "num_lock", "kp_6 3000"), watched("inside", press="0x66"), watched("arrow", press="0x27"))
    ana("hands", {"what": "mouse", "on": False})
    right("and it does not any more", watched("still", "kp_6 700") == (0, 0))


def hands_():
    right("the sound has nothing wrong", ails("sound") == [])
    say(ask("import devices\nout = devices._endpoint(False)"))
    sh("sc", "stop", "Audiosrv")
    time.sleep(3)
    beep(NOTES[0])
    right("the service of the sound is stopped: it says so", "dv.stopped" in ails("sound"))
    ana("dev_fix", {"id": "sound"})
    right("put right", ails("sound") == [])
    beep(NOTES[1])
    # The same way that Kernice uses to switch it on, the other way round
    say(knows("mute", "import inspect, devices\nexec(inspect.getsource(devices._endpoint).replace('call(v, 14, 0,', 'call(v, 14, 1,'))\nout = _endpoint(False, {'level': 0})"))
    right("the sound is off: it says so", "dv.mute" in ails("sound"))
    beep(NOTES[2])
    ana("dev_fix", {"id": "sound"})
    right("put right", ails("sound") == [])
    pointer()
    ana("hands", {"what": "keyboard", "on": True})
    time.sleep(6)
    say("PHOTO", "keyboard")
    seen = "import ctypes\nu = ctypes.windll.user32\nh = u.FindWindowW('OSKMainClass', None)\nprint(bool(h and u.IsWindowVisible(h)))"
    right("there is a keyboard on the screen", hers("seen", seen) == "True")
    ana("hands", {"what": "keyboard", "on": False})
    time.sleep(3)
    right("and it goes away", hers("seen", seen) == "False")


# ---------------------------------------------------------------------------------------------------------------------------- the hour
def hour():
    """Kernice puts it right by itself: here nobody asks it for anything."""
    say("it woke up at", time.strftime("%Y-%m-%d %H:%M:%S %z"))
    t = time.monotonic()
    while time.monotonic() - t < 600:
        state, note, here = ask("import clock, core\nnote = core.load(clock.FILE, {})\nout = [clock.state(), note, clock.since(dict(note))[0]]")
        if note.get("boot") == here:
            break
        time.sleep(10)
    right(f"it has looked at the hour by itself, {time.monotonic() - t:.0f} s later", note.get("boot") == here)
    say(ps("""Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-Kernel-General','Microsoft-Windows-Kernel-Boot','Microsoft-Windows-Time-Service','Microsoft-Windows-Power-Troubleshooter','EventLog'} -MaxEvents 45 | ForEach-Object {
        "$($_.RecordId) $($_.TimeCreated.ToUniversalTime().ToString('o')) $($_.ProviderName -replace 'Microsoft-Windows-','') $($_.Id) $(($_.Properties | ForEach-Object { if ($_.Value -is [datetime]) { $_.Value.ToUniversalTime().ToString('o') } else { $_.Value } }) -join ' ; ')".Replace("`n",' ') }"""))
    say(sh("reg", "query", r"HKLM\SYSTEM\CurrentControlSet\Services\W32Time\SecureTimeLimits", "/s")[1], sh("reg", "query", r"HKLM\SYSTEM\CurrentControlSet\Control\Windows", "/v", "ShutdownTime")[1])
    say("HOUR", time.time())
    say(json.dumps([state, note]), ask("import clock\nout = [clock.psj(clock.START), clock.board(clock.uptime())]"))
    return state, note


def hour_first():
    do("auto", turned())
    do("clock")
    right("the battery is fine", not hour()[0]["dead"])


def hour_night():
    state, note = hour()
    right("the battery is fine", not state["dead"] and not note.get("backs"))
    right("it learns how long this PC is usually off", 8 * H < note["gaps"][-1] < 11 * H)


def hour_zone():
    state, note = hour()
    right("it is not the battery: it is another system on the same PC", not state["dead"] and not note.get("backs"))


def hour_dead():
    _, note = hour()
    right("it writes down that the board forgot it", len(note.get("backs", [])) == 1)


def hour_alone():
    state, note = hour()
    right("without internet it works it out", note["fixed"][-1]["how"] == "sum" and not state["net"])


def hour_dead_again():
    right("it says the battery of the board is spent", "ck.jumps" in hour()[0]["dead"])


def clocks():
    """Which start this is and of which kind (0 whole, 1 the fast one, 2 it was asleep on the disk), and what each clock says."""
    say(started(), ask("import ctypes, time, disks, win, clock\nk, t = ctypes.windll.kernel32, ctypes.c_ulonglong()\nk.GetTickCount64.restype = ctypes.c_ulonglong\nk.QueryUnbiasedInterruptTime(ctypes.byref(t))\n"
                       "out = {'boot': disks.boot_id(), 'on': k.GetTickCount64() / 1000, 'awake': t.value / 1e7, 'hour': time.strftime('%Y-%m-%d %H:%M:%S'), 'asleep': win.asleep(), 'wakes': clock.wakes()}"))


def slept(what, *a, **k):
    """The hours that the PC is off also count for who is waiting here: it is not that it takes long."""
    for _ in range(3):
        try:
            return what(*a, **k)
        except subprocess.TimeoutExpired:
            say("it slept in the middle of", what.__name__)
    return None


def started():
    return ps("Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-Kernel-Boot';Id=27} -MaxEvents 1 | ForEach-Object { \"$($_.RecordId) $($_.Properties[0].Value)\" }").strip()


def fast(then, nap=False):
    """The «fast startup» that Windows comes with: the inside of Windows is kept on the disk and goes on where it was. So does this file.
    With `nap`, whoever is in stays in too: that is to leave it asleep on the disk."""
    say(sh("powercfg", "/h", "on"), sh("powercfg", "/a")[1], sh("reg", "query", r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Power", "/v", "HiberbootEnabled")[1])
    hour()      # it has already looked in this start: it has to look again when it comes back, without waiting for the next hour
    clocks()
    was, last = started(), time.time()
    say("DONE")
    if nap:
        say(sh("powercfg", "/h", "/type", "full"))
        with contextlib.suppress(subprocess.TimeoutExpired):
            say(sh("shutdown", "/h"))
    else:
        person("off", "shutdown /s /hybrid /f /t 0")      # as she does it
    while slept(started) == was and abs(time.time() - last) < 600:
        last = time.time()
        time.sleep(2)
    say(slept(ps, """Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-Kernel-Power','Microsoft-Windows-Kernel-Boot','User32'} -MaxEvents 25 | ForEach-Object {
        "$($_.RecordId) $($_.TimeCreated.ToUniversalTime().ToString('o')) $($_.ProviderName -replace 'Microsoft-Windows-','') $($_.Id) $(($_.Properties | ForEach-Object { $_.Value }) -join ' ; ')" }"""))
    turn(then)
    sys.exit()


def nap(then):
    fast(then, True)


def rested():
    clocks()
    time.sleep(240)
    clocks()
    state, note = hour()
    right("the battery is fine", not state["dead"] and not note.get("backs"))
    right("it learns how long this PC is usually off", 8 * H < note["gaps"][-1] < 11 * H)


def quick():
    clocks()
    time.sleep(240)
    clocks()
    state, note = hour()
    right("off for a moment, without internet: nothing is touched", not state["net"] and not note.get("backs") and not any(f["how"] == "sum" for f in note.get("fixed", [])))


def spent():
    clocks()
    time.sleep(240)
    clocks()
    state, note = hour()
    right("without internet it works it out", not state["net"] and any(f["how"] == "sum" and time.time() - f["t"] < 1800 for f in note.get("fixed", [])[-1:]))


def end():
    do("restore")
    left = [n for n in ("system", "user") if sh("schtasks", "/query", "/tn", f"\\Kernice\\{n}")[0] == 0]
    right(f"nothing starts by itself any more, and no change is left written: {left}", not left and not (STATE / "auto.json").exists() and not journal())


# ----------------------------------------------------------------------------------------------------- a program that nobody has signed
def running(*names):
    text = sh("tasklist", "/fo", "csv", "/nh")[1].lower()
    return [n for n in names if f'"{n}.exe"' in text]


def opens(name, photo, mark=False):
    """She opens it with two clicks. What comes up: the question of Windows for permission (consent), or its warning."""
    say("Ana opens", name, front(f'explorer.exe "{fresh(photo, mark)}"'))
    t, came = time.time(), []
    while time.time() - t < 60 and "consent" not in came:
        time.sleep(2)
        came = running("consent", "smartscreen", SETUP.stem.lower())
    time.sleep(4)
    say("PHOTO", photo)
    time.sleep(3)
    say("  ", name, "→", "it asks for permission, and nothing else" if "consent" in came else "IT WARNS, or it does not open", came)
    for x in ("consent", "smartscreen", SETUP.stem):
        sh("taskkill", "/f", "/im", f"{x}.exe")
    time.sleep(3)
    return "consent" in came


def fresh(folder, mark):
    """A copy of its own for each time: the one before may still be in use."""
    import shutil
    at = SETUP.parent / folder / SETUP.name
    at.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(HERE / "kernice.exe", at)
    if mark:
        with open(f"{at}:Zone.Identifier", "w", encoding="ascii") as f:
            f.write("[ZoneTransfer]\nZoneId=3\nHostUrl=https://github.com/\n")
    return at


def nobodys():
    """A program that did not exist a moment ago: if the control lets it in, the control was not really on, and what it says of Kernice is worth nothing."""
    code, at = HERE / "new.cs", SETUP.parent / f"new{os.getpid()}.exe"
    code.write_text('class P { static void Main() { System.Console.WriteLine("it ran ' + os.urandom(32).hex() + '"); } }')
    say(sh(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe", "/nologo", f"/out:{at}", str(code)))
    return person("nobody", str(at), 1)


def trust():
    """With the mark that a browser leaves in what it downloads, and without it, which is how it stays when it comes from the console."""
    right("the internet is there", sh("curl.exe", "-sS", "-m", "30", "-o", "NUL", "https://github.com/")[0] == 0)
    say("SEEN with the mark:", opens("with the mark", "marked", True))
    say("SEEN without the mark:", opens("without the mark", "unmarked"))


def guard_on():
    """The Smart App Control of Windows 11, which does not ask: what it does not know, it does not let in."""
    say(ps("Get-MpComputerStatus | Select-Object SmartAppControlState,SmartAppControlExpiration | Out-String"))
    say(sh("reg", "add", r"HKLM\SYSTEM\CurrentControlSet\Control\CI\Policy", "/v", "VerifiedAndReputablePolicyState", "/t", "REG_DWORD", "/d", "1", "/f"))
    say(sh("cmd", "/c", "CiTool.exe -r -json"))


def blocked():
    return ps("Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-CodeIntegrity/Operational';Id=3076,3077,3033,3118} -MaxEvents 30 -ErrorAction SilentlyContinue"
              " | ForEach-Object { \"$($_.Id) $($_.TimeCreated.ToString('HH:mm:ss')) \" + ($_.Message -replace '\\s+',' ').Substring(0,230) }")


def guard():
    say(ps("Get-MpComputerStatus | Select-Object SmartAppControlState,SmartAppControlExpiration | Out-String"))
    say("its rules:", ps("CiTool.exe -lp -json | ConvertFrom-Json | Select-Object -ExpandProperty Policies | Where-Object { $_.FriendlyName -like '*Reputable*' }"
                         " | Select-Object FriendlyName,IsEnforced,IsAuthorized | Out-String -Width 200"))
    say("SEEN a program made just now by nobody:", nobodys())
    say("before:", blocked())
    say("SEEN with the control on, without the mark:", opens("with the control on", "guarded"))
    say("the setup:", blocked())
    say("SEEN what is signed by others:", sh(r"C:\t\copy\python\python.exe", "-I", "-B", r"C:\t\copy\app\kernice.py", "version"))
    say("SEEN by her:", person("version", r"C:\t\copy\python\python.exe -I -B C:\t\copy\app\kernice.py status", 2))
    say("her PowerShell:", person("mode", 'powershell -NoProfile -Command "$ExecutionContext.SessionState.LanguageMode"', 2))
    say("SEEN the order of the page:", person("order", 'powershell -NoProfile -Command "irm https://raw.githubusercontent.com/qhero256/kernice/main/install.ps1 | iex"', 8))
    say("PHOTO", "order")
    say("is it in?", APP.exists(), blocked())


def inside():
    try:
        mute = (HERE / "said.txt").read_text("utf-8").rstrip().rsplit("\n", 1)[-1].startswith("SMALL here")
    except OSError:
        mute = False
    say("here", "(the last time it came in too, and could not say more)" if mute else "")
    step = ps("(Get-CimInstance Win32_ComputerSystemProduct).IdentifyingNumber").strip()
    what = PLANS[(HERE / "what.txt").read_text().strip()]
    if step not in {p["step"] for p in what}:
        step = "ready"
    turn(step)


def turn(step):
    name, _, more = step.partition("-")
    say("START", step, time.strftime("%H:%M:%S"))
    for _ in range(60):      # until she is in
        if running("explorer"):
            break
        time.sleep(3)
    time.sleep(40)
    try:
        if name == "nvme_hot":
            nvme(True)
        else:
            {**globals(), "hands": hands_}[name](*([more] if more else []))
        if w.BAD:
            say("   WRONG", w.BAD)
    except Exception as e:      # noqa: BLE001 — whatever it is, it has to be read outside
        import traceback
        say(traceback.format_exc()[-1500:])
        right(f"{type(e).__name__}: {e}", False)
    say("DONE" if step != "ready" else "ALL WELL")
    sh("shutdown", "/s", "/t", "3")


if __name__ == "__main__":
    order, *rest = sys.argv[1:] or ["inside"]
    if order == "plan":
        print(*range(len(PLANS[rest[0]])))
    elif order == "with":
        pieces(rest[0], rest[1], int(rest[2]))
    else:
        sys.exit({"inside": inside, "hands": hands, "verdict": verdict}[order](*rest))
