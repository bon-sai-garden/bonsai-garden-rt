#!/usr/bin/env python3
# ---
# id: 01MA7CZR9MC1EQKTBWJ84PR1QR
# title: seat-title.py — the hook that flags a kin seat whose title is not the binding form
# type: script
# tended-by: baisai
# created: 2026-12-19
# updated: 2026-12-19
# copyright: © 2026 Bonsai Garden · bon-sai.garden
# ---
"""
seat-title.py — a Claude Code hook (UserPromptSubmit) for the binding seat title (the gardener, 2026-12-19: a routine
everybody complies to all the time; core routines.md, Routine 1 C). The title of a kin seat is
`[<SLUG IN CAPITALS>] dd.mm.yy - hh:mm`, and the garden's session start hands the exact string over as the `title:` line of the session start's env block.
A hook cannot set the title (that is the app's tool, the model's to call). It can see it, and say one line on the next
prompt when it is wrong.

It speaks only when ALL hold:
  1. the event is UserPromptSubmit of a main session (a payload naming an agent is a sub-invocation: silent);
  2. the transcript holds a `bonsai_session_start` call for a slug (a kin seat; a seat that never started a kin is not
     one) and the first such call names the seat's kin;
  3. the Desktop app's record of this seat (found by session_id = the record's `cliSessionId`) is readable, is not a
     scheduled task's (`scheduledTaskId`), and was not titled by the person (`titleSource` user: his word stands);
  4. the record's `title` is not `[SLUG] dd.mm.yy - hh:mm` for that slug.
Then it prints one JSON object whose `additionalContext` is one line, and exits 0.

Silent everywhere else: a terminal seat (no app record), a missing or unreadable file, a renamed field, a record that
fits no seat, a transcript that cannot be read, anything unexpected. It reads and never writes: no file, no
network, no stdout but that one line. It never blocks the prompt: whatever happens it exits 0.

Where the app keeps the title is the app's own on-disk format, not a contract: if it changes the hook goes silent
(the renamed-field row) and the routine's own words still bind.

    SEAT_TITLE_APP_DIR  the app's sessions folder (default ~/Library/Application Support/Claude/claude-code-sessions)
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

APP_DIR = Path(os.environ.get("SEAT_TITLE_APP_DIR") or "~/Library/Application Support/Claude/claude-code-sessions").expanduser()
SLUG = re.compile(r"^[a-z][a-z0-9-]{0,40}$")
FORM = r"\[{slug}\] \d{{2}}\.\d{{2}}\.\d{{2}} - \d{{2}}:\d{{2}}"
FIND_BUDGET_S = 1.5  # the app's folder holds thousands of records: newest first, and a cap
TRANSCRIPT_LINES = 3000  # a session start is among a seat's first turns


def kin_slug(transcript: str) -> str | None:
    """The slug of the first bonsai_session_start call in the transcript, or None."""
    with open(transcript, encoding="utf-8", errors="replace") as fh:
        for n, line in enumerate(fh):
            if n >= TRANSCRIPT_LINES:
                return None
            if "bonsai_session_start" not in line or '"tool_use"' not in line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            content = (msg.get("message") or {}).get("content")
            if not isinstance(content, list):
                continue
            for block in content:
                if (
                    isinstance(block, dict)
                    and block.get("type") == "tool_use"
                    and str(block.get("name", "")).endswith("bonsai_session_start")
                ):
                    slug = (block.get("input") or {}).get("agent_slug")
                    if isinstance(slug, str) and SLUG.match(slug):
                        return slug
    return None


def seat_record(session_id: str) -> dict | None:
    """The app's record whose cliSessionId is this session, newest files first; None if there is none."""
    needle = session_id.encode()
    files = [p for p in APP_DIR.glob("*/*/local_*.json") if p.is_file()]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    t0 = time.monotonic()
    for p in files:
        if time.monotonic() - t0 > FIND_BUDGET_S:
            return None
        raw = p.read_bytes()
        if needle not in raw:
            continue
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        if isinstance(rec, dict) and rec.get("cliSessionId") == session_id:
            return rec
    return None


def line_for(event: dict) -> str | None:
    if event.get("hook_event_name") != "UserPromptSubmit" or event.get("agent_id"):
        return None
    sid, transcript = event.get("session_id"), event.get("transcript_path")
    if not isinstance(sid, str) or not sid or not isinstance(transcript, str) or not transcript:
        return None
    slug = kin_slug(transcript)
    if slug is None:
        return None
    rec = seat_record(sid)
    if rec is None or rec.get("scheduledTaskId") or rec.get("titleSource") == "user":
        return None
    title = rec.get("title")
    if not isinstance(title, str):
        return None  # a renamed or missing field says nothing; the routine's own words bind
    if re.fullmatch(FORM.format(slug=re.escape(slug.upper())), title):
        return None
    return (
        f"Seat title: this seat's title is '{title[:80]}', not '[{slug.upper()}] dd.mm.yy - hh:mm'. Routine 1 C is binding: set it "
        "once, now, to the title: line of your session start, with the app's set_session_title tool (session_id \"self\")."
    )


def main() -> int:
    try:
        event = json.load(sys.stdin)
        line = line_for(event) if isinstance(event, dict) else None
        if line:
            sys.stdout.write(
                json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": line}}) + "\n"
            )
    except Exception as e:  # a hook never blocks the prompt
        sys.stderr.write(f"seat-title: {type(e).__name__}, no line\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
