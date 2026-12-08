/*
 * P2 - ESP32FirmwareController
 * Asistente Tecnologico Inteligente - periferico USB (boton fisico + LED RGB)
 *
 * Protocolo serie (115200 baudios, un JSON por linea):
 *   ESP32 -> PC : {"event":"button","type":"short"} | {"event":"button","type":"long"}
 *                 {"event":"hello","fw":"1.0.0"}
 *   PC -> ESP32 : {"cmd":"led","state":"ESCUCHA"}
 *
 * Regla del manual: el ESP32 es 100% pasivo. No decide estados ni tiene
 * temporizadores de estado. Solo reporta el boton y pinta lo que le mandan.
 *
 * Conexiones (cambiar los #define si tu placa usa otros pines):
 *   Boton : entre PIN_BUTTON y GND (usa pull-up interno)
 *   LED RGB catodo comun: R->PIN_LED_R, G->PIN_LED_G, B->PIN_LED_B (resistencias de 220 ohm)
 *   Si tu LED es anodo comun, cambia LED_COMMON_ANODE a 1.
 *
 * Probado para Arduino-ESP32 core 2.x y 3.x (usa analogWrite).
 */

#include <Arduino.h>

#define FW_VERSION "1.0.0"
#define PIN_BUTTON 4
#define PIN_LED_R 25
#define PIN_LED_G 26
#define PIN_LED_B 27
#define LED_COMMON_ANODE 0

#define DEBOUNCE_MS 30
#define LONG_PRESS_MS 800

class ESP32FirmwareController {
 public:
  ESP32FirmwareController(int pinButton, int pinLedRgb)
      : pin_button(pinButton), pin_led_rgb(pinLedRgb) {}

  void begin() {
    pinMode(pin_button, INPUT_PULLUP);
    pinMode(PIN_LED_R, OUTPUT);
    pinMode(PIN_LED_G, OUTPUT);
    pinMode(PIN_LED_B, OUTPUT);
    setRgb(0, 0, 0);
    send_serial_json("hello");
  }

  // Lee el boton con antirrebote y distingue pulsacion corta/larga.
  void loop_read_button() {
    bool pressed = digitalRead(pin_button) == LOW;
    unsigned long now = millis();
    if (pressed != lastRaw) {
      lastRaw = pressed;
      lastChange = now;
    }
    if (now - lastChange < DEBOUNCE_MS) return;

    if (pressed && !isDown) {
      isDown = true;
      downAt = now;
      longSent = false;
    } else if (pressed && isDown && !longSent && now - downAt >= LONG_PRESS_MS) {
      longSent = true;
      send_serial_json("long");
    } else if (!pressed && isDown) {
      isDown = false;
      if (!longSent) send_serial_json("short");
    }
  }

  // Cambia el patron segun el nombre del estado recibido de la PC.
  void apply_led_pattern(const String& state_name) {
    currentState = state_name;
  }

  // Envia un evento a la PC. event_type: "short", "long" o "hello".
  void send_serial_json(const String& event_type) {
    if (event_type == "hello") {
      Serial.print("{\"event\":\"hello\",\"fw\":\"");
      Serial.print(FW_VERSION);
      Serial.println("\"}");
    } else {
      Serial.print("{\"event\":\"button\",\"type\":\"");
      Serial.print(event_type);
      Serial.println("\"}");
    }
  }

  // Lee comandos de la PC sin bloquear.
  void loop_read_serial() {
    while (Serial.available() > 0) {
      char c = (char)Serial.read();
      if (c == '\n') {
        handleLine(inputLine);
        inputLine = "";
      } else if (c != '\r' && inputLine.length() < 128) {
        inputLine += c;
      }
    }
  }

  // Dibuja el patron actual (parpadeos y pulsos) sin usar delay().
  void loop_render_led() {
    unsigned long t = millis();
    if (currentState == "ESCUCHA") {
      setRgb(0, 60, 255);                                   // azul fijo
    } else if (currentState == "PROCESAMIENTO") {
      int v = breathe(t, 1200);                              // morado respirando
      setRgb(v * 6 / 10, 0, v);
    } else if (currentState == "EJECUCION") {
      int v = breathe(t, 600);                               // cian rapido
      setRgb(0, v, v);
    } else if (currentState == "RESPUESTA") {
      setRgb(0, 200, 60);                                    // verde
    } else if (currentState == "NOTIFICACION") {
      bool on = (t / 300) % 2 == 0;                          // naranja intermitente
      setRgb(on ? 255 : 0, on ? 90 : 0, 0);
    } else if (currentState == "ERROR") {
      setRgb(255, 0, 0);                                     // rojo
    } else {
      setRgb(0, 0, 0);                                       // ESPERA: apagado
    }
  }

 private:
  int pin_button;
  int pin_led_rgb;  // se conserva por el diagrama; los 3 canales estan en los #define
  bool lastRaw = false;
  bool isDown = false;
  bool longSent = false;
  unsigned long lastChange = 0;
  unsigned long downAt = 0;
  String inputLine = "";
  String currentState = "ESPERA";

  void handleLine(const String& line) {
    if (line.indexOf("\"cmd\":\"led\"") < 0) return;
    int key = line.indexOf("\"state\":\"");
    if (key < 0) return;
    int start = key + 9;
    int end = line.indexOf('"', start);
    if (end > start) apply_led_pattern(line.substring(start, end));
  }

  int breathe(unsigned long t, unsigned long period) {
    float phase = (float)(t % period) / (float)period;
    float v = 0.5f - 0.5f * cosf(phase * 2.0f * PI);
    return (int)(20 + v * 235);
  }

  void setRgb(int r, int g, int b) {
    if (LED_COMMON_ANODE) {
      r = 255 - r; g = 255 - g; b = 255 - b;
    }
    analogWrite(PIN_LED_R, r);
    analogWrite(PIN_LED_G, g);
    analogWrite(PIN_LED_B, b);
  }
};

ESP32FirmwareController controller(PIN_BUTTON, PIN_LED_R);

void setup() {
  Serial.begin(115200);
  delay(200);
  controller.begin();
}

void loop() {
  controller.loop_read_serial();
  controller.loop_read_button();
  controller.loop_render_led();
  delay(5);
}
