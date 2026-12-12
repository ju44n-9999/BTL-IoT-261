# Kết nối phần cứng thật với dashboard và CoreIoT

Luồng dữ liệu:

`VL53L0X/SG90 → firmwareSlave → ESP-NOW kênh 1 → firmwareMaster → USB serial → gateway.py`

Gateway gửi song song tới CoreIoT (`v1/gateway/*`) và MQTT local (`vendoai/v1/*`) khi bật bridge. Backend lưu PostgreSQL, dashboard đọc API/WebSocket. Không cần frontend đọc trực tiếp dữ liệu cloud.

## 1. Build và nạp

Tại thư mục gốc repository:

```sh
pio run -d firmwareSlave -e esp32-s3-devkitc1-n16r8
pio run -d firmwareMaster -e yolo_uno
```

Thêm `-t upload --upload-port <COM hoặc /dev/ttyACM…>` cho đúng board. Không dùng `yolo_uno_demo` khi kiểm tra thiết bị thật. Board master và slave phải cùng kênh 1. Master ghim MAC controller đầu tiên gửi telemetry hợp lệ cho tới khi reboot; bật đúng một slave của máy trong lúc ghép. Đây chưa phải ghép cặp có mã hóa/xác thực.

## 2. Chạy web/backend

```sh
docker compose up -d --build backend web ai-service
```

Dashboard http://localhost:8080. MQTT local đã ánh xạ cổng `11883`, database nằm trong Docker. Seed tạo `VENDO_01`, `VENDO_01-CONTROL`, `VENDO_01-SENSOR`, các ngăn A01/A02/A03. Mapping radio id 1/2/3 tương ứng A01/A02/A03. Nếu dùng mã khác, phải tạo machine/devices/slots phù hợp trước.

## 3. Chạy gateway trên máy đang cắm USB

Không mở Serial Monitor cùng lúc với gateway. Dùng Python trên Windows nếu cổng COM thuộc Windows; chạy gateway trong WSL chỉ khi USB đã được attach vào WSL.

```powershell
python -m pip install -r gateway/requirements.txt
$env:BACKEND_MQTT_ENABLED="true"
$env:BACKEND_MQTT_HOST="127.0.0.1"
$env:BACKEND_MQTT_PORT="11883"
$env:BACKEND_MACHINE_ID="VENDO_01"
python gateway/gateway.py --serial-port COM5 --device <ten-thiet-bi-CoreIoT>
```

Thay COM5 và tên thiết bị bằng thông tin thật. Token CoreIoT được hỏi kín trong terminal hoặc đọc từ file local `gateway/secrets_local.py` theo example. Không commit token. Username/password MQTT local đọc từ `BACKEND_MQTT_USERNAME` / `BACKEND_MQTT_PASSWORD`; mặc định dùng tài khoản device của Compose, phải đổi tương ứng nếu đã tùy chỉnh broker.

Linux/WSL dùng `export BACKEND_MQTT_ENABLED=true`, `export BACKEND_MACHINE_ID=VENDO_01`, sau đó chạy `python gateway/gateway.py --serial-port /dev/ttyACM0 --device <ten-CoreIoT>`. Không truyền token trên command line.

`--host` và `--tls` phải khớp broker CoreIoT hiện có. Tên thiết bị cloud có thể khác mã VENDO_01; bridge local map độc lập bằng BACKEND_MACHINE_ID. Đừng dùng cùng tài khoản gateway cloud cho hai tiến trình MQTT cạnh tranh sở hữu cùng thiết bị.

## 4. Xác minh dữ liệu thật

- Xem máy VENDO_01 → tab dữ liệu máy: khoảng cách, tình trạng cảm biến, phát hiện sản phẩm và góc PWM servo.
- Thay đổi vật trước từng cảm biến: kiểm tra đúng ngăn A01/A02/A03, đồng thời xem các key tray1/2/3 trên CoreIoT.
- Slave gửi heartbeat ESP-NOW mỗi 5 giây và phát sớm khi tồn kho hoặc servo đổi trạng thái. Master đánh dấu đường radio nhị phân offline sau 8 giây thiếu bản tin. Ngắt hẳn gateway: backend đánh dấu stale theo timeout heartbeat (mặc định 30 giây).
- Lỗi cảm biến truyền null kèm trạng thái lỗi, không biến thành 0 mm.
- Góc servo là lệnh PWM, không phải góc đo thực tế. Stock là có/hết, không phải số lượng sản phẩm.

