# BTL-IoT-261 — VendoAI

VendoAI là hệ thống máy bán hàng tự động gồm:

```text
ESP32-S3 slave → ESP-NOW → YoloUNO master → USB serial → gateway Python
                                                              ↓
                                             MQTT → FastAPI/PostgreSQL → React web
                                                              ↓
                                                   AI service / Ollama / CoreIoT
```

Hệ thống hỗ trợ đọc tồn kho theo cảm biến laser, điều khiển servo, dashboard quản trị, mô phỏng nhả hàng, thanh toán chuyển khoản sandbox và tư vấn mua hàng cục bộ bằng Ollama. Thanh toán sandbox không dùng tiền thật; build hoặc test phần mềm không thay thế kiểm tra với mạch thật.

## Cấu trúc repository

| Thư mục | Vai trò |
| --- | --- |
| `backend/` | FastAPI, PostgreSQL/SQLAlchemy, Alembic, MQTT, WebSocket, sandbox payment |
| `frontend/` | React/Vite dashboard, shop và giao diện Wi-Fi trên thiết bị |
| `ai-service/` | Dịch vụ suy luận lỗi nhả hàng bằng scikit-learn |
| `gateway/` | Cầu nối USB serial, MQTT local và CoreIoT trên máy PC |
| `firmwareMaster/` | Firmware Arduino cho YoloUNO và web gateway tích hợp |
| `firmwareSlave/` | Firmware Arduino cho ESP32-S3, cảm biến VL53L0X và servo |
| `simulator/` | Node MQTT mô phỏng telemetry và kết quả nhả hàng |
| `mosquitto/` | MQTT broker dùng trong Docker Compose |
| `coreiot/` | Thư mục dành cho export tenant nếu có; không commit schema tự đoán |
| `reports/` | Mã nguồn LaTeX, hình ảnh và bản báo cáo PDF/DOCX |

## Yêu cầu

- Docker Desktop và Docker Compose.
- Node.js/npm và PlatformIO CLI nếu build firmware.
- Python 3.12 nếu chạy gateway hoặc script kiểm thử ngoài Docker.
- Ollama chỉ bắt buộc khi muốn dùng chatbot hoặc AI tư vấn mua hàng trực tiếp.

## Chạy backend và web

Từ thư mục root:

```powershell
Copy-Item .env.example .env
docker compose up -d --build backend web ai-service
```

Chỉ chạy `Copy-Item` lần đầu; không ghi đè `.env` đã cấu hình. Compose tự khởi động PostgreSQL và Mosquitto, chạy Alembic migration trước backend và tạo model lỗi mặc định cho AI service.

Các địa chỉ mặc định:

