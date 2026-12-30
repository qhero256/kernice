#!/bin/sh
# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
# A Windows that really restarts, in a virtual machine with its security chip and its safe start:   sh tests/windows.sh dist 11|10 [what]
# It is the evaluation that Microsoft gives for testing programs, taken from Microsoft each time and thrown away at the end. The photos of
# its screen stay in shots/. What runs inside:
#   starts         tests/windows.py: what is done before Windows starts (what it does if nothing is said)
#   plain|kernice  tests/least.py: with how little memory it still works, as it comes or with Kernice at its most
#   turns          tests/least.py: the same PC before Kernice, with it and once it is given back, several times each
#   gear|cuts|trust|few  tests/parts.py: the parts that the PCs of the cloud do not have, and what Windows says of a program that nobody has signed
set -eu
cd "$(dirname "$0")/.."
dist=$1 w=$2 what=${3:-starts}
case $what in plain|kernice|turns) script=least;; gear|cuts|trust|few) script=parts;; *) script=windows;; esac
case $w in
  11) iso=https://aka.ms/Win11E-ISO-25H2-en-us;;
  10) iso='https://go.microsoft.com/fwlink/p/?LinkID=2208844&clcid=0x409&culture=en-us&country=us';;
esac
at=$(mktemp -d)
telling=; trap 'kill $telling 2>/dev/null; rm -rf "$at"' EXIT
df -h / /mnt
sudo apt-get install -qy --no-install-recommends qemu-system-x86 qemu-utils ovmf swtpm genisoimage socat >/dev/null
sudo apparmor_parser -R /etc/apparmor.d/usr.bin.swtpm 2>/dev/null || true
curl -fsSL --retry 3 -o "$at/windows.iso" "$iso"
ls -l "$at"
mkdir "$at/cd" "$at/tpm" && mkdir -p shots
cp "$dist"/*-setup.exe "$at/cd/kernice.exe"
cp tests/windows.py "tests/$script.py" "$at/cd/"
[ $script != parts ] || cp tests/real.py "$at/cd/"
echo "$what" > "$at/cd/what.txt"
if [ $script = least ]; then
  get() { curl -fsSL --retry 3 -o "$at/cd/$1" "$2"; }      # programs that anybody has, from where each one is made
  get firefox.exe 'https://download.mozilla.org/?product=firefox-latest-ssl&os=win64&lang=en-US'
  office=https://download.documentfoundation.org/libreoffice/stable/
  v=$(curl -fsSL "$office" | grep -oE 'href="[0-9]+\.[0-9]+\.[0-9]+' | cut -d'"' -f2 | sort -V | tail -n 1)
  get office.msi "$office$v/win/x86_64/LibreOffice_${v}_Win_x86-64.msi"
  video=https://download.videolan.org/pub/videolan/vlc/last/win64/
  get video.exe "$video$(curl -fsSL "$video" | grep -oE 'vlc-[0-9.]+-win64\.exe' | head -n 1)"
  ls -l "$at/cd"
fi
cp tests/windows.xml "$at/cd/autounattend.xml"
sed "s/SCRIPT/$script/; s/\$/\r/" > "$at/cd/go.cmd" <<'C'
@echo off
echo SMALL HERE > \\.\COM1
mkdir C:\t
copy /y %1\*.py C:\t\
copy /y %1\what.txt C:\t\
if exist %1\office.msi copy /y %1\*.msi C:\t\
if exist %1\firefox.exe copy /y %1\firefox.exe C:\t\
if exist %1\video.exe copy /y %1\video.exe C:\t\
if SCRIPT==parts copy /y %1\kernice.exe C:\t\
%1\kernice.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=C:\t\setup.txt
echo SMALL INSTALLED %errorlevel% > \\.\COM1
xcopy /e /i /q /y "C:\Program Files\Kernice\python" C:\t\python
set run=C:\t\python\python.exe -I -B C:\t\SCRIPT.py
if SCRIPT==windows set run=\"C:\Program Files\Kernice\python\python.exe\" -I -B C:\t\windows.py
schtasks /create /f /tn kernice-test /ru SYSTEM /rl highest /sc onstart /tr "%run%"
shutdown /r /t 30
echo SMALL READY %errorlevel% > \\.\COM1
C
genisoimage -quiet -J -r -V KERNICE -o "$at/cd.iso" "$at/cd"
qemu-img create -q -f qcow2 "$at/disk.qcow2" 70G
qemu-img create -q -f qcow2 "$at/spare.qcow2" 1G
cp /usr/share/OVMF/OVMF_VARS_4M.ms.fd "$at/vars.fd"
sudo chmod 666 /dev/kvm
: > "$at/said"
order() { echo "$1" | socat - "unix:$at/monitor" >/dev/null 2>&1 || true; }

# machine <MB> <most seconds> <photos> <disk> <chip and start> [more pieces]: it runs until it turns itself off
machine() {
  mb=$1 most=$2 photos=$3 disk=$4 self=$5; shift 5; mkdir -p "$photos"; rm -f "$self/sock"
  swtpm socket --tpm2 --tpmstate "dir=$self" --ctrl "type=unixio,path=$self/sock" --terminate &
  while [ ! -S "$self/sock" ]; do sleep 0.2; done
  # The clocks are those that Windows uses in a virtual machine (stimer, no hpet): with the old ones, Windows 10 stopped for good now and then, even while it was being installed
  timeout "$most" qemu-system-x86_64 -enable-kvm -machine q35,smm=on,hpet=off -rtc "driftfix=slew${clock:+,base=$clock}" -global kvm-pit.lost_tick_policy=delay -global driver=cfi.pflash01,property=secure,value=on \
    -cpu host,svm=off,vmx=off,hv_relaxed,hv_vapic,hv_spinlocks=0x1fff,hv_time,hv_vpindex,hv_runtime,hv_synic,hv_stimer,hv_frequencies,hv_tlbflush,hv_ipi -smp 4 -m "$mb" -display none -vga std -nic none \
    -drive if=pflash,unit=0,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.ms.fd -drive "if=pflash,unit=1,format=raw,file=$self/vars.fd" \
    -chardev "socket,id=chip,path=$self/sock" -tpmdev emulator,id=tpm,chardev=chip -device tpm-crb,tpmdev=tpm \
    -drive "if=none,id=a,$disk" -device ide-hd,drive=a,bus=ide.0,bootindex=1 \
    -chardev "file,id=said,path=$at/said,append=on" -serial chardev:said -monitor "unix:$at/monitor,server,nowait" "$@" & machine=$!
  was='' out='' n=0 wait=0 still=0 first=$(wc -c < "$at/said")
  case "$*" in *windows.iso*) i=0; while [ $i -lt 16 ]; do sleep 1; order "sendkey ret"; i=$((i + 1)); done;; esac      # «press any key to start from the disc»
  while kill -0 $machine 2>/dev/null; do      # one photo each time the screen changes, and a key when the machine is at a menu
    sleep 6
    n=$((n + 1))
    order "screendump $at/now.png -f png"
    sleep 0.5
    now=$(md5sum < "$at/now.png" 2>/dev/null || echo none)
    [ "$now" = "$was" ] && still=$((still + 1)) || still=0
    # Before the first word of the one that is installed: a machine that does not move for ten minutes has hung, as real ones do
    [ $still -lt 90 ] || grep -q 'SMALL HERE' "$at/said" || { echo "IT HUNG: restarted"; order system_reset; still=0; }
    [ "$now" = "$was" ] || cp "$at/now.png" "$photos/$(printf %04d $n).png" 2>/dev/null || true
    was=$now
    [ -n "$out" ] || ! grep -q 'SMALL READY' "$at/said" || { out=1; order "eject -f c"; order "eject -f d"; }      # with a disc in, BitLocker does not want its chip
    [ -z "${start:-}" ] || [ $n -lt "$start" ] || tail -c "+$((first + 1))" "$at/said" | grep -q 'SMALL START' || { echo "SMALL WITH $mb MB IT DOES NOT START"; kill $machine; }
    case $(grep -a SMALL "$at/said" | tail -n 1) in *KEYS*) wait=$((wait + 1)); [ $wait -lt 10 ] || [ $((wait % 3)) -ne 0 ] || order "sendkey ret";; *YES?*) wait=$((wait + 1)); [ $((wait % 3)) -ne 0 ] || order "sendkey alt-y";; *) wait=0;; esac
  done
  wait $machine || { echo "IT ENDED BADLY: $?"; return 1; }
}

tail -n +1 -F "$at/said" 2>/dev/null & telling=$!
mv "$at/vars.fd" "$at/tpm/vars.fd"
machine 4096 7800 shots "file=$at/disk.qcow2,cache=unsafe,discard=unmap" "$at/tpm" \
  -drive "if=none,id=b,file=$at/spare.qcow2,cache=unsafe" -device ide-hd,drive=b,bus=ide.1 \
  -drive "if=none,id=c,file=$at/windows.iso,media=cdrom,readonly=on" -device ide-cd,drive=c,bus=ide.2,bootindex=2 \
  -drive "if=none,id=d,file=$at/cd.iso,media=cdrom,readonly=on" -device ide-cd,drive=d,bus=ide.3 || true
grep -q 'SMALL ALL WELL' "$at/said"
[ $script != windows ] || exit 0
rm "$at/windows.iso" "$at/cd.iso"

# The same Windows, once and again, each time with the parts, the hour and the end that its step needs
if [ $script = parts ]; then
  sudo apt-get install -qy --no-install-recommends acpica-tools dmsetup >/dev/null
  python3 tests/parts.py hands "$at" & telling="$telling $!"
  for turn in $(python3 tests/parts.py plan "$what"); do
    python3 tests/parts.py with "$at" "$what" "$turn"
    . "$at/now.sh"
    set --; while IFS= read -r x; do set -- "$@" "$x"; done < "$at/args"
    start=200 machine 4096 "$most" "shots/$turn-$step" "file=$at/disk.qcow2,cache=unsafe,discard=unmap$slow" "$at/tpm" "$@" || true
    [ "$turn" != 0 ] || grep -q "SMALL START $step" "$at/said" || { echo "SMALL WRONG not even the first one starts"; exit 1; }
  done
  python3 tests/parts.py verdict "$at" "$what"
  exit
fi

# The same Windows, once and again from the same point, each time in a PC with less memory. Its disk goes as fast as an ordinary SSD: what
# does not fit in the memory is taken there, and the one of these machines would make it look better than it is.
bad=0 start=130 most=2700
[ $what != turns ] || { LEVELS=4096 most=9000; }
for mb in ${LEVELS:-4096 3072 2048 1536 1024 768 512}; do
  rm -rf "$at/level" "$at/level.qcow2"; cp -r "$at/tpm" "$at/level"
  qemu-img create -q -f qcow2 -b "$at/disk.qcow2" -F qcow2 "$at/level.qcow2"
  echo "===== $mb MB"
  machine "$mb" $most "shots/$mb" "file=$at/level.qcow2,cache=unsafe,discard=unmap,throttling.bps-total=450000000,throttling.iops-total=40000" "$at/level" || bad=$((bad + 1))
  [ $bad -lt 2 ] || break
done
grep -a 'SMALL LEAST' "$at/said"
