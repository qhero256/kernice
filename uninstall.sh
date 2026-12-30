#!/bin/sh
# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
# Takes Kernice away from Linux and macOS with one command, as if it had never been here:
#   curl -fsSL https://raw.githubusercontent.com/qhero256/kernice/main/uninstall.sh | sh
# First Kernice puts back everything it changed, and then it goes away with everything it brought.
# Everything runs from main(), at the end: a shell that reads this through a pipe has read all of it before it starts.
set -eu
SCRIPT=https://raw.githubusercontent.com/qhero256/kernice/main/install.sh

say() { printf '%s\n%s\n' "$1" "$2" >&2; }
opens() { kernice version >/dev/null 2>&1; }

traces() {      # something of it is here: its program, or the notes of what it changed, that «--keep» leaves
  for d in /opt/kernice /var/lib/kernice "/Library/Application Support/Kernice" "${XDG_DATA_HOME:-$HOME/.local/share}/kernice" "$HOME/Library/Application Support/Kernice"; do
    [ ! -e "$d" ] || return 0
  done
  return 1
}

main() {
  PATH="$PATH:/usr/local/bin:/usr/bin"
  if ! opens; then
    traces || { say "Kernice is not in this system: there is nothing to remove." "Kernice no está en este sistema: no hay nada que quitar."; return 0; }
    say "Kernice does not open, but it left something here. First it is put back whole, because only it knows how to return what it changed." \
        "Kernice no abre, pero dejó algo aquí. Primero se vuelve a poner entero, porque solo él sabe devolver lo que cambió."
    case "$0" in
      */uninstall.sh|uninstall.sh) near=$(cd "$(dirname "$0")" && pwd)/install.sh ;;
      *) near= ;;   # read through a pipe
    esac
    if [ -n "$near" ] && [ -f "$near" ]; then DISPLAY='' WAYLAND_DISPLAY='' sh "$near" || true
    elif command -v curl >/dev/null 2>&1; then curl -fsSL --proto '=https' --tlsv1.2 "$SCRIPT" | DISPLAY='' WAYLAND_DISPLAY='' sh || true
    else wget -qO- "$SCRIPT" | DISPLAY='' WAYLAND_DISPLAY='' sh || true; fi
    opens || { say "It could not be put back. Nothing was removed." "No se pudo volver a poner. No se quitó nada."; return 1; }
  fi
  kernice uninstall --yes "$@"
}

main "$@"