- Web dashboard: [http://localhost:8080](http://localhost:8080)
- Swagger API: [http://localhost:8000/docs](http://localhost:8000/docs)
- Backend health: [http://localhost:8000/health/live](http://localhost:8000/health/live) và [http://localhost:8000/health/ready](http://localhost:8000/health/ready)
- AI service health: [http://localhost:8100/health](http://localhost:8100/health)
- MQTT local: `localhost:11883`

Tài khoản demo lấy từ `.env` mặc định là `admin / admin123` và `customer / customer123`. Đây chỉ là credential cho môi trường đồ án; hãy đổi chúng cùng `JWT_SECRET`, mật khẩu MQTT và device token trước khi dùng ngoài mạng thử nghiệm.

Mặc định chỉ có vai trò `ADMIN` và `CUSTOMER`. `SEED_DEMO=false` không tạo sản phẩm, tồn kho hoặc vị trí giả; sau khi khởi động cần tạo sản phẩm, máy và cấu hình ngăn thực tế trong dashboard.

Các lệnh tiện ích:

```powershell
make up
make down
make logs
make sim
```

Trên Windows không có `make`, dùng trực tiếp `docker compose up`, `docker compose down`, `docker compose logs -f --tail=100 backend` hoặc `docker compose --profile simulation up -d --build`.

## Build và nạp firmware

Build từ root repository:

```powershell
npm --prefix frontend ci
pio run -d firmwareMaster -e yolo_uno
pio run -d firmwareSlave -e esp32-s3-devkitc1-n16r8
```

Build master tự chạy `firmwareMaster/web_gateway/scripts/arduino.py`: script build frontend và nhúng HTML/CSS/JavaScript/asset vào firmware. Không cần chạy bước đóng gói web riêng. Artifact sau build nằm trong `.pio` (đã bị Git ignore), ví dụ:

```text
firmwareMaster/.pio/build/yolo_uno/firmware.bin
firmwareSlave/.pio/build/esp32-s3-devkitc1-n16r8/firmware.bin
```

Nạp từng board sau khi thay cổng theo `pio device list`:

```powershell
pio run -d firmwareMaster -e yolo_uno -t upload --upload-port COM16
pio run -d firmwareSlave -e esp32-s3-devkitc1-n16r8 -t upload --upload-port COM17
```

Đóng Serial Monitor và gateway trước khi upload. Nếu board chưa vào download mode, giữ BOOT, nhấn/thả RESET rồi upload. Master dùng YoloUNO 8 MB; slave dùng ESP32-S3-N16R8 16 MB. Môi trường `yolo_uno_demo` chỉ dành cho demo firmware. Môi trường `esp32-s3-devkitc1-n16r8-simulated-dispense` mô phỏng chu kỳ servo và không đại diện cho giao hàng thật.

`firmwareMaster/web_gateway/platformio.ini` là project ESP-IDF độc lập cho gateway ESP32-S3 16 MB. Nó không thay thế target Arduino `firmwareMaster` dùng cho YoloUNO.

## Wi-Fi và web trên YoloUNO

Sau khi nạp master, kết nối AP:

```text
SSID: VendoAI-Gateway
Password: VendoAI123
URL: http://192.168.4.1/wifi
```

Nhập SSID, mật khẩu Wi-Fi và `backend_url`, ví dụ `http://<HOST_LAN_IP>:8080`, rồi lưu. Thiết bị giữ AP để cấu hình lại và lưu thông tin mạng trong NVS. API local là `GET /device/network` và `POST /device/network`; mật khẩu không được trả về trình duyệt.

ESP32 không thể dùng `localhost` để truy cập máy chạy Docker. Nếu cần truy cập từ board hoặc điện thoại, đặt trong `.env`:

```dotenv
SANDBOX_PUBLIC_BASE_URL=http://<HOST_LAN_IP>:8080
WEB_BIND_ADDRESS=<HOST_LAN_IP>
```

Sau đó mở cổng 8080 trong firewall cho mạng LAN tin cậy. ESP-NOW hiện dùng kênh 1; master và slave phải ở cùng kênh khi master kết nối router.

## Gateway USB trên máy có board

Gateway đọc JSON từ USB serial của YoloUNO, chuyển telemetry sang MQTT local và tùy chọn gửi song song lên CoreIoT.

```powershell
Copy-Item gateway/.env.example gateway/.env
python -m pip install -r gateway/requirements.txt
```

Chỉnh `gateway/.env`:

```dotenv
SERIAL_PORT=COM16
BACKEND_MQTT_ENABLED=true
BACKEND_MQTT_HOST=127.0.0.1
BACKEND_MQTT_PORT=11883
BACKEND_MACHINE_ID=VENDO_01
```

Trên máy thành viên, thay `BACKEND_MQTT_HOST` bằng IP LAN của máy host. Username/password MQTT phải khớp `MQTT_DEVICE_USERNAME` và `MQTT_DEVICE_PASSWORD` trong `.env` root.

Chạy gateway:

```powershell
python gateway/gateway.py
```

Hoặc truyền cổng trực tiếp:

```powershell
python gateway/gateway.py --serial-port COM16 --no-coreiot
```

Không mở Serial Monitor cùng lúc. Gateway lưu journal chống gửi lặp tại `gateway/.state/`; thư mục này bị Git ignore.

## CoreIoT

CoreIoT connector của backend mặc định tắt. Chỉ bật sau khi có broker, token và tenant đã kiểm chứng:

```dotenv
COREIOT_ENABLED=true
COREIOT_MODE=gateway
COREIOT_MQTT_HOST=<COREIOT_HOST>
COREIOT_MQTT_PORT=1883
COREIOT_GATEWAY_TOKEN=<TOKEN>
```

Để gateway gửi cloud, đặt `COREIOT_ENABLED=true`, `COREIOT_HOST`, `COREIOT_PORT`, `COREIOT_DEVICE_NAME` và cung cấp `COREIOT_TOKEN` qua biến môi trường hoặc file local `gateway/secrets_local.py`. Không commit token. Không đặt credential CoreIoT thật vào `.env.example`.

Luồng CoreIoT dùng các topic gateway tương thích ThingsBoard (`v1/gateway/connect`, `telemetry`, `rpc`). Dashboard, device profile và rule chain phải được tạo/xuất từ đúng tenant; repository không chứa export giả định.

## Mô phỏng

Khởi động backend, broker và simulator:

```powershell
docker compose --profile simulation up -d --build
```

Compose chạy scenario `success` mặc định. Simulator chỉ tạo telemetry và kết quả mô phỏng qua MQTT. Với mô phỏng trên mạch, nạp slave bằng môi trường `esp32-s3-devkitc1-n16r8-simulated-dispense`; kết quả `simulated_success` không được coi là giao hàng thật và không tự động trừ tồn kho.

## Mua hàng, QR và AI tư vấn

Thanh toán hiện là sandbox chuyển khoản. Backend tự lấy số tiền và nội dung từ đơn, xác thực lại trước khi phát lệnh nhả; QR chỉ cấp quyền xác nhận đúng đơn trong thời hạn. Thanh toán thành công và nhả hàng thành công là hai trạng thái riêng. Chỉ kết quả nhả hàng thật `SUCCESS` mới được phép trừ tồn kho; trạng thái không rõ chuyển sang cần đối soát.

Để dùng AI tư vấn mua hàng, cài và nạp model trên máy host Ollama:

```powershell
ollama pull qwen3:0.6b
docker compose up -d --build backend web
```

Đặt `OLLAMA_ENABLED=true`, `OLLAMA_BASE_URL` trỏ tới Ollama của host và giữ `SHOP_ADVISOR_MODEL=qwen3:0.6b`. Nếu Ollama tắt hoặc timeout, backend vẫn trả kết quả từ bộ lọc danh mục. Model không được phép tạo giá, mã sản phẩm hoặc xác nhận thanh toán.

Admin cần nhập thông tin sản phẩm đã đối chiếu trong **Sản phẩm → Sửa → Thông tin cho tư vấn AI**. Giá trị chưa biết để trống; không dùng `0` để thay cho dữ liệu thiếu.

API chính:

- `GET /api/v1/shop/advisor/health`
- `POST /api/v1/shop/advisor`
- `GET /api/v1/shop/catalog`
- `POST /api/v1/shop/orders`

## Kiểm thử và giới hạn

```powershell
make test
python -m unittest discover -s gateway -p "test_gateway.py"
npm --prefix frontend run build
```

`make test` chạy test backend và AI service nếu các dependency dev đã được cài. Kiểm thử gateway cần `gateway/requirements.txt`. Build firmware và kiểm thử software không thay thế kiểm chứng với board, cảm biến, servo, mạng LAN và tenant CoreIoT thật.

Các tính năng AI/chat, payment sandbox và simulated dispense có đường fallback an toàn nhưng không phải hệ thống thanh toán hoặc hệ thống bảo đảm hàng đã rơi. Không bật cloud hoặc mở port LAN ngoài phạm vi mạng tin cậy.