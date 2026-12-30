# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Drivers: what each part of the PC uses, what is missing and where the good one is.

Only official places: Windows Update and the catalog of Microsoft, where the drivers of twenty years ago still are; in Linux, the
distribution. What works is not touched unless its own maker offers something newer; what is installed is signed, checked, and goes
back by itself if any part of the PC stops working. The firmware of the board (BIOS) is never touched."""
from __future__ import annotations

import base64
import contextlib
import hashlib
import html
import json
import os
import platform
import re
import shutil
import tempfile
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import core
from core import LINUX, MAC, STATE, SYS32, WIN, WINDIR, Refused, action, journal, many, ps, psj, read, run, tool, undoes

GUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
CATALOG = "https://www.catalog.update.microsoft.com/"
FILES = re.compile(r"https://(?:[\w-]+\.)*(?:download\.windowsupdate\.com|dl\.delivery\.mp\.microsoft\.com)/[\w./%()-]+\.cab", re.I)
ERAS = ["Windows 11", "Windows 10", "Windows 8.1", "Windows 8", "Windows 7", "Windows Vista", "Windows XP"]


# ---------------------------------------------------------------------------------------------------------- the catalog of Microsoft
def _web(url, data=None, limit=1 << 23):
    req = urllib.request.Request(url, data, {"User-Agent": "Mozilla/5.0"})   # noqa: S310 — always CATALOG or FILES
    with urllib.request.urlopen(req, timeout=40) as r:   # noqa: S310
        return r.read(limit)


def _arch():
    m = (os.environ.get("PROCESSOR_ARCHITEW6432") or platform.machine()).lower()
    return "arm64" if "arm64" in m or "aarch64" in m else "amd64" if "64" in m else "x86"


def _date(us):
    m = re.fullmatch(r"(\d+)/(\d+)/(\d{4})", us.strip())
    return f"{m[3]}-{int(m[1]):02}-{int(m[2]):02}" if m else ""


def _cell(row, n):
    m = re.search(rf'_C{n}_R\d+"[^>]*>(.*?)</td>', row, re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m[1]))).strip() if m else ""


def search(hwid):
    page = _web(CATALOG + "Search.aspx?q=" + urllib.parse.quote(hwid, "")).decode("utf-8", "replace")
    out = []
    for guid, row in re.findall(r'<tr id="([0-9a-f-]{36})_R\d+"[^>]*>(.*?)</tr>', page, re.S):
        size = re.search(r'_originalSize">(\d+)<', row)
        out.append({"guid": guid, "title": _cell(row, 1), "for": _cell(row, 2), "class": _cell(row, 3), "date": _date(_cell(row, 4)), "size": int(size[1]) if size else 0})
    return out


def details(guid):
    page = _web(CATALOG + "ScopedViewInline.aspx?updateid=" + guid).decode("utf-8", "replace")

    def field(name):
        m = re.search(rf'id="ScopedViewHandler_{name}"[^>]*>([^<]*)', page)
        return html.unescape(m[1]).strip() if m else ""
    arch = re.search(r'labelArchitecture_Separator"[^>]*>[^<]*</span>\s*([\w, ]+)', page)
    box = re.search(r'id="driverhwIDs"(.*?)<div class="[^"]*tab', page + '<div class="tab', re.S)
    return {"title": field("titleText"), "version": field("version"), "date": _date(field("versionDate")), "maker": field("driverProvider") or field("manufacturer"),
            "model": field("driverModel"), "class": field("driverClass"), "arch": arch[1].strip().lower() if arch else "",
            "ids": {html.unescape(x).strip().lower() for x in re.findall(r"<div[^>]*>\s*([^<>]+?)\s*</div>", box[1] if box else "")}}


def _when(version):
    """1903, 21H2… as something that can be compared."""
    m = re.fullmatch(r"(\d\d)(H\d|\d\d)", version or "")
    return int(m[1]) * 100 + ({"H1": 4, "H2": 9}.get(m[2]) or int(m[2])) if m else 0


def this_windows():
    """(place in ERAS, version) of the Windows of this PC."""
    import win
    key = r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion"
    build = int(win.get(key, "CurrentBuildNumber", "0") or 0)
    return 0 if build >= 22000 else 1 if build >= 10240 else 2, _when(win.get(key, "DisplayVersion") or win.get(key, "ReleaseId"))


def era(products, mine=(0, 9999)):
    """How far from the Windows of this PC are the ones a driver says it is for: 0 is this one, 99 is that it is not for it."""
    for i, e in enumerate(ERAS):
        parts = [p for p in re.split(r",\s*(?=Windows)", products) if e in p]
        if i < mine[0] or not parts:
            continue
        since = [_when(m[1]) if (m := re.search(r"version (\w{4}) and later", p)) else 0 for p in parts]
        if i > mine[0] or min(since) <= mine[1]:
            return i - mine[0]
    return 99


HWID = re.compile(r"(PCI|USB|HDAUDIO|ACPI|HID|BTH\w*|DISPLAY|MONITOR|PCMCIA|SD|1394|SCSI|IDE|ISAPNP|LPTENUM|USBPRINT)\\[\w&.\- ]{4,180}", re.I)
FULL = 300     # the catalog writes this many parts of a driver, and no more


def find_old(hwids, arch=None, mine=None):
    """The driver of a part nobody has one for: from its exact name to its family, and from the Windows of today to older ones."""
    arch, mine, seen, names = arch or _arch(), mine or this_windows(), set(), [h for h in hwids if HWID.fullmatch(h)]
    for hwid in names[:5]:
        rows = [(era(r["for"], mine), r) for r in search(hwid) if "irmware" not in r["title"] + r["class"]]
        rows.sort(key=lambda x: x[1]["date"], reverse=True)
        rows.sort(key=lambda x: x[0])
        left = 10
        for age, r in rows:
            same = (r["title"], r["date"], r["size"])
            if age == 99 or r["guid"] in seen or same in seen or not left:
                continue
            seen.add(r["guid"])
            left -= 1
            d = details(r["guid"])
            fits = next((h for h in names if h.lower() in d["ids"]), hwid if len(d["ids"]) >= FULL else None)
            if arch in re.split(r"[,\s]+", d["arch"]) and fits:
                return {"from": "catalog", "id": f"{r['guid']}|{fits}", "name": d["model"] or d["title"], "version": d["version"], "date": d["date"] or r["date"], "maker": d["maker"],
                        "size": r["size"], "old": age + mine[0] > 1}
            if arch in d["arch"]:
                seen.add(same)     # the same one for another Windows: no need to ask again
    return None


def file_of(guid):
    """(address, kind of sum, sum) of a driver of the catalog, only if it is on a server of Microsoft. The oldest ones only have SHA-1: the
    signature of what is inside is checked in all of them."""
    ask = json.dumps([{"size": 0, "languages": "", "uidInfo": guid, "updateID": guid}])
    page = _web(CATALOG + "DownloadDialog.aspx", urllib.parse.urlencode({"updateIDs": ask}).encode()).decode("utf-8", "replace")
    url = re.search(r"downloadInformation\[0\]\.files\[0\]\.url = '([^']+)'", page)
    sums = {k: v for k, v in re.findall(r"downloadInformation\[0\]\.files\[0\]\.(sha256|digest) = '([^']+)'", page)}
    url = re.sub(r"^http:", "https:", url[1]) if url else ""
    if not FILES.fullmatch(url) or not sums:
        raise Refused("err.nodriver")
    kind = "sha256" if "sha256" in sums else "sha1"
    return url, kind, base64.b64decode(sums.get("sha256") or sums["digest"])


# --------------------------------------------------------------------------------------------------------------------------- Windows
DEVICES = """Get-CimInstance Win32_PnPEntity | Where-Object { $_.Present -ne $false } | Select-Object DeviceID,Name,PNPClass,Service,Manufacturer,
@{n='Code';e={[int]$_.ConfigManagerErrorCode}},@{n='Ids';e={@($_.HardwareID)}},@{n='More';e={@($_.CompatibleID)}}"""
INSTALLED = """Get-CimInstance Win32_PnPSignedDriver | Where-Object { $_.DriverVersion } | Select-Object DeviceID,DriverVersion,DriverProviderName,InfName,
@{n='Date';e={if($_.DriverDate){$_.DriverDate.ToString('yyyy-MM-dd')}}}"""
OFFERED = """$s=New-Object -ComObject Microsoft.Update.Session; $s.ClientApplicationID='Kernice'
$s.CreateUpdateSearcher().Search("IsInstalled=0 and Type='Driver'").Updates | ForEach-Object { [pscustomobject]@{Id=$_.Identity.UpdateID; Title=$_.Title; Model=$_.DriverModel;
Class=$_.DriverClass; Maker=$_.DriverProvider; Hwid=$_.DriverHardwareID; Size=[double]$_.MaxDownloadSize; Date=if($_.DriverVerDate){$_.DriverVerDate.ToString('yyyy-MM-dd')}} }"""
PLAIN = {"Net", "Display", "MEDIA", "Bluetooth", "Image", "Camera", "Printer", "USB", "HDC", "SCSIAdapter", "System", "Biometric", "Mouse", "Keyboard", "HIDClass", "Ports", "SmartCardReader",
         "Monitor", "Battery", "AudioEndpoint", "SoftwareDevice"}
SHOWN = {"Net", "Display", "MEDIA", "Bluetooth", "Image", "Camera", "Printer", "HDC", "SCSIAdapter", "Biometric", "SmartCardReader"}
NO_DRIVER = {1, 18, 28, 31, 39, 52}    # Windows itself says it is missing, broken or not signed


def _none(x):
    """If a piece has no driver at all, as Windows has it written down: the list of INSTALLED still tells of what is not there any more."""
    import win
    said = win.values(rf"HKLM\SYSTEM\CurrentControlSet\Enum\{x}")
    return bool(said) and not (said.get("Driver") or said.get("Service"))


def _windows(ctx):
    with ThreadPoolExecutor(3) as pool:    # the three slow questions, at once
        a, b, c = pool.submit(psj, DEVICES, 120), pool.submit(psj, INSTALLED, 180), pool.submit(psj, OFFERED, 400)
        ctx.say("dr.look")
        devices, installed, offered = a.result(), {x["DeviceID"]: x for x in b.result()}, c.result()
    offers, out, todo = {}, [], []
    for o in offered:
        if (o.get("Class") or "").lower() != "firmware" and o.get("Hwid"):
            offers[o["Hwid"].lower()] = o
    for d in devices:
        ids = [str(x) for x in many(d.get("Ids")) + many(d.get("More")) if x]
        now = installed.get(d["DeviceID"]) or {}
        basic = (d.get("Service") or "").lower() in ("basicdisplay", "basicrender") and d["DeviceID"].upper().startswith("PCI")
        # A piece that lost its driver without being unplugged stays with none, and Windows says that all is well
        bare = not (d.get("Service") or d.get("Code")) and d["DeviceID"].split("\\")[0].upper() in ("PCI", "USB") and _none(d["DeviceID"])
        now = {} if bare else now
        row = {"id": d["DeviceID"], "name": d.get("Name") or (ids[0] if ids else d["DeviceID"]), "kind": d.get("PNPClass") or "", "code": d.get("Code") or 0,
               "driver": {"version": now.get("DriverVersion", ""), "date": now.get("Date", ""), "maker": now.get("DriverProviderName", "")} if now else None, "state": "ok", "found": None}
        offer = next((offers.pop(i.lower()) for i in ids if i.lower() in offers), None)
        if offer:
            row["found"] = {"from": "update", "id": offer["Id"], "name": offer.get("Model") or offer["Title"], "version": (re.findall(r"[\d.]{5,}", offer["Title"]) or [""])[-1],
                            "date": offer.get("Date") or "", "maker": offer.get("Maker") or "", "size": int(offer.get("Size") or 0), "old": False}
            row["state"] = "missing" if row["code"] in NO_DRIVER or basic or bare else "update"
        elif row["code"] in NO_DRIVER or basic or bare:
            row["state"] = "missing"
            todo.append((row, ids))
        elif row["code"] in (22, 45, 47):       # switched off by the user, or not plugged in
            row["state"] = "off"
        elif row["code"]:
            row["state"] = "wrong"
        if row["state"] not in ("ok", "off") or row["kind"] in SHOWN and d["DeviceID"].split("\\")[0].upper() in ("PCI", "USB", "HDAUDIO", "BTH", "ACPI", "USBPRINT"):
            out.append(row)
    for o in offers.values():      # what Windows offers for something we could not match
        out.append({"id": o["Hwid"], "name": o.get("Model") or o["Title"], "kind": o.get("Class") or "", "code": 0, "driver": None, "state": "update",
                    "found": {"from": "update", "id": o["Id"], "name": o["Title"], "version": "", "date": o.get("Date") or "", "maker": o.get("Maker") or "", "size": int(o.get("Size") or 0), "old": False}})
    if todo:
        ctx.say("dr.old", n=len(todo))

        def hunt(x):
            with contextlib.suppress(OSError, ValueError):
                x[0]["found"] = find_old(x[1])
        with ThreadPoolExecutor(4) as pool:
            for i, _ in enumerate(pool.map(hunt, todo)):
                ctx.bar((i + 1) / len(todo))
    return out


def _codes():
    return {d["DeviceID"]: d.get("Code") or 0 for d in psj(DEVICES, 120)}


def _infs():
    return {f.name.lower(): hashlib.sha256(f.read_bytes()).hexdigest() for f in (WINDIR / "INF").glob("oem*.inf")}


@undoes("driver")
def _driver_back(d):
    """Takes out only what was put, if it is still the same file. Windows then goes back to the one there was, which stays in its store."""
    now, bad = _infs(), []
    mine = [name for name, sha in d["new"].items() if now.get(name) == sha]
    used = [x["DeviceID"] for x in psj(INSTALLED, 180) if (x.get("InfName") or "").lower() in mine] if mine else []
    for name in mine:
        if run(["pnputil", "/delete-driver", name, "/uninstall", "/force"], 180)[0] not in (0, 259, 3010):
            bad.append(name)
    for x in used:
        if _none(x):       # it had none before: found anew, Windows says again that its driver is missing. Without this it would keep quiet
            run(["pnputil", "/remove-device", x], 60)
    run(["pnputil", "/scan-devices"], 60)
    if bad:
        raise OSError(" ".join(bad))


def _from_update(ids):
    """Installs with Windows Update itself the ones chosen, looked up again here."""
    script = """$want=$env:K_IDS -split ','; $s=New-Object -ComObject Microsoft.Update.Session; $s.ClientApplicationID='Kernice'
