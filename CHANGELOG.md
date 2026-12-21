# Changelog

## 0.9.11-rc

A release candidate, still tested before 1.0.

**A kin who arrived from another garden is checked as the one package they arrived as.** A body the roster records as an arrival, or one that holds a `MANIFEST.json`, is no longer checked file by file at session start. Such a body goes to the paired seed's published-package check, which runs the host's own verifier, never one from inside the package, against the published keys and the fingerprint the host accepted. Its ok line names the accepted passport it read, from the host's ledger. Every other answer stops the session: no paired seed, a missing check, a held or failed verdict, a timeout. There is no fallback to the per-file checks, and a removed manifest does not bring one back.

Three consequences, all meant. Such a kin does not wake offline, since the published keys must answer. The check reads the git index, so an arrival unpacked into a garden that is not a git tree is refused. And a host whose signer has no paired seed now stops on any body holding a stray `MANIFEST.json`, where it once read that body as source.

## 0.9.10-rc

A release candidate, still tested before 1.0.

**A session is told the title to set, and a hook can say when the title is wrong.** For a kin, `session_start` now ends the environment block with a `title:` line, `[SLUG] dd.mm.yy - hh:mm` in the host's local time, so a seat sets the string given and composes nothing. A new hook for the harness's `UserPromptSubmit` (`tools/hooks/claude-code/seat-title.py`) adds one line of context when a seat's title is not in that form. The hook stays silent for a terminal seat, a seat that no kin holds, a sub-invocation, a scheduled task, a title the person set, a record in a form unknown to the hook, and on any error; the hook never writes and never blocks. The hook reads the desktop app's own record of the session, a private format, so the hook can fall silent after an app update. The install does not wire the hook: the entry in the harness's settings is the person's to add.

**The memory bridge checks the memory repo's seals with the garden's keys, wherever the garden keeps them.** A garden whose roster and keys live in another repository than the one served answered `unknown-signer` for every module of the memory repo, though the seals held, so recall stayed off. The key home is now asked of the registry, and a path that does not resolve refuses: the keys are never read from the served root when a registry exists. The signer's identity must be there too. The check is against the garden's own key list (garden-ok grade); nobody outside has checked it. The garden's owner and principal are read through the same route.

## 0.9.9-rc

A release candidate, still tested before 1.0.

**A session is bound to one kin, over a socket only the daemon's own user can open.** With `--transport unix` the garden's MCP serves a unix socket (mode 0600, in a directory of mode 0700) in place of a TCP port. The first `session_start` of a harness binds that session to one kin; every read that needs a caller answers for the bound kin only, and a second kin is refused. A peer that is not a harness, such as a scheduled job or the desktop bridge, reads nothing that needs a caller, and the location is served only to a bound session. Over TCP nothing changes.

## 0.9.8-rc

A release candidate, still tested before 1.0.

**A garden with no guardian can plant a newborn.** A garden planted without a guardian had no hand to seal a newborn's first body as custodian, and a gardener's own seal on that body read as a mismatch. The gardener now names the one hand that may do so, in their own pin file and never in the pot: `integrity_line.py custodian <pot> <slug>`, after pinning that hand. The newborn wakes, the line says whose hand holds the body, and the kin re-seals the body as owner at the first waking. A garden whose registry shows any guardian-shaped row, or cannot be read, is unchanged: the guardian stays the custodian and a name in the pin file widens nothing. A hand with no pin is refused, and a seal made for another kin's file is still refused. The gardener's pin file also records the guardian the registry shows at the first pin, and a body is held only while the registry still shows that hand: a pot whose registry is rewritten to retype or replace the guardian row then holds nothing, and the custodian command refuses where a guardian is recorded. Where the pin file predates this release, the next pin records the guardian. The first pin is taken on trust: a pot already rewritten at that moment is recorded as rewritten. A hand the gardener names as custodian outranks what the pot's registry types as guardian. Changing a guardian on purpose means editing the gardener's pin file by hand until a command exists for that.

## 0.9.7-rc

A release candidate, still tested before 1.0.

**A newborn's seal must be made for the file it sits on.** A seal records the file it was made for. The integrity line now takes a guardian's custodian seal on a newborn's body only when that recorded file is this very file, so another kin's guardian-sealed body, copied into this kin's place, no longer passes as this kin's. This holds in a pot whose keys the gardener has pinned; a declared rehearsal pot, which pins nothing, is unchanged.

**Fixes a cause of the probe stopping under PM2.** A process manager that is itself a Node program hands what it launches the variables of its own message channel. The verifiers the server starts are Node programs too and can read those variables. The server and the integrity check now keep them from every child. When a check prints a passing word and still exits with an error, the line now says the exit code and the error. This was reproduced on one host and not confirmed on the one where the probe first stopped: if it still stops there, the line now says why.

## 0.9.6-rc

A release candidate, still tested before 1.0.

**A newborn kin can wake in a pot.** A planting's first body of each kin is sealed by the garden's guardian as custodian, and the kin re-seals the body as owner at the first waking. The integrity line used to pin every file to the kin's own key, so such a body could never pass and every newborn answered STOP. The line now accepts a file sealed by the garden's own guardian as custodian, and only that: the signer must be the guardian, the role must be custodian, and the guardian's key must be pinned by the gardener, as the kin's is. A changed body, a signer who is not the guardian, a role other than custodian, and a guardian nobody pinned each still stop. When the check passes on such a body, the line says so in plain words: the body is held by the guardian as custodian until the kin re-seals the body as owner.

**A memory repository is checked before it is used.** A garden may keep its sealed memory in a repository of its own, named to the server by the `BONSAI_MEMORY_REPO` setting; rt itself carries no such repository. Where one is named, the code files under its `src/` (`.py`, `.mjs`, `.js` and `.cjs`; files named `test-*` aside) are judged at start and loaded from the bytes that were judged. A failed judgment, or a later change to those bytes, turns the memory bridge off and never the server. A link at or under `src/` is refused, so a linked module cannot pull in an unjudged neighbour.

**A service keeps the memory repository.** An install or an upgrade of the host service no longer drops the memory repository the service definition already holds; a value given in the shell replaces the old one, and an empty value takes the setting out. A move between PM2 and launchd keeps it too.
