# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The devices that no machine of the cloud has, made here for the system itself: it sees them as it would see real ones, and Kernice too.
A battery, a USB stick that lies about its size, a disk with damaged places, a wifi, a Bluetooth, a camera, speakers that can be heard, a printer
and a graphics card.

python3 tests/gear.py dist [piece …]      Only in GitHub Actions, or in a virtual machine with KERNICE_REALLY=1. Without names, every piece."""
import array
import hashlib
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import more  # noqa: E402
from more import BAD, TMP, act, ails, digest, ears, fetch, formatted, go, right, see, session, undo  # noqa: E402
from real import SUDO, inside, install, newest, opened, sh  # noqa: E402

GEAR, MISSED = {}, []


def gear(f):
    GEAR[f.__name__] = f
    return f


def root(text, timeout=300):
    """Orders of the administrator of the machine, not of Kernice. What they say."""
    code, out, why = sh([*SUDO, "sh", "-c", text], timeout)
    if code:
        print(f"   {text.strip()[:160]!r} → {code} {(out + why).strip()[-600:]}", flush=True)
    return out


def rooted(code):
    """A piece of Kernice as the administrator, as its automatic part runs it."""
    at, python = inside()
    got = sh([*SUDO, python, "-I", "-B", "-c", f"import sys; sys.path.insert(0, sys.argv[1])\n{code}", os.path.join(at, "app")])
    if got[0]:
        right(f"{code[:80]!r} runs: {got[2][-600:]}", False)
    return got[1].strip()


def told(path):
    return Path(path).read_text().strip()


def until(what, seconds=60):
    """Waits for it to be true, and gives it."""
    end = time.monotonic() + seconds
    while not (got := what()) and time.monotonic() < end:
        time.sleep(1)
    return got


# ------------------------------------------------------------------------------------------------------------------------- the battery
CELL = r"""#include <linux/module.h>
#include <linux/power_supply.h>
static int capacity = 72, online = 1, start, end = 100;
static struct power_supply *bat, *ac;
static int put(const char *v, const struct kernel_param *kp)
{
	int r = param_set_int(v, kp);
	if (!r && bat && ac) { power_supply_changed(ac); power_supply_changed(bat); }
	return r;
}
static const struct kernel_param_ops ops = { .set = put, .get = param_get_int };
module_param_cb(capacity, &ops, &capacity, 0644);
module_param_cb(online, &ops, &online, 0644);
static enum power_supply_property has[] = { POWER_SUPPLY_PROP_STATUS, POWER_SUPPLY_PROP_PRESENT, POWER_SUPPLY_PROP_TECHNOLOGY, POWER_SUPPLY_PROP_CYCLE_COUNT,
	POWER_SUPPLY_PROP_VOLTAGE_NOW, POWER_SUPPLY_PROP_POWER_NOW, POWER_SUPPLY_PROP_ENERGY_FULL_DESIGN, POWER_SUPPLY_PROP_ENERGY_FULL, POWER_SUPPLY_PROP_ENERGY_NOW,
	POWER_SUPPLY_PROP_CAPACITY, POWER_SUPPLY_PROP_CHARGE_CONTROL_START_THRESHOLD, POWER_SUPPLY_PROP_CHARGE_CONTROL_END_THRESHOLD };
