# Web gateway tích hợp YoloUNO

Source C trong thư mục này được nhúng vào firmware Arduino 3 của master qua `scripts/arduino.py`. Frontend dùng chung React/CSS/assets với web PC, không dùng CDN. Header nằm trong `inc/`, source C trong `src/`.

## Build YoloUNO

Từ gốc repo:

```powershell
npm --prefix frontend ci
python firmwareMaster/web_gateway/scripts/provisioning_key.py
pio run -d firmwareMaster -e yolo_uno
```

Script tự đóng gói UI vào `.pio/build/yolo_uno/web_gateway_artifacts/` của master. File bin cuối nằm ở `firmwareMaster/.pio/build/yolo_uno/firmware.bin`. Cấu hình ESP-IDF tại thư mục này dành riêng cho gateway 16 MB, không phải target YoloUNO 8 MB.

## Admin Wi-Fi dùng chung backend

Backend có cùng PROVISIONING_SECRET với file local `inc/provisioning_secret.h`; script trên đồng bộ hai giá trị và không in key. Cả `.env` và header secret đều bị Git bỏ qua. Build firmware trên host sở hữu key, hoặc dùng bin do host build.

1. Kết nối AP `VendoAI-Gateway` / `VendoAI123`; mở `/wifi` và sao chép mã phiên.
2. Giữ board đang bật. Đăng nhập admin trên web backend → Wi-Fi; nhập mã phiên, SSID/password và backend URL trong LAN, tải file cấu hình được ký.
3. Quay lại AP, nhập file. Thiết bị xác minh HMAC và nonce trước khi ghi NVS. File bị sửa hoặc đã dùng/thuộc phiên khác bị từ chối.
4. Master kết nối STA và giữ AP phục hồi. Khi online, admin có thể cấu hình trực tiếp bằng cùng tài khoản backend.

Không dùng tài khoản admin riêng trên ESP32, không yêu cầu setup key từ Serial. File cấu hình chứa mật khẩu Wi-Fi, chỉ chuyển cho thiết bị đích. Chữ ký có hiệu lực đến khi dùng hoặc reboot. Key nằm trong firmware, không phải cơ chế chống trích xuất flash.

Backend HTTP phải truy cập được bằng IP LAN. Bind 127.0.0.1 của Docker không nhận kết nối từ ESP32. Khi STA theo kênh router, slave ESP-NOW cũng phải cùng kênh.

## Telemetry và quyền

Master quan sát một slave đang gửi telemetry, kiểm tra độ mới từng ngăn và xuất USB JSON: distances_mm, slots, wifi_channel, radio_ready. Gateway PC hỗ trợ cả frame cũ chỉ có distances_mm và frame mới có thông tin từng ngăn. Khoảng cách lỗi là null; stock là có/hết, không phải số lượng tồn kho. Góc servo là lệnh PWM.

ADMIN quản trị và cấp cấu hình. CUSTOMER chỉ dùng `/shop` và đơn của mình. API cấu hình phần cứng kiểm tra quyền qua backend; API lưu Wi-Fi yêu cầu cấu hình đã được backend admin ký.

Trang `/shop` dùng QR sandbox và backend xác thực thanh toán trước khi dispatch. Kết quả SUCCESS/FAILED/TIMEOUT được phản ánh riêng với trạng thái thanh toán; chưa thử giao dịch trên mạch thật trong lần merge này.
