# BTL-IoT-261 — VendoAI

Hệ thống gồm master YoloUNO, slave ESP32-S3 gắn servo/cảm biến, gateway Python trên PC, backend FastAPI/PostgreSQL và frontend React.

## Build và nạp firmware

Chạy từ thư mục gốc repo, cài Node.js/npm và PlatformIO trước:

```powershell
npm --prefix frontend ci
python firmwareMaster/web_gateway/scripts/provisioning_key.py
pio run -d firmwareMaster -e yolo_uno
pio run -d firmwareSlave -e esp32-s3-devkitc1-n16r8
```

Master dùng Arduino 3 và tích hợp sẵn web gateway từ `firmwareMaster/web_gateway`. Script `arduino.py` tự build React và đóng gói HTML/CSS/JS/ảnh vào flash. Không cần chạy script đóng gói riêng. Slave dùng Arduino 3 và ESP32Servo.

Nạp từng board, thay COM theo `pio device list`:

```powershell
pio run -d firmwareMaster -e yolo_uno -t upload --upload-port COM16
pio run -d firmwareSlave -e esp32-s3-devkitc1-n16r8 -t upload --upload-port COM17
```

File ứng dụng tương ứng nằm ở `firmwareMaster/.pio/build/yolo_uno/firmware.bin` và `firmwareSlave/.pio/build/esp32-s3-devkitc1-n16r8/firmware.bin`. YoloUNO dùng cấu hình flash 8 MB, slave N16R8 dùng 16 MB. Đóng Serial Monitor/gateway trước khi upload. Nếu board chưa vào download mode: giữ BOOT, nhấn/thả RESET rồi upload.

Project ESP-IDF `firmwareMaster/web_gateway/platformio.ini` là lựa chọn riêng cho board gateway 16 MB; với YoloUNO dùng lệnh `-d firmwareMaster -e yolo_uno` ở trên. Đường dẫn cũ `firmware/web_gateway` đã được thay thế.

## Chạy backend và web

```powershell
Copy-Item .env.example .env
python firmwareMaster/web_gateway/scripts/provisioning_key.py
docker compose up -d --build backend web ai-service
```

Chỉ copy `.env` lần đầu, không ghi đè cấu hình đang dùng. Nếu đã build firmware bằng key local, giữ cùng key khi chạy backend. Backend tự chạy Alembic migration trước khi khởi động. PostgreSQL và MQTT nằm trong Docker; máy thành viên không cần cài PostgreSQL.

- Web: http://localhost:8080
- Swagger: http://localhost:8000/docs
- Admin: `admin / admin123`
- Customer: `customer / customer123`

Chỉ có ADMIN và CUSTOMER. Admin quản trị, cấu hình Wi-Fi; customer đăng nhập vào `/shop` để mua hàng và xem đơn của mình. Các tài khoản operator/viewer cũ được vô hiệu hóa, lịch sử tham chiếu vẫn giữ lại. Các mật khẩu trên là mặc định cho môi trường đồ án, chỉnh được trong `.env`.

## Gateway USB và máy thành viên

Luồng dữ liệu: `slave → ESP-NOW → YoloUNO → USB → gateway.py → MQTT → backend → web`; gateway cũng có thể gửi CoreIoT khi bật cấu hình cloud.

```powershell
Copy-Item gateway/.env.example gateway/.env
python -m pip install -r gateway/requirements.txt
python gateway/gateway.py
```

Sửa SERIAL_PORT và BACKEND_MQTT_HOST trong `gateway/.env`. Máy chạy backend dùng `127.0.0.1`; máy thành viên dùng IP LAN host (mẫu hiện tại `192.168.2.167:11883`). Không mở Serial Monitor đồng thời với gateway trên cùng cổng. Xem [hướng dẫn gateway](gateway/README.md) để mở firewall LAN và kiểm tra kết nối.

## Web trên YoloUNO và cấu hình STA

Kết nối AP `VendoAI-Gateway`, mật khẩu `VendoAI123`, mở http://192.168.4.1. Web dùng cùng source React và asset với bản trên PC.

Chỉ tài khoản admin backend được cấp cấu hình STA. Lần đầu chưa có mạng: lấy mã phiên từ `/wifi`, mở web backend bằng tài khoản admin để cấp file cấu hình được ký, rồi nhập file trở lại thiết bị. Không cần nhập MAC hoặc setup key Serial. Khi đã online, admin thao tác trực tiếp trên web firmware. AP vẫn được giữ để khôi phục.

ESP32 cần truy cập được backend bằng IP LAN, không dùng localhost. Nếu cần mở backend HTTP cho ESP32, đổi bind `127.0.0.1:8000:8000` sang bind LAN phù hợp và cho phép cổng 8000 qua firewall trong mạng tin cậy. ESP-NOW mặc định kênh 1; khi master kết nối router, slave phải dùng cùng kênh router.

Chi tiết và key provisioning local: [firmwareMaster/web_gateway](firmwareMaster/web_gateway/README.md). Không commit `.env`, `Secrets.h`, `secrets_local.py` hay `provisioning_secret.h`.

## Mua hàng và thanh toán

Thanh toán hiện dùng sandbox chuyển khoản, không có tiền thật. Backend xác thực số tiền/nội dung theo đơn trước khi phát lệnh cấp hàng. Giao diện phân biệt thanh toán đã nhận, đang cấp hàng, hoàn tất, cần hoàn tiền và cần xác minh. Chỉ kết quả cấp hàng thành công mới trừ tồn kho; không tự phát lại chuyển động khi chưa rõ kết quả.

Việc build/test không thay thế kiểm chứng với mạch thật. AI/chat còn các kiểm thử nâng cấp chưa hoàn tất; các module đang làm dở không nằm trong lần hợp nhất này.
