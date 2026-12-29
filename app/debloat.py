# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The apps that came with Windows and nobody asked for: what each one is, taking them out and bringing them back. So that nobody has to install a
cut-down Windows made by a stranger. Only what is in these lists can be touched; the shop, Edge, the sign-in of the games and the protection are not.

It is taken out for the person, without the administrator: the original stays in the PC and comes back without internet. What the person had
inside the app is kept aside too."""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

import core
from core import USER, WIN, Refused, action, journal, open_url, ps, psj, size_of, undoes

# group → (advised to take out if the person has nothing inside, names of the packages)
GROUPS = {
    "trial": (True, r"(king\.com\.\w+|(\S*\.)?(CandyCrush\w*|BubbleWitch\w*|FarmVille\w*|MarchofEmpires|Asphalt\w*|HiddenCity\w*|RoyalRevolt\w*|CaesarsSlots\w*|CookingFever|DisneyMagicKingdoms|Netflix|Disney(\.\w+)?|AmazonVideo\w*|"
                    r"PrimeVideo|Facebook|Instagram|TikTok|Twitter|LinkedInforWindows|Spotify\w*|Hulu\w*|PandoraMediaInc(\.\w+)?|iHeartRadio|TuneInRadio|Plex|Shazam|Viber|Duolingo\w*|Flipboard|EclipseManager|ActiproSoftware\w*|"
                    r"AdobePhotoshopExpress|AutodeskSketchBook|PicsArt\S*|Wunderlist|XING|Booking\w*|WhatsNew|McAfee\w*|Norton\w*|ExpressVPN|WildTangent\w*|DropboxOEM|DropboxPromotion))"),
    "news": (True, r"Microsoft\.(Bing(?!Search)\w+|News|Getstarted|Advertising\S*|MicrosoftTips)"),
    "old": (True, r"Microsoft\.(3DBuilder|Microsoft3DViewer|Print3D|MSPaint3D|MixedReality\.Portal|549981C3F5F10|Messaging|OneConnect|SkypeApp|People|Wallet|NetworkSpeedTest|windowscommunicationsapps|XboxApp|ZuneVideo|WindowsMaps|"
                  r"Windows\.DevHome|PCManager)|Microsoft\.MixedReality\.Portal"),
    "ai": (True, r"Microsoft\.(Copilot|Windows\.Ai\.Copilot\.Provider|Windows\.AIHub|MicrosoftCopilot)"),
    "office": (False, r"Microsoft\.(MicrosoftOfficeHub|OutlookForWindows|Todos|Office\.\w+|MicrosoftPowerBIForWindows|PowerAutomateDesktop|M365Companions|Whiteboard)|Clipchamp\.Clipchamp|MicrosoftTeams|MSTeams|MicrosoftCorporationII\.\w+"),
    "games": (False, r"Microsoft\.(GamingApp|MicrosoftSolitaireCollection|XboxGameOverlay|XboxGamingOverlay)"),
    "tools": (False, r"Microsoft\.(MicrosoftStickyNotes|WindowsAlarms|WindowsSoundRecorder|WindowsFeedbackHub|Paint|MSPaint|Windows\.Photos|WindowsCalculator|WindowsCamera|WindowsNotepad|ScreenSketch|RemoteDesktop|YourPhone|ZuneMusic|BingSearch)|"
                     r"MicrosoftWindows\.(CrossDevice|Client\.WebExperience)"),
    "maker": (False, r"AD2F1837\.\w+|\S*\.(Dell\w+|DellInc\S*|Lenovo\w+|LenovoCompanion|LenovoVantage|Acer\w+|NitroSense\w*|PredatorSense\w*|ArmouryCrate\w*|MyASUS|ASUS\w+|ScreenXpert|Samsung\w+|SamsungSettings|MSICenter|DragonCenter|LG\w+)"),
}
# whatever the lists say, never: without them other things stop working
NEVER = re.compile(r"(?i)(WindowsStore|StorePurchase|DesktopAppInstaller|SecHealthUI|MicrosoftEdge|WindowsTerminal|WindowsSubsystem|GetHelp|Xbox\.TCUI|XboxIdentityProvider|XboxSpeechToText|VCLibs|NET\.Native|UI\.Xaml|WindowsAppRuntime|Extension|LanguageExperience|"
                   r"NVIDIACorp|Realtek|IntelGraphics|AdvancedMicroDevices|Dolby|Synaptics|Waves|DTS)")
OWN = ("LocalState", "RoamingState", "Settings", "LocalCache/Local", "LocalCache/Roaming")     # what the person has inside an app. The last two, those that were made as programs of always
KEEP = 500 << 20
SHOP = True     # may the page of the shop be opened? Not when everything is put back at once: there would be one for each app


def group_of(name):
    """In which list an app is, or None: and then it is not touched."""
    if NEVER.search(name):
        return None
    return next((g for g, (_, words) in GROUPS.items() if re.fullmatch(rf"(?i)(?:{words})", name)), None)


def _apps():
    rows = psj("""$home_=(Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Appx\\AppxAllUserStore\\Applications\\*' -ErrorAction SilentlyContinue).PSChildName
Get-AppxPackage | Where-Object { -not $_.IsFramework -and -not $_.NonRemovable -and $_.SignatureKind -ne 'System' } | ForEach-Object { $p=$_; $m=$null; try{ $m=($p | Get-AppxPackageManifest).Package.Properties }catch{}
$stays=[bool]($home_ | Where-Object { $_ -like ($p.Name+'_*') }); [pscustomobject]@{Full=$p.PackageFullName; Fam=$p.PackageFamilyName; Name=$p.Name; Title="$($m.DisplayName)"; Dir="$($p.InstallLocation)"; Stays=$stays} }""", 90)
    return [r for r in rows if group_of(r["Name"])]


def listing():
    out, home = [], Path(os.environ.get("LOCALAPPDATA", "")) / "Packages"
    for a in _apps():
        g = group_of(a["Name"])
        title = a["Title"] if a.get("Title") and not a["Title"].startswith("ms-resource") else re.sub(r"(?<=[a-z])(?=[A-Z])", " ", a["Name"].split(".")[-1])
        mine = sum(size_of(home / a["Fam"] / d) for d in OWN)
        out.append({"id": a["Name"], "name": title, "group": g, "advised": GROUPS[g][0] and mine < 1 << 20, "back": "here" if a["Stays"] else "store", "size": size_of(a["Dir"]) if a["Dir"] else 0, "mine": mine})
    return sorted(out, key=lambda a: (list(GROUPS).index(a["group"]), a["name"].lower()))


@action("debloat_look", "user")
def look(ctx, _args):
    """{can, rows: [{id, name, group, advised, back: here|store, size, mine}]}"""
    ctx.say("db.looking")
    return {"can": bool(WIN), "rows": listing() if WIN else []}


@action("debloat", "user")
def take(ctx, args):
    """{ids}: takes those apps out for this person. {done, failed}"""
    if not WIN:
        raise Refused("err.unknown")
    want, done, failed = list(dict.fromkeys(map(str, args.get("ids", []))))[:200], [], []
    here = {a["Name"]: a for a in _apps()} if want else {}
    if not want:
        raise Refused("err.nothing")
    for n, i in enumerate(want):
        a = here.get(i)
        if not a:       # not in the lists, or gone already
            failed.append({"id": i, "key": "err.noapp", "a": {}})
            continue
        title = i if a["Title"].startswith("ms-resource") else a["Title"]
        ctx.say("db.taking", name=title)
        ctx.bar(n / len(want))
        try:
            kept = _keep(a["Fam"])
            row = {"at": a["Fam"], "name": i, "full": a["Full"], "kept": kept, "size": size_of(kept) if kept else 0}
            if not journal().add(title, "appx", row, "debloat"):      # each one with its name: one can come back alone
                for r in journal().all():       # taken out before, and the person had put it in again: what counts is what was inside now
                    if r["kind"] == "appx" and r["data"]["at"] == a["Fam"]:
                        journal().change(r["id"], {**row, "kept": kept or r["data"].get("kept", "")})
            said = ps("Remove-AppxPackage -Package $env:K_P -ErrorAction Stop; 'gone'", 300, K_P=a["Full"])[1].strip()
            still = "gone" if said.endswith("gone") else ps("try{ if(Get-AppxPackage -Name $env:K_N -ErrorAction Stop){'here'}else{'gone'} }catch{'?'}", 120, K_N=i)[1].strip()
            if still != "gone":       # it may have gone although it complained: then what was kept of it is still needed
                if still == "here":
                    _forget(a["Fam"])
                raise Refused("err.failed", why=said[-160:])
            done.append(i)
        except Refused as e:
            failed.append({"id": i, "key": e.key, "a": e.args_})
        except OSError as e:
            failed.append({"id": i, "key": "err.failed", "a": {"why": str(e)[:160]}})
    return {"done": done, "failed": failed}


def _keep(family):
    """What the person had inside the app, copied aside before it goes. Gives where, or an empty text if there was nothing."""
    home = Path(os.environ["LOCALAPPDATA"]) / "Packages" / family
    parts = [d for d in OWN if (home / d).is_dir() and size_of(home / d) > 0]
    size = sum(size_of(home / d) for d in parts)
    if not parts:
        return ""
    if size > KEEP:
        raise Refused("err.toomuch", size=size)
    to = USER / "apps" / re.sub(r"[^\w.-]", "_", family)
    shutil.rmtree(to, ignore_errors=True)
    for d in parts:
        shutil.copytree(home / d, to / d, ignore_dangling_symlinks=True)
    return str(to)


def _forget(family):
    for r in core.journal().all():
        if r["kind"] == "appx" and r["data"]["at"] == family:
            shutil.rmtree(r["data"].get("kept") or "?", ignore_errors=True)
            journal().drop(r["id"])


@undoes("appx")
def _back(d):
    """From the original that stayed in the PC, and if it is not there, the page of the app in the shop."""
    if d.get("wanted"):
        return      # the person put it back already, and what it has inside now is theirs
    said = ps("""$f=$env:K_F; $n=$env:K_N
if(-not (Get-AppxPackage -Name $n)){ try{ Add-AppxPackage -RegisterByFamilyName -MainPackage $f -ErrorAction Stop }catch{
  $k=(Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Appx\\AppxAllUserStore\\Applications\\*' -ErrorAction SilentlyContinue) | Where-Object { $_.PSChildName -like ($n+'_*') } | Select-Object -First 1
  if($k.Path){ Add-AppxPackage -Register $k.Path -DisableDevelopmentMode -ErrorAction SilentlyContinue } } }
if(Get-AppxPackage -Name $n){'here'}""", 300, K_F=d["at"], K_N=d["name"])[1].strip()
    if not said.endswith("here"):
        if not SHOP or not re.fullmatch(r"[\w.-]{3,120}", d["at"]):
            raise Refused("err.shop")
        open_url("ms-windows-store://pdp/?PFN=" + d["at"])
        raise Refused("err.store")
    kept = Path(d.get("kept") or "?")
    if kept.is_dir() and USER in kept.parents:
        home = Path(os.environ["LOCALAPPDATA"]) / "Packages" / d["at"]
        for p in kept.iterdir():
            shutil.copytree(p, home / p.name, dirs_exist_ok=True)
        shutil.rmtree(kept, ignore_errors=True)


def again(updated):
    """For the weekly look: an update of Windows sometimes brings back what was taken out. It goes again only if it came with an update and
    nobody has used it; any other one is there because the person wanted it, and it is not Kernice's business any more. Gives the names."""
    gone = {r["data"]["at"]: r for r in journal().all() if r["kind"] == "appx"}
    out, home = [], Path(os.environ.get("LOCALAPPDATA", "")) / "Packages"
    for a in _apps() if gone else []:
        r = gone.get(a["Fam"])
        if not r or r["data"].get("wanted"):
            continue
        if updated and sum(size_of(home / a["Fam"] / d) for d in OWN) < 1 << 16:
            if ps("Remove-AppxPackage -Package $env:K_P -ErrorAction Stop; 'gone'", 300, K_P=a["Full"])[1].strip().endswith("gone"):
                out.append(a["Name"])
        else:
            journal().change(r["id"], {**r["data"], "wanted": True})
    return out
