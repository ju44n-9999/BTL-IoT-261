# Web gateway tích hợp YoloUNO

Source C trong thư mục này được nhúng vào firmware Arduino 3 của master qua `scripts/arduino.py`. Frontend dùng chung React/CSS/assets với web PC, không dùng CDN. Header nằm trong `inc/`, source C trong `src/`.

## Build YoloUNO

Từ gốc repo:

```powershell
npm --prefix frontend ci
pio run -d firmwareMaster -e yolo_uno
```

Script tự đóng gói UI vào `.pio/build/yolo_uno/web_gateway_artifacts/` của master. File bin cuối nằm ở `firmwareMaster/.pio/build/yolo_uno/firmware.bin`. Cấu hình ESP-IDF tại thư mục này dành riêng cho gateway 16 MB, không phải target YoloUNO 8 MB.

## Cấu hình Wi-Fi trực tiếp trên AP

1. Kết nối AP `VendoAI-Gateway`, mật khẩu `VendoAI123`.
2. Mở `http://192.168.4.1` hoặc `http://192.168.4.1/wifi`.
3. Nhập tên Wi-Fi (SSID), mật khẩu và địa chỉ máy chủ đang chạy, ví dụ `http://192.168.2.167:8080`.
4. Chọn **Lưu và kết nối Wi-Fi**, chờ trạng thái đã kết nối rồi mở giao diện chính.

Không cần đăng nhập, mã phiên, file cấu hình hay khóa ký. Mọi role và người chưa đăng nhập đều được lưu Wi-Fi. Thông tin lưu trong NVS; thiết bị tự kết nối lại mạng đã lưu sau reboot, AP vẫn bật để cấu hình lại nếu đổi mạng. Mật khẩu đã lưu không trả về trình duyệt; cần nhập lại khi lưu. Backend tại máy chủ phải truy cập được từ mạng của board. Slave ESP-NOW phải cùng kênh với master sau khi master nối Wi-Fi.

API local: `GET /device/network` đọc trạng thái (không trả mật khẩu); `POST /device/network` nhận JSON `{ssid,password,backend_url}` trực tiếp. Quyền admin trên backend và API điều khiển phần cứng không thay đổi.

## Telemetry và quyền

Master quan sát một slave đang gửi telemetry, kiểm tra độ mới từng ngăn và xuất USB JSON: distances_mm, slots, wifi_channel, radio_ready. Gateway PC hỗ trợ cả frame cũ chỉ có distances_mm và frame mới có thông tin từng ngăn. Khoảng cách lỗi là null; stock là có/hết, không phải số lượng tồn kho. Góc servo là lệnh PWM.

ADMIN quản trị. CUSTOMER dùng `/shop` và đơn của mình. API cấu hình phần cứng kiểm tra quyền admin qua backend. Riêng cấu hình Wi-Fi local mở cho mọi người đã kết nối được tới thiết bị.

Trang `/shop` dùng QR sandbox và backend xác thực thanh toán trước khi dispatch. Kết quả SUCCESS/FAILED/TIMEOUT được phản ánh riêng với trạng thái thanh toán; chưa thử giao dịch trên mạch thật trong lần merge này.
