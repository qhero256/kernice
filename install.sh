#!/bin/sh
# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
# Kernice for Linux and macOS, with one command:
#   curl -fsSL https://raw.githubusercontent.com/qhero256/kernice/main/install.sh | sh
# To remove it, as if it had never been here:
#   curl -fsSL https://raw.githubusercontent.com/qhero256/kernice/main/uninstall.sh | sh
# It downloads the package that suits this system, checks it and asks for your password to install it. Inside the .tar.gz, it installs what is next to it.
# Everything runs from main(), at the end: a shell that reads this through a pipe has read all of it before it starts.
set -eu
REPO=qhero256/kernice
FROM=${KERNICE_FROM:-https://github.com/$REPO/releases/latest/download}      # or a folder of this PC that has the files

say() { printf '%s\n%s\n' "$1" "$2" >&2; }
bye() { say "$1" "$2"; exit 1; }
has() { command -v "$1" >/dev/null 2>&1; }

main() {
  remove=; keep=; anyway=
  for a in "$@"; do
    case "$a" in
      --remove) remove=1 ;;
      --keep) keep=--keep ;;
      --anyway) anyway=--anyway ;;      # even if something could not go back to how it was
      *) bye "Not known: $a. What there is: --remove, with --keep or --anyway" "No conozco: $a. Lo que hay: --remove, con --keep o --anyway" ;;
    esac
  done
  if [ "$(id -u)" = 0 ]; then ask=
  elif has sudo; then ask=sudo
  elif has doas; then ask=doas
  else bye "Run it as root: this system has neither sudo nor doas." "Ejecútalo como root: este sistema no tiene ni sudo ni doas."
  fi
  if [ -n "$remove" ]; then
    has kernice || { say "Kernice is not installed." "Kernice no está instalado."; exit 0; }
    exec kernice uninstall --yes $keep $anyway
  fi
  case "$0" in
    */install.sh|install.sh) here=$(cd "$(dirname "$0")" && pwd) ;;
    *) here= ;;   # read through a pipe
  esac
  if [ -n "$here" ] && [ -d "$here/tree/opt/kernice" ]; then python; place "$here/tree"; else fetched; fi
  say "Kernice is ready. Look for it in your menu, or write: kernice" "Kernice está listo. Búscalo en tu menú, o escribe: kernice"
  if [ -n "$ask" ] && [ -t 2 ] && { [ "$(uname)" = Darwin ] || [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; }; then
    nohup kernice open >/dev/null 2>&1 </dev/null &
  fi
}

python() {
  has python3 && python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 8))' && [ -x /usr/bin/python3 ] ||
    bye "Kernice needs Python 3.8 or newer (python3). Install it with your package manager and run this again." \
        "Kernice necesita Python 3.8 o más nuevo (python3). Instálalo con tu gestor de paquetes y vuelve a ejecutar esto."
}

