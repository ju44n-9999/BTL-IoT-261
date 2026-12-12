#include "ServoWeb.h"

#include <EspNowLink.h>
#include <TrayServo.h>
#include <WebServer.h>
#include <WiFi.h>
#include <esp_random.h>

namespace {

constexpr char apName[] = "Vending-Slave";
constexpr char apPassword[] = "SlaveServo-261";
const IPAddress apAddress(192, 168, 4, 1);
const IPAddress apSubnet(255, 255, 255, 0);
WebServer server(apAddress);
bool webReady = false;
char formToken[17];

bool isAccessPointRequest() {
  const String host = server.hostHeader();
  return server.client().localIP() == apAddress &&
         (host == "192.168.4.1" || host == "192.168.4.1:80");
}

void showControls() {
  if (!isAccessPointRequest()) {
    server.send(403, "text/plain; charset=utf-8", "Truy cập qua 192.168.4.1.");
    return;
  }

  String page;
  page.reserve(3200);
  page += R"html(<!doctype html>
<html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Điều khiển servo</title>
<style>
  *{box-sizing:border-box}body{margin:0;padding:32px 16px;background:#eef1f5;color:#17243a;font:16px system-ui,sans-serif}
  main{max-width:32rem;margin:auto}h1{font-size:1.65rem}
  form{margin:12px 0;padding:16px;background:white;border:1px solid #d5dce5;border-radius:12px}
  .row{display:flex;align-items:center;justify-content:space-between;margin-bottom:12px}
  .actions{display:grid;grid-template-columns:1fr 1fr;gap:8px}
  button{font:inherit;font-weight:600;min-height:44px;border:1px solid #2354a0;border-radius:8px;cursor:pointer;color:white;background:#2354a0}
  button[value="close"]{color:#2354a0;background:white}button:disabled{opacity:.5;cursor:default}
</style></head><body>
<main><h1>Điều khiển servo</h1>
)html";

  for (unsigned trayIndex = 0; trayIndex < trayServoCount(); ++trayIndex) {
    const char *status = trayServoStatus(trayIndex);
    const char *disabled = strcmp(status, "không rõ") == 0 ? " disabled" : "";

    page += F("<form method='post' action='/servo'><div class='row'><strong>Khay ");
    page += trayIndex + 1;
    page += F("</strong><span>");
    page += status;
    page += F("</span></div><input type='hidden' name='tray' value='");
    page += trayIndex + 1;
    page += F("'><input type='hidden' name='token' value='");
    page += formToken;
    page += F("'><div class='actions'><button name='action' value='open'");
    page += disabled;
    page += F(">Mở</button><button name='action' value='close'");
    page += disabled;
    page += F(">Đóng</button></div></form>");
  }

  page += F("</main></body></html>");
  server.sendHeader("Cache-Control", "no-store");
  server.send(200, "text/html; charset=utf-8", page);
}

void changeServo() {
  if (!isAccessPointRequest() || server.arg("token") != formToken) {
    server.send(403, "text/plain; charset=utf-8", "Yêu cầu không hợp lệ. Hãy mở lại trang điều khiển.");
    return;
  }

  const String tray = server.arg("tray");
  const String action = server.arg("action");
  if (tray.length() != 1 || tray[0] < '1' || tray[0] > '9' ||
      (action != "open" && action != "close")) {
    server.send(400, "text/plain; charset=utf-8", "Khay hoặc thao tác không hợp lệ.");
    return;
  }

  const unsigned trayIndex = tray[0] - '1';
  if (trayIndex >= trayServoCount()) {
    server.send(400, "text/plain; charset=utf-8", "Khay không hợp lệ.");
    return;
  }

  if (!setTrayServoOpen(trayIndex, action == "open")) {
    server.send(503, "text/plain; charset=utf-8", "Servo của khay chưa sẵn sàng.");
    return;
  }

  server.sendHeader("Location", "/");
  server.send(303);
}

}  // namespace

void setupServoWeb() {
  if (!WiFi.softAPConfig(apAddress, apAddress, apSubnet) ||
      !WiFi.softAP(apName, apPassword, vending::radioChannel)) {
    WiFi.softAPdisconnect(true);
    return;
  }

  snprintf(formToken, sizeof(formToken), "%08lx%08lx",
           static_cast<unsigned long>(esp_random()), static_cast<unsigned long>(esp_random()));
  server.on("/", HTTP_GET, showControls);
  server.on("/servo", HTTP_POST, changeServo);
  server.begin();
  webReady = true;
}

void handleServoWeb() {
  if (webReady) {
    server.handleClient();
  }
}
