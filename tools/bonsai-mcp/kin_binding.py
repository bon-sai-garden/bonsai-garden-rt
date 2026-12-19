# ---
# id: 01MA4RXBQ068NX5WH6RB83S75N
# title: kin_binding.py — which harness a connection belongs to, and which kin that harness is bound to (D1 to D5)
# type: script
# tended-by: baisai
# created: 2026-12-18
# updated: 2026-12-18
# copyright: © 2026 Bonsai Garden · bon-sai.garden
# ---
"""
kin_binding.py — the security rulings of 18 Dec 2026 (01MA4J7ECF8F3VTV2BXKV84VC2 section 7, 01MA4RQ66AS5TFT5Q6V225SFP8),
as code the daemon calls. Nothing here reads a token, a header, a file a caller wrote or an environment variable a
caller set, to decide who calls: only kernel facts about the connection's peer, and the daemon's own records.

    D1  the daemon serves a unix socket (server.py); here, the peer's uid and pid off that socket (LOCAL_PEERCRED,
        LOCAL_PEERPID), taken once, when the connection is made.
    D2  a session is a harness process: the nearest ancestor of the peer that is a `claude` binary passing the pinned
        code requirement, by pid and start time. No harness, or a harness under another harness: no session.
    D3  the binding comes from a hook (bind(<kin plugin>:<slug>)); the first one wins, a different one later marks
        the session rebound and no kin reads for the rest of the session. Until the hooks are watched (an install), the daemon
        is configured not to rely on them, and the first bonsai_session_start binds instead, graded (asserted).
    D4  every request: the peer's uid is ours, its pid still has the start time it had at connect, it is not
        sandboxed (sandbox_check, failing closed), its harness is alive with the same start time. Then the binding.
    D5  the grade: "(harness-bound; sandbox per settings)" only when D1 to D4 hold, the binding came from a hook the
        daemon relies on, and every settings level shows the sandbox on with its escape closed; else "(asserted)".

What this does not make true. The binding says which kin skill a harness's hook saw first, not who chose the skill: a typed
/<slug>, a model's own Skill call and a session started by another session look the same. The settings half of the
grade is a reading of files, not proof. Without the sandbox on, a seat's own Bash shares its harness and is that seat
to the daemon (K13, recorded). `sandbox_check` is a private libSystem call: a kernel fact this relies on, watched by
a canary row before every test run.

The kernel is reached through `Facts`. A test passes its own Facts; the shipped code has no other injection point.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import fnmatch
import json
import os
import socket
import struct
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path

HARNESS_NAME = "claude"
HARNESS_REQUIREMENT = (
    '=anchor apple generic and identifier "com.anthropic.claude-code" '
    'and certificate leaf[subject.OU] = "Q6L2SF6YDW"'
)
KIN_PLUGINS = ("bon-sai-team",)  # a kin skill is <one of these>:<slug>, or a kin's own plugin, <slug>:<slug>
MAX_ANCESTRY = 64
ASSERTED = "(asserted)"
HARNESS_BOUND = "(harness-bound; sandbox per settings)"  # never bare: the second half is a reading of files (S7)
REBOUND = "\x00rebound"

SOL_LOCAL, LOCAL_PEERCRED, LOCAL_PEERPID = 0, 0x001, 0x002
PROC_PIDTBSDINFO, PROC_PIDVNODEPATHINFO = 3, 9


@dataclass(frozen=True)
class Proc:
    pid: int
    ppid: int
    start: int  # microseconds since the epoch, as the kernel keeps it
    uid: int
    exe: str


@dataclass(frozen=True)
class Peer:
    """What the connection was, when it was made. `why` is set when even that could not be read."""

    uid: int | None
    pid: int | None
    start: int | None
    why: str = ""


@dataclass(frozen=True)
class Verdict:
    ok: bool
    why: str = ""
    harness: tuple[int, int] | None = None  # (pid, start) of the session's harness
    cwd: str | None = None


class Facts:
    """The real kernel. Every method answers or raises; none guesses."""

    def __init__(self) -> None:
        self._libproc = ctypes.CDLL(ctypes.util.find_library("proc") or "/usr/lib/libproc.dylib", use_errno=True)
        self._libsys = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
        self._codesign: dict[tuple[int, int], bool] = {}
        self._lock = threading.Lock()

    def peer(self, sock: socket.socket) -> tuple[int, int]:
        cred = sock.getsockopt(SOL_LOCAL, LOCAL_PEERCRED, 76)  # struct xucred: version, uid, ngroups, groups[16]
        version, uid = struct.unpack_from("=II", cred, 0)
        if version != 0:
            raise OSError(f"xucred version {version}")
        pid = struct.unpack("=i", sock.getsockopt(SOL_LOCAL, LOCAL_PEERPID, 4))[0]
        return uid, pid

    def proc(self, pid: int) -> Proc | None:
        buf = ctypes.create_string_buffer(136)  # struct proc_bsdinfo
        n = self._libproc.proc_pidinfo(ctypes.c_int(pid), PROC_PIDTBSDINFO, ctypes.c_uint64(0), buf, 136)
        if n != 136:
            return None
        raw = buf.raw
        rpid, ppid, uid = struct.unpack_from("=III", raw, 12)
        if rpid != pid:
            return None
        sec, usec = struct.unpack_from("=QQ", raw, 120)
        path = ctypes.create_string_buffer(4096)
        exe = path.value.decode("utf-8", "replace") if self._libproc.proc_pidpath(pid, path, 4096) > 0 else ""
        return Proc(pid=pid, ppid=ppid, start=sec * 1_000_000 + usec, uid=uid, exe=exe)

    def sandboxed(self, pid: int) -> bool:
        f = self._libsys.sandbox_check  # a missing symbol raises AttributeError: the caller fails closed
        f.restype, f.argtypes = ctypes.c_int, [ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
        r = f(pid, None, 0)
        if r < 0:
            raise OSError(f"sandbox_check({pid}) answered {r}")
        return r != 0

    def harness_ok(self, p: Proc) -> bool:
        """The running process satisfies the pinned code requirement (codesign by pid; cached per pid and start)."""
        key = (p.pid, p.start)
        with self._lock:
            if key in self._codesign:
                return self._codesign[key]
        r = subprocess.run(
            ["/usr/bin/codesign", "--verify", "-R", HARNESS_REQUIREMENT, str(p.pid)],
            capture_output=True,
            timeout=10,
            env={"PATH": "/usr/bin:/bin"},
        )
        ok = r.returncode == 0
        with self._lock:
            self._codesign[key] = ok
        return ok

    def cwd(self, pid: int) -> str | None:
        size = 2 * (152 + 1024)  # struct proc_vnodepathinfo: cdir then rdir, each vnode_info + path
        buf = ctypes.create_string_buffer(size)
        n = self._libproc.proc_pidinfo(ctypes.c_int(pid), PROC_PIDVNODEPATHINFO, ctypes.c_uint64(0), buf, size)
        if n != size:
            return None
        return buf.raw[152 : 152 + 1024].split(b"\x00", 1)[0].decode("utf-8", "replace") or None


@dataclass
class Binder:
    facts: Facts
    my_uid: int = field(default_factory=os.getuid)
    hooks_relied_on: bool = False  # D3 is relied on only once the hooks are watched (an install, after he is home)
    bindings: dict = field(default_factory=dict)  # (pid, start) of a harness -> slug, or REBOUND
    sources: dict = field(default_factory=dict)  # (pid, start) -> "hook" | "session_start"
    lock: threading.Lock = field(default_factory=threading.Lock)

    # -- D1: at connect ----------------------------------------------------------------------------------------------
    def connect(self, sock) -> Peer:
        try:
            uid, pid = self.facts.peer(sock)
            p = self.facts.proc(pid)
            if p is None:
                return Peer(uid, pid, None, "the peer's process could not be read")
            return Peer(uid, pid, p.start)
        except Exception as e:  # noqa: BLE001 — any failure reading the peer is a refusal, said
            return Peer(None, None, None, f"the peer could not be read ({type(e).__name__})")

    # -- D2 + D4: every request --------------------------------------------------------------------------------------
    def check(self, peer: Peer | None) -> Verdict:
        if peer is None:
            return Verdict(False, "no peer: not a unix-socket connection")
        if peer.why:
            return Verdict(False, peer.why)
        if peer.uid != self.my_uid:  # K1
            return Verdict(False, f"the peer's uid {peer.uid} is not this daemon's")
        p = self.facts.proc(peer.pid)
        if p is None or p.start != peer.start:  # S3, K7: the pid is gone or now another process
            return Verdict(False, "the peer's pid no longer has the start time it connected with")
        try:  # S1, S2: fails closed
            if self.facts.sandboxed(peer.pid):
                return Verdict(False, "the peer is sandboxed")
        except Exception as e:  # noqa: BLE001
            return Verdict(False, f"sandbox_check could not answer ({type(e).__name__}); taken as sandboxed")
        return self._harness_of(p)

    def _harness_of(self, p: Proc) -> Verdict:
        # The whole ancestry is read, to launchd, or there is no session: a walk that stops early has not looked for a
        # harness above the one it found (the security read of b9063c2, must 2).
        found: Proc | None = None
        cur: Proc = p
        for _ in range(MAX_ANCESTRY):
            if os.path.basename(cur.exe) == HARNESS_NAME and self.facts.harness_ok(cur):
                if found is not None:  # K4: a harness under another harness is no session
                    return Verdict(False, "a harness under another harness: no session")
                found = cur
            if cur.ppid <= 1:
                break  # the ancestry is read to its root
            nxt = self.facts.proc(cur.ppid)
            if nxt is None:  # M2: an ancestor that cannot be read
                return Verdict(False, f"ancestor {cur.ppid} could not be read: the ancestry is not known to its root, no session")
            cur = nxt
        else:  # M2: deeper than the walk reads
            return Verdict(False, f"the ancestry is deeper than {MAX_ANCESTRY}: not read to its root, no session")
        if found is None:  # K3, K9
            return Verdict(False, "no harness above the peer: open scope only")
        return Verdict(True, harness=(found.pid, found.start), cwd=self.facts.cwd(found.pid))

    # -- D3 ----------------------------------------------------------------------------------------------------------
    def bound(self, harness) -> str | None:
        with self.lock:
            s = self.bindings.get(harness)
        return None if s in (None, REBOUND) else s

    def is_rebound(self, harness) -> bool:
        with self.lock:
            return self.bindings.get(harness) == REBOUND

    def _bind(self, harness, slug: str, source: str) -> tuple[bool, str]:
        with self.lock:
            cur = self.bindings.get(harness)
            if cur == REBOUND:
                return False, "this session was rebound: no kin reads for the rest of the session"
            if cur is None:
                self.bindings[harness], self.sources[harness] = slug, source
                return True, f"bound to {slug} ({source})"
            if cur == slug:
                return True, f"already bound to {slug}"
            self.bindings[harness] = REBOUND  # K5: first wins, and a second name ends kin reads for the session
            return False, f"this session is bound to {cur}; {slug} refused, and the session is now marked rebound"

    def bind_from_hook(self, harness, skill: str, kin_ok) -> tuple[bool, str]:
        slug = skill_slug(skill, kin_ok)
        if slug is None:  # K8
            return False, f"{skill!r} is not a kin skill of this garden"
        return self._bind(harness, slug, "hook")

    def bind_from_session_start(self, harness, slug: str) -> tuple[bool, str]:
        """Until the hooks are relied on, the first session_start binds (asserted). After, session_start only has to agree."""
        cur = self.bound(harness)
        if self.is_rebound(harness):
            return False, "this session was rebound: no kin reads for the rest of the session"
        if cur is not None:
            return (True, f"bound to {cur}") if cur == slug else (False, f"this session is bound to {cur}, not {slug}")
        if self.hooks_relied_on:
            return False, "no kin skill has bound this session; session_start does not bind"
        return self._bind(harness, slug, "session_start")

    # -- D5 ----------------------------------------------------------------------------------------------------------
    def grade(self, verdict: Verdict, settings_ok: bool) -> str:
        if not verdict.ok or verdict.harness is None:
            return ASSERTED
        with self.lock:
            source = self.sources.get(verdict.harness)
        if self.hooks_relied_on and source == "hook" and settings_ok:
            return HARNESS_BOUND
        return ASSERTED


def skill_slug(skill: str, kin_ok) -> str | None:
    """`bon-sai-team:<slug>` or `<slug>:<slug>`, where kin_ok(slug) says the slug is a kin of this garden."""
    if not isinstance(skill, str) or skill.count(":") != 1:
        return None
    plugin, slug = skill.strip().split(":")
    if plugin not in KIN_PLUGINS and plugin != slug:
        return None
    return slug if slug and kin_ok(slug) else None


def kin_reader(entry: dict | None, gardener: str | None, lookup=None, _seen: tuple = ()) -> bool:
    """A slug a session may be bound to: an active kin of the registry, never a person. An entry that names a principal,
    of whatever type (the security read of b9063c2, must 3), is a reader only when that principal is this garden's gardener
    or is a reader kin of this garden in their own right (`lookup(slug)` gives the entry): a scout whose principal is the gardener's companion reads;
    another person's companion, or a shin whose principal is someone else, does not. A companion names one or is none.
    An unknown gardener reads no one who names a principal."""
    if not isinstance(entry, dict) or entry.get("status", "active") != "active":
        return False
    t = entry.get("type")
    if t not in ("sai", "shin", "scout-shin", "guardian", "companion-shin"):
        return False
    pr = entry.get("principal")
    if t == "companion-shin" and not pr:
        return False
    if not pr:
        return True
    if not gardener:
        return False
    if pr == gardener:
        return True
    if lookup is None or pr in _seen or len(_seen) >= 8:
        return False
    return kin_reader(lookup(pr), gardener, lookup, (*_seen, entry.get("slug"), pr))


# -- D5: the settings half, read and named as configuration ---------------------------------------------------------
def settings_levels(cwd: str | None, home: str) -> list[Path]:
    """Every level the harness reads for a session in cwd, in the order Claude Code documents (managed first)."""
    levels = [Path("/Library/Application Support/ClaudeCode/managed-settings.json"), Path(home) / ".claude/settings.json"]
    if cwd:
        levels += [Path(cwd) / ".claude/settings.json", Path(cwd) / ".claude/settings.local.json"]
    return levels


def _covers(rule_path: str, target: str, home: str) -> bool:
    p = rule_path.strip()
    if p.startswith("//"):
        p = p[1:]
    elif p.startswith("~/"):
        p = home + p[1:]
    if not p.startswith("/"):
        return False  # a relative rule is the project's; a protected path is named absolutely or not at all
    if p.endswith("/**") and (target == p[:-3] or target.startswith(p[:-2])):  # a directory's rule covers it and all below
        return True
    return target == p or fnmatch.fnmatch(target, p)


def settings_ok(levels: list[Path], socket_path: str, protected: list[str], home: str, cwd: str | None) -> tuple[bool, str]:
    """True only when, read from every level: the sandbox is on, allowUnsandboxedCommands is false, the daemon's
    socket is not allowed, Edit and Write are denied on every protected path, and none of those paths is inside the
    session's own write scope. A level that exists and cannot be read fails it (S5); a missing level sets nothing."""
    enabled = unsandboxed = None
    sockets: list[str] = []
    deny: list[str] = []
    writable: list[str] = [cwd] if cwd else []
    for lvl in levels:
        if not lvl.exists():
            continue
        try:
            d = json.loads(lvl.read_text("utf-8"))
        except (OSError, ValueError) as e:
            return False, f"{lvl} could not be read ({type(e).__name__})"
        if not isinstance(d, dict):
            return False, f"{lvl} is not a settings object"
        sb = d.get("sandbox") or {}
        if not isinstance(sb, dict):
            return False, f"{lvl}: sandbox is not an object"
        if "enabled" in sb:
            if sb["enabled"] is not True:  # S4: any level that turns it off fails it, whatever the precedence
                return False, f"{lvl} turns the sandbox off"
            enabled = True
        if "allowUnsandboxedCommands" in sb:
            if sb["allowUnsandboxedCommands"] is not False:
                return False, f"{lvl} allows unsandboxed commands"
            unsandboxed = False
        net = sb.get("network") or {}
        sockets += [str(s) for s in (net.get("allowUnixSockets") or [])]
        fs = sb.get("filesystem") or {}
        writable += [str(s) for s in (fs.get("allowWrite") or [])]
        deny += [str(r) for r in ((d.get("permissions") or {}).get("deny") or [])]
    if enabled is not True:
        return False, "no level turns the sandbox on"
    if unsandboxed is not False:
        return False, "no level sets allowUnsandboxedCommands to false"
    for s in sockets:
        if _covers(s, socket_path, home) or os.path.dirname(socket_path).startswith(s.rstrip("/")):
            return False, f"the daemon's socket is allowed ({s})"
    for target in protected:
        for verb in ("Edit", "Write"):
            if not any(r.startswith(f"{verb}(") and r.endswith(")") and _covers(r[len(verb) + 1 : -1], target, home) for r in deny):
                return False, f"{verb} is not denied on {target}"
        for w in writable:
            w2 = w.replace("~", home, 1) if w.startswith("~") else w
            if w2 and (target == w2 or target.startswith(w2.rstrip("/") + "/")):
                return False, f"{target} is inside the session's write scope ({w})"
    return True, "every level read: sandbox on, escape closed, socket not allowed, code and settings denied to Edit and Write"
