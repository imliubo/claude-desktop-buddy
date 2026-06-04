#!/usr/bin/env python3
"""Claude Code PreToolUse hook -> Claude Buddy bridge.

Reads the hook JSON on stdin, asks buddy_bridge_wifi.py (over its Unix socket)
to show the prompt on the stick, waits for the button decision, and emits a
PreToolUse permission decision. If the bridge/stick is unavailable or the user
doesn't press a button in time, it prints nothing -> Claude Code's normal flow
proceeds. Wire it up in settings.json:

  "hooks": { "PreToolUse": [ { "matcher": "Bash|Edit|Write",
    "hooks": [ { "type": "command", "command": "python3 /path/to/host/buddy_hook.py" } ] } ] }
"""
import json, os, socket, sys

SOCK = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "claude_buddy.sock")

def main():
    try:
        hook = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return
    tool = hook.get("tool_name", "?")
    ti = hook.get("tool_input", {}) or {}
    detail = (ti.get("command") or ti.get("file_path") or ti.get("url")
              or json.dumps(ti)[:60])
    req = {"tool": tool, "detail": str(detail)[:80], "timeout": 55}

    decision = "fallback"
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(62)
        s.connect(SOCK)
        s.sendall((json.dumps(req) + "\n").encode())
        buf = b""
        while b"\n" not in buf:
            chunk = s.recv(256)
            if not chunk:
                break
            buf += chunk
        s.close()
        decision = json.loads(buf.decode().strip() or "{}").get("decision", "fallback")
    except Exception:
        decision = "fallback"  # bridge down -> normal permission flow

    def emit(dec, reason):
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": dec,
            "permissionDecisionReason": reason,
        }}))

    if decision == "once":
        emit("allow", "Approved on Claude Buddy")
    elif decision == "deny":
        emit("deny", "Denied on Claude Buddy")
    # fallback/timeout: no output

if __name__ == "__main__":
    main()
