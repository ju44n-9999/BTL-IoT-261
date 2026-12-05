# Bàn giao luồng master → gateway PC → CoreIoT

## Kiến trúc

```text
ESP32-S3 N16R8 slave (3 khay) ⇄ ESP-NOW ⇄ YoloUNO master
                                                ⇅ USB CDC, 115200 baud
                                         Python gateway trên PC
                                                ⇅ MQTT Gateway API
                                              CoreIoT
```

- [Firmware master](../../firmwareMaster/src/main.cpp) phát một bản tin JSON mỗi giây và đáp ứng RPC chỉ đọc `getStatus`. Sketch dùng `setup()`, `loop()`, hàm camelCase và bộ đếm `millis()`. Bộ phân tích cJSON có sẵn trong Arduino-ESP32 của môi trường đã build.
- [Gateway Python](../../gateway/gateway.py) đăng ký một thiết bị logic trên CoreIoT và chuyển telemetry qua MQTT. Gateway phân loại trạng thái từng khay và chuyển RPC `getStatus` qua USB cho master.
- [Firmware slave](../../firmwareSlave/src/main.cpp) đọc ba VL53L0X và phát telemetry ESP-NOW mỗi giây. Môi trường master `yolo_uno` nhận số đo thật. Môi trường `yolo_uno_demo` khởi tạo khoảng cách `[90, 180, 150]` với `demo: true` và cho phép đổi giá trị từ terminal.

## Thử kết nối hai bo ESP-NOW

1. Chạy `pio device list` và xác định cổng USB của từng bo. Thay `<cổng-slave>` và `<cổng-master>` bên dưới bằng cổng thực tế.

   ```sh
   pio run -d firmwareSlave -e esp32-s3-devkitc1-n16r8 -t upload --upload-port <cổng-slave>
   pio run -d firmwareMaster -e yolo_uno -t upload --upload-port <cổng-master>
   pio device monitor -d firmwareMaster -e yolo_uno -p <cổng-master>
   ```

2. Hai bo dùng kênh Wi-Fi 1. Slave phát broadcast theo mặc định, nên có thể thử ngay khi nạp xong. YoloUNO lấy dữ liệu từ một slave tại một thời điểm.
3. Kiểm tra JSON ở 115200 baud có `"slave_online":true` và các giá trị `distances_mm` thay đổi khi đưa vật vào từng khay. Nếu ngắt nguồn slave, master báo `"slave_online":false` sau 5 giây và tự nhận lại khi slave bật lên.

## Cấu hình và secrets

| Thành phần | Thông số dùng chung | Secrets cục bộ |
|---|---|---|
| Firmware master | [`firmwareMaster/include/Config.h`](../../firmwareMaster/include/Config.h) có các `#define` cho baud rate, chu kỳ telemetry và khoảng cách demo. | Sao chép [`Secrets.h.example`](../../firmwareMaster/include/Secrets.h.example) thành `Secrets.h` cùng thư mục khi cần khai báo secrets dạng `#define`. Firmware hiện chưa cần secret. |
| Gateway PC | [`gateway/config.py`](../../gateway/config.py) chứa cổng serial, cấu hình MQTT, tên thiết bị, ngưỡng hết hàng và timeout. | Sao chép [`secrets_local.py.example`](../../gateway/secrets_local.py.example) thành `secrets_local.py` cùng thư mục rồi điền `COREIOT_TOKEN`. |

Git bỏ qua hai file secrets cục bộ. Token CoreIoT chỉ dùng trên PC. Gateway ưu tiên biến môi trường `COREIOT_TOKEN`, sau đó đến `gateway/.env` và `secrets_local.py`, cuối cùng hỏi qua prompt ẩn nếu chạy tương tác. Nếu đã đặt `SERIAL_PORT`, có thể bỏ `--serial-port`.

Khi đổi baud rate, chỉnh cả header firmware và cấu hình gateway. Nếu dùng Serial Monitor, chỉnh thêm `monitor_speed` trong `firmwareMaster/platformio.ini`. Giữ timeout telemetry của gateway dài hơn chu kỳ phát của master.

## Gửi telemetry tới hai broker

Gateway đọc `gateway/.env` theo đường dẫn của chương trình. Biến môi trường ghi đè giá trị trong file và tham số CLI ghi đè cấu hình tương ứng. Đặt `BACKEND_MQTT_ENABLED=true` cùng địa chỉ, tài khoản broker và mã máy trong các biến `BACKEND_MQTT_*` và `BACKEND_MACHINE_ID`. Giá trị mặc định của `BACKEND_DEVICE_ID` là mã máy kèm hậu tố `-SENSOR`, giống thiết bị mẫu của backend.

