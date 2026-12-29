# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Official packages of a Linux: which ones there are, putting one with what it needs, and taking out exactly what came with it."""
from __future__ import annotations

import re

from core import Refused, journal, run, tool, undoes

QUIET = {"DEBIAN_FRONTEND": "noninteractive"}
WAIT = ["-o", "DPkg::Lock::Timeout=120"]        # the updates of the system could be at it
PUT = {"apt-get": [*WAIT, "-y", "--no-remove", "--no-install-recommends", "-o", "Dpkg::Options::=--force-confold", "install"], "dnf": ["-y", "install"], "zypper": ["-n", "install"], "pacman": ["-S", "--noconfirm", "--needed"]}


def manager():
    return next((t for t in PUT if tool(t)), None)


def have():
    """The packages of this PC, each one as its own tool wants it said."""
    t = manager()
    if t == "apt-get":
        own = run(["dpkg", "--print-architecture"], 10)[1].strip()
        rows = re.findall(r"^i\S*\s+(\S+) (\S+)$", run(["dpkg-query", "-W", "-f", "${db:Status-Abbrev} ${Package} ${Architecture}\\n"], 60)[1], re.M)
        return {n if a in (own, "all") else f"{n}:{a}" for n, a in rows}
    return set(run(["pacman", "-Qq"] if t == "pacman" else ["rpm", "-qa", "--qf", "%{NAME}.%{ARCH}\\n"], 60)[1].split()) if t else set()


def _bare(name):
    return re.sub(r"[:.](?:x86_64|noarch|all|amd64|arm64|armhf|aarch64|armv7hl|i[3-6]86)$", "", name)


def _note(key, group, at, new):
    j = journal()
    if new and not j.add(key, "packages", {"at": at, "new": sorted(new)}, group):
        for r in j.all():
            if r["kind"] == "packages" and r["group"] == group and r["data"]["at"] == at:
                j.change(r["id"], {**r["data"], "new": sorted({*r["data"]["new"], *new})})


def put(ctx, key, group, names, at=None):
    """Installs and writes down what came with it, so that all of it can go. If it does not end well, nothing stays."""
    t, before, at = manager(), have(), at or names[0]
    if not t or not before:
        raise Refused("err.notools", name=names[0])
    there = {_bare(n) for n in before}
    _note(key, group, at, {n for n in names if _bare(n) not in there})       # if the light goes out halfway, at least this is known
    if t == "apt-get":
        run(["apt-get", *WAIT, "update", "-qq"], 600, env=QUIET, line=ctx.line)
    code, text = run([t, *PUT[t], *names], 1800, env=QUIET, line=ctx.line)
    _note(key, group, at, {n for n in have() - before if _bare(n) in text})      # only what this order names: something else could be installing at the same time
    if code:
        j = journal()
        j.undo(ids=[r["id"] for r in j.all() if r["kind"] == "packages" and r["group"] == group and r["data"]["at"] == at])
        raise Refused("err.failed", why=text[-160:])


def _out(t, names):
    """Takes these out, if nothing else needs them. False if something does."""
    if t == "apt-get":
        text = run(["apt-get", "-s", "purge", *names], 120)[1]
        gone = set(re.findall(r"^(?:Remv|Purg) (\S+)", text, re.M))
        if not gone or gone - set(names):
            return False
        code, text = run(["apt-get", *WAIT, "-y", "purge", *names], 1800, env=QUIET)
    else:
        test, real = (["pacman", "-Rnp"], ["pacman", "-Rn", "--noconfirm"]) if t == "pacman" else (["rpm", "-e", "--test"], ["rpm", "-e"])
        if run([*test, *names], 120)[0]:
            return False
        code, text = run([*real, *names], 1800)
    if code:
        raise OSError(text[-200:])
    return True


@undoes("packages")
def _back(d):
    t, now = manager(), have()
    left = [n for n in d["new"] if re.fullmatch(r"[A-Za-z0-9][\w.+:-]*", n) and (n in now or t != "apt-get" and any(_bare(x) == n for x in now))]
    if not left or _out(t, left):
        return
    going = True        # something newer needs some of them now: those stay, and the rest goes
    while going and left:
        going = [n for n in left if _out(t, [n])]
        left = [n for n in left if n not in going]
