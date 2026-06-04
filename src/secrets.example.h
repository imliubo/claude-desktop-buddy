#pragma once
// Copy to secrets.h and fill in. secrets.h is gitignored.
//
// The stick dials OUT to the host bridge, so BUDDY_HOST must be the LAN IP of
// the machine running buddy_bridge_wifi.py, and BUDDY_PORT the port it listens
// on. BUDDY_TOKEN must match the bridge's --token (shared secret, sent on
// connect as {"hello":"<token>"}).

#define WIFI_SSID    "your-ssid"
#define WIFI_PASS    "your-password"
#define BUDDY_HOST   "192.168.1.10"   // LAN IP of the host running the bridge
#define BUDDY_PORT   9000
#define BUDDY_TOKEN  "change-me"
