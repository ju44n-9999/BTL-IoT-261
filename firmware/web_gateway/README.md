# Web gateway ? React UI, customer checkout v? admin Wi-Fi

Giao di?n firmware d?ng c?ng source React/CSS/assets v?i web th?ng th??ng, m? trang ??ng nh?p/dashboard. Kh?ng c?n m?c ??nh m? trang setup servo v?i m? Serial/MAC.

## Quy?n

- ADMIN: qu?n tr? v? c?p c?u h?nh Wi-Fi.
- CUSTOMER: ??ng nh?p v?o `/shop`, ch? mua h?ng v? xem ??n c?a m?nh. API v?n h?nh v? WebSocket m?y b? ch?n.

## C?u h?nh Wi-Fi b?ng t?i kho?n admin backend

L?n ??u AP ch?a c? m?ng n?n ESP32 kh?ng th? g?i backend ?? ki?m tra ??ng nh?p. Lu?ng bootstrap d?ng file do backend admin k?, kh?ng d?ng t?i kho?n admin ri?ng tr?n ESP32:

1. Tr?n host backend, ch?y `python firmware/web_gateway/scripts/provisioning_key.py` ?? ??ng b? key local v?i `.env`. Key kh?ng ???c in ho?c commit. Rebuild backend v? firmware sau khi t?o/??i key. D?ng b?n bin build t? host n?y cho c?c thi?t b? c?a c?ng h? th?ng.
2. K?t n?i AP, m? `http://192.168.4.1/wifi`, sao ch?p m? phi?n thi?t b?. Gi? board ?ang b?t.
3. M? web backend tr?n m?ng LAN, ??ng nh?p ADMIN ? Wi-Fi. Nh?p m? phi?n, SSID/password v? ??a ch? backend m? ESP32 truy c?p ???c; t?i file `vendoai-wifi.json`.
4. Quay l?i AP v? nh?p file. ESP32 x?c minh HMAC v? nonce c?a phi?n hi?n t?i tr??c khi l?u NVS. File b? s?a ho?c thu?c phi?n kh?c b? t? ch?i; c?u h?nh ?? d?ng kh?ng th? d?ng l?i.
5. Thi?t b? k?t n?i STA v? gi? AP ?? ph?c h?i. K?nh ESP-NOW theo k?nh router khi d?ng AP+STA; slave ph?i c?ng k?nh.

Khi ?? online, admin ??ng nh?p ngay tr?n web firmware c? th? c?p v? l?u tr?c ti?p. Quy?n API thi?t b? c?ng ???c x?c minh qua backend, kh?ng tin role do browser g?i. File c?u h?nh ch?a m?t kh?u Wi-Fi; ch? chuy?n cho thi?t b? ??ch. Ch? k? ch? d?ng ???c ??n khi ?p d?ng th?nh c?ng ho?c board reboot. Key HMAC l? b? m?t deployment, firmware tr?ch xu?t ???c key n?u ng??i kh?c c? quy?n ??c flash; ??y l? c? ch? provisioning trong ph?m vi ?? ?n, kh?ng ph?i secure element.

N?u backend Docker ch? bind `127.0.0.1:8000`, ESP32 ch?a g?i ???c. M? bind theo IP LAN v? firewall c?ng 8000 trong LAN tr??c khi c?u h?nh URL; kh?ng d?ng localhost.

## Mua h?ng v? k?t qu?

CUSTOMER d?ng trang `/shop` chung cho web React v? firmware: ch?n s?n ph?m ? QR sandbox ? thanh to?n m? ph?ng ? ch? k?t qu?. Backend t? l?y s? ti?n/reference t? ??n, ??i chi?u v? ch? dispatch sau thanh to?n ?? l?u. Customer kh?ng th? t? g?i gi? ho?c c? paid ?? m? servo.

K?t qu? t? giao th?c control/result ???c ??ng b?:

- SUCCESS: ho?n t?t, tr? m?t ??n v? t?n kho duy nh?t.
- FAILED: c?n ho?n thanh to?n m? ph?ng, kh?ng tr? t?n kho.
- TIMEOUT/UNKNOWN: c?n x?c minh, kh?ng t? ph?t l?i l?nh.

Hi?n gateway USB/master v?n ch?a c? l?nh c?p h?ng c? x?c nh?n h?ng r?i. V? v?y ???ng c?p h?ng th?t ch?a ho?n t?t; d?ng simulator ri?ng ho?c test backend ?? th? th?nh c?ng/th?t b?i. Kh?ng ch?y simulator c?ng m? VENDO_01 v?i m?y th?t trong c?ng m?t phi?n test.

