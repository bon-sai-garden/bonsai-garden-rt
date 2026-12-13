# Changelog

## 0.9.6-rc

A release candidate, still tested before 1.0.

**A newborn kin can wake in a pot.** A planting's first body of each kin is sealed by the garden's guardian as custodian, and the kin re-seals the body as owner at the first waking. The integrity line used to pin every file to the kin's own key, so such a body could never pass and every newborn answered STOP. The line now accepts a file sealed by the garden's own guardian as custodian, and only that: the signer must be the guardian, the role must be custodian, and the guardian's key must be pinned by the gardener, as the kin's is. A changed body, a signer who is not the guardian, a role other than custodian, and a guardian nobody pinned each still stop. When the check passes on such a body, the line says so in plain words: the body is held by the guardian as custodian until the kin re-seals the body as owner.

**A memory repository is checked before it is used.** A garden may keep its sealed memory in a repository of its own, named to the server by the `BONSAI_MEMORY_REPO` setting; rt itself carries no such repository. Where one is named, the code files under its `src/` (`.py`, `.mjs`, `.js` and `.cjs`; files named `test-*` aside) are judged at start and loaded from the bytes that were judged. A failed judgment, or a later change to those bytes, turns the memory bridge off and never the server. A link at or under `src/` is refused, so a linked module cannot pull in an unjudged neighbour.

**A service keeps the memory repository.** An install or an upgrade of the host service no longer drops the memory repository the service definition already holds; a value given in the shell replaces the old one, and an empty value takes the setting out. A move between PM2 and launchd keeps it too.
