#!/bin/sh
# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
# A PC with little memory, in a virtual machine:   sh tests/small.sh dist 256            (tests/small.py is what runs inside)
# The light goes out, the battery of the board dies, a disk dies:   sh tests/small.sh dist 1024 cuts       (tests/cuts.py)
# With how little it works, with a desktop or without:   sh tests/small.sh dist 0 little desk|text plain|kernice|swap|both [sizes]    (tests/little.py)
# What is done before the system starts:           sh tests/small.sh dist 1024 before    (tests/before.py), with photos of its screen in shots/
set -eu
cd "$(dirname "$0")/.."
dist=$1 mb=$2 what=${3:-small} at=$(mktemp -d)
trap 'rm -rf "$at"' EXIT
image=genericcloud; [ "${4:-}" != desk ] || image=generic      # the kernel of the other one does not know what a screen is
sudo apt-get install -qy --no-install-recommends qemu-system-x86 qemu-utils cloud-image-utils genisoimage >/dev/null
curl -fsSL --retry 3 -o "$at/disk.qcow2" "https://cloud.debian.org/images/cloud/trixie/latest/debian-13-$image-amd64.qcow2"
qemu-img resize -q "$at/disk.qcow2" 16G
mkdir "$at/cd"
cp "$dist"/*_all.deb "$at/cd/kernice.deb"
cp "tests/$what.py" "$at/cd/small.py"
cp tests/real.py "$at/cd/real.py"
cp tests/small.py "$at/cd/fits.py"
echo "${4:-} ${5:-}" > "$at/cd/what.txt"
qemu-img create -q -f qcow2 "$at/spare.qcow2" 1G
genisoimage -quiet -J -r -V KERNICE -o "$at/cd.iso" "$at/cd"
# OOMPolicy: if not, when Linux closes one of the programs because there is no room, systemd stops what measures too and nobody says how many fitted
cat > "$at/user" <<'Y'
#cloud-config
runcmd:
  - mkdir -p /cd && mount -L KERNICE /cd && cp /cd/* /root/ && umount /cd
  - apt-get update -q
  - DEBIAN_FRONTEND=noninteractive apt-get install -qy /root/kernice.deb
  - printf '[Unit]\nAfter=multi-user.target\n[Service]\nType=exec\nExecStart=/usr/bin/python3 -u /root/small.py\nStandardOutput=file:/dev/ttyS1\nStandardError=file:/dev/ttyS1\nTimeoutStartSec=infinity\nOOMScoreAdjust=-900\nOOMPolicy=continue\n[Install]\nWantedBy=graphical.target\n' > /etc/systemd/system/small.service
  - systemctl enable small.service && touch /etc/cloud/cloud-init.disabled && apt-get clean && poweroff
Y
cloud-localds "$at/seed.img" "$at/user"
sudo chmod 666 /dev/kvm
vm() {
  timeout "$1" qemu-system-x86_64 -enable-kvm -cpu host -smp 2 -m "$2" -display none -serial "file:$at/serial" -serial "file:$at/said" -nic "user,model=virtio${net:-}" \
    -drive "file=$at/disk.qcow2,${how:-if=virtio,cache=unsafe}" ${turns:+-device virtio-scsi-pci -device scsi-hd,drive=own,bootindex=0,rotation_rate=$turns} -drive "file=$at/seed.img,if=virtio,format=raw" -cdrom "$at/cd.iso" \
    -drive "file=$at/spare.qcow2,if=virtio,cache=unsafe" -monitor "unix:$at/monitor,server,nowait" || true
}
[ "$what" != little ] || { turns=$([ -n "${SLOW:-}" ] && echo 7200 || echo 1); how="if=none,id=own,cache=unsafe"; }      # it says whether it spins: Kernice looks at that
vm 420 1024M; tail -n 5 "$at/serial"
if [ "$what" = little ]; then      # the same PC once and again, each time with less memory, and with a disk as fast as a common SSD, or as one that spins (SLOW=1)
  sudo apt-get install -qy --no-install-recommends socat >/dev/null
  mkdir -p shots
  vm 4200 4096M; cat "$at/said"
  mv "$at/disk.qcow2" "$at/base.qcow2"; well=$(grep -c 'SMALL ALL WELL' "$at/said" || true)
  [ "$4" = desk ] && most=2100 all="${6:-4096 2048 1536 1024 768 512 384 256}" || most=420 all="${6:-256 192 160 128 112 96 80 64 56 48}"
  for mb in $all; do
    qemu-img create -q -f qcow2 -b "$at/base.qcow2" -F qcow2 "$at/disk.qcow2"; : > "$at/said"
    (while sleep 15; do echo "screendump $at/now.png -f png" | socat - "unix:$at/monitor" >/dev/null 2>&1; [ ! -s "$at/now.png" ] || cp "$at/now.png" "shots/$4-$5-$mb.png"; done) & photos=$!
    how="if=none,id=own,cache=none,throttling.bps-total=$([ -n "${SLOW:-}" ] && echo 100000000,throttling.iops-total=120 || echo 450000000,throttling.iops-total=40000)" net=",restrict=on" vm "$most" "${mb}M"
    kill "$photos"; echo "===== $mb MB"; cat "$at/said"; grep -q 'SMALL LEAST' "$at/said" || { echo "SMALL LEAST $5 none"; tail -c 700 "$at/serial"; }
    rm -f "$at/disk.qcow2" "$at/now.png"
    grep -q 'SMALL LEAST' "$at/said" || [ "$4" != desk ] || break
  done
  test "$well" -gt 0; exit
fi
if [ "$what" = cuts ]; then python3 -u tests/cuts.py "$at"; exit; fi
if [ "$what" = before ]; then
  sudo apt-get install -qy --no-install-recommends socat >/dev/null
  mkdir -p shots
  (while sleep 2; do      # one photo each time the screen changes
    echo "screendump $at/now.png -f png" | socat - "unix:$at/monitor" >/dev/null 2>&1 && sleep 0.3 && cp "$at/now.png" "shots/$(md5sum < "$at/now.png" | cut -c1-8).png" || true
  done) & photos=$!
fi
vm 1500 "${mb}M"
[ -z "${photos:-}" ] || kill "$photos"
cat "$at/said"
grep -q 'SMALL ALL WELL' "$at/said" || { tail -c 3000 "$at/serial"; exit 1; }
