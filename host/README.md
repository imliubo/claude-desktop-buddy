# Host bridge (WiFi transport)

`buddy_bridge_wifi.py` is a small, dependency-free host for the optional WiFi
transport (`src/wifi_bridge.cpp`). Use it when you'd rather drive the stick over
the LAN than over BLE — e.g. on Linux or a headless box where the Hardware Buddy
desktop app isn't available.

The stick **dials out** to this process (stick = TCP client, host = TCP server),
so the stick's DHCP address can change freely; only the host address has to be
stable and configured in the firmware's `secrets.h`.

## Run

```bash
python3 host/buddy_bridge_wifi.py --port 9000 --token <shared-secret>
```

`--port` / `--token` must match `BUDDY_PORT` / `BUDDY_TOKEN` in `src/secrets.h`,
and `BUDDY_HOST` in `secrets.h` must be this machine's LAN IP. Standard library
only (Python 3.8+); no pip install needed. Open the port in your firewall, e.g.
`sudo ufw allow <port>/tcp`.

On a Fritz!Box-style LAN this just works once both sides are on the same 2.4 GHz
network (the ESP32 is 2.4 GHz only) and WiFi is enabled in the stick's settings
menu. The stick reconnects within a few seconds after either side restarts.

## Raising permission prompts

The bridge listens on a Unix socket at `$XDG_RUNTIME_DIR/claude_buddy.sock`.
Write one JSON line and read one back:

```jsonc
// request  ->
{"tool": "Bash", "detail": "echo hi", "timeout": 55}
// response <-  (button A = once/approve, button B = deny; timeout/no link = fallback)
{"decision": "once"}
```

Point any approval flow at that socket. A ready-to-use Claude Code `PreToolUse`
hook is included as [`buddy_hook.py`](buddy_hook.py): it forwards the tool
name/detail and returns `allow` on `once`, `deny` on `deny`, and nothing on
`fallback` (so an unreachable stick falls back to the normal prompt). Wire it in
`settings.json`:

```json
{ "hooks": { "PreToolUse": [ { "matcher": "Bash|Edit|Write",
  "hooks": [ { "type": "command", "command": "python3 /path/to/host/buddy_hook.py" } ] } ] } }
```

## Autostart (systemd user service)

```ini
# ~/.config/systemd/user/claude-buddy-bridge.service
[Unit]
Description=Claude Buddy WiFi/TCP bridge
After=network-online.target
Wants=network-online.target

[Service]
ExecStart=/usr/bin/python3 %h/path/to/host/buddy_bridge_wifi.py --port 9000 --token <shared-secret>
Restart=always
RestartSec=3

[Install]
WantedBy=default.target
```

```bash
systemctl --user enable --now claude-buddy-bridge
# headless boot without login: loginctl enable-linger "$USER"
```
