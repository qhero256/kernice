# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""How much fits in a PC with very little memory, before and after Kernice (K4). It only runs inside a virtual machine that is thrown away.

At each start of that machine it does its next step: the PC as it comes, then Kernice, and then the same again. What it says goes out by
the serial port. A «program» here holds 20 MB of words and goes over a part of them every second, as something that is open does."""
import json
import os
import random
import re
import select
import subprocess
import sys
import time
from pathlib import Path

NOTES = Path("/root/small.json")
MB = 1 << 20


def say(*a):
    print("SMALL", *a, flush=True)


def memory():
    m = {k: int(v) >> 10 for k, v in re.findall(r"(\w+):\s+(\d+) kB", Path("/proc/meminfo").read_text())}
    return {"total": m["MemTotal"], "used": m["MemTotal"] - m["MemAvailable"], "swap": m["SwapTotal"] - m["SwapFree"], "of": m["SwapTotal"]}


def program(wire, seed):
    """20 MB, page by page different, of which it uses 1 MB each time it is told to."""
    r = random.Random(seed)
    words = Path("/usr/share/common-licenses/GPL-3").read_text().split()
    data = bytearray()
    while len(data) < 20 * MB:
        data += (" ".join(r.choices(words, k=2000)) + str(r.random())).encode()
    os.write(wire[1], b"+")
    while os.read(wire[0], 1):
        at = r.randrange(19) * MB
        for i in range(at, at + MB, 4096):
            data[i] ^= 1
        os.write(wire[1], b"+")


def fits(most=60, tell=lambda n, slow: None):
    """How many programs fit before one is killed or all of them together take more than 3 s to answer. `tell` hears each one that fits: a PC with no room at all may never say more."""
    alive, slow = [], 0.0
    try:
        for n in range(most):
            (a, b), (c, d) = os.pipe(), os.pipe()
            pid = os.fork()
            if not pid:
                Path("/proc/self/oom_score_adj").write_text("900")        # if something has to go, one of these
                for x in (b, c, *[y for p in alive for y in p[1:]]):
                    os.close(x)
                program((a, d), n)
                os._exit(0)
            os.close(a)
            os.close(d)
            alive.append((pid, b, c))
            if not select.select([c], [], [], 40)[0]:       # with no room left at all, a PC can take a quarter of an hour to give up
                return n, slow, "stuck"
            if not os.read(c, 1):
                return n, slow, "killed"
            time.sleep(1)
            for _ in range(2):
                t = time.time()
                for _, w, r in alive:
                    try:
                        os.write(w, b"+")
                    except BrokenPipeError:
                        return n, slow, "killed"
                    if not select.select([r], [], [], 40)[0]:
                        return n, slow, "stuck"
                    if not os.read(r, 1):
                        return n, slow, "killed"
                slow = time.time() - t
            if slow > 3:
                return n, slow, "slow"
            tell(n + 1, slow)
        return most, slow, "enough"
    finally:
        for _, w, r in alive:
            os.close(w)
            os.close(r)
        for pid, *_ in alive:
            try:
                os.kill(pid, 9)
            except ProcessLookupError:
                pass
            os.waitpid(pid, 0)


def main():
    if os.geteuid() or not NOTES.parent.is_dir() or subprocess.run(["systemd-detect-virt", "-q"], check=False).returncode:
        sys.exit("only in a virtual machine")
    notes = json.loads(NOTES.read_text()) if NOTES.exists() else {"step": 0}
    step, notes["step"] = notes["step"], notes["step"] + 1
    NOTES.write_text(json.dumps(notes))
    if step in (0, 2):
        name = "before" if not step else "after"
        time.sleep(45)          # what starts with the PC has ended
        idle = memory()
        say(name, "idle", json.dumps(idle))
        n, slow, why = fits()
        say(name, "programs of 20 MB:", n, why, f"(all answer in {slow:.2f} s)", json.dumps(memory()))
        notes[name] = {"idle": idle, "fit": n}
        NOTES.write_text(json.dumps(notes))
    if step == 1:
        t = time.time()
        got = subprocess.run(["kernice", "boost", "--yes"], capture_output=True, text=True, check=False)
        say("optimize", f"{time.time() - t:.0f} s", got.returncode, (got.stdout + got.stderr)[-1500:])
        if got.returncode:
            step = 9
    if step >= 2:
        a, b = notes.get("before"), notes.get("after")
        say("RESULT", json.dumps({k: notes.get(k) for k in ("before", "after")}))
        say("ALL WELL" if a and b and b["fit"] > a["fit"] and b["idle"]["used"] <= a["idle"]["used"] + 8 else "WRONG")
        subprocess.run(["systemctl", "poweroff"], check=False)
        return
    subprocess.run(["systemctl", "reboot"], check=False)


if __name__ == "__main__":
    main()
