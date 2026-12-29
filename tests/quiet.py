# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The mistakes of the program that somebody catches and nobody sees: with one of them, «there is nothing wrong» can be a lie.

listen(folder) writes down each NameError, TypeError… born in the files of that folder, even if there is an `except` waiting for it. From Python 3.12 on.
place(python, folder) puts it in every process of that Python, also those of the administrator: only in a machine that is thrown away."""
import ast
import os
import subprocess
import sys

OURS = (NameError, TypeError, AttributeError, RecursionError, NotImplementedError)
heard = []


def meant(file, line, kind):
    """Whether the code waits for that mistake by its name around that line: it is not an oversight, it is how it looks at what others write."""
    for n in ast.walk(ast.parse(open(file, encoding="utf-8").read())):
        if isinstance(n, ast.Try) and n.body[0].lineno <= line <= n.body[-1].end_lineno:
            names = [ast.unparse(h.type) for h in n.handlers if h.type]
        elif isinstance(n, ast.With) and n.lineno <= line <= n.end_lineno:
            names = [ast.unparse(i.context_expr) for i in n.items]
        else:
            continue
        if any(kind in x for x in names):
            return True
    return False


def listen(folder, out=None):
    m = getattr(sys, "monitoring", None)
    if not m or m.get_tool(m.DEBUGGER_ID):
        return heard
    folder = os.path.normcase(os.path.abspath(folder)) + os.sep

    def raised(code, at, e):
        """It is called in each function it goes through, from where it was born outwards: only the first one counts."""
        if not isinstance(e, OURS) or getattr(e, "heard", False):
            return
        e.heard = True
        if not os.path.normcase(code.co_filename).startswith(folder):
            return
        line = next((n for a, b, n in code.co_lines() if a <= at < b), 0) or code.co_firstlineno
        if meant(code.co_filename, line, type(e).__name__):
            return
        text = f"{os.path.basename(code.co_filename)}:{line} {code.co_qualname}: {type(e).__name__}: {str(e)[:200]}".replace("\n", " ")
        if text not in heard:
            heard.append(text)
            if out:
                try:
                    with open(os.path.join(out, f"{os.getpid()}-{os.urandom(4).hex()}"), "w", encoding="utf-8") as f:
                        f.write(text)
                except OSError:
                    pass
    m.use_tool_id(m.DEBUGGER_ID, "kernice")
    m.register_callback(m.DEBUGGER_ID, m.events.RAISE, raised)
    m.set_events(m.DEBUGGER_ID, m.events.RAISE)
    return heard


def place(python, folder, out, sudo=()):
    """The file that Python reads each time it starts (not with `-S`: the icon and the wait of the switch-off have their own tests). Gives its place, or None."""
    p = subprocess.run([python, "-I", "-c", "import site, sys; print(site.getsitepackages()[-1 if sys.platform == 'win32' else 0] if hasattr(sys, 'monitoring') else '')"],
                       stdout=subprocess.PIPE, text=True)
    where = p.stdout.strip()
    if not where:
        return None
    os.makedirs(out, exist_ok=True)
    os.chmod(out, 0o777)        # noqa: S103 — whoever runs Kernice writes there, also other people
    line = f"import sys; g = {{'__name__': 'quiet'}}; exec(open({os.path.abspath(__file__)!r}, encoding='utf-8').read(), g); g['listen']({folder!r}, {out!r})\n"
    file = os.path.join(where, "kernice-quiet.pth")
    subprocess.run([*sudo, python, "-I", "-c", "import os, sys; os.makedirs(os.path.dirname(sys.argv[1]), exist_ok=True); open(sys.argv[1], 'w', encoding='utf-8').write(sys.argv[2])", file, line], check=True)
    return file


def collect(out):
    """What has been heard since the last time."""
    rows = set()
    for name in os.listdir(out) if os.path.isdir(out) else []:
        with open(os.path.join(out, name), encoding="utf-8") as f:
            rows.add(f.read())
    return rows