$all=$s.CreateUpdateSearcher().Search("IsInstalled=0 and Type='Driver'").Updates; $c=New-Object -ComObject Microsoft.Update.UpdateColl
foreach($u in $all){ if($want -contains $u.Identity.UpdateID -and $u.DriverClass -ne 'Firmware'){ if(-not $u.EulaAccepted){$u.AcceptEula()}; [void]$c.Add($u) } }
if($c.Count){ $d=$s.CreateUpdateDownloader(); $d.Updates=$c; [void]$d.Download(); $i=$s.CreateUpdateInstaller(); $i.Updates=$c; $i.AllowSourcePrompts=$false; $r=$i.Install()
for($n=0;$n -lt $c.Count;$n++){ "$($c.Item($n).Identity.UpdateID) $($r.GetUpdateResult($n).ResultCode) $($r.RebootRequired)" } }"""
    out = ps(script, 2400, K_IDS=",".join(ids))[1]
    rows = re.findall(r"^(\S{36}) (\d) (\w+)", out, re.M)
    return [i for i, code, _ in rows if code in "23"], any(b == "True" for *_, b in rows)


def _inf(path):
    data = path.read_bytes()
    return data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "replace")


def _from_catalog(guid, hwid, folder):
    d = details(guid)
    if not HWID.fullmatch(hwid) or hwid.lower() not in d["ids"] and len(d["ids"]) < FULL or _arch() not in re.split(r"[,\s]+", d["arch"]) or "irmware" in d["title"] + d["class"]:
        raise Refused("err.nodriver")
    url, kind, total = file_of(guid)
    data = _web(url, limit=1 << 31)
    if hashlib.new(kind, data).digest() != total:
        raise Refused("err.damaged")
    cab, out = folder / "driver.cab", folder / "files"
    cab.write_bytes(data)
    out.mkdir()
    run([str(SYS32 / "expand.exe"), "-F:*", str(cab), str(out)], 300)
    if not any(hwid.lower() in _inf(f).lower() for f in out.rglob("*") if f.suffix.lower() == ".inf"):
        raise Refused("err.nodriver")
    signed = ps("$c=@(Get-ChildItem -LiteralPath $env:K_DIR -Recurse -Filter *.cat | Get-AuthenticodeSignature); if($c.Count -and -not ($c | Where-Object Status -ne 'Valid')){'signed'}", 120, K_DIR=str(out))[1]
    if not signed.strip().endswith("signed"):
        raise Refused("err.unsigned")
    code, text = run(["pnputil", "/add-driver", str(out / "*.inf"), "/subdirs", "/install"], 900)
    if code not in (0, 259, 3010, 1641):
        raise Refused("err.failed", why=text[-200:])
    return code in (3010, 1641)


def _install_windows(ctx, items):
    with core.lock("drivers"):
        core.save(STATE / "drivers.json", {"was": _infs()})       # if the light goes out in the middle, `halfway` knows what is new
        try:
            return _put_in(ctx, items)
        finally:
            (STATE / "drivers.json").unlink()


def halfway():
    """The light went out while a driver was going in: what is new since then is written down now, so that it can also go back."""
    with core.lock("drivers", 0):
        was, now = core.load(STATE / "drivers.json", {}).get("was"), _infs()
        new = {n: h for n, h in now.items() if was.get(n) != h} if was is not None else {}
        if new:
            journal().add("dr.done", "driver", {"at": ",".join(new), "new": new}, "drivers")
        (STATE / "drivers.json").unlink()


def _put_in(ctx, items):
    import win
    ctx.say("boost.point")
    win.restore_point()
    before, infs, done, failed, again = _codes(), _infs(), [], [], False
    updates = [i["id"] for i in items if i["from"] == "update" and GUID.fullmatch(str(i["id"]).lower())]

    def note(key):
        """Writes down what is new right after it is in, and looks whether some part of the PC got worse with it."""
        nonlocal infs
        now = _infs()
        new = {n: h for n, h in now.items() if infs.get(n) != h}
        if new:
            journal().add(key, "driver", {"at": ",".join(new), "new": new}, "drivers")
            core.save(STATE / "drivers.json", {"was": now})
        infs = now
        run(["pnputil", "/scan-devices"], 60)
        time.sleep(4)
        after = _codes()
        worse = [d for d, c in after.items() if c not in (0, 14, 22, 45) and not before.get(d, 1)]
        if worse and new:
            _driver_back({"new": new})
            j = journal()
            j.undo(ids=[r["id"] for r in j.all() if r["data"].get("at") == ",".join(new)])
            infs = _infs()
            raise Refused("err.worse")
    for n, i in enumerate([i for i in items if i["from"] == "catalog"]):
        guid, _, hwid = str(i["id"]).partition("|")
        ctx.say("dr.put", name=str(i.get("name", ""))[:120])
        ctx.bar(n / len(items))
        folder = Path(tempfile.mkdtemp(prefix="driver", dir=STATE))     # a folder only administrators write in
        try:
            if not GUID.fullmatch(guid):
                raise Refused("err.nodriver")
            try:
                again |= _from_catalog(guid, hwid, folder)
            finally:
                note("dr.done")     # also if it fails halfway: some of it may be in already, and what is not written down cannot go back
            done.append(i["id"])
        except Refused as e:
            failed.append({"id": i["id"], "key": e.key, "a": e.args_})
        except (OSError, ValueError) as e:
            failed.append({"id": i["id"], "key": "err.failed", "a": {"why": str(e)[:200]}})
        finally:
            shutil.rmtree(folder, ignore_errors=True)
    if updates:
        ctx.say("dr.updates", n=len(updates))
        good, restart = _from_update(updates)
        again |= restart
        try:
            note("dr.done")
            done += good
        except Refused as e:
            good = []
            failed.append({"id": updates[0], "key": e.key, "a": {}})
        failed += [{"id": i, "key": "err.nodriver", "a": {}} for i in updates if i not in good and not any(f["id"] == i for f in failed)]
    return {"done": done, "failed": failed, "restart": again}


# ----------------------------------------------------------------------------------------------------------------------------- Linux
FIRMWARE = [("iwlwifi", "firmware-iwlwifi"), ("rtl_nic|rtw8|rtlwifi|rtl_bt", "firmware-realtek"), ("ath1|ath9|qca", "firmware-atheros"), ("amdgpu|radeon", "firmware-amd-graphics"),
            ("brcm", "firmware-brcm80211"), ("b43", "firmware-b43-installer"), ("i915|mediatek|nvidia", "firmware-misc-nonfree"), ("sof|intel/", "firmware-sof-signed"),
            (r"regulatory\.db", "wireless-regdb")]
FIRMWARE_AT = "/lib/firmware"
CLASSES = {"01": "HDC", "02": "Net", "03": "Display", "04": "MEDIA", "0d": "Net", "28": "Net"}


def _names():
    """The names of the parts, from the list every distribution brings."""
    out, maker = {}, ("", "")
    for p in ("/usr/share/misc/pci.ids", "/usr/share/hwdata/pci.ids"):
        for line in read(p, 1 << 23).splitlines():
            if m := re.match(r"([0-9a-f]{4})  (.+)", line):
                maker = m.groups()
            elif (m := re.match(r"\t([0-9a-f]{4})  (.+)", line)) and maker[0]:
                out[f"{maker[0]}:{m[1]}"] = f"{re.sub(r',? (Inc|Corp|Co|Corporation|Ltd|Limited|Semiconductor).*', '', maker[1])} {m[2]}"
            elif line.startswith("C "):
                break
        if out:
            break
    return out


def _has(package):
    return "Installed: (none)" not in (t := run(["apt-cache", "policy", package], 20)[1]) and "Installed:" in t


def _exists(package):
    return bool(re.search(r"Candidate: (?!\(none\))", run(["apt-cache", "policy", package], 20)[1]))


def _choices():
    """What the distribution says about each part: {modalias: [(package, recommended, builtin)]}"""
    out, now = {}, None
    for line in run(["ubuntu-drivers", "devices"], 90)[1].splitlines() if tool("ubuntu-drivers") else []:
        if line.startswith("modalias"):
            now = line.split(":", 1)[1].strip().lower()
        elif now and (m := re.match(r"driver\s*:\s*(\S+) - (.*)", line)):
            out.setdefault(now, []).append((m[1], "recommended" in m[2], "builtin" in m[2]))
    return out


def _lost(kernel):
    """The files that a part asked for when the PC started, and that are not here. The wifi of Intel asks for the newest first, and the one it finds is good."""
    files = set(re.findall(r"(?:Direct firmware load for|failed to load firmware) ([\w./-]+)", kernel))
    if re.search(r"iwlwifi .*loaded firmware version", kernel):
        files = {f for f in files if not f.startswith("iwlwifi")}
    return sorted(f for f in files if ".." not in f and not any(os.path.exists(f"{FIRMWARE_AT}/{f}{end}") for end in ("", ".zst", ".xz")))


def _linux(ctx):
    ctx.say("dr.look")
    names, choices, out = _names(), _choices(), []
    kernel = run(["journalctl", "-k", "-b", "--no-pager", "-o", "cat"], 30)[1]
    lost = _lost(kernel)
    for d in sorted(Path("/sys/bus/pci/devices").glob("*")):
        cls, ids = read(d / "class")[2:4], f"{read(d / 'vendor')[2:]}:{read(d / 'device')[2:]}"
        module = os.path.basename(os.path.realpath(d / "driver")) if (d / "driver").exists() else ""
        offered = choices.get(read(d / "modalias").lower(), [])
        if cls not in CLASSES and not offered:
            continue
        row = {"id": f"{d.name} {ids}", "name": names.get(ids, ids), "kind": CLASSES.get(cls, ""), "code": 0, "driver": {"version": module, "date": "", "maker": "Linux"} if module else None,
               "state": "ok" if module else "missing", "found": None}
        pick = next((p for p, best, builtin in offered if best and not builtin), None) or (None if module else next((p for p, _, builtin in offered if not builtin), None))
        own = any(_has(p) for p, _, builtin in offered if not builtin)
        if pick and not own:
            row["found"] = {"from": "distro", "id": pick, "name": pick, "version": "", "date": "", "maker": "", "size": 0, "old": False}
            row["state"] = "missing" if not module else "update"
        if not module and not row["found"]:
            row["link"] = f"https://linux-hardware.org/?id=pci:{ids.replace(':', '-')}"
        out.append(row)
    for f in lost[:12]:
        pack = next((p for rx, p in FIRMWARE if re.search(rx, f)), None)
        every = () if pack == "wireless-regdb" else ("linux-firmware",)
        pack = next((p for p in (pack, *every) if p and tool("apt-cache") and _exists(p) and not _has(p)), None)
        out.append({"id": f"fw {f}", "name": f, "kind": "firmware", "code": 0, "driver": None, "state": "missing" if pack else "wrong",
                    "found": {"from": "distro", "id": pack, "name": pack, "version": "", "date": "", "maker": "", "size": 0, "old": False} if pack else None})
    return out


def _install_linux(ctx, items):
    import parcels
    if not tool("apt-get"):
        raise Refused("err.nodriver")
    allowed = {p for rows in _choices().values() for p, _, builtin in rows if not builtin} | {p for _, p in FIRMWARE} | {"linux-firmware"}
    done, failed, plan = [], [], []
    ctx.say("dr.list")
    run(["apt-get", *parcels.WAIT, "update", "-qq"], 600)
    for i in items:
        p = str(i["id"])
        if p not in allowed:
            failed.append({"id": p, "key": "err.nodriver", "a": {}})
            continue
        m = re.match(r"nvidia-driver-(\d+(?:-server)?(?:-open)?)$", p)
        ready = _ready(m[1]) if m else []
        ways = [[p, *ready]] if ready else []       # made and signed by the distribution: nothing to compile
        compiled = m or "dkms" in p
        if not compiled or "enabled" not in run(["mokutil", "--sb-state"], 10)[1]:
            ways.append([p, *(_compiled(m and m[1]) if compiled else [])])
        if not ways:
            failed.append({"id": p, "key": "err.secureboot", "a": {}})
            continue
        for want in ways:      # the one already made goes with one version of the driver: with updates pending, it is not that of today
            code, text = run(["apt-get", "-s", "-y", "--no-remove", "install", *want], 120)
            behind = re.search(r"^Inst linux-(image|modules)-\d", text, re.M) or "unmet dependencies" in text and "remove is disabled" not in text
            if not code and not behind:      # a new kernel comes with the updates, with all its pieces: brought from here, the next start would have no wifi
                break
        new = re.findall(r"^Inst (\S+) (?!\[)", text, re.M)
        if code or behind or re.search(r"^Remv ", text, re.M) or not new:
            failed.append({"id": p, "key": "err.behind" if behind else "err.conflict", "a": {}})
            continue
        plan.append((p, want, new))
    for n, (p, want, new) in enumerate(plan):
        ctx.say("dr.put", name=p)
        ctx.bar(n / len(plan))
        code, text = parcels.bring(ctx, want)
        if code:
            failed.append({"id": p, "key": "err.failed", "a": {"why": text[-200:]}})
            continue
        journal().add("dr.done", "packages", {"at": p, "new": new}, "drivers")
        code, text = run(["apt-get", *parcels.WAIT, "-y", "--no-remove", "-o", "Dpkg::Options::=--force-confold", "install", *want], 7200, env=parcels.QUIET, line=ctx.line)
        broken = re.search(r"(Bad return status for module build|Error! |dpkg: error processing)", text) or \
            p.startswith("nvidia-driver-") and run(["modinfo", "-k", platform.release(), "nvidia"], 20)[0]      # without it, the next start is a black screen
        if code or broken:
            j = journal()
            j.undo(ids=[r["id"] for r in j.all() if r["kind"] == "packages" and r["data"].get("at") == p])
            failed.append({"id": p, "key": "err.failed", "a": {"why": text[-200:]}})
        else:
            done.append(p)
    return {"done": done, "failed": failed, "restart": bool(done)}


def _ready(version):
    """The driver of NVIDIA already made for the kernel that is running, and the package that brings it for the next ones. One for another kernel is a black screen."""
    kernel = platform.release()
    mine = f"linux-modules-nvidia-{version}-{kernel}"
    if not _exists(mine):
        return []
    return [mine, *(x for x in (f"linux-modules-nvidia-{version}-{_tail(kernel)}",) if _exists(x))]


def _compiled(version):
    """What it needs to be made here, for the kernel that is running and for the next ones."""
    kernel = platform.release()
    return [*(x for x in (f"nvidia-dkms-{version}",) if version and _exists(x)), *(x for x in (f"linux-headers-{kernel}", f"linux-headers-{_tail(kernel)}") if _exists(x) and not _has(x))]


def _tail(kernel):
    """How the packages that follow this kernel end."""
    flavour, r = re.sub(r"^[\d.]+-\d+-", "", kernel), _release()
    return next((x for x in (f"{flavour}-hwe-{r}", f"{flavour}-{r}", flavour) if _has(f"linux-image-{x}")), flavour)


def _release():
    m = re.search(r'^UBUNTU_CODENAME=(\w+)', read("/etc/os-release"), re.M)
    return {"focal": "20.04", "jammy": "22.04", "noble": "24.04", "resolute": "26.04"}.get(m[1] if m else "", "24.04")


# --------------------------------------------------------------------------------------------------------------- what the app asks for
def _mac(ctx):
    ctx.say("dr.look")
    text = run(["softwareupdate", "-l"], 240)[1]
    return [{"id": label, "name": label, "kind": "System", "code": 0, "driver": None, "state": "update", "found": None, "link": "x-apple.systempreferences:com.apple.Software-Update-Settings.extension"}
            for label in re.findall(r"^\s*\* (?:Label: )?(.+)$", text, re.M)]


@action("scan_drivers", "user")
def scan(ctx, _args):
    rows = (_windows if WIN else _mac if MAC else _linux)(ctx)
    order = {"missing": 0, "wrong": 1, "update": 2, "off": 3, "ok": 4}
    return {"devices": sorted(rows, key=lambda r: (order[r["state"]], r["kind"], r["name"])), "exact": not LINUX or bool(tool("ubuntu-drivers"))}


@action("drivers", "root")
def install(ctx, args):
    items = [i for i in args.get("items", []) if isinstance(i, dict) and i.get("id") and i.get("from") in ("update", "catalog", "distro")][:40]
    if not items or MAC:
        raise Refused("err.nothing")
    return _install_windows(ctx, items) if WIN else _install_linux(ctx, items)
