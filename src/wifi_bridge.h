#pragma once
#include <stdint.h>
#include <stddef.h>

// Optional WiFi transport, parallel to the Nordic-UART BLE bridge.
//
// Unlike BLE (where the desktop connects in), here the STICK dials OUT to a
// host bridge on the LAN — the stick's DHCP address can change, the host's is
// stable, so an outbound TCP client is the robust direction. The wire format
// is identical to BLE/USB: one JSON object per line, '\n'-terminated, fed
// through the same _applyJson() path in data.h. Replies go out via wifiWrite().
//
// Authentication: right after the socket opens we send {"hello":"<token>"}
// so the host can reject a stranger. A LAN TCP socket is unencrypted; the
// token is a cheap guard, not real crypto.
//
// All calls are no-ops until wifiBegin() is invoked AND the "wifi" setting is
// on, so a stick without secrets.h configured behaves exactly as before.

// Bring the WiFi stack up and start dialing the host. Safe to call repeatedly.
void wifiBegin();
// Tear the link + radio down (settings toggle off / factory reset).
void wifiStop();
// Pump the state machine: (re)connect WiFi, (re)dial the host, drain RX.
// Call once per loop().
void wifiPoll();
// True while the TCP link to the host is up and the hello was sent.
bool wifiConnected();
// Local IP as a string ("0.0.0.0" until associated) — for the status page.
const char* wifiIp();

size_t wifiAvailable();
int    wifiRead();
size_t wifiWrite(const uint8_t* data, size_t len);
