#!/usr/bin/env python3
"""Claude Buddy host bridge — WiFi/TCP transport.

A minimal standalone host for the WiFi transport (src/wifi_bridge.cpp): instead
of the desktop app driving the stick over BLE, the STICK dials out to this
process over the LAN and we feed it the same line-JSON the firmware expects.
Useful on Linux / headless setups where the Hardware Buddy desktop app isn't
available. No pairing, no passkey, no Bluetooth.

Wire format (see src/data.h / src/main.cpp):
  stick->host on connect: {"hello":"<token>"}   (auth; must match --token)
  host->stick: {"time":[epoch,off]} once, then a heartbeat object every ~5s.
               A pending prompt rides in the "prompt":{"id","tool","hint"} field.
  stick->host: {"cmd":"permission","id":"<id>","decision":"once"|"deny"}

It also exposes a Unix socket ($XDG_RUNTIME_DIR/claude_buddy.sock): write one
JSON line {"tool","detail","timeout"} to raise a permission prompt on the stick
and read back {"decision": "once"|"deny"|"fallback"}. Wire that to whatever
needs approvals (e.g. a Claude Code PreToolUse hook).

Run:  python buddy_bridge_wifi.py --port 9000 --token <shared-secret>
The port/token must match BUDDY_PORT/BUDDY_TOKEN in the firmware's secrets.h.
"""
import argparse, asyncio, json, os, time

SOCK = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "claude_buddy.sock")
BASE_MSG = "Claude Code"

conn_writer = None            # asyncio StreamWriter of the live stick, or None
current_prompt = None         # {"id","tool","hint"} or None
pending = {}                  # id -> Future[decision]
hb_wake = asyncio.Event()     # trigger an immediate heartbeat
prompt_lock = asyncio.Lock()  # one prompt on the stick at a time
TOKEN = "change-me"


def now_offset():
    lt = time.localtime()
    return int(time.time()), int(lt.tm_gmtoff)


async def send_line(writer, obj):
    writer.write((json.dumps(obj) + "\n").encode())
    await writer.drain()


def heartbeat_obj():
    hb = {"total": 0, "running": 0,
          "waiting": 1 if current_prompt else 0,
          "msg": (f"approve: {current_prompt['tool']}" if current_prompt else BASE_MSG),
          "entries": [], "tokens": 0, "tokens_today": 0}
    if current_prompt:
        hb["prompt"] = {"id": current_prompt["id"],
                        "tool": current_prompt["tool"],
                        "hint": current_prompt["hint"]}
    return hb


async def heartbeat_loop(writer):
    epoch, off = now_offset()
    await send_line(writer, {"time": [epoch, off]})
    while not writer.is_closing():
        await send_line(writer, heartbeat_obj())
        try:
            await asyncio.wait_for(hb_wake.wait(), timeout=5)
        except asyncio.TimeoutError:
            pass
        hb_wake.clear()


def handle_notify(line):
    line = line.strip()
    if not line.startswith("{"):
        return
    try:
        o = json.loads(line)
    except ValueError:
        return
    if o.get("cmd") == "permission":
        fut = pending.get(o.get("id"))
        if fut and not fut.done():
            fut.set_result(o.get("decision", "fallback"))


async def stick_session(reader, writer):
    """One connected stick: validate token, then pump heartbeat + read replies."""
    global conn_writer
    peer = writer.get_extra_info("peername")
    try:
        raw = await asyncio.wait_for(reader.readline(), timeout=5)
        hello = json.loads(raw.decode() or "{}")
        if hello.get("hello") != TOKEN:
            print(f"[bridge] reject {peer}: bad token", flush=True)
            writer.close(); return
    except Exception as e:
        print(f"[bridge] reject {peer}: no hello ({e})", flush=True)
        writer.close(); return

    print(f"[bridge] stick connected {peer}", flush=True)
    conn_writer = writer
    hb = asyncio.create_task(heartbeat_loop(writer))
    try:
        while True:
            raw = await reader.readline()
            if not raw:
                break
            handle_notify(raw.decode(errors="replace"))
    except Exception as e:
        print(f"[bridge] stick error: {e}", flush=True)
    finally:
        hb.cancel()
        if conn_writer is writer:
            conn_writer = None
        try:
            writer.close()
        except Exception:
            pass
        print(f"[bridge] stick disconnected {peer}", flush=True)


async def handle_hook(reader, writer):
    """PreToolUse hook over the Unix socket — identical to the BLE bridge."""
    global current_prompt
    decision = "fallback"
    try:
        raw = await asyncio.wait_for(reader.readline(), timeout=5)
        req = json.loads(raw.decode() or "{}")
        tool = str(req.get("tool", "?"))[:24]
        hint = str(req.get("detail", ""))[:60]
        timeout = float(req.get("timeout", 55))
        if conn_writer is None or conn_writer.is_closing():
            decision = "fallback"
        else:
            async with prompt_lock:
                pid = "req_%d" % (int(time.time() * 1000) % 1000000000)
                fut = asyncio.get_event_loop().create_future()
                pending[pid] = fut
                current_prompt = {"id": pid, "tool": tool, "hint": hint}
                hb_wake.set()
                try:
                    decision = await asyncio.wait_for(fut, timeout=timeout)
                except asyncio.TimeoutError:
                    decision = "fallback"
                finally:
                    pending.pop(pid, None)
                    current_prompt = None
                    hb_wake.set()
    except Exception as e:
        print("[bridge] hook error:", e, flush=True)
        decision = "fallback"
    try:
        writer.write((json.dumps({"decision": decision}) + "\n").encode())
        await writer.drain()
        writer.close()
    except Exception:
        pass


async def main():
    global TOKEN
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9000, help="TCP port the stick dials")
    ap.add_argument("--token", default="change-me", help="shared secret, must match secrets.h")
    args = ap.parse_args()
    TOKEN = args.token

    try:
        os.unlink(SOCK)
    except FileNotFoundError:
        pass
    hook_srv = await asyncio.start_unix_server(handle_hook, path=SOCK)
    os.chmod(SOCK, 0o600)
    tcp_srv = await asyncio.start_server(stick_session, "0.0.0.0", args.port)
    print(f"[bridge] socket {SOCK}", flush=True)
    print(f"[bridge] listening for stick on :{args.port}", flush=True)
    async with hook_srv, tcp_srv:
        await asyncio.gather(hook_srv.serve_forever(), tcp_srv.serve_forever())


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
