#!/bin/sh
# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
# A PC with little memory, in a virtual machine:   sh tests/small.sh dist 256            (tests/small.py is what runs inside)
# What is done before the system starts:           sh tests/small.sh dist 1024 before    (tests/before.py), with photos of its screen in shots/
set -eu
cd "$(dirname "$0")/.."
dist=$1 mb=$2 what=${3:-small} at=$(mktemp -d)
trap 'rm -rf "$at"' EXIT
sudo apt-get install -qy --no-install-recommends qemu-system-x86 qemu-utils cloud-image-utils genisoimage >/dev/null
curl -fsSL --retry 3 -o "$at/disk.qcow2" https://cloud.debian.org/images/cloud/trixie/latest/debian-13-genericcloud-amd64.qcow2
qemu-img resize -q "$at/disk.qcow2" 8G
mkdir "$at/cd"
cp "$dist"/*_all.deb "$at/cd/kernice.deb"
cp "tests/$what.py" "$at/cd/small.py"
qemu-img create -q -f qcow2 "$at/spare.qcow2" 1G
genisoimage -quiet -J -r -V KERNICE -o "$at/cd.iso" "$at/cd"
cat > "$at/user" <<'Y'
#cloud-config
runcmd:
  - mkdir -p /cd && mount -L KERNICE /cd && cp /cd/* /root/ && umount /cd
  - apt-get update -q
  - DEBIAN_FRONTEND=noninteractive apt-get install -qy /root/kernice.deb
  - printf '[Unit]\nAfter=multi-user.target\n[Service]\nType=exec\nExecStart=/usr/bin/python3 -u /root/small.py\nStandardOutput=file:/dev/ttyS1\nStandardError=file:/dev/ttyS1\nTimeoutStartSec=infinity\nOOMScoreAdjust=-900\n[Install]\nWantedBy=graphical.target\n' > /etc/systemd/system/small.service
  - systemctl enable small.service && touch /etc/cloud/cloud-init.disabled && apt-get clean && poweroff
Y
cloud-localds "$at/seed.img" "$at/user"
sudo chmod 666 /dev/kvm
vm() {
  timeout "$1" qemu-system-x86_64 -enable-kvm -cpu host -smp 2 -m "$2" -display none -serial "file:$at/serial" -serial "file:$at/said" -nic user,model=virtio \
    -drive "file=$at/disk.qcow2,if=virtio,cache=unsafe" -drive "file=$at/seed.img,if=virtio,format=raw" -cdrom "$at/cd.iso" \
    -drive "file=$at/spare.qcow2,if=virtio,cache=unsafe" -monitor "unix:$at/monitor,server,nowait" || true
}
vm 420 1024M; tail -n 5 "$at/serial"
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
