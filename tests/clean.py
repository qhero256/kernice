# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""No antivirus says that Kernice is a virus (K58):   python3 tests/clean.py dist app ui      In GitHub Actions, with what each one knows today.

Windows Defender in Windows and ClamAV in Linux. First they have to find the test file that all of them know, so that saying nothing means something."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def sh(*cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", check=False)
    text = (p.stdout + p.stderr).strip()
    print(f"→ {p.returncode}  {' '.join(map(str, cmd))}\n{text[-1500:]}\n", flush=True)
    return p.returncode, text


def scanner():
    if os.name != "nt":
        sh("sudo", "apt-get", "update", "-q")
        sh("sudo", "apt-get", "install", "-qy", "--no-install-recommends", "clamav")
        sh("sudo", "systemctl", "stop", "clamav-freshclam")
        sh("sudo", "freshclam")
        return lambda at: sh("clamscan", "-r", "--infected", "--detect-pua=yes", "--max-filesize=200M", "--max-scansize=800M", at)[0] == 1
    exe = str(max((p for p in Path(os.environ["ProgramData"], r"Microsoft\Windows Defender\Platform").glob("*/MpCmdRun.exe")), default=Path(os.environ["ProgramFiles"], r"Windows Defender\MpCmdRun.exe")))
    sh("powershell", "-NoProfile", "-Command", "Set-MpPreference -PUAProtection AuditMode; Start-Service WinDefend")
    sh(exe, "-SignatureUpdate")
    return lambda at: sh(exe, "-Scan", "-ScanType", "3", "-File", at, "-DisableRemediation")[0] == 2


def main(folders):
    found = scanner()
    with tempfile.TemporaryDirectory() as t:
        test = "X5O!P%@AP[4\\PZX54(P^)7CC)7}$" + "EICAR-STANDARD-" + "ANTIVIRUS-TEST-FILE!$H+H*"
        Path(t, "test.txt").write_text(test)
        if not found(t):
            sys.exit("this antivirus finds nothing: it is not a test")
    bad = [f for f in folders if found(os.path.abspath(f))]
    print("WRONG " + ", ".join(bad) if bad else "ALL WELL")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
