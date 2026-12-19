#!/usr/bin/env python3
# ---
# id: 01MA4RXBQ068NX5WH6RB83S75P
# title: bind-kin.py — the hook that tells the garden daemon which kin skill this session invoked first (D3)
# type: script
# tended-by: baisai
# created: 2026-12-18
# updated: 2026-12-18
# copyright: © 2026 Bonsai Garden · bon-sai.garden
# ---
"""
bind-kin.py — a Claude Code hook (PreToolUse with matcher `Skill`, and UserPromptSubmit) for the security ruling's D3, 18 Dec
2026. The hook reads the event's JSON on stdin, finds a kin skill's name (`bon-sai-team:<slug>`, or a typed `/<slug>` or
`/bon-sai-team:<slug>`), and says bind(<skill>) to the daemon over the daemon's unix socket. The daemon finds this hook's
harness from the socket alone (the hook is a child of the session's `claude`), and the first kin skill wins.

It carries no secret and gets none back. It never blocks the prompt or the tool: whatever happens it exits 0 and
prints nothing to stdout. What it could not do goes to stderr, one line.

NOT INSTALLED. The daemon is configured not to rely on it (--bind-by-hook off) until a watch shows which events fire
for a Skill call and for a typed /slug in the Desktop Code tab and in the CLI (the D6 spike's (a)). Installing it is a
line in a settings file: after the gardener is home, announced to him first.

    BONSAI_MCP_SOCKET  the daemon's socket (default ~/.bonsai-garden/run/bonsai-mcp.sock)
"""

from __future__ import annotations

import json
import os
import socket
import sys

SOCKET = os.environ.get("BONSAI_MCP_SOCKET") or os.path.expanduser("~/.bonsai-garden/run/bonsai-mcp.sock")
KIN_PLUGIN = "bon-sai-team"


def skill_of(event: dict) -> str | None:
    if event.get("hook_event_name") == "PreToolUse" and event.get("tool_name") == "Skill":
        name = (event.get("tool_input") or {}).get("skill")
        return name if isinstance(name, str) and name else None
    if event.get("hook_event_name") == "UserPromptSubmit":
        prompt = str(event.get("prompt") or "").strip()
        if prompt.startswith("/") and len(prompt) > 1:
            name = prompt[1:].split()[0]
            return name if ":" in name else f"{KIN_PLUGIN}:{name}"
    return None


def bind(skill: str) -> str:
    body = json.dumps({"skill": skill}).encode()
    req = (
        b"POST /bind HTTP/1.1\r\nHost: localhost:1\r\nContent-Type: application/json\r\n"
        + f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode()
        + body
    )
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(3)
        s.connect(SOCKET)
        s.sendall(req)
        out = b""
        while chunk := s.recv(4096):
            out += chunk
    return out.split(b"\r\n\r\n", 1)[-1].decode("utf-8", "replace")[:300]


def main() -> int:
    try:
        event = json.loads(sys.stdin.read() or "{}")
        skill = skill_of(event) if isinstance(event, dict) else None
        if skill:
            print(f"bind-kin: {skill}: {bind(skill)}", file=sys.stderr)
    except Exception as e:  # noqa: BLE001 — a hook that fails never blocks the seat; the hook says so
        print(f"bind-kin: not bound ({type(e).__name__}: {e})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
