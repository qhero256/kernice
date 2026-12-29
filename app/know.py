# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""What a program is, in words anybody understands, and what happens if it goes: `kn.<kind>` says what it is and `kn.<kind>.s` what you lose.
keep: better leave it; can: as you like; go: you will not miss it. It never guesses: what it does not know, it says so."""
from __future__ import annotations

import re

# the first that matches is the one: from the most delicate to the most common
KINDS = [(kind, say, re.compile(rf"(?i)(?:^|[^a-z0-9])(?:{words})")) for kind, say, words in (
    ("access", "keep", r"nvda|jaws|orca\b|narrator|narrador|voiceover|onboard|magnus|braille|dragon naturally|zoomtext"),
    ("lock", "keep", r"bitwarden|keepass|1password|lastpass|dashlane|enpass|proton ?pass|yubi(key|co)|gnome-keyring|seahorse|authy|nordpass|keeper ?(password|security|desktop)|roboform|sticky password"),
    ("miracle", "go", r"driver ?(booster|easy|updater|genius|toolkit|identifier|reviver)|driver(fix|max|support|pack)|driver pack solution|registry (cleaner|mechanic|repair|booster)|pc ?(cleaner|accelerate|tuneup|optimizer|speed|matic|health (boost|advisor|optimi))|(avast|avg) (cleanup|tuneup)|slim ?(cleaner|ware)|reimage|restoro|fortect|outbyte|mackeeper|macbooster|cleanmymac|advanced systemcare|iobit|wise care|glary|auslogics|winzip driver|ccleaner|system mechanic|one ?safe pc"),
    ("runtime", "keep", r"visual c\+\+|microsoft \.net|\.net (runtime|framework|desktop|host)|webview2|directx|vulkan|openal|java(\(tm\))? \d|java runtime|jre\b|openjdk|physx|redistributable|xna framework|python \d|node\.?js|mesa\b|gstreamer|codec|windows app runtime"),
    ("gpu", "keep", r"nvidia (graphics|control|settings|display|hd audio|physx)|nvidia[- ]driver|nvcontainer|amd (software|settings|radeon)|radeon|adrenalin|intel.{0,6}graphics|igfx|arc control|mesa-"),
    ("sound", "keep", r"realtek|rtkaud|rthdv|dolby|dts\b|nahimic|waves ?maxx|maxxaudio|sound blaster|pavucontrol|easyeffects|audio (console|driver|manager)|pulseaudio|pipewire|sonic studio|conexant|voicemeeter"),
    ("touch", "keep", r"synaptics|elan\b|etd(ctrl|service)|touchpad|precision touch|alps\b|wacom|huion|xp-?pen|libinput|bettertouch"),
    ("driver", "keep", r"chipset|driver|serial io|management engine|rapid storage|thunderbolt|bluetooth|blueman|wireless|killer (network|control)|fingerprint|huella|firmware|fwupd|bios|uefi|usb 3|hotkey|power manager|thermal"),
    ("guard", "keep", r"defender|securityhealth|windows security|kaspersky|bitdefender|eset\b|malwarebytes|avast|avg\b|avira|sophos|f-secure|trend micro|clamav|clamtk|ufw|gufw|firewall|panda (dome|security)|360 total|total ?av\b"),
    ("trial", "go", r"mcafee|norton|wildtangent|booking\.com|expressvpn trial|dropbox promotion|dropbox oem|amazon (assistant|1button)|ebay|agoda|candy crush|webadvisor|securline"),
    ("junk", "go", r"toolbar|ask\.com|babylon|conduit|mindspark|coupon|webcompanion|web companion|adaware web|search protect|browser assistant|wave ?browser|onelaunch|pc app ?store|shopathome|weatherbug|segurazo|santivirus|relevantknowledge|opencandy|bytefence|mypc backup|quick ?driver ?updater"),
    ("backup", "keep", r"backup|copia de seguridad|timeshift|deja-?dup|acronis|macrium|veeam|backblaze|carbonite|arq\b|duplicati|time machine|restic|borg"),
    ("cloud", "can", r"onedrive|dropbox|google ?drive|drivefs|backup and sync|icloud|mega ?sync|megasync|nextcloud|owncloud|syncthing|pcloud|box sync|box drive|insync|proton ?drive"),
    ("vpn", "can", r"\w*vpn|wireguard|tailscale|zerotier|hamachi|warp\b|mullvad|surfshark|windscribe|tunnelbear"),
    ("remote", "can", r"teamviewer|anydesk|rustdesk|remote ?desktop|vnc\b|parsec|splashtop|logmein|ammyy|supremo|ultraviewer|chrome remote|remmina|krfb|vino(?= *$|-)"),
    ("light", "can", r"icue|rgb\b|aura\b|armou?ry crate|razer|synapse|logitech|lghub|g hub|logi ?options|steelseries|hyperx|mystic light|nzxt|signalrgb|openrgb|aorus|redragon"),
    ("store", "can", r"steam\b|epic ?games|origin(?= *$)|ea ?(app|desktop|launcher)|ubisoft|uplay|gog galaxy|battle\.net|blizzard|riot (client|games)|vanguard|rockstar games|xbox|gamebar|gaming services|itch\b|lutris|heroic|bottles|minecraft launcher|playnite"),
    ("chat", "can", r"discord|whatsapp|telegram|skype|slack|teams|zoom\b|signal\b|messenger|viber|(?<!command )line(?= *$| desktop| for )|wechat|webex|element\b|thunderbird chat|hexchat|pidgin|facetime"),
    ("music", "can", r"spotify|itunes|apple music|deezer|tidal|amazon music|winamp|foobar|aimp|musicbee|rhythmbox|clementine|strawberry|audacious|lollypop|elisa\b|soundcloud"),
    ("mail", "can", r"thunderbird|outlook|evolution|geary|mailspring|em client|correo|windows mail|betterbird|kmail"),
    ("browser", "can", r"chrome\b|chromium|firefox|microsoft edge|msedge|opera\b|brave|vivaldi|safari|tor browser|waterfox|librewolf|falkon|epiphany|yandex"),
    ("office", "can", r"office\b|microsoft 365|libreoffice|openoffice|wps\b|onlyoffice|word\b|excel\b|powerpoint|onenote|softmaker|calligra|abiword|gnumeric|notion|obsidian|evernote|joplin"),
    ("pdf", "can", r"acrobat|adobe reader|pdf|foxit|okular|evince|xreader|sumatra|nitro\b"),
    ("photo", "can", r"photoshop|lightroom|gimp|krita|inkscape|illustrator|paint|canva|affinity|darktable|rawtherapee|picasa|irfanview|shotwell|pix\b|gthumb|xviewer|digikam|figma|coreldraw"),
    ("video", "can", r"vlc|obs\b|obs studio|premiere|davinci|kdenlive|shotcut|openshot|handbrake|capcut|filmora|vegas pro|mpv|celluloid|totem|kodi|plex|stremio|k-lite|media player|potplayer|audacity|quicktime|camtasia"),
    ("print", "can", r"printer|impresora|hp (smart|deskjet|laserjet|officejet)|hplip|epson|canon\b|brother\b|lexmark|xerox|scan(ner)?\b|cups\b|system-config-printer|simple-scan"),
    ("share", "can", r"torrent|emule|amule|jdownloader|transmission|deluge|soulseek|nicotine|internet download manager|free download manager|xdman|filezilla"),
    ("phone", "can", r"phone link|your ?phone|samsung (dex|flow|smart switch|kies)|kde ?connect|gsconnect|3utools|imazing|hisuite|mi ?phone|scrcpy|android file|warpinator|localsend|bonjour|mobile device support"),
    ("build", "can", r"visual studio|command line tools|xcode|vscode|vscodium|android studio|intellij|pycharm|webstorm|eclipse|netbeans|docker|git\b|github|sublime|notepad\+\+|geany|postman|virtualbox|vmware|qemu|virt-manager|unity hub|blender|godot|arduino|powershell|cmake|mysql|postgres|mongodb|xampp|wamp|filezilla server|cursor\b|sdk\b"),
    ("zip", "can", r"7-?zip|winrar|winzip|peazip|bandizip|the unarchiver|keka|file-roller|ark(?= *$)|unrar"),
    ("maker", "can", r"hp (support|audio|omen|system|wolf|sure|connection|jump|documentation|update)|omen\b|dell (supportassist|update|digital|command|optimizer|mobile)|supportassist|lenovo (vantage|now|welcome|utility)|acer (care|quick|collection|configuration|jumpstart)|asus\b|myasus|msi (center|dragon)|dragon center|samsung (update|settings|recovery)|toshiba|vaio|alienware|nitrosense|predatorsense|huawei pc|mi pc"),
    ("update", "can", r"update(r|s| manager| service)?\b|actualiza|jusched|java update|adobearm|adobe (genuine|creative cloud|update)|creative cloud|googleupdate|check for updates|autoupdate|update-notifier|mintupdate"),
    ("assistant", "can", r"cortana|copilot|chatgpt|claude\b|gemini|alexa|siri|ollama|lm studio|recall\b"),
    ("gadget", "can", r"widget|rainmeter|wallpaper engine|conky|variety\b|lively|fences|stardock|desklet|translucenttb|powertoys|plank\b|ulauncher|flameshot|sharex|greenshot|lightshot|snipping|redshift|f\.lux"),
    ("game", "can", r"counter-strike|dota|fortnite|minecraft|roblox|valorant|league of legends|the sims|sims 4|fifa|ea sports|pes ?20|efootball|grand theft|gta\b|call of duty|solitaire|chess|sudoku|mahjong|supertux|0 ?a\.?d\.?|mines\b|aisleriot|among us|genshin|rocket league|need for speed|assassin|age of empires|starcraft|warcraft|overwatch|tetris"),
)]


# what the programs of Linux and mac say of themselves, for the ones that are not above
SORTS = [(kind, re.compile(words, re.I)) for kind, words in (
    ("game", r"game"), ("browser", r"webbrowser"), ("mail", r"\bemail"), ("chat", r"instantmessaging|\bchat|ircclient|videoconference|telephony|social-networking"), ("remote", r"remoteaccess"), ("share", r"filetransfer|p2p"),
    ("print", r"printing|scanning"), ("access", r"accessibility"), ("zip", r"archiving|compression"), ("music", r"\bmusic|player;.*audio|\bmidi"), ("video", r"audiovideo|\bvideo|\baudio"), ("photo", r"graphics|photo"),
    ("office", r"office|productivity|calendar|education"), ("build", r"development|developer|\bide\b"), ("tool", r"utility|utilities|system|settings|filetools|terminal|network"))]


def about(name, maker="", needed=False, sorts="", said=""):
    """{"kind", "say", "said"}: `kn.<kind>` and `kn.<kind>.s` are its two sentences, and `said` what its own maker says of it."""
    out = {"kind": "", "say": "can", "said": said[:200]}
    for text in (name, maker):
        for kind, say, words in KINDS if text and not out["kind"] else ():
            if words.search(f" {text} "):
                out.update(kind=kind, say=say)
                break
    if not out["kind"]:
        out["kind"] = next((kind for kind, words in SORTS if sorts and words.search(sorts)), "system" if needed else "unknown")
    if needed:
        out["say"] = "keep"
    return out
