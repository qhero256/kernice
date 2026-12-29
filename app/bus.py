# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""A small D-Bus in pure Python, for Linux: calls with an answer and a limit of time, objects of our own and signals, on the bus of the
session or on the one of the system. The values are those of Python: «ay» is bytes, «a{…}» a dict, «(…)» a tuple, and «v» a tuple with its
type and its value: ("s", "text"). Limits: one thread; only unix sockets, signed in as this user; no open file travels, «h» is just its
number. What another program sends is checked before it is used: a message that is badly made is dropped, and the connection goes on."""
import _socket  # what is under «socket», without the half a MB the rest of it takes: the icon next to the clock is always in memory
import os
import select
import struct
import time

DBUS, AT, ERROR = "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus.Error."
FIXED = {"y": ("B", 1), "b": ("I", 4), "n": ("h", 2), "q": ("H", 2), "i": ("i", 4), "u": ("I", 4), "x": ("q", 8), "t": ("Q", 8), "d": ("d", 8), "h": ("I", 4)}
ALIGN = dict({k: n for k, (_, n) in FIXED.items()}, **{"s": 4, "o": 4, "a": 4, "g": 1, "v": 1, "(": 8, "{": 8})
FIELDS = {1: "o", 2: "s", 3: "s", 4: "s", 5: "u", 6: "s", 7: "s", 8: "g"}      # path, interface, member, error, answer to, for, from, signature
MOST, ARRAY, DEEP = 1 << 27, 1 << 26, 64      # the limits of D-Bus itself


class BusError(OSError):
    """The other one said no, is not there or took too long: BusError(what D-Bus calls it, why)."""


def _must(x, why="wrong type"):
    if not x:
        raise ValueError(why)


def _end(sig, i, deep=0):
    """Where the type that starts at `i` ends."""
    c, inside = sig[i:i + 1], 0
    _must(c and c in "ybnqiuxtdhsogva({" and deep < DEEP)
    if c == "a":
        return _end(sig, i + 1, deep + 1)
    if c in "({":
        _must(c == "(" or i and sig[i - 1] == "a" and sig[i + 1:i + 2] not in ("a", "(", "v"))
        while sig[i + 1:i + 2] != (")" if c == "(" else "}"):
            i, inside = _end(sig, i + 1, deep + 1) - 1, inside + 1
        _must(inside == 2 or inside and c == "(")
        i += 1
    return i + 1


def split(sig):
    """«a{sv}as» → ["a{sv}", "as"]"""
    out, i = [], 0
    while i < len(sig):
        out.append(sig[i:_end(sig, i)])
        i += len(out[-1])
    return out


def _put(out, sig, v, end):
    c = sig[0]
    out += bytes(-len(out) % ALIGN[c])
    if c in FIXED:
        out += struct.pack(end + FIXED[c][0], bool(v) if c == "b" else v)
    elif c in "sog":
        raw = v.encode()
        _must(0 not in raw and (c != "g" or len(raw) < 256) and (c != "o" or v == "/" or v[:1] == "/" and all(x.isascii() and x.replace("_", "a").isalnum() for x in v[1:].split("/"))), "text")
        out += struct.pack(end + ("B" if c == "g" else "I"), len(raw)) + raw + b"\0"
    elif c == "a":
        at, item = len(out) + 4, sig[1:]
        first = at + -at % ALIGN[item[0]]
        out += bytes(first - at + 4) + (v if item == "y" else b"")
        for x in () if item == "y" else v.items() if item[0] == "{" else v:
            _put(out, item, x, end)
        _must(len(out) - first <= ARRAY, "too big")
        struct.pack_into(end + "I", out, at - 4, len(out) - first)
    else:
        parts = ["g", v[0]] if c == "v" else split(sig[1:-1])
        _must(len(parts) == len(v) and (c != "v" or len(split(v[0])) == 1), "how many")
        for p, x in zip(parts, v):
            _put(out, p, x, end)


def pack(sig, args, end="<"):
    """The bytes of some values («<» or «>»: which end goes first), or ValueError if they are not what the signature says."""
    out = bytearray()
    try:
        _put(out, f"({sig})", args, end)
    except (struct.error, TypeError, AttributeError, LookupError) as e:
        raise ValueError(str(e)) from None
    return bytes(out)


def _take(data, at, sig, end, deep=0):
    """(value, where the next one starts)"""
    c, out = sig[0], []
    at += -at % ALIGN[c]
    _must(deep < DEEP, "too deep")
    if c in FIXED:
        _must(at + FIXED[c][1] <= len(data), "size")
        v = struct.unpack_from(end + FIXED[c][0], data, at)[0]
        _must(c != "b" or v < 2, "boolean")
        return v == 1 if c == "b" else v, at + FIXED[c][1]
    if c in "sogva":
        n, at = _take(data, at, "y" if c in "gv" else "u", end)
        at += -at % ALIGN[sig[1]] if c == "a" else 0
        stop = at + n
        _must(n <= ARRAY and stop + (c != "a") <= len(data) and (c == "a" or not data[stop]), "size")
        if sig == "ay" or c in "sog":
            return data[at:stop] if c == "a" else data[at:stop].decode(), stop + (c != "a")
    if c == "v":
        sig = data[at:stop].decode()
        _must(len(split(sig)) == 1)
        v, at = _take(data, stop + 1, sig, end, deep + 1)
        return (sig, v), at
    for p in split(sig[1:-1]) if c in "({" else iter(lambda: sig[1:] if at < stop else "", ""):
        v, at = _take(data, at, p, end, deep + 1)
        out.append(v)
    _must(c != "a" or at == stop, "size")
    return tuple(out) if c != "a" else dict(out) if sig[1] == "{" else out, at


def unpack(sig, data, end="<", at=0):
    """The values, or ValueError if the bytes are not what the signature says."""
    return list(_take(data, at, f"({sig})", end)[0])


def _connect(where, timeout):
    """The socket of the first address that answers, once signed in: «unix:path=/run/user/1000/bus,guid=…;unix:abstract=/tmp/dbus-x»."""
    why, mine = "no address", os.environ.get("DBUS_SESSION_BUS_ADDRESS") or f"unix:path={os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}'}/bus"
    where = {"session": mine, "system": os.environ.get("DBUS_SYSTEM_BUS_ADDRESS") or "unix:path=/run/dbus/system_bus_socket;unix:path=/var/run/dbus/system_bus_socket"}.get(where, where)
    for kind, _, at in [w.partition("=") for one in where.split(";") if one.startswith("unix:") for w in one[5:].split(",") if w.startswith(("path=", "abstract="))]:
        s, line = _socket.socket(_socket.AF_UNIX, _socket.SOCK_STREAM), b""
        try:
            first, *rest = at.encode().split(b"%")
            s.settimeout(timeout)
            s.connect(b"\0"[kind == "path":] + first + b"".join(bytes.fromhex(x[:2].decode()) + x[2:] for x in rest))
            s.sendall(b"\0AUTH EXTERNAL " + str(os.geteuid()).encode().hex().encode() + b"\r\n")
            while not line.endswith(b"\n") and len(line) < 4096:
                line += s.recv(1) or b"closed\n"
            if line.startswith(b"OK "):
                s.sendall(b"BEGIN\r\n")
                return s
            why = line.decode("ascii", "replace").strip()
        except (OSError, ValueError) as e:
            why = str(e)
        s.close()
    raise BusError(ERROR + "NoServer", why)


class Bus:
    """A connection. `where` is «session», «system» or an address. If the bus goes away, whoever is using it gets a ConnectionError."""
    def __init__(self, where="session", timeout=5.0):
        self.got, self.serial, self.objects, self.ears, self.waiting = bytearray(), 0, {}, [], {}
        self.sock = _connect(where, timeout)
        self.name = self.call("Hello")[0]

    def send(self, kind, fields, sig="", args=(), flags=0):
        """Sends a message (1 call, 2 answer, 3 error, 4 signal; `fields`, see FIELDS) and gives its number."""
        body = pack(sig, args)
        self.serial = self.serial % 0xFFFFFFFF + 1
        head = pack("yyyyuua(yv)", [108, kind, flags, 1, len(body), self.serial, [(k, (FIELDS[k], v)) for k, v in {**fields, 8: sig}.items() if v]])
        _must(len(head) + len(body) < MOST, "too big")
        try:
            self.sock.sendall(head + bytes(-len(head) % 8) + body)
        except OSError as e:     # with half a message sent there is no way back
            raise ConnectionResetError(str(e)) from None
        return self.serial

    def call(self, member, sig="", args=(), dest=DBUS, path=AT, iface=DBUS, timeout=5.0):
        """The answer, as a list; without `dest`, that of the bus itself (NameHasOwner, RequestName…). With timeout=0 none is asked for.
        What others ask of us in the meantime is answered too."""
        serial, limit = self.send(1, {1: path, 2: iface, 3: member, 6: dest}, sig, args, 0 if timeout else 1), time.monotonic() + timeout
        self.waiting[serial] = None if timeout else ("", [])
        try:
            while not self.waiting[serial]:
                if time.monotonic() >= limit:
                    raise BusError(ERROR + "NoReply", member)
                self.pump(max(0, limit - time.monotonic()))
        finally:
            error, body = self.waiting.pop(serial) or ("", [])
        if error:
            raise BusError(error, str(body[0]) if body else "")
        return body

    def pump(self, timeout=None):
        """Waits for something to arrive, `timeout` seconds at most (None: as long as it takes), and does what it asks."""
        if not select.select([self.sock], [], [], timeout)[0]:
            return
        new = self.sock.recv(1 << 18)
        self.got += new
        while len(self.got) >= 16 or not new:
            end = ">" if self.got[:1] == b"B" else "<"
            body, _, fields = struct.unpack_from(end + "III", self.got.ljust(16), 4)
            head = 16 + fields + -fields % 8
            if not new or self.got[0] not in (66, 108) or self.got[3] != 1 or fields > ARRAY or head + body > MOST:
                raise ConnectionResetError("the bus is gone, or it is not D-Bus")
            if len(self.got) < head + body:
                return
            whole, self.got = bytes(self.got[:head + body]), self.got[head + body:]
            self._handle(whole, end, head)

    def _handle(self, whole, end, head):
        kind, f, args = whole[1], {}, None
        try:
            serial, rows = unpack("ua(yv)", whole[:head], end, 8)
            f = {k: v for k, (sig, v) in rows if sig == FIELDS.get(k)}
            args = unpack(f.get(8, ""), whole[head:], end)
        except ValueError:
            if not f:
                return
        path, iface, member, sender = (f.get(k, "") for k in (1, 2, 3, 7))
        if kind in (2, 3) and f.get(5) in self.waiting:
            self.waiting[f[5]] = (f.get(4, "error") if kind == 3 else "" if args is not None else ERROR + "InconsistentMessage", args)
        elif kind == 4:
            for do in [x[2] for x in self.ears if x[:2] == (iface, member) and x[4] in (None, path) and (x[3] != DBUS or sender == DBUS)]:
                try:
                    do(*args)
                except (TypeError, ValueError, LookupError):     # anybody can send one that is not as it should
                    pass
        elif kind == 1:
            back, send = {5: serial, 6: sender}, (lambda *_: None) if whole[2] & 1 else self.send
            try:
                takes, gives, do = next((x[0][member] for name, x in self.objects.get(path, {}).items() if iface in ("", name) and member in x[0]), (None, "", None))
                if not do or args is None or takes != f.get(8, ""):
                    raise BusError(ERROR + ("InvalidArgs" if do else "UnknownMethod"), f"{path} {iface}.{member}")
                send(2, back, gives, do(*args) or [])
            except ConnectionError:
                raise
            except Exception as e:     # it is told to who asked, and this goes on
                why = f"{type(e).__name__}: {e}"[:300].replace("\0", "").encode("ascii", "backslashreplace").decode()
                send(3, {4: e.args[0] if isinstance(e, BusError) else ERROR + "Failed", **back}, "s", [why])

    def listen(self, iface, member, do, sender=None, path=None, arg0=None):
        """Calls do(*arguments) each time that signal comes."""
        rule = {"type": "signal", "interface": iface, "member": member, "sender": sender, "path": path, "arg0": arg0}
        self.call("AddMatch", "s", [",".join(f"{k}='{v}'" for k, v in rule.items() if v)])
        self.ears.append((iface, member, do, sender, path))

    emit = lambda self, path, iface, member, sig="", args=(): self.send(4, {1: path, 2: iface, 3: member}, sig, args)

    def export(self, path, iface, methods, props=None, signals=None):
        """methods: {name: (takes, gives, function → a list or None)}; props, only to be read: {name: (type, value or function)}; signals: {name: type}."""
        mine = self.objects.setdefault(path, {})
        now = lambda name: {k: (sig, v() if callable(v) else v) for k, (sig, v) in mine[name][1].items()}
        mine[iface] = (methods, props or {}, signals or {})
        mine[DBUS + ".Properties"] = ({"Get": ("ss", "v", lambda i, name: [now(i)[name]]), "GetAll": ("s", "a{sv}", lambda i: [now(i)])}, {}, {})
        mine[DBUS + ".Introspectable"] = ({"Introspect": ("", "s", lambda: [self._describe(mine)])}, {}, {})

    def _describe(self, mine):
        """What an object has, in the XML that D-Bus uses for it."""
        out, arg = "<node>", lambda sig, way="out": "".join(f"<arg type='{x}' direction='{way}'/>" for x in split(sig))
        for name, (methods, props, signals) in mine.items():
            out += f"<interface name='{name}'>" + "".join(f"<method name='{m}'>{arg(x[0], 'in')}{arg(x[1])}</method>" for m, x in methods.items())
            out += "".join(f"<property name='{k}' type='{x[0]}' access='read'/>" for k, x in props.items())
            out += "".join(f"<signal name='{m}'>{arg(x)}</signal>" for m, x in signals.items()) + "</interface>"
        return out + "</node>"
