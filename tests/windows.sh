#!/bin/sh
# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
# A Windows that really restarts, in a virtual machine with its security chip and its safe start:   sh tests/windows.sh dist 11|10
# It is the evaluation that Microsoft gives for testing programs, taken from Microsoft each time and thrown away at the end. What runs
# inside is tests/windows.py; the photos of its screen stay in shots/.
set -eu
cd "$(dirname "$0")/.."
dist=$1
case $2 in
  11) iso=https://aka.ms/Win11E-ISO-25H2-en-us;;
  10) iso='https://go.microsoft.com/fwlink/p/?LinkID=2208844&clcid=0x409&culture=en-us&country=us';;
esac
at=$(mktemp -d)
trap 'rm -rf "$at"' EXIT
df -h / /mnt
sudo apt-get install -qy --no-install-recommends qemu-system-x86 qemu-utils ovmf swtpm genisoimage socat >/dev/null
sudo apparmor_parser -R /etc/apparmor.d/usr.bin.swtpm 2>/dev/null || true
curl -fsSL --retry 3 -o "$at/windows.iso" "$iso"
ls -l "$at"
mkdir "$at/cd" "$at/tpm" && mkdir -p shots
cp "$dist"/*-setup.exe "$at/cd/kernice.exe"
cp tests/windows.py "$at/cd/windows.py"
cp tests/windows.xml "$at/cd/autounattend.xml"
sed 's/$/\r/' > "$at/cd/go.cmd" <<'C'
@echo off
echo SMALL HERE > \\.\COM1
mkdir C:\t
copy /y %1\windows.py C:\t\
%1\kernice.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=C:\t\setup.txt
echo SMALL INSTALLED %errorlevel% > \\.\COM1
schtasks /create /f /tn kernice-test /ru SYSTEM /rl highest /sc onstart /tr "\"C:\Program Files\Kernice\python\python.exe\" -I -B C:\t\windows.py"
shutdown /r /t 30
echo SMALL READY %errorlevel% > \\.\COM1
C
genisoimage -quiet -J -r -V KERNICE -o "$at/cd.iso" "$at/cd"
qemu-img create -q -f qcow2 "$at/disk.qcow2" 70G
qemu-img create -q -f qcow2 "$at/spare.qcow2" 1G
cp /usr/share/OVMF/OVMF_VARS_4M.ms.fd "$at/vars.fd"
swtpm socket --tpm2 --tpmstate "dir=$at/tpm" --ctrl "type=unixio,path=$at/tpm.sock" --daemon
sudo chmod 666 /dev/kvm
: > "$at/said"
# The clocks are those that Windows uses in a virtual machine (stimer, no hpet): with the old ones, Windows 10 stopped for good now and then, even while it was being installed
timeout 7800 qemu-system-x86_64 -enable-kvm -machine q35,smm=on,hpet=off -rtc driftfix=slew -global kvm-pit.lost_tick_policy=delay -global driver=cfi.pflash01,property=secure,value=on \
  -cpu host,svm=off,vmx=off,hv_relaxed,hv_vapic,hv_spinlocks=0x1fff,hv_time,hv_vpindex,hv_runtime,hv_synic,hv_stimer,hv_frequencies,hv_tlbflush,hv_ipi -smp 4 -m 4096 -display none -vga std -nic none \
  -drive if=pflash,unit=0,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.ms.fd -drive "if=pflash,unit=1,format=raw,file=$at/vars.fd" \
  -chardev "socket,id=chip,path=$at/tpm.sock" -tpmdev emulator,id=tpm,chardev=chip -device tpm-crb,tpmdev=tpm \
  -drive "if=none,id=a,file=$at/disk.qcow2,cache=unsafe,discard=unmap" -device ide-hd,drive=a,bus=ide.0,bootindex=1 \
  -drive "if=none,id=b,file=$at/spare.qcow2,cache=unsafe" -device ide-hd,drive=b,bus=ide.1 \
  -drive "if=none,id=c,file=$at/windows.iso,media=cdrom,readonly=on" -device ide-cd,drive=c,bus=ide.2,bootindex=2 \
  -drive "if=none,id=d,file=$at/cd.iso,media=cdrom,readonly=on" -device ide-cd,drive=d,bus=ide.3 \
  -serial "file:$at/said" -monitor "unix:$at/monitor,server,nowait" & machine=$!
order() { echo "$1" | socat - "unix:$at/monitor" >/dev/null 2>&1 || true; }
tail -n +1 -F "$at/said" 2>/dev/null & telling=$!
i=0
while [ $i -lt 16 ]; do sleep 1; order "sendkey ret"; i=$((i + 1)); done      # «press any key to start from the disc»
was='' out='' n=0 wait=0 still=0
while kill -0 $machine 2>/dev/null; do      # one photo each time the screen changes, and a key when the machine is at a menu
  sleep 6
  n=$((n + 1))
  order "screendump $at/now.png -f png"
  sleep 0.5
  now=$(md5sum < "$at/now.png" 2>/dev/null || echo none)
  [ "$now" = "$was" ] && still=$((still + 1)) || still=0
  # Before the first word of the one that is installed: a machine that does not move for ten minutes has hung, as real ones do
  [ $still -lt 90 ] || grep -q 'SMALL HERE' "$at/said" || { echo "IT HUNG: restarted"; order system_reset; still=0; }
  [ "$now" = "$was" ] || cp "$at/now.png" "shots/$(printf %04d $n).png" 2>/dev/null || true
  was=$now
  [ -n "$out" ] || ! grep -q 'SMALL READY' "$at/said" || { out=1; order "eject -f c"; order "eject -f d"; }      # with a disc in, BitLocker does not want its chip
  case $(grep -a SMALL "$at/said" | tail -n 1) in *KEYS*) wait=$((wait + 1)); [ $wait -lt 10 ] || [ $((wait % 3)) -ne 0 ] || order "sendkey ret";; *YES?*) wait=$((wait + 1)); [ $((wait % 3)) -ne 0 ] || order "sendkey alt-y";; *) wait=0;; esac
done
kill $telling
grep -q 'SMALL ALL WELL' "$at/said"