## Công tắc servo trên CoreIoT

Nạp firmware mới cho cả master và slave. Lệnh này dùng đường ESP-NOW nhị phân với cùng khóa `RadioKey.h` trên hai board. Master phải hoạt động cùng kênh 6 với slave nhị phân. Chạy gateway với TLS cho CoreIoT, trên cổng TLS của broker. Ví dụ nếu broker dùng cổng `8883`:

```sh
gateway/.venv/bin/python gateway/gateway.py --coreiot --tls --mqtt-port 8883
```

Chỉ cấp quyền gửi RPC trên thiết bị này cho tài khoản vận hành. Trong dashboard, thêm **Control widgets → Single Switch** và chọn device `vending-machine-01` (hoặc tên đặt trong `COREIOT_DEVICE_NAME`). Cấu hình cho khay 1:

| Mục | Giá trị |
|---|---|
| Initial State | Get Time Series, key `tray1_servo`, giá trị ON là `1` |
| Turn On | Execute RPC, method `setServo`, JSON parameters `{"tray_id":1,"open":true}` |
| Turn Off | Execute RPC, method `setServo`, JSON parameters `{"tray_id":1,"open":false}` |
| Disabled State | Get Time Series, key `tray1_servo_online`, disabled khi giá trị là `false` |

Đặt timeout widget khoảng 5 giây và tắt **Persistent request** để thao tác không bị xếp hàng chờ thiết bị online lại. Nhân đôi widget cho khay 2 và 3 rồi đổi cả key và `tray_id`. Servo tự đóng sau 3 giây. Trạng thái switch lấy từ telemetry slave, với `1` là mở, `0` là đóng và `-1` là không có trạng thái khả dụng. ACK xác nhận lệnh PWM được áp dụng. Phần cứng chưa đo góc thực hay xác nhận hàng đã rơi.

## Nhả hàng từ backend VendoAI

Khi bật MQTT local, gateway nhận lệnh `DISPENSE` của `BACKEND_MACHINE_ID`, ánh xạ A01/A02/A03 sang khay 1/2/3 và gửi `paymentResult` qua USB. Gateway gửi ACK khi tiếp nhận lệnh và lưu `command_id` tại `gateway/.state/backend_dispense.sqlite3` để tránh gửi lại lệnh đã xử lý, kể cả sau khi khởi động lại.

- Firmware từ chối rõ ràng, ví dụ khay trống, thì gateway báo `FAILED`.
- Firmware báo servo chạy xong hoặc kết quả chưa rõ thì gateway ghi `UNKNOWN` và dừng xử lý lệnh đó. Backend dùng timeout kết quả hiện có để chuyển lần nhả sang `UNKNOWN` và đơn sang `REVIEW_REQUIRED`. Tồn kho chỉ được trừ khi giao dịch được xác nhận thành công.
- Sau khi kiểm tra hàng thực tế, người vận hành có thể đối soát giao dịch thủ công. Để tự động hoàn tất đơn cần cảm biến ở đường rơi và tín hiệu xác nhận gắn với đúng lệnh. Ba cảm biến đo tồn trong khay chỉ cung cấp trạng thái có hàng hoặc hết hàng.

Để thử tín hiệu thành công mô phỏng, nạp slave với môi trường PlatformIO `esp32-s3-devkitc1-n16r8-simulated-dispense` và master với môi trường `yolo_uno` của cùng bản code. Khi chấp nhận lệnh nhả, slave mở servo trong 2 giây, đóng lại rồi trả `simulated_success`. Gateway chuyển tiếp trạng thái này trong RPC CoreIoT. Với đơn VendoAI, gateway lưu và gửi `SIMULATED_SUCCESS` qua `control/result` đến khi backend xác nhận `RECEIVED`. [Backend](BACKEND_GATEWAY_REQUIREMENTS.md) chuyển đơn sandbox đã thanh toán và có `refund_status=NONE` sang `SIMULATED_COMPLETED`, giữ nguyên tồn kho. Bản slave mặc định vẫn dùng chu kỳ thông thường.

