#include "wifi_bridge.h"
#include <WiFi.h>
#include <Arduino.h>
#include "secrets.h"

// Same ring-buffer shape as ble_bridge.cpp so data.h drains both identically.
static const size_t RX_CAP = 2048;
static uint8_t  rxBuf[RX_CAP];
static size_t   rxHead = 0;
static size_t   rxTail = 0;

static WiFiClient sock;
static bool     enabled    = false;   // gated by the "wifi" setting
static bool     helloSent  = false;
static uint32_t lastDial   = 0;       // throttle outbound connect attempts
static uint32_t lastWifiTry= 0;       // throttle WiFi.begin retries

static void rxPush(const uint8_t* p, size_t n) {
  for (size_t i = 0; i < n; i++) {
    size_t next = (rxHead + 1) % RX_CAP;
    if (next == rxTail) return;       // full — drop (host should keep up)
    rxBuf[rxHead] = p[i];
    rxHead = next;
  }
}

void wifiBegin() {
  enabled = true;
  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(true);                // play nice with BLE coexistence
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  lastWifiTry = millis();
  Serial.printf("[wifi] begin, joining '%s'\n", WIFI_SSID);
}

void wifiStop() {
  enabled = false;
  helloSent = false;
  if (sock.connected()) sock.stop();
  WiFi.disconnect(true);
  WiFi.mode(WIFI_OFF);
  Serial.println("[wifi] stopped");
}

bool wifiConnected() { return enabled && sock.connected() && helloSent; }

const char* wifiIp() {
  static char ip[16];
  IPAddress a = WiFi.localIP();
  snprintf(ip, sizeof(ip), "%u.%u.%u.%u", a[0], a[1], a[2], a[3]);
  return ip;
}

void wifiPoll() {
  if (!enabled) return;
  uint32_t now = millis();

  // Periodic status heartbeat so silent failures are visible on serial.
  static uint32_t lastStatus = 0;
  if (now - lastStatus >= 3000) {
    lastStatus = now;
    Serial.printf("[wifi] status=%d ip=%s sock=%d\n",
                  (int)WiFi.status(), wifiIp(), sock.connected() ? 1 : 0);
  }

  // 1. Keep the radio associated.
  if (WiFi.status() != WL_CONNECTED) {
    if (sock.connected()) { sock.stop(); helloSent = false; }
    if (now - lastWifiTry >= 15000) {  // periodic rejoin (don't abort a join in progress)
      Serial.println("[wifi] not joined, retrying WiFi.begin");
      WiFi.begin(WIFI_SSID, WIFI_PASS);
      lastWifiTry = now;
    }
    return;
  }

  // 2. Keep the outbound link to the host up.
  if (!sock.connected()) {
    helloSent = false;
    if (now - lastDial < 3000) return; // throttle dial attempts
    lastDial = now;
    Serial.printf("[wifi] joined ip=%s, dialing %s:%d ...\n",
                  wifiIp(), BUDDY_HOST, BUDDY_PORT);
    if (sock.connect(BUDDY_HOST, BUDDY_PORT, 800)) {
      char hello[80];
      int n = snprintf(hello, sizeof(hello), "{\"hello\":\"%s\"}\n", BUDDY_TOKEN);
      sock.write((const uint8_t*)hello, n);
      helloSent = true;
      Serial.printf("[wifi] connected to %s:%d as %s\n",
                    BUDDY_HOST, BUDDY_PORT, wifiIp());
    } else {
      Serial.println("[wifi] dial FAILED (host/port/firewall?)");
    }
    return;
  }

  // 3. Drain RX into the ring buffer; data.h does the line/JSON parsing.
  int avail = sock.available();
  while (avail-- > 0) {
    int c = sock.read();
    if (c < 0) break;
    uint8_t b = (uint8_t)c;
    rxPush(&b, 1);
  }
}

size_t wifiAvailable() { return (rxHead + RX_CAP - rxTail) % RX_CAP; }

int wifiRead() {
  if (rxHead == rxTail) return -1;
  int b = rxBuf[rxTail];
  rxTail = (rxTail + 1) % RX_CAP;
  return b;
}

size_t wifiWrite(const uint8_t* data, size_t len) {
  if (!wifiConnected()) return 0;
  return sock.write(data, len);
}