---

## T?i li?u ph?n c?ng tr??c ??y

# Web gateway ESP32-S3 — BTL-IoT-261

> Hướng dẫn cho thành viên: [build/nạp hai board, chạy backend không Docker và
> chuẩn bị dùng backend/database cloud](../../README.md). Build và thử
> `/hardware` không yêu cầu cài PostgreSQL; dịch vụ cloud sẽ được cấp sau.

Gateway dùng C, ESP-IDF/FreeRTOS, PlatformIO; board N16R8, flash 16 MB.
Trình duyệt chạy chính frontend React/CSS/assets của repo này. MCU phục vụ
bundle từ flash, không chạy React, không dùng CDN hay server ảnh bên ngoài.

## Hai board và cấu trúc

- Gateway: project `firmware/web_gateway`, nhận HTTP và gửi lệnh ESP-NOW.
- Controller: project `firmware`, môi trường `esp32-s3-devkitc1-n16r8`, gắn
  3 servo SG90 và 3 cảm biến VL53L0X. Dùng platform 6.7.0 / Arduino 2.0.16
  tương thích API LEDC hiện tại. Phải nạp lại cả hai board để dùng giao thức mới.

```
web_gateway/
  inc/
    ap_config.h         # SSID, mật khẩu và kênh AP cố định
    network.h           # API Wi-Fi AP/STA
    server.h            # API khởi động HTTP
    control_bridge.h    # API ESP-NOW, peer, trạng thái lệnh
    radio_protocol.h    # Định dạng và parser telemetry
    web_assets.h        # Manifest tự sinh khi build
  src/
    main.c              # NVS -> Wi-Fi -> ESP-NOW -> HTTP
    network.c
    server.c
    control_bridge.c
    radio_protocol.c
    CMakeLists.txt
  scripts/
    prepare.py
    build_ui.py
  generated/web.bin
  tests/                # Test parser C và UI trình duyệt
  platformio.ini
  partitions.csv
  sdkconfig.defaults
```

Header ở `inc/`, mã C ở `src/`. Project gateway không ghi đè entry point
`firmware/src/main.cpp` của controller; mỗi board nạp một firmware riêng.
Không có phân vùng OTA trong cấu hình gateway này.

## Build và nạp

Từ thư mục gốc repo, trong terminal PlatformIO:

```powershell
cd frontend
npm ci
cd ..
pio run -d firmware -e esp32-s3-devkitc1-n16r8
pio run -d firmware/web_gateway
```

Chọn đúng COM của từng board khi nạp:

```powershell
pio run -d firmware -e esp32-s3-devkitc1-n16r8 -t upload --upload-port COM_CONTROLLER
pio run -d firmware/web_gateway -t upload --upload-port COM_GATEWAY
pio device monitor -d firmware/web_gateway -p COM_GATEWAY -b 115200
```

Thay `COM_CONTROLLER`, `COM_GATEWAY` bằng cổng thật. Nếu `pio` chưa có trên PATH,
trên máy này dùng `& "$env:USERPROFILE\.platformio\penv\Scripts\platformio.exe"`
thay cho `pio`. Build gateway tự build frontend ở mode `firmware`, nén gzip và
nhúng bundle vào flash; không cần `uploadfs`. Cần Node.js/npm và dependencies
frontend đã được cài. Chỉ các màn hình của mode firmware mới có điều khiển local.

## Kết nối AP, cấu hình STA và ghép controller

1. AP cố định: SSID **VendoAI-Gateway**, mật khẩu **VendoAI123**, IP
   **192.168.4.1**, kênh mặc định **1**. Đổi tại `inc/ap_config.h` rồi build/nạp
   lại. Mật khẩu AP ngẫu nhiên đã lưu từ phiên bản cũ không còn được dùng;
   không cần xóa NVS, cấu hình STA và MAC controller vẫn được giữ.
   Mã cấu hình để mở khóa điều khiển là mã riêng, in trong Serial Monitor
   gateway và đổi sau mỗi reboot; không phải mật khẩu kết nối Wi-Fi AP.
2. Kết nối Wi-Fi AP đó, mở `http://192.168.4.1/hardware` hoặc `/`. Nhập mã
   cấu hình, rồi nhập Local MAC in trong Serial Monitor của controller.
