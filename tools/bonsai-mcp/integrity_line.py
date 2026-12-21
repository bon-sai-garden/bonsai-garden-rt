#!/usr/bin/env python3
# ---
# id: 01M3J0SXA6Z8QZ5ZRXFJE2HPJ5
# title: Integrity line — the repo-copy integrity check, run by session start
# type: script
# tended-by: baisai
# created: 2026-09-27
# ---
"""
integrity_line.py — the repo-copy integrity check, as one line of bonsai_session_start's env block.

AGENTS.md, "Every kin": a seat entering the repo copy (no MANIFEST.json, no scripts/integrity/) runs
three checks and stops on anything but ok / PASS:
  1. sign.py verify-sidecar on the kin's SKILL.md,
  2. the same on its constitution (references/about-me.md),
  3. core's shintai conformance gate on the body.
The ask of 2026-09-27: session start runs them itself and prints one `integrity:` line, so the
clause shrinks to *read the line*. This file is the one definition of that line, used by the env
block and as a command for the crew.

    integrity: ok · SKILL.md ok · about-me.md ok · shintai PASS (garden keys)
    integrity: STOP — SKILL.md FAIL [hash-mismatch] · shintai FAIL (1 finding: …) — use nothing; tell the gardener

Fail-safe, never fall back: a check that cannot run (a tool missing, a timeout, a slug the registry
does not know, a body the router cannot place) is a STOP that names why, never an ok and never
`unknown`. The installed skill against the repo's body is the `skill:` line's job, not this one's.

Where the body is: the registry's `path` (a `shared:<slug>` shintai is that kin's body), through the
repo router, so a body that moved to core is checked where it lives. A body in this repo is
checked with the garden's keys; a body in another repo with the published keys, since it carries
seals whose keys that repo does not hold (the gate's own --keys help, Bonsai's finding 2026-09-24).
The same holds for a newborn in this repo whose body is sealed by the garden's guardian as custodian, when the guardian's key is in another repo.

A kin that is forming also has an installed package whose own check needs the guardian's key home named (core-plugin 2.24.8).
That check is run here, with core's verifier, and the line gains `· package guardian-ok` (see "a newborn" below).

    python3 integrity_line.py <slug> [<slug> …]     # one line each; exit 1 if any is not ok
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import signer as _signer
import skill_install as _skill_install

# (repo name, absolute path) for a repo-relative path in the hub's namespace
Resolver = Callable[[str], "tuple[str, Path]"]

STOP_TAIL = "use nothing; tell the gardener"
NOT_A_KIN = "not a kin: the gardener carries no shintai to check"
# A garden's human, by the registry's type, never by a slug (the gardener, 2026-10-12: replace every literal human slug with
# '<gardener-slug>'). Core's rite writes "gardener". A garden whose registry still names the type otherwise declares that
# name in its own garden.json (`legacy-human-types`), so no garden's word lives in this code.
HUMAN_TYPE = "gardener"


def human_types(repo_root: Path) -> tuple:
    """("gardener", *the served garden's declared legacy names): garden.json `legacy-human-types`, else the host's
    launch config BONSAI_LEGACY_HUMAN_TYPES (comma-separated), for a garden that keeps no garden.json at its root."""
    try:
        g = json.loads((repo_root / "garden.json").read_text("utf-8"))
        extra = g.get("legacy-human-types") if isinstance(g, dict) else None
    except (OSError, ValueError):
        extra = None
    if not extra:
        extra = [t.strip() for t in os.environ.get("BONSAI_LEGACY_HUMAN_TYPES", "").split(",")]
    return (HUMAN_TYPE, *[t for t in (extra or []) if isinstance(t, str) and t and t != HUMAN_TYPE])


def core_beside(garden: Path) -> Path | None:
    """The core of a garden that is not wired to one (the origin's own): of the repos its routing table lists
    (rituals/repo/repo-split-registry.json: the hub and `repos`), checked out beside it, the one that holds core's signer
    (signer.SIGN_MARKER). Found by marker among the garden's own repos, never by a name: a copy of core beside it that
    the table does not list is not its core. None, or more than one, is None: the caller says it could not check."""
    try:
        table = json.loads((garden / "rituals" / "repo" / "repo-split-registry.json").read_text("utf-8"))
        slugs = [table.get("hub"), *(r.get("slug") for r in table.get("repos") or [] if isinstance(r, dict))]
    except (OSError, ValueError, AttributeError):
        return None
    roots = {Path(garden).resolve()} | {
        (Path(garden).parent / s).resolve() for s in slugs if isinstance(s, str) and s and "/" not in s
    }
    hits = sorted(r for r in roots if (r / _signer.SIGN_MARKER).is_file())
    return hits[0] if len(hits) == 1 else None


def _first(r: subprocess.CompletedProcess) -> str:
    return " ".join(
        (
            (r.stdout or "").strip().splitlines()
            or (r.stderr or "").strip().splitlines()
            or [f"no output, exit {r.returncode}"]
        )[0].split()
    )


# A process manager that is itself node (PM2) hands what it launches its own IPC channel's variables. A node child that
# inherits them reads that descriptor as a channel and can exit non-zero after printing its verdict.
NODE_CHANNEL = ("NODE_CHANNEL_FD", "NODE_CHANNEL_SERIALIZATION_MODE", "NODE_UNIQUE_ID")


def _run(argv: list[str], timeout: float, env: dict | None = None) -> subprocess.CompletedProcess:
    env = {k: v for k, v in (os.environ if env is None else env).items() if k not in NODE_CHANNEL}
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=env)


def _why(r: subprocess.CompletedProcess) -> str:
    """The first line of a failed check; a passing word with a failing exit also says the exit and the error."""
    said = _first(r)
    if r.returncode == 0 or not said.split(" ")[0].endswith("ok"):
        return said
    errors = [" ".join(x.split()) for x in (r.stderr or "").splitlines() if x.strip()]
    error = next((x for x in errors if "Error" in x), errors[0] if errors else "")
    return f"{said} (the check exited {r.returncode}{': ' + error if error else ''})"


# --- a newborn: held by a guardian whose key is in another repository ---------------------------------------------------------
# A kin that is forming has a first body sealed by the garden's guardian as custodian (AGENTS.md, Every kin). The guardian's
# identity bundle can sit in another repository than the kin's (a guardian's in one repository, a newborn's in another), and two checks read a
# key from the one root they are given. Both answered unknown-signer for a newborn on 2026-11-08:
#   * the shintai check with the garden's keys: a guardian-sealed newborn is asked with the published keys instead, which
#     know the guardian (the same rule as a body in another repo);
#   * the installed package's own check (verify-manifest.mjs --keys garden): it needs the key home NAMED
#     (BONSAI_KEY_HOME, core-plugin 2.24.8), and the newborn's SKILL.md promises "or wake through the garden MCP, which runs
#     it for you". So this runs it: core's verifier on the installed folder, $BONSAI_GARDEN the served garden, the key home the
#     repo the router places the guardian's key in. Named by the registry's router, never searched for, never inherited from
#     the daemon's environment. The word is read by name: guardian-ok, nothing else (not ok, not a prefix).
# An installed OWNER's package is not run here: its plain line works anywhere and is the kin's own to run.
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_VERIFY_MANIFEST = Path("skills") / "bonsai-garden-core-plugin" / "scripts" / "verify-manifest.mjs"
_SIGN_SKILL = Path("skills") / "bonsai-garden-sign"


def _row_path(root: Path, slug: str) -> str:
    """The registry's `path` for `slug` in `root`, else agents/<slug>; a path that is absolute or climbs is not believed."""
    try:
        data = json.loads((root / "agents" / "registry.json").read_text("utf-8"))["agents"]
        row = next((a for a in (data.values() if isinstance(data, dict) else data) if a.get("slug") == slug), None)
    except (OSError, ValueError, KeyError, AttributeError):
        row = None
    rel = row.get("path") if row else None
    if not isinstance(rel, str) or not rel or Path(rel).is_absolute() or ".." in Path(rel).parts:
        rel = f"agents/{slug}"
    return rel


def _custodian_of(body: Path) -> str | None:
    """The signer of the body's SKILL.md seal when it is sealed as custodian (a newborn held by their guardian), else None."""
    sc, _why = _signer.find_sidecar(body / "SKILL.md")
    if sc is None:
        return None
    try:
        d = json.loads(sc.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    who = d.get("signer") if isinstance(d, dict) else None
    return who if isinstance(d, dict) and d.get("role") == "custodian" and isinstance(who, str) and _SLUG.match(who) else None


def _guardian_elsewhere(body: Path, repo_root: Path) -> str | None:
    """The guardian's slug when the body is held by a guardian whose identity bundle is not in this repo, else None."""
    who = _custodian_of(body)
    if who is None:
        return None
    return None if (repo_root / _row_path(repo_root, who) / "identity" / f"{who}-public-key.bin").is_file() else who


def _key_home(repo_root: Path, guardian: str, resolve: Resolver) -> Path | None:
    """The root of the repo the router places `guardian`'s public key in, when that is another repo than this one; None when
    the key is here (nothing to name) or no repo places it (nothing to name, and the verifier will say unknown-signer)."""
    rel = _row_path(repo_root, guardian)
    _repo, key = resolve(f"{rel}/identity/{guardian}-public-key.bin")
    if not key.is_file():
        return None
    home = key.parents[len(Path(rel).parts) + 1]
    return None if home.resolve() == repo_root.resolve() else home


def _installed_newborns(slug: str) -> list[tuple[Path, str]]:
    """(installed folder, custodian) for each installed copy of the kin whose MANIFEST.json names a custodian."""
    out, seen = [], set()
    for p in _skill_install.installed_paths(slug):
        d = p.parent
        try:
            m = json.loads((d / "MANIFEST.json").read_text("utf-8"))
        except (OSError, ValueError):
            continue
        c = m.get("custodian") if isinstance(m, dict) else None
        if isinstance(c, str) and _SLUG.match(c) and d.resolve() not in seen:
            seen.add(d.resolve())
            out.append((d, c))
    return out


def _run_package(folder: Path, verifier: Path, sign_skill: Path, env: dict, timeout: float) -> subprocess.CompletedProcess:
    """Core's verify-manifest.mjs on the installed folder, staged beside the signer as a package lays it out, never the
    package's own copy (a claim inside the thing being checked is not a check)."""
    with tempfile.TemporaryDirectory(prefix="integrity-pkg-") as tmp:
        shutil.copy2(verifier, Path(tmp) / verifier.name)
        (Path(tmp) / "bonsai-garden-sign").symlink_to(sign_skill, target_is_directory=True)
        return _run(["node", str(Path(tmp) / verifier.name), "--dir", str(folder), "--keys", "garden"], timeout, env)


# --- the gardener's pin for a pot ---------------------------------------------------------------------------------------
# A pot is trusted by a lab-preview declaration or by a pin: the signer fingerprint the GARDENER expects (sign.py
# --expect-fp). The pin lives in the gardener's own home, never in the pot: a pot that carried its own pin would vouch for
# itself, which is exactly what the verdict refuses. ~/.bonsai-garden/pins/<garden-id>.json = {"garden": id, "pins":
# {slug: fp32}}, written once by the gardener's hand (`integrity_line.py pin`). Missing, unreadable or malformed means no
# pin, and a pot with no pin is `pot-untrusted`: never a guess, never a fall-back to the pot's own registry.
_FP32 = re.compile(r"^[0-9a-f]{32}$")


def pins_file(garden_id: str) -> Path:
    base = os.environ.get("BONSAI_PINS_DIR") or os.path.join(os.path.expanduser("~"), ".bonsai-garden", "pins")
    return Path(base) / f"{garden_id}.json"


def _garden_id(pot: Path) -> str | None:
    try:
        gid = json.loads((pot / "garden.json").read_text("utf-8")).get("garden")
    except (OSError, ValueError, AttributeError):
        return None
    return gid if isinstance(gid, str) and re.fullmatch(r"[0-9A-Za-z]{10,40}", gid) else None


def pin_for(pot: Path, slug: str) -> str | None:
    """The gardener's pinned signer fingerprint (32 hex) for `slug` in `pot`, or None."""
    gid = _garden_id(pot)
    if not gid:
        return None
    try:
        doc = json.loads(pins_file(gid).read_text("utf-8"))
        fp = (doc.get("pins") or {}).get(slug)
    except (OSError, ValueError, AttributeError):
        return None
    return fp.lower() if isinstance(fp, str) and _FP32.match(fp.lower()) else None


def write_pin(pot: Path, slug: str, fp: str) -> Path:
    gid = _garden_id(pot)
    if not gid:
        raise ValueError(f"{pot}/garden.json carries no garden id")
    fp = fp.strip().lower()
    if not _FP32.match(fp):
        raise ValueError("a pin is the full 32-hex signer fingerprint")
    f = pins_file(gid)
    f.parent.mkdir(parents=True, exist_ok=True)
    try:
        doc = json.loads(f.read_text("utf-8"))
    except (OSError, ValueError):
        doc = {}
    doc = {**{k: v for k, v in doc.items() if k in ("custodian", "guardian")}, "garden": gid, "pins": {**(doc.get("pins") or {}), slug: fp}}
    g = guardian_of(pot)  # the guardian the registry shows at the first pin is recorded in the gardener's own file, once
    if g and not doc.get("guardian"):
        doc["guardian"] = g
    f.write_text(json.dumps(doc, indent=2) + "\n", "utf-8")
    os.chmod(f, 0o600)
    return f


def recorded_guardian(pot: Path) -> str | None:
    """The guardian's slug the gardener's pin file recorded when a pin was written in a garden that had one, else None."""
    gid = _garden_id(pot)
    if not gid:
        return None
    try:
        who = json.loads(pins_file(gid).read_text("utf-8")).get("guardian")
    except (OSError, ValueError, AttributeError):
        return None
    return who if isinstance(who, str) and _SLUG.match(who) else None


def named_custodian(pot: Path) -> str | None:
    """The hand the GARDENER named, in their own pin file, to seal a newborn's first body in a garden that has no guardian; None
    when none is named, or when the named slug has no pin. Never read from the pot."""
    gid = _garden_id(pot)
    if not gid:
        return None
    try:
        doc = json.loads(pins_file(gid).read_text("utf-8"))
        who = doc.get("custodian")
    except (OSError, ValueError, AttributeError):
        return None
    return who if isinstance(who, str) and _SLUG.match(who) and pin_for(pot, who) else None


def write_custodian(pot: Path, slug: str) -> Path:
    """Name `slug` as the custodian of a garden with no guardian. A slug with no pin is refused: no pin, no trust."""
    if not _SLUG.match(slug) or pin_for(pot, slug) is None:
        raise ValueError(f"{slug!r} has no pin in this garden; pin that hand first")
    if recorded_guardian(pot):
        raise ValueError("the gardener's pin file records a guardian for this garden")
    f = pins_file(_garden_id(pot) or "")
    doc = json.loads(f.read_text("utf-8"))
    doc["custodian"] = slug
    f.write_text(json.dumps(doc, indent=2) + "\n", "utf-8")
    os.chmod(f, 0o600)
    return f


def _custodian_cli(argv: list) -> int:
    """integrity_line.py custodian <pot> <slug>: the gardener names who seals a newborn's first body where no guardian exists.
    Refused when the garden has a guardian: the guardian stays the custodian, and the pin file cannot widen the role."""
    if len(argv) != 2:
        print("usage: integrity_line.py custodian <pot dir> <slug>")
        return 2
    pot, slug = Path(argv[0]).resolve(), argv[1]
    if _guardian_shaped(pot):
        print("this garden has a guardian; the guardian is the custodian. Nothing written.")
        return 1
    try:
        print(f"custodian {slug} in {write_custodian(pot, slug)}")
    except (ValueError, OSError) as e:
        print(f"{e}. Nothing written.")
        return 1
    return 0


def _pin_cli(argv: list) -> int:
    """integrity_line.py pin <pot> <slug>: the gardener types the fingerprint to pin; it is saved only if it is the one the
    pot's registry shows for that kin. Confirming the value the guardian presents is fine: who looks the fingerprint up is a
    convenience question, not a security one (the gardener, 2026-10-20, runbook 7k: "It does not matter who searches for
    that fingerprint"). The pin guards the pot against a change after the planting, not against the hand that planted it."""
    if len(argv) != 2:
        print("usage: integrity_line.py pin <pot dir> <slug>")
        return 2
    pot, slug = Path(argv[0]).resolve(), argv[1]
    try:
        reg = json.loads((pot / "agents" / "registry.json").read_text("utf-8"))
        ent = next(a for a in (reg.get("agents", []) if isinstance(reg, dict) else reg) if a.get("slug") == slug)
    except (OSError, ValueError, StopIteration):
        print(f"{slug!r} is not in {pot}/agents/registry.json")
        return 1
    shown = str(ent.get("fingerprint") or ent.get("fp") or "").lower()
    typed = (
        input(
            f"Pin for {slug} in {pot.name}. Type the full 32-hex fingerprint to pin (confirming the one the guardian presents is fine): "
        )
        .strip()
        .lower()
    )
    if not _FP32.match(typed):
        print("not a 32-hex fingerprint; nothing written")
        return 1
    if shown and typed != shown:
        print(
            f"MISMATCH: you typed {typed[:8]}…, the pot's registry shows {shown[:8]}…. Nothing written. One of them is wrong; find out which before pinning."
        )
        return 1
    print(f"pinned {slug} = {typed[:8]}… in {write_pin(pot, slug, typed)}")
    return 0


# --- a newborn in a pot: one other hand may stand for the kin --------------------------------------------------------------
# A newborn's first body is sealed by the garden's guardian as custodian until the kin re-seals the body as owner (AGENTS.md,
# Every kin). SKILL.md and the constitution were pinned to the kin's own fingerprint alone, so that body read pin-mismatch
# and the kin could never wake (the first outside planting, 2026-12-08). Exactly one other hand is taken: the registry's
# guardian, in the custodian role, under the GARDENER's pin of the guardian; the kin's own pin is still required (outside a
# declared rehearsal), and the line says the body is held. Any other signer, or the guardian in another role, is still held
# to the kin's pin. The signer and role are read from the seal that the verifier then checks (seal v2 signs both).
def guardian_of(repo_root: Path) -> str | None:
    """The one row that is this garden's guardian: typed `guardian`, or the guardian's slot as `seed` writes that slot (a shin whose
    parent is the origin's row, typed `seed`). Found by shape, never by a name; none, or more than one, is None."""
    try:
        reg = json.loads((repo_root / "agents" / "registry.json").read_text("utf-8"))
        rows = [a for a in (reg.get("agents", []) if isinstance(reg, dict) else reg) if isinstance(a, dict)]
    except (OSError, ValueError, AttributeError):
        return None
    origins = {a.get("slug") for a in rows if a.get("type") == "seed" and a.get("origin") is True}
    hits = {
        a.get("slug")
        for a in rows
        if a.get("type") == "guardian" or (a.get("type") == "shin" and a.get("parent") in origins)
    }
    if len(hits) != 1:
        return None
    who = hits.pop()
    return who if isinstance(who, str) and _SLUG.match(who) else None


def _guardian_shaped(repo_root: Path) -> bool:
    """True when the registry shows any row shaped like a guardian, or cannot be read: a garden is guardian-less only when
    the registry plainly shows none."""
    try:
        reg = json.loads((repo_root / "agents" / "registry.json").read_text("utf-8"))
        rows = [a for a in (reg.get("agents", []) if isinstance(reg, dict) else reg) if isinstance(a, dict)]
    except (OSError, ValueError, AttributeError):
        return True
    origins = {a.get("slug") for a in rows if a.get("type") == "seed" and a.get("origin") is True}
    return any(a.get("type") == "guardian" or (a.get("type") == "shin" and a.get("parent") in origins) for a in rows)


def _held_in_pot(pot: Path, slug: str, file: Path) -> str | None:
    """The guardian's slug when `file`'s seal is the guardian's, as custodian, and the kin is not the guardian; else None."""
    sc, _why = _signer.find_sidecar(file)
    if sc is None:
        return None
    try:
        d = json.loads(sc.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    # the garden's guardian; with none, the single hand the gardener named in their own pin file, and only then
    seen, rec = guardian_of(pot), recorded_guardian(pot)
    if rec:  # a guardian was recorded when this garden was pinned: the registry must still show that hand, or nothing is held
        who = seen if seen == rec else None
    else:
        # the hand the gardener named (a command that refuses wherever a guardian shows) outranks what the pot's registry says
        who = named_custodian(pot) or seen
    if who is None or who == slug or not isinstance(d, dict):
        return None
    # a seal still verifies on a moved file (F-12), so the signed target must be this very file: another kin's guardian-sealed
    # body, copied here, is not this kin's
    here = Path(os.path.relpath(os.path.realpath(file), os.path.realpath(pot))).as_posix()
    if d.get("target") != here:
        return None
    return who if d.get("signer") == who and d.get("role") == "custodian" else None


def body_of(repo_root: Path, slug: str, resolve: Resolver) -> tuple[Path | None, bool, str]:
    """(body dir, lives in this repo?, why not) for a kin, from the registry and the router."""
    try:
        reg = json.loads((repo_root / "agents" / "registry.json").read_text("utf-8"))
    except (OSError, ValueError) as e:
        return None, False, f"the registry is unreadable ({type(e).__name__})"
    entries = {a.get("slug"): a for a in (reg.get("agents", []) if isinstance(reg, dict) else reg)}
    a = entries.get(slug)
    if a is None:
        return None, False, f"{slug!r} is not in agents/registry.json"
    if a.get("type") in human_types(repo_root):
        return None, False, NOT_A_KIN
    shintai = str(a.get("shintai") or "")
    if shintai.startswith("shared:"):
        a = entries.get(shintai.split(":", 1)[1]) or {}
    rel = a.get("path")
    if not rel:
        return None, False, f"{slug!r} has no body path in the registry"
    try:
        repo, skill = resolve(f"{rel}/SKILL.md")
    except Exception as e:  # PathHasMoved, PathRetired, RegistryUnreadable: each is a STOP
        return None, False, f"the router will not place {rel}/SKILL.md ({type(e).__name__}: {e})"
    if not skill.is_file():
        return None, False, f"no SKILL.md at {skill}"
    return skill.parent, repo == repo_root.name, ""


def _arrived(repo_root: Path, slug: str) -> bool:
    """True when the row whose body this slug uses (the one behind a shared: row, as body_of reads it) records an
    accepted arrival from another garden (carried-from). An unreadable registry answers True: the package check then
    refuses, which is a STOP, never a way to the per-file checks."""
    try:
        reg = json.loads((repo_root / "agents" / "registry.json").read_text("utf-8"))
    except (OSError, ValueError):
        return True
    rows = reg.get("agents", []) if isinstance(reg, dict) else reg
    entries = {a.get("slug"): a for a in rows if isinstance(a, dict)}
    a = entries.get(slug) or {}
    shintai = str(a.get("shintai") or "")
    if shintai.startswith("shared:"):
        a = entries.get(shintai.split(":", 1)[1]) or {}
    return bool(a.get("carried-from"))


def line(
    repo_root: Path,
    slug: str,
    resolve: Resolver,
    *,
    sign_py: Path | None = None,
    conformance: Path | None = None,
    timeout: float = 45.0,
    pot: Path | None = None,
    pin: str | None = None,
    no_core: bool = False,
    signer=None,
) -> str:
    """The integrity line for one kin, without the `integrity: ` key.

    `pot`: the daemon is serving a POT (a garden that is not the one it runs from). SKILL.md and the constitution are then
    verified against the pot's own registry and keys (`sign.py verify-sidecar --keys pot --pot <dir>`, the ruling of
    2026-10-11), a pot's yes reads `pot-ok`, never `ok`, and a lab-preview pot says so in the line, so a rehearsal's green
    never reads as production's. `pin` is the signer's fingerprint a caller pins for a pot that is not lab-preview."""
    if not slug:
        return "no agent slug given"
    try:
        body, local, why = body_of(repo_root, slug, resolve)
        if why == NOT_A_KIN:
            return why
        if body is None:
            return f"STOP — {why} — {STOP_TAIL}"
        if pot is not None and no_core:
            # the checker is the core the pot is WIRED to (git config bonsai.core); none wired is never answered by a guess
            return f"STOP — cannot check: no core wired to this pot (git config bonsai.core is unset in {pot}) — {STOP_TAIL}"
        # The verifier is the SIGNER's (signer.py): the origin's own sign.py for its own garden, the wired core's Node
        # verifier for a pot. A caller that names `sign_py` (the tests, the CLI) gets the Python one, as before.
        signer = signer or _signer.PySigner(sign_py or repo_root / "tools" / "sign.py")
        # A registered installed arrival is checked by the wired core's trusted
        # package verifier, with published keys and the host's accepted fingerprint.
        # Never execute the verifier supplied inside the package itself.
        # The registry decides, not the disk: an arrival (a row with carried-from) is a package even when its
        # manifest is gone, so a removed MANIFEST.json is a refusal, never a way back to the per-file checks.
        # Two consequences, both fail-closed and meant (the security read, 21 Dec): a signer with no wired core (the
        # origin's own PySigner) STOPs on any body holding a stray MANIFEST.json, where it once read it as source;
        # and the helper reads the git index, so an arrival unzipped into a pot that is not a git tree is refused.
        # The helper's ok also needs the published key list: offline, such a kin does not wake.
        if (body / "MANIFEST.json").exists() or _arrived(repo_root, slug):
            core = getattr(signer, "core", None)
            if core is None:
                return f"STOP — cannot check package: no trusted core verifier — {STOP_TAIL}"
            verifier = Path(core) / "skills/bonsai-garden-keys/lib/published-package.mjs"
            if not verifier.is_file():
                return f"STOP — cannot check package: {verifier} is missing — {STOP_TAIL}"
            r = _run([getattr(signer, "node", None) or "node", str(verifier), str(repo_root), str(body)], timeout)
            first = _first(r)
            # _first normalizes whitespace; compare words, not spacing.
            if r.returncode == 0 and first.startswith("ok integrity:"):
                return "ok · installed package · " + first
            return f"STOP — {first} — {STOP_TAIL}"
        if conformance is None:
            core = core_beside(repo_root)
            if core is None:
                return f"STOP — cannot check: no core beside this garden (its routing table lists none holding core's signer) — {STOP_TAIL}"
            conformance = core / "tools" / "check-shintai-conformance.py"
        gone = signer.missing()
        if gone:
            return f"STOP — cannot check: {gone} — {STOP_TAIL}"
        if not conformance.is_file():
            return f"STOP — cannot check: {conformance} is missing — {STOP_TAIL}"
        abouts = sorted((body / "references").glob("about-me.*"))
        about = next((p for p in abouts if p.suffix == ".md"), abouts[0] if abouts else None)
        if about is None:
            return f"STOP — no constitution (references/about-me.*) in {body} — {STOP_TAIL}"
        # a body in this repo is asked with the garden's keys, unless the guardian's key lives in another repo (a newborn)
        keys = "pot" if pot is not None else ("garden" if local and not _guardian_elsewhere(body, repo_root) else "published")
        # an installed newborn's package: core's verifier, run here with the key home named from the router (not for a pot)
        pkgs = _installed_newborns(slug) if pot is None else []
        verifier = conformance.parent.parent / _VERIFY_MANIFEST
        if pkgs and not verifier.is_file():
            return f"STOP — cannot check: {verifier} is missing, and an installed newborn's package needs it — {STOP_TAIL}"
        if pkgs and not shutil.which("node"):
            return f"STOP — cannot check: no node on this host to run the installed package's check — {STOP_TAIL}"
        py = sys.executable or "python3"
        potflags = []
        lab = False
        if pot is not None:
            # the body holds seals by more than one signer (a custodian's, a sibling's): the shintai check pins each seal by
            # its own signer from the gardener's pin file, when there is one; one --expect-fp pinned only the kin, and every
            # other seal read pin-mismatch (the 0.8.2 acceptance run, 2026-10-17)
            gid = _garden_id(Path(pot))
            pf = pins_file(gid) if gid else None
            potflags = ["--keys", "pot", "--pot", str(pot)] + (
                ["--pins", str(pf)]
                if pin and pf is not None and pf.is_file()
                else (["--expect-fp", pin] if pin else [])
            )
            try:
                lab = json.loads((Path(pot) / "garden.json").read_text("utf-8")).get("lab-preview") is True
            except (OSError, ValueError):
                lab = False
        vp = pot if pot is not None else None
        # each of the two files is pinned to the hand that may have sealed that file: the kin's, or the guardian's (a newborn)
        held, unpinned, file_pins = {}, {}, {}
        for k, f in (("SKILL.md", body / "SKILL.md"), (about.name, about)):
            file_pins[k] = pin
            who = _held_in_pot(Path(pot), slug, f) if pot is not None else None
            if who is None:
                continue
            held[k] = who
            if pin:
                theirs = pin_for(Path(pot), who)
                if theirs is None:
                    unpinned[k] = who  # the kin's pin stays on the check, which then refuses
                else:
                    file_pins[k] = theirs
        jobs = {
            "SKILL.md": signer.verify_argv(body / "SKILL.md", pot=vp, pin=file_pins["SKILL.md"]),
            about.name: signer.verify_argv(about, pot=vp, pin=file_pins[about.name]),
            "shintai": [
                py,
                str(conformance),
                *(potflags if pot is not None else ["--keys", keys]),
                str(body),
            ],
        }
        pkg_env = []
        for folder, guardian in pkgs:
            env = {k: v for k, v in os.environ.items() if k != "BONSAI_KEY_HOME"}  # named from the router, never inherited
            env["BONSAI_GARDEN"] = str(repo_root.resolve())
            home = _key_home(repo_root, guardian, resolve)
            if home is not None:
                env["BONSAI_KEY_HOME"] = str(home)
            pkg_env.append((folder, env))
        with ThreadPoolExecutor(max_workers=len(jobs) + len(pkg_env)) as ex:
            futs = {k: ex.submit(_run, argv, timeout) for k, argv in jobs.items()}
            for i, (folder, env) in enumerate(pkg_env):
                futs[f"package {i}"] = ex.submit(
                    _run_package, folder, verifier, conformance.parent.parent / _SIGN_SKILL, env, timeout
                )
            res = {}
            for k, f in futs.items():
                try:
                    res[k] = f.result()
                except subprocess.TimeoutExpired:
                    res[k] = None
        parts, ok = [], True
        for k in ("SKILL.md", about.name):
            r = res[k]
            if k in unpinned:
                ok = False
                parts.append(f"{k} FAIL [pot-untrusted] sealed by {unpinned[k]} as custodian, who is not pinned")
            elif r is None:
                ok = False
                parts.append(f"{k} not checked (timed out after {timeout:.0f}s)")
            elif r.returncode == 0 and _first(r).startswith("ok"):
                parts.append(f"{k} ok")
            elif pot is not None and r.returncode == 0 and _first(r).startswith("pot-ok"):
                parts.append(f"{k} pot-ok")
            else:
                ok = False
                f = _why(r)
                bare = " ".join(f.replace(str(body / k), "").replace(str(about), "").split())
                parts.append(f"{k} {bare or f}")
        r = res["shintai"]
        if r is None:
            ok = False
            parts.append(f"shintai not checked (timed out after {timeout:.0f}s)")
        else:
            out = (r.stdout or "").splitlines()
            findings = [ln[4:] for ln in out if ln.startswith("  - ")]
            if r.returncode == 0 and out and out[0].startswith("PASS"):
                parts.append(f"shintai PASS ({keys} keys)")
            elif pot is not None and r.returncode == 0 and out and out[0].startswith("POT-PASS"):
                parts.append(f"shintai POT-PASS ({keys} keys)")  # never PASS: a rehearsal's green is not production's
            else:
                ok = False
                shown = findings[0].replace(str(body) + "/", "") if findings else _first(r)
                n = len(findings)
                parts.append(
                    f"shintai FAIL ({keys} keys; {n} finding{'s' if n != 1 else ''}"
                    f"{': ' + shown if shown else ''}{'; …' if n > 1 else ''})"
                )
        if pkg_env:  # the word by name: a newborn's package says guardian-ok, never a bare ok, never a prefix
            said = []
            for i in range(len(pkg_env)):
                r = res[f"package {i}"]
                if r is None:
                    said.append(f"package not checked (timed out after {timeout:.0f}s)")
                elif r.returncode == 0 and (_first(r).split() or [""])[0] == "guardian-ok":
                    continue
                else:
                    said.append(f"package {_first(r)}")
            ok = ok and not said
            parts.extend(dict.fromkeys(said) if said else ["package guardian-ok"])
        if ok and held:  # said only of a body that passed: the line names the debt
            who = next(iter(held.values()))
            parts.append(f"body held by {who} as custodian until {slug} re-seals the body as owner")
        if pot is not None:  # a pot's line says what vouched; a rehearsal says it is one
            parts.insert(
                0,
                "lab-preview pot (a rehearsal, not production)"
                if lab
                else (
                    "pot (the pot's own keys, pinned)"
                    if pin
                    else "pot (the pot's own keys, neither lab-preview nor pinned)"
                ),
            )
        return ("ok · " + " · ".join(parts)) if ok else f"STOP — {' · '.join(parts)} — {STOP_TAIL}"
    except Exception as e:
        return f"STOP — the integrity check itself failed ({type(e).__name__}: {e}) — {STOP_TAIL}"


def _cli_resolver(repo_root: Path) -> Resolver:
    """The router the server uses; without it, this repo only (a moved body then reads STOP)."""
    here = Path(__file__).resolve().parent
    sys.path.insert(0, str(here))
    try:
        import repo_routing as rr

        router = rr.Router(
            repo_root / "rituals" / "repo" / "repo-split-registry.json",
            repos_root=repo_root.parent,
            served_root=repo_root,
        )
        return lambda rel: (lambda x: (x.repo, x.path))(router.resolve(rel))
    except Exception:
        return lambda rel: (repo_root.name, repo_root / rel)


def _garden_root() -> Path:
    for d in Path(__file__).resolve().parents:
        if (d / "agents" / "registry.json").is_file():
            return d
    sys.exit("garden root not found (no agents/registry.json above this file)")


if __name__ == "__main__":
    if sys.argv[1:2] in (["-h"], ["--help"]):
        print(__doc__)
        sys.exit(0)
    if sys.argv[1:2] == ["pin"]:
        sys.exit(_pin_cli(sys.argv[2:]))
    if sys.argv[1:2] == ["custodian"]:
        sys.exit(_custodian_cli(sys.argv[2:]))
    root = _garden_root()
    slugs = sys.argv[1:]
    if not slugs:
        sys.exit(__doc__.strip().splitlines()[-1].strip())
    res = _cli_resolver(root)
    bad = 0
    for s in slugs:
        v = line(root, s, res)
        bad += not v.startswith("ok")
        print(f"{s}: integrity: {v}")
    sys.exit(1 if bad else 0)
