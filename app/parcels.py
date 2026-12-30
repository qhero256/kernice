# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Official packages of a Linux: which ones there are, putting one with what it needs, and taking out exactly what came with it."""
from __future__ import annotations

import re

from core import Refused, journal, read, run, tool, undoes

QUIET = {"DEBIAN_FRONTEND": "noninteractive"}
WAIT = ["-o", "DPkg::Lock::Timeout=120"]        # the updates of the system could be at it
PUT = {"apt-get": [*WAIT, "-y", "--no-remove", "--no-install-recommends", "-o", "Dpkg::Options::=--force-confold", "install"], "dnf": ["-y", "install"], "zypper": ["-n", "install"], "pacman": ["-S", "--noconfirm", "--needed"]}


RULES = {"debian": "apt-get", "ubuntu": "apt-get", "fedora": "dnf", "rhel": "dnf", "centos": "dnf", "suse": "zypper", "opensuse": "zypper", "arch": "pacman"}


def manager():
    """The one that rules in this system: an apt-get can also be in a Fedora, as one more program, and there it is of no use."""
    me = dict(re.findall(r"^(ID|ID_LIKE)=[\"']?([^\"'\n]*)", read("/etc/os-release"), re.M))
    mine = next((RULES[w] for w in f"{me.get('ID', '')} {me.get('ID_LIKE', '')}".split() if w in RULES), "")
    return mine if mine and tool(mine) else next((t for t in PUT if tool(t)), None)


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


def bring(ctx, names, *how):
    """Only downloads them. With a slow internet, what is cut is this, when nothing has been touched yet, and never an installation halfway."""
    return run(["apt-get", *WAIT, "-o", "Acquire::Retries=3", "-d", "-y", "--no-remove", *how, "install", *names], 3600, env=QUIET, line=ctx.line)


def put(ctx, key, group, names, at=None):
    """Installs and writes down what came with it, so that all of it can go. If it does not end well, nothing stays."""
    t, before, at = manager(), have(), at or names[0]
    if not t or not before:
        raise Refused("err.notools", name=names[0])
    if t == "apt-get":
        run(["apt-get", *WAIT, "update", "-qq"], 600, env=QUIET, line=ctx.line)
        code, text = bring(ctx, names, "--no-install-recommends")
        if code:
            raise Refused("err.failed", why=text[-160:])
    there = {_bare(n) for n in before}
    _note(key, group, at, {n for n in names if _bare(n) not in there})       # if the light goes out halfway, at least this is known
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
        test, real = (["pacman", "-Rp"], ["pacman", "-Rn", "--noconfirm"]) if t == "pacman" else (["rpm", "-e", "--test"], ["rpm", "-e"])
        code, text = run([*test, *names], 120)
        if code and re.search(r"needed by|required by|breaks dependency", text):
            return False
        if code:
            raise OSError(text[-200:])
        code, text = run([*real, *names], 1800)
    if code:
        raise OSError(text[-200:])
    return True


@undoes("packages")
def take(d):
    """Takes out what is written there, except what something else needs now."""
    t, now = manager(), have()
    left = [n for n in d["new"] if re.fullmatch(r"[A-Za-z0-9][\w.+:-]*", n) and (n in now or t != "apt-get" and any(_bare(x) == n for x in now))]
    if not left or _out(t, left):
        return
    going = True        # something newer needs some of them now: those stay, and the rest goes
    while going and left:
        going = [n for n in left if _out(t, [n])]
        left = [n for n in left if n not in going]
