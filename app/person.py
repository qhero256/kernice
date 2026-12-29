# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Windows: something done as another person who uses this PC and may not have their session open. Windows itself enters as them, brings
their settings and takes them away afterwards; it has no more permission than they have. Only the account of the system can ask for it."""
import contextlib
import ctypes
import os
import subprocess
from ctypes import wintypes as w

import win

ref, size = ctypes.byref, ctypes.sizeof


class Text(ctypes.Structure):
    _fields_ = [("n", w.USHORT), ("room", w.USHORT), ("at", ctypes.c_void_p)]


class Words(ctypes.Structure):
    _fields_ = [("n", w.USHORT), ("room", w.USHORT), ("at", ctypes.c_char_p)]


class Ask(ctypes.Structure):        # MSV1_0_S4U_LOGON, and KERB_S4U_LOGON, which is the same
    _fields_ = [("kind", ctypes.c_int), ("flags", w.ULONG), ("name", Text), ("where", Text)]


class Profile(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("flags", w.DWORD), ("name", w.LPWSTR), ("path", w.LPWSTR), ("base", w.LPWSTR), ("server", w.LPWSTR), ("policy", w.LPWSTR), ("key", w.HANDLE)]


class Start(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("a", w.LPWSTR), ("desk", w.LPWSTR), ("title", w.LPWSTR), ("x", w.DWORD * 8), ("show", w.WORD), ("cb2", w.WORD), ("b", ctypes.c_void_p), ("std", w.HANDLE * 3)]


class Info(ctypes.Structure):
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


def _check(fine, what):
    if not fine:
        raise OSError(ctypes.get_last_error(), what)


def _words(text):
    return Words(len(text), len(text) + 1, text)


def who(sid):
    """(name, where it is from) of a person, by the number Windows gives them."""
    adv, at = ctypes.WinDLL("advapi32", use_last_error=True), ctypes.c_void_p()
    _check(adv.ConvertStringSidToSidW(ctypes.c_wchar_p(sid), ref(at)), "sid")
    name, home, n, m, use = ctypes.create_unicode_buffer(260), ctypes.create_unicode_buffer(260), w.DWORD(260), w.DWORD(260), w.DWORD()
    _check(adv.LookupAccountSidW(None, at, name, ref(n), home, ref(m), ref(use)), "name")
    return name.value, home.value


def enter(name, home):
    """The key (token) of that person, without their password and without the permission of administrator, even if they could have it."""
    sec, adv = ctypes.WinDLL("secur32"), ctypes.WinDLL("advapi32", use_last_error=True)
    lsa, mode, pack, key = w.HANDLE(), w.ULONG(), w.ULONG(), w.HANDLE()
    bad = sec.LsaRegisterLogonProcess(ref(_words(b"Kernice")), ref(lsa), ref(mode))
    if bad:
        raise OSError(bad & 0xFFFFFFFF, "door")
    here = home.lower() == os.environ.get("COMPUTERNAME", "").lower()
    bad = sec.LsaLookupAuthenticationPackage(lsa, ref(_words(b"MICROSOFT_AUTHENTICATION_PACKAGE_V1_0" if here else b"Kerberos")), ref(pack))
    a, b = name.encode("utf-16-le"), home.encode("utf-16-le")
    raw = ctypes.create_string_buffer(size(Ask) + len(a) + len(b))
    ask, at = Ask.from_buffer(raw), ctypes.addressof(raw) + size(Ask)
    ask.kind, ask.name, ask.where = 12, Text(len(a), len(a), at), Text(len(b), len(b), at + len(a))
    ctypes.memmove(at, a + b, len(a) + len(b))
    said, n, luid, quota, why = ctypes.c_void_p(), w.ULONG(), ctypes.c_int64(), (ctypes.c_int64 * 8)(), w.LONG()
    source = ctypes.create_string_buffer(b"Kernice\0", 16)
    bad = bad or sec.LsaLogonUser(lsa, ref(_words(b"Kernice")), 3, pack, raw, w.ULONG(len(raw)), None, source, ref(said), ref(n), ref(luid), ref(key), quota, ref(why))
    if said:
        sec.LsaFreeReturnBuffer(said)
    sec.LsaDeregisterLogonProcess(lsa)
    if bad:
        raise OSError(bad & 0xFFFFFFFF, f"enter {why.value & 0xFFFFFFFF:x}")
    kind, less, got = w.DWORD(), w.HANDLE(), w.DWORD()
    if adv.GetTokenInformation(key, 18, ref(kind), 4, ref(got)) and kind.value == 2 and adv.GetTokenInformation(key, 19, ref(less), size(less), ref(got)):
        win.k32.CloseHandle(key)        # of an administrator, the half without permission
        key = less
    own = w.HANDLE()
    try:
        _check(adv.DuplicateTokenEx(key, 0x02000000, None, 2, 1, ref(own)), "key")
    finally:
        win.k32.CloseHandle(key)
    return own


def run(sid, cmd, timeout=120):
    """Its exit code. OSError if Windows does not let."""
    adv, env, k = ctypes.WinDLL("advapi32", use_last_error=True), ctypes.WinDLL("userenv", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    for p in ("SeTcbPrivilege", "SeAssignPrimaryTokenPrivilege", "SeIncreaseQuotaPrivilege", "SeBackupPrivilege", "SeRestorePrivilege"):
        win.privilege(p)
    name, home = who(sid)
    key, block, info, code = enter(name, home), ctypes.c_void_p(), Info(), w.DWORD()
    profile = Profile(size=size(Profile), flags=1, name=name)
    try:
        _check(env.LoadUserProfileW(key, ref(profile)), "profile")
        try:
            _check(env.CreateEnvironmentBlock(ref(block), key, False), "folders")
            line = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(c) for c in cmd]))
            start = Start(cb=size(Start), desk="")      # a desktop of its own, that nobody sees
            _check(adv.CreateProcessAsUserW(key, None, line, None, None, False, 0x08000400, block, ctypes.c_wchar_p(os.environ["SystemRoot"]), ref(start), ref(info)), "start")
            if k.WaitForSingleObject(info.process, int(timeout * 1000)):
                k.TerminateProcess(info.process, 124)
                k.WaitForSingleObject(info.process, 5000)
            k.GetExitCodeProcess(info.process, ref(code))
            return code.value
        finally:
            for h in (info.process, info.thread):
                if h:
                    k.CloseHandle(w.HANDLE(h))
            with contextlib.suppress(OSError):
                if block:
                    env.DestroyEnvironmentBlock(block)
            env.UnloadUserProfile(key, w.HANDLE(profile.key))
    finally:
        k.CloseHandle(key)