Backend CoreIoT connector mặc định tắt. Gateway PC hiện sở hữu kết nối telemetry cloud; AI/outbox backend chỉ đồng bộ khi cấu hình connector riêng đúng thiết bị/credential. Việc model AI phân tích trực tiếp stream cần cửa sổ mẫu cùng timestamp/uptime và model đã huấn luyện; dashboard chỉ hiển thị dữ liệu đo/thống kê khi chưa có model.

Các bước kiểm thử trên chỉ được coi là đạt sau khi thực hiện với hai board và tenant CoreIoT thật.

## Chưa cấu hình CoreIoT

Master dùng YoloUNO (`yolo_uno`), slave dùng ESP32-S3. Có thể chạy riêng backend/web trước:

```powershell
$env:BACKEND_MQTT_ENABLED="true"
python gateway/gateway.py --serial-port COM5 --no-coreiot
```

Thay COM5 bằng cổng master. Chế độ này không hỏi token và không kết nối cloud. Khi có CoreIoT, bỏ `--no-coreiot`, thêm `--host <broker> --device <ten-thiet-bi>` và `--tls` nếu broker yêu cầu. Không cần sửa/nạp lại firmware chỉ để đổi cấu hình cloud.

## Dùng file .env (không phải gõ lại $env mỗi lần)

Máy host backend tạo file ở gốc repo:

```powershell
Copy-Item .env.example .env
```

Máy thành viên tạo file riêng cho gateway:

```powershell
Copy-Item gateway/.env.example gateway/.env
python -m pip install -r gateway/requirements.txt
```

Chỉnh `gateway/.env`: `SERIAL_PORT` là cổng YoloUNO, `BACKEND_MQTT_HOST` là IP LAN máy host. Username/password phải khớp MQTT của host. Sau đó mỗi lần chỉ chạy:

```powershell
python gateway/gateway.py
```

`COREIOT_ENABLED=false` chạy local, không cần token. Gateway tự đọc `gateway/.env`; biến môi trường terminal ưu tiên hơn file, và tham số CLI ưu tiên hơn cấu hình tương ứng. Khởi động lại gateway sau khi sửa file. Hai file `.env` đều được Git bỏ qua; `.env.example` được chia sẻ. Không chạy lệnh copy lại lên file đã tùy chỉnh vì sẽ ghi đè cấu hình.

## Máy thành viên kết nối host LAN hiện tại

Mẫu gateway đang trỏ đến `192.168.2.167:11883`. Máy host dùng `gateway/.env` trỏ về `127.0.0.1`. Nếu IP Wi-Fi host đổi, cập nhật BACKEND_MQTT_HOST trên máy thành viên. Máy host phải cùng LAN và bật Docker.

Wi-Fi host hiện là profile Public; rule chỉ cho Private không áp dụng. Mở PowerShell **Run as Administrator trên host**, chạy một lần:

```powershell
New-NetFirewallRule -Name "VendoAI-MQTT-WiFi-LAN" -DisplayName "VendoAI MQTT WiFi LAN" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 11883 -RemoteAddress LocalSubnet -InterfaceAlias "Wi-Fi" -Profile Any
```

Trên máy thành viên, kiểm tra trước khi chạy gateway:

```powershell
Test-NetConnection 192.168.2.167 -Port 11883
Copy-Item gateway/.env.example gateway/.env
python -m pip install -r gateway/requirements.txt
python gateway/gateway.py
```

Chỉ copy lần đầu; sửa SERIAL_PORT cho đúng cổng master, đóng Serial Monitor. `TcpTestSucceeded` phải là True. Nếu False, kiểm tra firewall và chức năng chặn giao tiếp giữa các client trên router. Không cần mở PostgreSQL ra LAN.