# The files of the .tar.gz, one by one: a folder that is a link in this system (/opt in some of them) stays being one.
place() {
  say "Installing. It may ask for your password." "Instalando. Puede pedirte tu contraseña."
  $ask sh -eu -c '
    cd "$1"
    old=$(cd /opt/kernice 2>/dev/null && pwd -P || true)
    if [ -n "$old" ]; then rm -rf "$old/app" "$old/ui"; fi
    mkdir -p /opt/kernice
    make() { [ -d "$1" ] || { make "$(dirname "$1")" && mkdir "$1" 2>/dev/null && echo "$1" >> /opt/kernice/made; }; }      # what was not here goes away with Kernice
    find . -type d | while read -r d; do make "/${d#./}" || true; done
    find . -type f | while read -r f; do
      if cp "$f" "/$f" 2>/dev/null; then chmod "$(stat -c %a "$f")" "/$f"
      else case "$f" in
        ./usr/share/*) make "$(dirname "/usr/local/${f#./usr/}")" && cp "$f" "/usr/local/${f#./usr/}" ;;      # a system whose /usr is only read
        *) echo "$f" >&2; exit 1 ;;
      esac; fi
    done
    /usr/bin/python3 -m compileall -q /opt/kernice/app >/dev/null 2>&1 || true
    [ ! -f /var/lib/kernice/boot.json ] || /usr/bin/python3 -I -B /opt/kernice/app/kernice.py ready || true
  ' sh "$1" || bye "Kernice could not be installed." "No se pudo instalar Kernice."
}

get() {      # what → where
  case "$FROM" in
    https://*)
      if has curl; then curl -fsSL --proto '=https' --tlsv1.2 -o "$2" "$FROM/$1"
      elif has wget; then wget -q -O "$2" "$FROM/$1"
      else bye "Install curl or wget and run this again." "Instala curl o wget y vuelve a ejecutar esto."; fi ;;
    /*) cp "$FROM/$1" "$2" ;;
    *) false ;;
  esac || bye "Kernice could not be downloaded. Check your internet connection and run this again." "No se pudo descargar Kernice. Mira tu conexión a internet y vuelve a ejecutar esto."
}

fetched() {
  case "$(uname)" in
    Darwin) end=.pkg ;;
    Linux)
      like=$([ -r /etc/os-release ] && . /etc/os-release; echo " ${ID:-} ${ID_LIKE:-} ")      # an apt-get can also be in a Fedora, as one more program
      case "$like" in *" fedora "*|*" rhel "*|*suse*) deb= ;; *) deb=1 ;; esac
      if [ -e /run/ostree-booted ]; then end=-linux.tar.gz
      elif [ -n "$deb" ] && has apt-get && has dpkg; then end=_all.deb
      elif has dnf || has zypper; then end=.noarch.rpm
      else end=-linux.tar.gz; fi ;;
    *) bye "Kernice is for Windows, Linux and macOS." "Kernice es para Windows, Linux y macOS." ;;
  esac
  [ "$end" = -linux.tar.gz ] && python
  tmp=$(mktemp -d); chmod 755 "$tmp"
  trap 'rm -rf "$tmp"' EXIT
  get SHA256SUMS "$tmp/sums"
  name=$(awk -v end="$end" 'substr($2, length($2) - length(end) + 1) == end { print $2; exit }' "$tmp/sums")
  case "$name" in ''|*/*) bye "There is no Kernice for this system yet." "Todavía no hay un Kernice para este sistema." ;; esac
  say "Downloading $name" "Descargando $name"
  get "$name" "$tmp/$name"
  want=$(awk -v name="$name" '$2 == name { print $1; exit }' "$tmp/sums")
  if has sha256sum; then is=$(sha256sum "$tmp/$name"); else is=$(shasum -a 256 "$tmp/$name"); fi
  [ "${is%% *}" = "$want" ] || bye "What was downloaded is not whole. Nothing was installed: run this again." "Lo descargado no llegó entero. No se instaló nada: vuelve a ejecutar esto."
  [ "$end" = -linux.tar.gz ] || say "Installing. It may ask for your password." "Instalando. Puede pedirte tu contraseña."
  few=       # without a screen, what asks for permission in a window is not needed
  [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] || [ -d /usr/share/xsessions ] || [ -d /usr/share/wayland-sessions ] || few=1
  seen > "$tmp/before"; folders > "$tmp/etc"
  case "$end" in
    .pkg) $ask installer -pkg "$tmp/$name" -target / >&2 ;;
    _all.deb) put="$ask apt-get install -y --reinstall ${few:+--no-install-recommends}"; $put "$tmp/$name" >&2 || { $ask apt-get update >&2; $put "$tmp/$name" >&2; } ;;      # a list of programs that is old asks for what is not there any more
    .noarch.rpm) if has dnf; then
        what=install; ! rpm -q "$(rpm -qp "$tmp/$name" 2>/dev/null)" >/dev/null 2>&1 || what=reinstall      # the same one again: something of it got broken
        $ask dnf $what -y ${few:+--setopt=install_weak_deps=False} "$tmp/$name" >&2
      else $ask zypper --non-interactive install --force ${few:+--no-recommends} --allow-unsigned-rpm "$tmp/$name" >&2; fi ;;
    *) tar -xzf "$tmp/$name" -C "$tmp"; place "$tmp/${name%-linux.tar.gz}/tree"; return ;;
  esac || bye "Kernice could not be installed." "No se pudo instalar Kernice."
  seen > "$tmp/after"
  folders | LC_ALL=C comm -13 "$tmp/etc" - > "$tmp/made"
  [ ! -s "$tmp/made" ] || $ask sh -c 'cat "$1" >> /opt/kernice/made' sh "$tmp/made" || true
  LC_ALL=C comm -13 "$tmp/before" "$tmp/after" | grep -vx kernice > "$tmp/came" || return 0
  $ask sh -c 'cat "$1" >> /opt/kernice/came' sh "$tmp/came" || true       # what came with it goes away with it
}

folders() { find /etc -maxdepth 2 -type d 2>/dev/null | LC_ALL=C sort; }      # some packages leave theirs behind, empty

seen() {      # the packages of this Linux
  case "$end" in
    _all.deb) dpkg-query -W -f '${db:Status-Abbrev}${Package}\n' | sed -n 's/^i. //p' ;;
    .noarch.rpm) rpm -qa --qf '%{NAME}\n' ;;
  esac | LC_ALL=C sort -u
}

main "$@"
