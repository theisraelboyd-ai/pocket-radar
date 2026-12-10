// Radar USB bridge for Pocket Radar Scope
//
// Reads one or two LD2450-protocol radars (HLK-LD2450 or Ai-Thinker Rd-03D) and forwards their
// target frames over the ESP32's native USB serial port to the phone.
//   - Front frames are sent unchanged:          AA FF 03 00 ... 55 CC
//   - Rear frames get header byte 4 set to 01:  AA FF 03 01 ... 55 CC
// The phone app uses that byte to place rear targets behind the user.
// On start-up the bridge switches each radar to multi-target tracking (the Rd-03D starts in single-target mode).
//
// Wiring: radar 5V -> 5V, GND -> GND, radar TX -> the board's RX pin below, radar RX -> the board's TX pin.

#include <Arduino.h>

#if defined(BOARD_C3_SUPERMINI)
// ESP32-C3 SuperMini: every pin used is on the same edge as 5V and GND (5V, GND, 3V3, 4, 3, 2, 1, 0).
static const int FRONT_RX = 4, FRONT_TX = 3;     // radar TX -> GPIO 4, radar RX -> GPIO 3
static const int REAR_RX = 1, REAR_TX = 0;       // optional second radar: TX -> GPIO 1, RX -> GPIO 0
static const int LED_PIN = 8;                    // onboard blue LED, lit when the pin is LOW
#define LED_SIMPLE 1
#else
// Waveshare ESP32-S3-Zero
static const int FRONT_RX = 5, FRONT_TX = 6;
static const int REAR_RX = 7, REAR_TX = 8;
static const int RGB_PIN = 21;                   // onboard WS2812 RGB LED
#endif

static const uint32_t RADAR_BAUD = 256000;
static const size_t FRAME_LEN = 30;

HardwareSerial FrontRadar(1);
#if defined(BOARD_C3_SUPERMINI)
HardwareSerial RearRadar(0);                     // the C3 has two UARTs; USB serial is separate hardware
#else
HardwareSerial RearRadar(2);
#endif

struct FrameReader {
  HardwareSerial &port;
  uint8_t tag;               // 0x00 front, 0x01 rear
  uint8_t buf[FRAME_LEN];
  size_t len = 0;
  uint32_t frames = 0;
  uint32_t lastFrameMs = 0;

  FrameReader(HardwareSerial &p, uint8_t t) : port(p), tag(t) {}

  // Returns true when a complete, valid frame has been forwarded.
  bool poll() {
    bool sent = false;
    static const uint8_t HEAD[4] = {0xAA, 0xFF, 0x03, 0x00};
    while (port.available()) {
      uint8_t b = port.read();
      if (len < 4) {                            // sync on the 4-byte header AA FF 03 00
        if (b == HEAD[len]) buf[len++] = b;
        else len = (b == HEAD[0]) ? (buf[0] = b, 1) : 0;
        continue;
      }
      buf[len++] = b;
      if (len == FRAME_LEN) {
        if (buf[28] == 0x55 && buf[29] == 0xCC) {
          buf[3] = tag;
          if (Serial) Serial.write(buf, FRAME_LEN);   // drop frames while the phone is not listening
          frames++; lastFrameMs = millis(); sent = true;
        }
        len = 0;
      }
    }
    return sent;
  }
};

FrameReader front(FrontRadar, 0x00);
FrameReader rear(RearRadar, 0x01);

// Command frame: FD FC FB FA | len u16 | command u16 | data | 04 03 02 01
static void sendCmd(HardwareSerial &port, uint16_t cmd, const uint8_t *data, uint8_t n) {
  const uint8_t head[4] = {0xFD, 0xFC, 0xFB, 0xFA}, tail[4] = {0x04, 0x03, 0x02, 0x01};
  uint16_t len = 2 + n;
  port.write(head, 4);
  port.write((uint8_t)(len & 0xFF)); port.write((uint8_t)(len >> 8));
  port.write((uint8_t)(cmd & 0xFF)); port.write((uint8_t)(cmd >> 8));
  if (n) port.write(data, n);
  port.write(tail, 4);
  port.flush();
}
static void multiTarget(HardwareSerial &port) {
  const uint8_t enable[2] = {0x01, 0x00};
  sendCmd(port, 0x00FF, enable, 2); delay(100);   // open configuration
  sendCmd(port, 0x0090, nullptr, 0); delay(100);  // multi-target tracking
  sendCmd(port, 0x00FE, nullptr, 0); delay(50);   // close configuration
}

static void led(uint8_t r, uint8_t g, uint8_t b) {
#ifdef LED_SIMPLE
  digitalWrite(LED_PIN, (r | g | b) ? LOW : HIGH);
#elif defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
  rgbLedWrite(RGB_PIN, r, g, b);
#else
  neopixelWrite(RGB_PIN, r, g, b);
#endif
}

void setup() {
#ifdef LED_SIMPLE
  pinMode(LED_PIN, OUTPUT);
#endif
  Serial.begin(115200);                       // native USB: the baud value is ignored
  FrontRadar.setRxBufferSize(1024);
  RearRadar.setRxBufferSize(1024);
  FrontRadar.begin(RADAR_BAUD, SERIAL_8N1, FRONT_RX, FRONT_TX);
  RearRadar.begin(RADAR_BAUD, SERIAL_8N1, REAR_RX, REAR_TX);
  led(8, 8, 8);
  delay(500);                                 // let the radars boot
  multiTarget(FrontRadar);
  multiTarget(RearRadar);                     // harmless if no rear radar is fitted
}

void loop() {
  static uint32_t ledOffAt = 0, lastRetry = 0;
  bool f = front.poll();
  bool r = rear.poll();
  uint32_t now = millis();
  if (f || r) { led(0, f ? 24 : 0, r ? 24 : 0); ledOffAt = now + 25; }
  else if (ledOffAt && now > ledOffAt) {
    // Steady dim red (S3) or LED on (C3) if the front radar, or a rear radar that was working, goes quiet for 2 s
    bool quiet = (now - front.lastFrameMs > 2000) || (rear.frames && now - rear.lastFrameMs > 2000);
    led(quiet ? 10 : 0, 0, 0);
    ledOffAt = 0;
  }
  // A radar powered up after the bridge misses the start-up command: repeat it while it is silent
  if (now - lastRetry > 5000) {
    lastRetry = now;
    if (now - front.lastFrameMs > 3000) multiTarget(FrontRadar);
  }
  delay(1);
}