static enum power_supply_property plug[] = { POWER_SUPPLY_PROP_ONLINE };
static int get(struct power_supply *p, enum power_supply_property w, union power_supply_propval *v)
{
	switch (w) {
	case POWER_SUPPLY_PROP_STATUS: v->intval = !online ? POWER_SUPPLY_STATUS_DISCHARGING : capacity >= end ? POWER_SUPPLY_STATUS_NOT_CHARGING : POWER_SUPPLY_STATUS_CHARGING; break;
	case POWER_SUPPLY_PROP_PRESENT: v->intval = 1; break;
	case POWER_SUPPLY_PROP_TECHNOLOGY: v->intval = POWER_SUPPLY_TECHNOLOGY_LION; break;
	case POWER_SUPPLY_PROP_CYCLE_COUNT: v->intval = 321; break;
	case POWER_SUPPLY_PROP_VOLTAGE_NOW: v->intval = 11800000; break;
	case POWER_SUPPLY_PROP_POWER_NOW: v->intval = 9500000; break;
	case POWER_SUPPLY_PROP_ENERGY_FULL_DESIGN: v->intval = 50000000; break;
	case POWER_SUPPLY_PROP_ENERGY_FULL: v->intval = 42000000; break;
	case POWER_SUPPLY_PROP_ENERGY_NOW: v->intval = 420000 * capacity; break;
	case POWER_SUPPLY_PROP_CAPACITY: v->intval = capacity; break;
	case POWER_SUPPLY_PROP_CHARGE_CONTROL_START_THRESHOLD: v->intval = start; break;
	case POWER_SUPPLY_PROP_CHARGE_CONTROL_END_THRESHOLD: v->intval = end; break;
	case POWER_SUPPLY_PROP_ONLINE: v->intval = online; break;
	default: return -EINVAL;
	}
	return 0;
}
/* The same rules as the laptops that have it: the start is always under the end, not even for a moment the other way round. */
static int set(struct power_supply *p, enum power_supply_property w, const union power_supply_propval *v)
{
	if (w == POWER_SUPPLY_PROP_CHARGE_CONTROL_START_THRESHOLD) {
		if (v->intval < 0 || v->intval >= end) return -EINVAL;
		start = v->intval;
	} else if (w == POWER_SUPPLY_PROP_CHARGE_CONTROL_END_THRESHOLD) {
		if (v->intval < 1 || v->intval > 100 || v->intval <= start) return -EINVAL;
		end = v->intval;
	} else return -EINVAL;
	return 0;
}
static int may(struct power_supply *p, enum power_supply_property w)
{
	return w == POWER_SUPPLY_PROP_CHARGE_CONTROL_START_THRESHOLD || w == POWER_SUPPLY_PROP_CHARGE_CONTROL_END_THRESHOLD;
}
static const struct power_supply_desc bd = { .name = "BAT0", .type = POWER_SUPPLY_TYPE_BATTERY, .properties = has, .num_properties = ARRAY_SIZE(has), .get_property = get, .set_property = set, .property_is_writeable = may };
static const struct power_supply_desc ad = { .name = "AC", .type = POWER_SUPPLY_TYPE_MAINS, .properties = plug, .num_properties = ARRAY_SIZE(plug), .get_property = get };
static int __init in(void)
{
	struct power_supply_config c = {};
	ac = power_supply_register(NULL, &ad, &c);
	if (IS_ERR(ac)) return PTR_ERR(ac);
	bat = power_supply_register(NULL, &bd, &c);
	if (IS_ERR(bat)) { power_supply_unregister(ac); return PTR_ERR(bat); }
	return 0;
}
static void __exit out(void) { power_supply_unregister(bat); power_supply_unregister(ac); }
module_init(in);
module_exit(out);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("A battery that is not there");
"""


@gear
def battery():
    """A laptop battery with the switch that stops the charge, and the rules of the real ones."""
    kernel, at, bat = os.uname().release, TMP / "cell", Path("/sys/class/power_supply/BAT0")
    fetch(f"linux-headers-{kernel}", "gcc", "make")
    at.mkdir()
    (at / "cell.c").write_text(CELL)
    (at / "Makefile").write_text("obj-m := cell.o\n")
    got = sh(["make", "-C", f"/lib/modules/{kernel}/build", f"M={at}", "modules"], 600)
    if got[0]:
        print(got[1][-1500:], got[2][-1500:])
    put, param = lambda: root(f"insmod {at}/cell.ko; udevadm settle"), Path("/sys/module/cell/parameters")
    limits = lambda: (told(bat / "charge_control_start_threshold"), told(bat / "charge_control_end_threshold"))  # noqa: E731
    put()
    if not right("there is a battery", bat.exists()):
        return
    try:
        b = see("battery", "battery.state()")
        right("it reads it: how full, how worn, how many times", b["there"] and not b["away"] and (b["pct"], b["health"], b["cycles"], b["charging"], b["watts"]) == (72, 84, 321, True, 9.5))
        right("and that it can stop the charge", b["can"] == "yes" and b["limit"] == 100)
        act("battery", {"limit": 80})
        right(f"it stops at 80: {limits()}", limits() == ("75", "80"))
        right("and it says so", see("battery", "battery.state()")["advice"] == "bt.kept")
        root("sleep 4; rmmod cell")
        put()
        right(f"a battery that forgets it is told again as soon as the system sees it: {until(lambda: limits()[1] == '80' and limits(), 15)}", limits() == ("75", "80"))
        print("  ", told("/etc/udev/rules.d/61-kernice-battery.rules"), flush=True)
        root(f"echo 0 > {bat}/charge_control_start_threshold; echo 100 > {bat}/charge_control_end_threshold")
        rooted("import battery; battery.tick()")
        right(f"if something else changes it, the automatic part puts it back: {limits()}", limits() == ("75", "80"))
        act("battery", {"limit": 100, "once": True})
        right(f"«only today, up to 100»: {limits()}", limits()[1] == "100")
        rooted("import battery; battery.tick()")
        right("it does not come back before it is full", limits()[1] == "100")
        root(f"echo 100 > {param}/capacity")
        rooted("import battery; battery.tick()")
        right(f"and once full, 80 again: {limits()}", limits() == ("75", "80"))
        act("battery", {"limit": 60})
        right(f"and 60: {limits()}", limits() == ("55", "60"))
        undo("battery")
        right(f"undone, it is as it came: {limits()}", limits() == ("0", "100") and not Path("/etc/udev/rules.d/61-kernice-battery.rules").exists())
        root(f"echo 0 > {param}/online; echo 20 > {param}/capacity")
        b = see("battery", "battery.state()")
        right("unplugged, it knows it", b["away"] and not b["charging"] and b["pct"] == 20)
        right("and the live numbers too", (see("sensors", "sensors.live()['battery']") or {}).get("pct") == 20)
    finally:
        root("rmmod cell")


# --------------------------------------------------------------------------------------------------------------------- the USB that lies
PLUG = r"""import os, socket, sys, time
import struct, threading
port, mute = int(sys.argv[1]), sys.argv[2] == "mute"
s = socket.create_server(("127.0.0.1", 0))
a = socket.create_connection(s.getsockname())
b = s.accept()[0]
for x in (a, b):
    x.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