Đặt thêm `COREIOT_ENABLED=true` và khai báo token của CoreIoT để gửi đồng thời. Có thể bật hai đích cho một lần chạy từ thư mục gốc repo:

```sh
gateway/.venv/bin/python -m pip install -r gateway/requirements.txt
gateway/.venv/bin/python gateway/gateway.py --serial-port /dev/ttyACM0 --backend-mqtt --coreiot
```

Backend nhận mẫu khoảng cách ba khay qua `vendoai/v1/<mã-máy>/sensor/telemetry` khi slave đang online. CoreIoT nhận telemetry và xử lý RPC `getStatus` theo giao thức Gateway API. Các lần chạy với file cấu hình chỉ bật một đích vẫn dùng cùng cổng USB.

## Chạy trên PC của nhóm

1. Trong tenant CoreIoT, tạo `vending-gateway` với **Is gateway** hoặc từ mục **Gateways**. Lấy access token của gateway. Gateway tự gửi yêu cầu đăng ký `vending-machine-01` với cờ gateway đã bật bên CoreIoT.
2. Cắm YoloUNO rồi build và nạp cấu hình demo từ thư mục gốc repo.

   ```sh
   pio run -d firmwareMaster -e yolo_uno_demo -t upload
   pio device list
   ```

3. Cài các thư viện Python rồi chạy gateway. Thay cổng USB theo máy. Đóng Serial Monitor trước khi gateway mở cùng cổng.

   ```sh
   python3 -m venv gateway/.venv
   gateway/.venv/bin/python -m pip install -r gateway/requirements.txt
   gateway/.venv/bin/python gateway/gateway.py --serial-port /dev/ttyACM0
   ```

   Trên Windows, dùng `py -m venv gateway/.venv`, chạy Python từ `gateway\.venv\Scripts\python.exe` và thay cổng bằng `COM3` hoặc cổng thực tế. Mặc định MQTT ở `app.coreiot.io:1883` theo ví dụ CoreIoT. Nếu tenant cấp endpoint TLS, cập nhật `MQTT_TLS`, `MQTT_HOST`, `MQTT_PORT` trong `config.py` hoặc dùng các cờ `--tls`, `--host`, `--mqtt-port` theo **Check connectivity**. Cổng mặc định khi bật TLS là 8883.
4. Vào **Devices → vending-machine-01 → Latest telemetry**. Bản demo cho `master_online=true`, `slave_online=true`, `demo=true`. Trạng thái khay lần lượt là `in_stock`, `empty`, `in_stock`. Thử rút USB trong lúc PC vẫn kết nối MQTT và kiểm tra các khay chuyển sang `offline`. Cắm lại đúng cổng để kiểm tra tự kết nối lại.
5. Từ widget RPC trên dashboard, gửi RPC hai chiều `getStatus` với params `{}` tới `vending-machine-01`. Kết quả dự kiến có `ok: true` cùng các khóa trạng thái và khoảng cách.

Nếu MQTT báo đã kết nối nhưng thiết bị chưa xuất hiện, kiểm tra token thuộc đúng gateway và tenant cho phép `v1/gateway/*`. Chỉ xác nhận cấu hình cloud thành công sau khi nhìn thấy telemetry thật trong **Latest telemetry**.

## Chỉnh dữ liệu demo từ terminal

Nạp môi trường `yolo_uno_demo`, rồi chạy gateway với cờ `--interactive`. Trên Windows CMD, thay cổng ví dụ bằng cổng của YoloUNO.

```cmd
gateway\.venv\Scripts\python.exe gateway\gateway.py --serial-port COM3 --interactive
```

Trên Linux, dùng `gateway/.venv/bin/python gateway/gateway.py --serial-port /dev/ttyACM0 --interactive`. Nhập lệnh ngay tại dấu nhắc `demo>` trong terminal đang chạy gateway.

| Lệnh | Tác dụng |
|---|---|
| `demo set 2 140` | Đặt khoảng cách khay 2 là 140 mm. Khay chuyển sang `in_stock` theo ngưỡng mặc định. |
| `demo set 2 180` | Đặt khay 2 là 180 mm để thử trạng thái `empty` và cảnh báo. |
| `demo set 3 error` | Gửi `null` cho khay 3 để thử trạng thái `sensor_error`. |
| `demo online off` / `demo online on` | Chuyển slave sang offline hoặc online. Khi bật lại, các giá trị đã đặt xuất hiện trở lại. |
| `demo status` | Xem trạng thái hiện tại của master. |
| `demo reset` | Đưa slave về online và khôi phục ba khoảng cách từ `Config.h`. |