3. Khai báo kênh của controller, mặc định 1. Hai board phải cùng kênh Wi-Fi.
   Ô kênh trên web không đổi kênh controller từ xa. Gateway chỉ nhận dữ liệu
   từ MAC đã cấu hình và gửi lệnh unicast tới board đó.
4. `/wifi` dùng để lưu SSID, mật khẩu STA và địa chỉ backend vào NVS. AP vẫn
   hoạt động khi STA lỗi. STA dùng kênh của router: cần đặt router hoặc
   `ESPNOW_WIFI_CHANNEL` của controller cùng kênh gateway. Kênh sai sẽ khóa nút.
5. Khi dùng các tab quản lý backend, nhập origin LAN, ví dụ
   `http://192.168.1.100:8000`, không dùng localhost hoặc thêm `/api`.
   NVS lưu cấu hình qua reboot; backend phải truy cập được từ mạng STA.

Trang điều khiển local không cần đăng nhập backend. Token backend hết hạn không
được chuyển trang local sang login. Điều khiển local không tạo đơn thanh toán
hoặc cập nhật sổ tồn kho backend. Các tab quản lý hiện có vẫn dùng backend;
AI vẫn chạy trên máy backend. Bản firmware dùng polling 15 giây ở tổng quan
thay đường WebSocket; trang hardware lấy trạng thái mỗi giây.

## Flag, cảm biến và xác nhận

- `servo=1`: đặt PWM 90°, tự đóng về 180° sau 3 giây.
- `servo=0`: đóng ngay về 180°. UI không gửi góc tùy ý.
- Controller phát mỗi giây: `id`, `stock`, `servo`, `seq`, `distance_mm`,
  `sensor_status`, `angle_deg`, `command_seq`.
- Khoảng cách dùng mm. Timeout/ngoài phạm vi/chưa sẵn sàng trả `null` và hiện
  trạng thái lỗi, không chuyển thành 0 mm. `angle_deg` là góc PWM được đặt,
  không phải encoder hoặc phản hồi vị trí cơ khí.
- HTTP 202 / ESP-NOW đã nhận lệnh gửi chỉ có nghĩa đã gửi, chưa phải servo
  đã quay. Gateway xác nhận khi controller trả đúng `command_seq` và flag
  trong 5 giây. Không tự gửi lại khi hết hạn, tránh mở ngăn lặp.
- Dữ liệu quá 5 giây hoặc không có dữ liệu sẽ khóa điều khiển và ẩn số đo cũ.
- Callback Wi-Fi chỉ đẩy frame vào queue; task FreeRTOS riêng phân tích JSON.

API local đều cần header `X-Setup-Key`:

```
GET  /device/control
POST /device/control/peer     {"mac":"24:6F:28:12:34:56","channel":1}
POST /device/control/command  {"id":1,"servo":1}
```

## Kiểm tra

```powershell
pio test -d firmware -e native
node firmware/web_gateway/tests/browser.cjs
```

Test browser cần Playwright và Chrome đã có trên máy phát triển. Fixtures chỉ
nằm trong test, không được đưa vào bundle. Test xác minh 8 tab VI/EN, tài nguyên,
flag mở/đóng, pending/ACK/timeout, lỗi cảm biến, kênh sai, dữ liệu cũ và mobile.
Parser C kiểm tra giới hạn payload, trường trùng, số không nguyên và giá trị mm.

Chưa xác minh radio/nguồn servo/cảm biến trên hai board thật. Cần kiểm tra mất
nguồn controller, mất radio, auto-close và lỗi cảm biến sau khi nạp. Các servo
không có phản hồi vị trí: ACK chỉ xác nhận xử lý lệnh đặt PWM.

## Giao diện được lấy từ đâu?

`frontend/src` chứa React/TypeScript, `frontend/public/assets` chứa ảnh PNG/SVG.
Khi chạy `pio run -d firmware/web_gateway` (hoặc target upload), hook
`scripts/prepare.py` gọi `scripts/build_ui.py`. Script chạy build Vite mode
`firmware`, tạo HTML/CSS/JS trong `build-ui/`, nén và đóng gói thành
`generated/web.bin` cùng manifest `inc/web_assets.h`. PlatformIO và CMake nhúng
binary này vào `firmware.bin`. HTTP server C đọc từ flash và trả cho trình
duyệt render. Không cần chạy máy tính/Vite hay `uploadfs` sau khi đã nạp.

Sửa UI ở `frontend/`, sau đó build và nạp lại gateway để cập nhật giao diện.
Sửa `web_assets.h` hoặc `web.bin` bằng tay sẽ bị ghi đè trong lần build kế tiếp.