def say(path, text):
    f = os.open("/sys/devices/platform/" + path, os.O_WRONLY)
    os.write(f, text.encode())
    os.close(f)
if not mute:
    say("usbip-vudc.0/usbip_sockfd", str(b.fileno()))
say("vhci_hcd.0/attach", f"{port} {a.fileno()} {port + 1} 3")
def broken():      # as with a bad cable: whatever it is asked, the answer never arrives whole
    while True:
        ask = b.recv(48, socket.MSG_WAITALL)
        if len(ask) < 48:
            return
        kind, n, dev, way, end, _, size = struct.unpack(">7I", ask[:28])
        if kind == 1 and not way:
            b.recv(size, socket.MSG_WAITALL)
        b.sendall(struct.pack(">5Ii", kind + 2, n, dev, way, end, -71 if kind == 1 else -104) + bytes(24))
if mute:
    threading.Thread(target=broken, daemon=True).start()
time.sleep(20 if mute else 2)
"""
USB = r"""modprobe -a libcomposite usb_f_mass_storage usbip-vudc vhci-hcd usb-storage
g=/sys/kernel/config/usb_gadget/fake
mkdir -p $g/strings/0x409 $g/configs/c.1 $g/functions/mass_storage.0
echo 0x058f > $g/idVendor; echo 0x6387 > $g/idProduct; echo 0x0200 > $g/bcdUSB
echo 0123456789ABCDEF > $g/strings/0x409/serialnumber; echo Generic > $g/strings/0x409/manufacturer; echo 'Mass Storage' > $g/strings/0x409/product
echo 1 > $g/functions/mass_storage.0/lun.0/removable
echo 'Generic Samsung SSD T7  1.00' > $g/functions/mass_storage.0/lun.0/inquiry_string
echo /dev/{0} > $g/functions/mass_storage.0/lun.0/file
ln -s $g/functions/mass_storage.0 $g/configs/c.1/
echo usbip-vudc.0 > $g/UDC"""
ALLOW = 'polkit.addRule(function(a, s) { if (/^org\\.freedesktop\\.(udisks2|NetworkManager)\\./.test(a.id)) return polkit.Result.YES; });'


def sitting():
    """What somebody sitting in front of the PC may do without a password: here nobody is sitting."""
    fetch("polkitd", "udisks2")
    root(f"mkdir -p /etc/polkit-1/rules.d; echo '{ALLOW}' > /etc/polkit-1/rules.d/00-gear.rules; systemctl restart polkit udisks2")


def scsi(**how):
    """A disk made by the system for testing, with the faults that it is asked for. Its name."""
    root("apt-get install -y -q linux-modules-extra-$(uname -r); modprobe -r scsi_debug; { :; }", 900)
    was = set(os.listdir("/sys/block"))
    root("modprobe scsi_debug " + " ".join(f"{k}={v}" for k, v in how.items()) + "; udevadm settle")
    return next(iter(until(lambda: [n for n in set(os.listdir("/sys/block")) - was if n.startswith("sd")], 20)), None)


@gear
def liar():
    """A USB stick that says it is a Samsung of 10 TB, and has half a gigabyte: what is written further on goes on top of what was before."""
    sitting()
    fetch("exfatprogs", "dosfstools")
    (TMP / "plug.py").write_text(PLUG)
    inner, was = scsi(virtual_gb=10240, dev_size_mb=512), set(os.listdir("/sys/block"))
    if not right("there is something to put inside", inner):
        return
    root(USB.replace("{0}", inner))
    root(f"python3 {TMP}/plug.py 0 good; udevadm settle")
    name = next(iter(until(lambda: [n for n in set(os.listdir("/sys/block")) - was if n.startswith("sd")], 30) or []), None)
    try:
        if not right("a USB stick has been plugged in", name):
            print(root("dmesg | tail -40; cat /sys/devices/platform/vhci_hcd.0/status"))
            return
        print(sh(["lsblk", "-o", "NAME,MODEL,SIZE,ROTA,TRAN,FSTYPE,MOUNTPOINT", f"/dev/{name}"])[1], flush=True)
        right("without anything inside, it says so", "nofiles" in ails("usb"))
        one = formatted(name, "mkfs.exfat -q")      # with places of 4 MB, Linux itself does not show the files, in any disk
        right("it is not open, and it says so", ails("usb").get("notopen", {}).get("id") == one)
        act("dev_fix", {"id": "usb"})
        at = until(lambda: next((x.split()[1] for x in told("/proc/mounts").splitlines() if x.startswith(f"/dev/{one} ")), ""), 10)
        right(f"now it is open: {at}", bool(at) and "notopen" not in ails("usb"))
        for n in range(6):
            (Path(at) / f"photo {n}").write_bytes(os.urandom(30 << 20))
        print("  ", sorted(os.listdir(at)), flush=True)
        root("sync; echo 3 > /proc/sys/vm/drop_caches")
        was = digest(at)
        if len(was) != 6:
            print("  ", root(f"ls -la {at}; grep {one} /proc/mounts; dmesg | grep -iE 'exfat|{name}|usb' | tail -25"), flush=True)
        got = act("genuine_look", {"id": name}, timeout=600) or {}
        right(f"it does not believe it: {[s['k'] for s in got.get('signs', [])]}", got.get("verdict") == "fake")
        copy = f"sync; echo 3 > /proc/sys/vm/drop_caches; dd if=/dev/{inner} of={TMP}/%s bs=4M count=128 status=none"      # all that there really is
        root(copy % "before")
        got = act("genuine_size", {"part": one}, timeout=900) or {}
        right(f"it says how much there really is: {got}", got.get("verdict") == "fake" and got.get("holds") == 512 << 20)
        root(copy % "after")
        changed = root(f"cmp -l {TMP}/before {TMP}/after | wc -l; stat -c %s {TMP}/before {TMP}/after; rm -f {TMP}/before {TMP}/after").split()
        right(f"and not one byte of it has changed: {changed}", changed == ["0", *[str(512 << 20)] * 2])
        right(f"and the files that were in it are still whole ({len(was)})", len(was) == 6 and digest(at) == was)
        root(f"umount -l /dev/{one}")
    finally:
        root("echo 0 > /sys/devices/platform/vhci_hcd.0/detach; sleep 2; echo '' > /sys/kernel/config/usb_gadget/fake/UDC; echo '' > /sys/kernel/config/usb_gadget/fake/functions/mass_storage.0/lun.0/file; sleep 1; modprobe -r scsi_debug")
    right("nothing wrong with the ports", "usbbad" not in ails("usb"))
    root(f"python3 {TMP}/plug.py 1 mute")      # something that is plugged in and never answers, as with a broken cable
    print(root("dmesg | grep 'usb ' | tail -8"), flush=True)
    right("a device that does not answer: it says so", "usbbad" in ails("usb"))
    root("echo 1 > /sys/devices/platform/vhci_hcd.0/detach || true")


# ------------------------------------------------------------------------------------------------------------- a disk with damaged places
@gear
def wounded():
    """Places that cannot be read any more in the middle of a file: which file it is, and nobody writes there again."""
    name, at = scsi(dev_size_mb=300), Path("/mnt/wounded")
    if not right("there is a disk to break", name):
        return
    one = formatted(name, "mkfs.ext4 -q -F -b 4096 -E lazy_itable_init=0,lazy_journal_init=0")
    faults = "/sys/module/scsi_debug/parameters"
    try:
        root(f"mkdir -p {at}; mount /dev/{one} {at}; chmod 777 {at}")
        for n in range(12):
            (at / f"photo {n:02}").write_bytes(os.urandom(8 << 20))
        was = digest(at)
        root("sync")
        block = int(root(f"debugfs -R 'bmap \"/photo 05\" 3' /dev/{one}").split()[-1])
        first = int(told(f"/sys/class/block/{one}/start")) + block * 8
        root(f"echo {first} > {faults}/medium_error_start; echo 8 > {faults}/medium_error_count; echo 2 > {faults}/opts; echo 3 > /proc/sys/vm/drop_caches")
        right("the disk does fail", sh(["cat", str(at / "photo 05")], 60)[0] != 0)
        got = act("disk_scan", {"id": name, "whole": True}, timeout=600) or {}
        print("  ", {k: v for k, v in got.items() if k != "map"}, flush=True)
        right(f"it finds the place ({first * 512}) and what was there", got.get("where") == [first * 512] and got.get("files") == [f"{at}/photo 05"])
        right("this only looks: nothing has changed", {k: v for k, v in digest_all(at).items() if k != "photo 05"} == {k: v for k, v in was.items() if k != "photo 05"})
        root(f"umount {at}")
        act("disk_repair", {"part": one, "deep": True, "copied": True}, timeout=900)
        right(f"that place ({block}) is set apart", str(block) in root(f"dumpe2fs -b /dev/{one}").split())
        right("and the disk is in order", (act("disk_check", {"part": one, "copied": True}) or {}).get("clean") is True)
        root(f"mount /dev/{one} {at}")
        now = digest_all(at)
        right("the other files are as they were", all(now.get(k) == v for k, v in was.items() if k != "photo 05"))
        new, size = hashlib.sha256(), 0
        try:
            with open(at / "new", "wb") as f:      # all that is left, full
                while True:
                    piece = os.urandom(1 << 20)
                    f.write(piece)
                    f.flush()
                    new.update(piece)
                    size += len(piece)
        except OSError:
            os.truncate(at / "new", size)
        root("sync; echo 3 > /proc/sys/vm/drop_caches")
        right(f"with the disk full ({size >> 20} MB more), nothing falls in the damaged place", digest_all(at).get("new") == new.hexdigest())
    finally:
        root(f"umount -l {at}; echo 0 > {faults}/opts; sleep 1; modprobe -r scsi_debug")


def digest_all(top):
    """The same as `digest`, with what cannot be read as «lost»."""
    out = {}
    for f in sorted(Path(top).iterdir()):
        if f.is_file():
            code, text, _ = sh(["sha256sum", str(f)], 120)
            out[f.name] = "lost" if code else text.split()[0].lstrip("\\")
    return out


@gear
def trimmed():
    """An SSD that is told what is free: looked at from the side of the disk."""
    name, at, map_ = scsi(dev_size_mb=300, lbpu=1, lbpws=1), Path("/mnt/trimmed"), Path("/sys/bus/pseudo/drivers/scsi_debug/map")
    if not right("there is an SSD", name):
        return
    one = formatted(name, "mkfs.ext4 -q -F -E lazy_itable_init=0,lazy_journal_init=0")
    used = lambda: sum(int(b) - int(a) + 1 for a, b in re.findall(r"(\d+)-(\d+)", root(f"cat {map_}"))) >> 11  # noqa: E731
    try:
        root(f"mkdir -p {at}; mount /dev/{one} {at}; chmod 777 {at}")
        (at / "big").write_bytes(os.urandom(150 << 20))
        root("sync")
        full = used()
        (at / "big").unlink()
        root("sync")
        still = used()
        got = act("disk_tidy", {"part": one}) or {}
        now = used()
        right(f"the disk knows what is free: {full} MB, {still} after deleting, {now} after Kernice", got.get("ssd") is True and got.get("size", 0) > 100 << 20 and still > 120 and now < still - 120)
    finally:
        root(f"umount -l {at}; sleep 1; modprobe -r scsi_debug")


# ----------------------------------------------------------------------------------------------------------------------------- the wifi
POINT = "interface={0}\ndriver=nl80211\nssid=Kernice test\nhw_mode=g\nchannel=6\nwpa=2\nwpa_key_mgmt=WPA-PSK\nrsn_pairwise=CCMP\nwpa_passphrase=only-a-test\n"


@gear
def air():
    """Two wifi cards: one is the router and the other is ours. Off with the key, off in the system, and connected."""
    sitting()
    fetch("network-manager", "wpasupplicant", "hostapd", "iw", "rfkill", "wireless-regdb")
    root("apt-get install -y -q linux-modules-extra-$(uname -r); modprobe mac80211_hwsim radios=2; udevadm settle", 900)
    cards = sorted(p.parent.name for p in Path("/sys/class/net").glob("*/phy80211"))
    print("   cards:", cards, "with the old folder:", [c for c in cards if os.path.exists(f"/sys/class/net/{c}/wireless")], "old list:", os.path.exists("/proc/net/wireless"), flush=True)
    if not right("there are two cards", len(cards) == 2):
        return
    router, mine = cards
    root(f"printf '[keyfile]\\nunmanaged-devices=interface-name:{router};interface-name:hwsim0\\n' > /etc/NetworkManager/conf.d/99-gear.conf; systemctl restart NetworkManager; sleep 3")
    try:
        right("nothing wrong at first", not ails("wifi"))
        root("rfkill block wlan")
        right("off with the key: it says so", "off" in ails("wifi"))
        act("dev_fix", {"id": "wifi"})
        right("it is on", not ails("wifi") and "Soft blocked: yes" not in root("rfkill list wlan"))
        root("nmcli radio wifi off")
        right("off in the menu of the system: it says so", "off" in ails("wifi"))
        act("dev_fix", {"id": "wifi"})
        right("it is on again", root("nmcli radio wifi").strip() == "enabled" and not ails("wifi"))
        (TMP / "point.conf").write_text(POINT.format(router))
        root(f"rfkill unblock all; ip link set {router} up; ip addr add 192.168.77.1/24 dev {router}; hostapd -B {TMP}/point.conf; sleep 3")
        root(f"nmcli device wifi rescan ifname {mine}; sleep 5; nmcli connection add type wifi ifname {mine} con-name gear ssid 'Kernice test' wifi-sec.key-mgmt wpa-psk wifi-sec.psk only-a-test"
             " ipv4.method manual ipv4.addresses 192.168.77.2/24 ipv4.gateway 192.168.77.1 ipv4.route-metric 50 ipv6.method disabled autoconnect no")
        root("nmcli connection up gear", 90)
        here, heard, live = see("net", "net.here()"), see("net", "net.signal()"), see("sensors", "sensors.live()['net']['links']")
        root(f"iw dev {mine} link; iw dev {mine} get power_save")
        right("it knows that this PC goes out by wifi", bool(here) and here["dev"] == mine and here["wifi"] is True)
        right(f"and how well it arrives: {heard}", isinstance(heard, int) and 0 < heard <= 100)
        right("in the live numbers too", any(x["name"] == mine and x["kind"] == "wifi" and x["signal"] for x in live or []))
        saves = lambda: "on" in root(f"iw dev {mine} get power_save").lower().split()  # noqa: E731
        root(f"iw dev {mine} set power_save on")
        if saves():
            rooted("import net; assert net._wifi_awake(net.here())")
            right("it stops sleeping between packets", not saves())
            undo("net")
            right("and undone, it sleeps again", saves())
    finally:
        root("nmcli connection delete gear; pkill hostapd; sleep 1; modprobe -r mac80211_hwsim")


# ------------------------------------------------------------------------------------------------------------------------- the Bluetooth
@gear
def blue():
    """A Bluetooth that does not exist, made with the tool of the ones who write the Bluetooth of Linux. Off, off in the menu, and with its service stopped."""
    fetch("bluez", "rfkill")
    root("apt-get install -y -q linux-modules-extra-$(uname -r); modprobe -a bluetooth hci_vhci", 900)
    if sh(["modinfo", "hci_vhci"])[0]:       # GitHub lends machines of two kinds, and the kernel of one of them comes without Bluetooth
        MISSED.append("blue: the kernel of this machine has no Bluetooth to emulate")
        return
    print("  ", ails("bluetooth"), flush=True)
    root("docker run -d --name blue --privileged --net=host -v /dev:/dev debian:13 sh -c 'apt-get update -q && apt-get install -qy bluez-test-tools && exec btvirt -l1'")
    if not right("there is a Bluetooth", until(lambda: list(Path("/sys/class/bluetooth").glob("hci*")), 180)):
        print(root("docker logs --tail 30 blue 2>&1"))
        return
    on = lambda: "Powered: yes" in sh(["bluetoothctl", "show"], 20)[1]  # noqa: E731
    try:
        root("systemctl start bluetooth; sleep 3; rfkill unblock bluetooth; bluetoothctl power on")
        right("nothing wrong at first", not ails("bluetooth") and on())
        for how, what in (("rfkill block bluetooth", "off"), ("bluetoothctl power off", "off"), ("systemctl stop bluetooth", "stopped")):
            root(f"{how}; sleep 2")
            right(f"{how}: it says so", what in ails("bluetooth"))
            act("dev_fix", {"id": "bluetooth"})
            right("and it is on again", until(on, 15) and not ails("bluetooth"))
    finally:
        root("docker rm -f blue")


# ------------------------------------------------------------------------------------------------------- what is heard, spoken and seen
def notes(raw):
    """What a recording of two sides plays: [(left, right: how loud, the note of the loudest, in Hz)], each tenth of a second that is not silence."""
    a, out = array.array("h", raw[:len(raw) // 4 * 4]), []
    for at in range(0, len(a) - 9600, 9600):
        sides = [a[at + s:at + 9600:2] for s in (0, 1)]
        loud = [round((sum(x * x for x in s) / len(s)) ** 0.5) for s in sides]
        if max(loud) > 300:
            one = sides[loud[1] > loud[0]]
            ups = [n for n in range(1, len(one)) if one[n - 1] < 0 <= one[n]]
            out.append((*loud, round(48000 * (len(ups) - 1) / (ups[-1] - ups[0])) if len(ups) > 2 else 0))
    return out


@gear
def senses():
    """The real window in a real browser: the button of the speakers is heard, by the side it says; the voice moves the bar; and the camera is seen."""
    from playwright.sync_api import sync_playwright
    ears()
    fetch("xvfb", "v4l-utils", "psmisc")
    root("apt-get install -y -q linux-modules-extra-$(uname -r); modprobe vivid n_devs=1 node_types=0x1; udevadm settle; chmod 666 /dev/video*", 900)
    for order in (["module-null-sink", "sink_name=speakers"], ["module-null-sink", "sink_name=room"], ["module-remap-source", "master=room.monitor", "source_name=voice"]):
        print("  ", sh(["pactl", "load-module", *order], 30)[:2], flush=True)
    time.sleep(2)
    sh(["pactl", "set-default-sink", "speakers"], 30)
    sh(["pactl", "set-default-source", "voice"], 30)
    screen = subprocess.Popen(["Xvfb", ":77", "-screen", "0", "1280x1000x24"], stderr=subprocess.DEVNULL)
    time.sleep(2)
    url, key, window = opened()
    word = json_words()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=False, env={**os.environ, "DISPLAY": ":77"}, ignore_default_args=["--mute-audio"], args=["--use-fake-ui-for-media-stream"])
            page = browser.new_context(locale="en", viewport={"width": 1200, "height": 900}).new_page()
            page.add_init_script(f"sessionStorage.setItem('key', '{key}')")
            page.goto(f"{url}/#fix/devices")
            page.get_by_text(word["tr.t"]).first.wait_for(timeout=60000)
            for side, n in (("tr.left", 0), ("tr.right", 1)):
                tape = TMP / f"{side}.raw"
                with open(tape, "wb") as f:
                    mic = subprocess.Popen(["parec", "-d", "speakers.monitor", "--format=s16le", "--rate=48000", "--channels=2", "--latency-msec=50"], stdout=f)
                    time.sleep(1.5)
                    page.get_by_role("button", name=word[side], exact=True).click()
                    time.sleep(4)
                    mic.kill()
                    mic.wait()
                got = notes(tape.read_bytes())
                print("  ", side, got, flush=True)
                right(f"{word[side]}: only that side is heard", len(got) >= 6 and all(x[n] > 5 * x[1 - n] for x in got))
                near = [next((w for w in (523, 659, 784) if abs(x[2] - w) < w * 0.03), 0) for x in got]
                right(f"and it is the tune: {near}", [w for i, w in enumerate(near) if w and w not in near[:i]] == [523, 659, 784])
            page.get_by_role("button", name=word["test.go"], exact=True).nth(0).click()
            page.get_by_text(word["tr.talk"]).wait_for(timeout=20000)
            time.sleep(2)
            right("in silence, nobody is heard", page.get_by_text(word["tr.heard"]).count() == 0)
            tone = array.array("h", (int(20000 * ((n // 60) % 2 * 2 - 1)) for n in range(48000 * 4) for _ in (0, 1)))
            (TMP / "voice.raw").write_bytes(tone.tobytes())
            sh(["pacat", "-p", "-d", "room", "--format=s16le", "--rate=48000", "--channels=2", str(TMP / "voice.raw")], 30)
            right("somebody speaks and they are heard", page.get_by_text(word["tr.heard"]).count() == 1)
            page.get_by_role("button", name=word["test.go"], exact=True).nth(1).click()
            page.locator("video.seen").wait_for(timeout=20000)
            time.sleep(3)
            seen = page.evaluate("""() => { const v = document.querySelector("video.seen"), c = document.createElement("canvas"); c.width = v.videoWidth; c.height = v.videoHeight; const g = c.getContext("2d"); g.drawImage(v, 0, 0);
                return [v.videoWidth, v.videoHeight, new Set(Array.from({ length: 200 }, (_, n) => g.getImageData(n * c.width / 200, c.height / 2, 1, 1).data.join())).size]; }""")
            right(f"the camera is seen, and it is not black: {seen}", seen[0] > 100 and seen[2] > 3)
            browser.close()
    finally:
        window.kill()
        screen.kill()
    cheese = TMP / "cheese"
    shutil.copy2(shutil.which("v4l2-ctl"), cheese)
    right("the camera: nothing wrong at first", not ails("camera"))
    p = subprocess.Popen([str(cheese), "-d", "/dev/video0", "--stream-mmap"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(3)
        right("somebody else has the camera, and it says who", p.poll() is None and "cheese" in ails("camera").get("used", {}).get("name", ""))
    finally:
        p.kill()
        p.wait()
    right("and when they let go of it, nothing", not ails("camera"))


def json_words():
    import json
    return json.loads((Path(inside()[0]) / "ui" / "lang" / "en.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------------------------------------------------------------- the printer
@gear
def paper():
    """A printer that does print, paused: with one press, the paper comes out."""
    fetch("cups", "cups-client", "cups-bsd", "cups-filters", "cups-ipp-utils", "avahi-daemon", "ghostscript", "poppler-utils", "fonts-dejavu-core")
    papers, door = [], socket.create_server(("127.0.0.1", 9100))      # as most of the ones of an office: what arrives there is what it prints

    def printer():
        while True:
            try:
                who = door.accept()[0]
            except OSError:
                return
            with who:
                papers.append(b"".join(iter(lambda: who.recv(65536), b"")))
    threading.Thread(target=printer, daemon=True).start()
    try:
        root("lpadmin -p gear -E -v socket://127.0.0.1:9100 && cupsdisable gear", 120)      # what is sent goes as it is, without a driver
        if "gear" not in sh(["lpstat", "-p"])[1]:
            print(root("tail -n 25 /var/log/cups/error_log"), flush=True)
        (TMP / "letter.txt").write_text("Dear printer,\n")
        print("  ", sh(["lp", "-o", "raw", "-d", "gear", str(TMP / "letter.txt")])[:3], flush=True)
        time.sleep(5)
        right("nothing comes out, and it says that it is paused", not papers and "paused" in ails("printer"))
        act("dev_fix", {"id": "printer"})
        until(lambda: papers, 60)
        right(f"the paper comes out: {papers}", papers == [b"Dear printer,\n"])
        right("and nothing is wrong any more", not ails("printer"))
        print("  ", sh(["lpstat", "-W", "all", "-o"])[1], sh(["lpstat", "-p"])[1], flush=True)
    finally:
        root("lpadmin -x gear")
        door.close()


# ------------------------------------------------------------------------------------------------------------------------- the drivers
def owned():
    return set(see("parcels", "sorted(parcels.have())", quiet=True) or [])


@gear
def voiceless():
    """The wifi asks for the list of what each country allows, and the PC does not have it."""
    root("apt-get install -y -q linux-modules-extra-$(uname -r); apt-get install -y -q iw && cp $(command -v iw) /usr/local/bin/iw-kept; apt-get purge -y -q wireless-regdb", 900)
    known = lambda: "country ES" in root("modprobe -r mac80211_hwsim mac80211 cfg80211; modprobe cfg80211; sleep 2; iw-kept reg set ES; sleep 2; iw-kept reg get")  # noqa: E731
    right("without it, it does not know the countries", not known())
    row = next((r for r in (act("scan_drivers") or {}).get("devices", []) if r["name"] == "regulatory.db"), {})
    right(f"it says what is missing, and where it is: {row}", row.get("state") == "missing" and (row.get("found") or {}).get("id") == "wireless-regdb")
    before = owned()
    got = act("drivers", {"items": [row.get("found") or {}]}, timeout=1800) or {}
    right("it is in", bool(got.get("done")) and not got.get("failed"))
    right("and it knows them", known())
    right("it is not asked for any more", not any(r["name"] == "regulatory.db" for r in (act("scan_drivers") or {}).get("devices", [])))
    undo("drivers")
    right(f"undone, there is nothing of it left: {sorted(owned() ^ before)[:9]}", owned() == before)


@gear
def card():
    """A graphics card that is not there, with its papers in the list of the system, as Linux shows it: which driver it gets, whether that one is for the kernel
    that is running (one for another is a black screen), and undoing it."""
    fetch("ubuntu-drivers-common", "pciutils")
    top, pci = TMP / "slots", "/sys/bus/pci/devices"
    slot = top / "0000:99:00.0"
    slot.mkdir(parents=True)
    for f, text in (("class", "0x030000"), ("vendor", "0x10de"), ("device", "0x2504"), ("modalias", "pci:v000010DEd00002504sv00001043sd0000880Dbc03sc00i00")):
        (slot / f).write_text(text + "\n")
    spare = root("find /sys/devices/virtual -maxdepth 4 -type d -name power | sort | head -n 1").strip()
    root(f"mount --bind {top} {pci} && mount --bind {top} {spare}")      # one for Kernice and the other for what Ubuntu uses to choose
    try:
        print(sh(["ubuntu-drivers", "devices"])[1], flush=True)
        row = next((r for r in (act("scan_drivers") or {}).get("devices", []) if "10de:2504" in r["id"]), {})
        right(f"it knows the card and its driver: {row}", "RTX 3060" in row.get("name", "") and row.get("state") == "missing" and "nvidia-driver" in (row.get("found") or {}).get("id", ""))
        before = owned()
        got = act("drivers", {"items": [row.get("found") or {}]}, timeout=1500) or {}
        right("it is in", bool(got.get("done")) and not got.get("failed"))
        print("  ", sorted(owned() - before)[:60], flush=True)
        there = sh(["modinfo", "-F", "vermagic", "nvidia"])
        right(f"for the kernel that is running: {there}", there[1].split()[:1] == [os.uname().release])
        said = sh([*SUDO, "modprobe", "nvidia"])
        right(f"the kernel takes it, and only the card is not there: {said}", "No such device" in said[1] + said[2])
        undo("drivers")
        right(f"undone, there is nothing of it left: {sorted(owned() ^ before)[:9]}", owned() == before)
        right("nor in the kernel", sh(["modinfo", "nvidia"])[0] != 0)
    finally:
        root(f"umount {spare}; umount {pci}")


# --------------------------------------------------------------------------------------------------------- the keyboard that seems broken
@gear
def slow():
    """The help that makes the keys answer only after holding them: it is on by mistake, and the keyboard seems broken."""
    fetch("gsettings-desktop-schemas", "dconf-gsettings-backend", "dconf-service", "libglib2.0-bin")
    session(XDG_CURRENT_DESKTOP="ubuntu:GNOME")
    order = ["org.gnome.desktop.a11y.keyboard", "slowkeys-enable"]
    right("nothing wrong at first", not ails("keys"))
    sh(["gsettings", "set", *order, "true"])
    right("it says so", "slowkeys" in ails("keys"))
    act("dev_fix", {"id": "keys"})
    right("the keys answer at once", sh(["gsettings", "get", *order])[1].strip() == "false" and not ails("keys"))


def main(folder, *names):
    print(f"GEAR · {os.uname().release} · {TMP}", flush=True)
    install(newest(folder))
    at, python = inside()
    listening = more.quiet.place(python, os.path.join(at, "app"), more.HEARD, SUDO)
    print("listening from", listening, flush=True)
    for n, f in GEAR.items():
        if not names or n in names:
            go(n, f)
    print("\n===== " + ("ALL WELL" if not BAD else "WRONG"))
    for b in BAD:
        print("  !", b)
    for m in MISSED:
        print(f"::warning::NOT TRIED {m}")
    return 1 if BAD else 0


if __name__ == "__main__":
    if not (os.environ.get("GITHUB_ACTIONS") or os.environ.get("KERNICE_REALLY")):
        sys.exit("This changes the whole system: only in a machine that is thrown away.")
    sys.exit(main(*(sys.argv[1:] or ["dist"])))