`help` liệt kê lệnh. `Ctrl+C` dừng gateway. Master trả `demo_result` để terminal hiển thị kết quả, sau đó gửi telemetry mới nếu lệnh thành công. Các thay đổi chỉ được lưu trong RAM và luôn phát kèm `demo: true`. Bản `yolo_uno` trả lỗi `demo_disabled`. Khi thử trực tiếp qua Serial Monitor, gửi cùng cú pháp với LF hoặc CRLF. Gateway cần giữ cổng USB khi muốn xem kết quả trên CoreIoT.

## Giao thức và cách mở rộng

USB dùng JSON UTF-8 cho telemetry và RPC. Lệnh terminal dùng văn bản bắt đầu bằng `demo `. Mỗi bản tin hoặc lệnh kết thúc bằng LF và chấp nhận CRLF. Các phần tử khoảng cách lần lượt thuộc khay 1, 2 và 3. Dùng số nguyên mm hoặc `null` khi không có phép đo hợp lệ.

```jsonl
{"type":"telemetry","slave_online":true,"demo":true,"distances_mm":[90,180,150]}
{"type":"rpc","request_id":"8edc82d4aded4144a0728166e659ca07","method":"getStatus"}
{"type":"rpc_result","request_id":"8edc82d4aded4144a0728166e659ca07","result":{"ok":true,"slave_online":true,"demo":true,"distances_mm":[90,180,150]}}
```

- Bản tin đầu đi từ master lên PC. Bản tin thứ hai đi từ PC xuống master. Bản tin thứ ba đi từ master lên PC với cùng `request_id`. Hạn mức khung lệnh USB là 255 byte trước LF. Gateway chờ phản hồi tối đa 3 giây và xử lý một RPC mỗi lần.
- Gateway gửi `v1/gateway/connect`, chờ PUBACK rồi publish `v1/gateway/telemetry`. RPC dùng `v1/gateway/rpc` hai chiều và giữ nguyên `data.id` của CoreIoT trong trường `id` của phản hồi. Gateway đăng ký lại khi MQTT kết nối lại. Telemetry chỉ lưu mẫu mới nhất trong bộ nhớ.
- Các khóa CoreIoT là `master_online`, `slave_online`, `demo`, `tray{1..3}_status` và `tray{1..3}_distance_mm` khi có phép đo. Theo cấu hình mặc định, khoảng cách **lớn hơn 150 mm** là `empty` và **150 mm trở xuống** là `in_stock`. Giá trị `null` khi slave còn online là `sensor_error`. Nếu mất bản tin master hợp lệ trong 5 giây theo mặc định, gateway đánh dấu cả ba khay `offline`.
- Dùng trạng thái khay và thời gian mẫu để quyết định cho mua và phát cảnh báo. CoreIoT có thể vẫn hiển thị khoảng cách lịch sử trong Latest telemetry nếu bản tin mới bỏ khóa khoảng cách. Nếu cả PC hoặc kết nối cloud bị ngắt, dùng thêm tình trạng hoạt động của thiết bị hoặc tuổi mẫu trên CoreIoT.

## Tiếp tục trong task khác

1. Kiểm tra luồng số đo thật với cả hai bo và tenant của nhóm. `getStatus` xác minh đường truyền RPC. Để minh chứng phần điều khiển T08/T11, bổ sung một lệnh vận hành được nhóm chấp nhận, ví dụ khóa khay từ CoreIoT, và trả kết quả thực từ slave.
2. Khi nối luồng mua hàng, dùng `order_id` và `tray_id` xuyên suốt. Chống lệnh nhả trùng tại slave và xử lý kết quả chưa xác định khi mất phản hồi. Dùng kịch bản demo riêng để kiểm chứng cả ba khay.

## Kiểm tra lại

```sh
pio run -d firmwareMaster -e yolo_uno -e yolo_uno_demo
python3 -m unittest discover -s gateway -p 'test_*.py' -v
```

Test Python dùng cổng serial ảo Unix và MQTT giả lập để kiểm tra phân mảnh JSON, ngưỡng, ID RPC, offline và đăng ký lại. Thử trên bo thật và tenant CoreIoT là bước kiểm tra riêng. Thư mục `docs/references` được bỏ qua bởi Git, nên tài liệu bàn giao này chứa các bước cần để chạy mà không phụ thuộc vào bản sao thư mục đó.

Tham khảo [kết nối MQTT của CoreIoT](https://coreiot.io/docs/ket-noi-va-gui-du-lieu/) và [MQTT Gateway API](https://thingsboard.io/docs/reference/gateway-api/overview/).
