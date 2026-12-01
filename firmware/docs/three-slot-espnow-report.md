# Báo Cáo Triển Khai: Mở Rộng 3 Ngăn (VL53L0X + SG90) & Giao Thức JSON ESP-NOW

- **Dự án**: Firmware Máy Bán Hàng Tự Động 3 Tầng (`BTL-IoT-261/firmware`)
- **Vi điều khiển mục tiêu**: `ESP32-S3-DevKitC-1 N16R8` (16MB Quad Flash, 8MB Octal PSRAM)
- **Ngày hoàn thành**: 2026-12-01
- **Kế hoạch tham chiếu**: Plan 06 (`three-slot-espnow-telemetry`)

---

## 1. Mục tiêu Thực hiện

Mở rộng mã nguồn firmware từ bản kiểm thử đơn kênh sang hệ thống điều khiển đồng thời **3 ngăn bán hàng (`id = 1, 2, 3`)** trên một vi điều khiển `ESP32-S3-N16R8` duy nhất, đáp ứng đầy đủ 3 nhóm yêu cầu:

1. **Phát hiện trạng thái hàng hóa bằng cảm biến laser `VL53L0X`**:
   - Khoảng cách đo được **`>= 200 mm`** (bao gồm cả trạng thái ngoài tầm đo `OutOfRange >= 8190 mm`) duy trì liên tục trong **3 giây (`3000 ms`)** $\rightarrow$ kết luận **khay trống (`stock = 0`)**.
   - Khoảng cách đo hợp lệ **`< 200 mm`** (lọc chống nhiễu 2 mẫu liên tiếp ~`200 ms`) $\rightarrow$ kết luận **còn hàng (`stock = 1`)** và xóa bộ đếm trống 3 giây.
   - Khi cảm biến gặp lỗi `Timeout` / `NotReady`, hệ thống cô lập lỗi từng ngăn (không treo 2 ngăn còn lại) và giữ nguyên trạng thái `stock` gần nhất.
2. **Điều khiển góc đóng/mở động cơ Servo `SG90 (180°)`**:
   - **`180°` = Đóng (`servo = 0`)**: trạng thái mặc định an toàn của cả 3 ngăn khi khởi động.
   - **`90°` = Mở (`servo = 1`)**: khi nhận lệnh mở, bộ đếm non-blocking `millis()` sẽ **tự động đóng Servo về `180°` sau đúng 3 giây (`3000 ms`)**.
3. **Truyền nhận gói tin `.json` qua giao thức không dây `ESP-NOW`**:
   - Định nghĩa chuẩn cấu trúc JSON tại `schemas/espnow_packet.json`.
   - Đóng gói và phát Telemetry tức thời mỗi khi đổi trạng thái (`stock` hoặc `servo`), phản hồi sau khi thực thi lệnh, và phát định kỳ **Heartbeat mỗi 5 phút (`300000 ms`)**.
   - Nhận gói lệnh `.json` qua ESP-NOW an toàn đa luồng, kiểm tra tính hợp lệ, chống lặp gói theo `seq`, điều khiển Servo ngăn tương ứng và gửi phản hồi cập nhật.

---

## 2. Cấu hình Phần cứng & Sơ đồ Chân (ESP32-S3-DevKitC-1 N16R8)

Toàn bộ cấu hình chân được khai báo tập trung tại `include/board_config.h`, tuân thủ nghiêm ngặt vùng chân cấm của `ESP32-S3 N16R8` (tránh `GPIO 26–32` SPI Flash, `GPIO 35–37` Octal PSRAM, strapping pins `GPIO 0, 3, 45, 46`, USB `19/20`, UART0 `43/44` và RGB `48`):

| Ngăn / Ngoại vi | Chức năng | GPIO ESP32-S3 | Kênh / Địa chỉ | Thông số hoạt động |
|---|---|---|---|---|
| **Bus I2C chung** | Giao tiếp 3× VL53L0X | `GPIO 8` (SDA), `GPIO 9` (SCL) | `Wire` | `Wire.setTimeOut(500 ms)`, chu kỳ đọc `100 ms` |
| **Ngăn 1 (`id = 1`)** | VL53L0X #1 (`XSHUT`) + SG90 #1 | `XSHUT = GPIO 15`, `PWM = GPIO 4` | I2C `0x30`, LEDC `CH 0` | Ngưỡng `200 mm`/3s; Servo `90°` (mở) / `180°` (đóng) |
| **Ngăn 2 (`id = 2`)** | VL53L0X #2 (`XSHUT`) + SG90 #2 | `XSHUT = GPIO 16`, `PWM = GPIO 5` | I2C `0x31`, LEDC `CH 1` | Ngưỡng `200 mm`/3s; Servo `90°` (mở) / `180°` (đóng) |
| **Ngăn 3 (`id = 3`)** | VL53L0X #3 (`XSHUT`) + SG90 #3 | `XSHUT = GPIO 17`, `PWM = GPIO 6` | I2C `0x32`, LEDC `CH 2` | Ngưỡng `200 mm`/3s; Servo `90°` (mở) / `180°` (đóng) |
| **ESP-NOW Radio** | Truyền Telemetry & Nhận lệnh | Ăng-ten PCB tích hợp | `WIFI_STA`, Kênh `1` | Peer mặc định: Broadcast `FF:FF:FF:FF:FF:FF` |
| **Serial CLI** | Giám sát & Giả lập lệnh | `GPIO 43` (TX), `GPIO 44` (RX) | `UART0` | `115200` baud, bộ đệm lệnh `128 bytes` |

> **Tương thích bàn test 1 cảm biến**: Quy trình `LaserSensor::beginAll()` kéo cả 3 chân `XSHUT` xuống `LOW`, sau đó bật tuần tự từng ngăn (`1 -> 2 -> 3`) để đổi địa chỉ từ mặc định `0x29` sang `0x30, 0x31, 0x32`. Nếu trên bàn test mới cắm 1 cảm biến chưa nối dây `XSHUT`, cảm biến đó vẫn tự động được gán vào **Ngăn 1 (`0x30`)**, còn Ngăn 2 và 3 được đánh dấu `NOT_READY` mà không làm treo vòng lặp chính.

---

## 3. Kiến trúc Phần mềm & Danh sách Module

Dự án áp dụng kiến trúc tách biên phần cứng (**HAL Separation**): toàn bộ logic nghiệp vụ và giao thức JSON nằm trong `lib/` bằng C++11 thuần (không phụ thuộc `<Arduino.h>`, không cấp phát bộ nhớ động `malloc`/`String`), cho phép kiểm thử trực tiếp trên máy tính qua `pio test -e native`.

| Đường dẫn File | Vai trò trong kiến trúc |
|---|---|
| `schemas/espnow_packet.json` | JSON Schema chuẩn hóa gói Telemetry gửi đi và gói Command nhận tới kèm ví dụ mẫu |
| `include/board_config.h` | Hằng số cấu hình 3 ngăn, chân GPIO, LEDC, XSHUT, ngưỡng `200 mm`/3s, ESP-NOW kênh 1 & heartbeat 5 phút |
| `lib/vending_core/slot_logic.h/.cpp` | State machine thuần C++ `SlotStateMachine`: xử lý debounce cảm biến laser 3s và hẹn giờ tự đóng Servo 3s |
| `lib/espnow_protocol/espnow_protocol.h/.cpp` | Bộ mã hóa `encodeTelemetryJson()` (`snprintf`) & bộ giải mã chặt chẽ `parseCommandJson()` + lọc trùng `SeqDeduplicator` |
| `lib/serial_cmd/serial_cmd.h/.cpp` | Bộ phân tích lệnh CLI mở rộng (`status`, `open`, `close`, `servo`, `read`, `stream`, `tx`, `rx <json>`, `help`) |
| `src/servo_driver.h/.cpp` | Driver đa thực thể điều khiển SG90 qua phần cứng LEDC (`50 Hz`, `16-bit`, `500–2400 us`) |
| `src/laser_sensor.h/.cpp` | Driver đa thực thể quản lý cụm VL53L0X qua `XSHUT`, đọc liên tục non-blocking và ngắt kênh lỗi sau 5 lần timeout |
| `src/espnow_transport.h/.cpp` | Khởi tạo Wi-Fi STA kênh 1 + ESP-NOW, quản lý hàng đợi vòng nhận gói (`RingBuffer` bảo vệ bởi `portMUX_TYPE`) |
| `src/main.cpp` | Điều phối vòng lặp non-blocking cho 3 ngăn, phát telemetry tức thời & định kỳ, xử lý gói nhận và Serial CLI |
| `test/test_vending_logic/test_main.cpp` | Bộ 13 kịch bản Unit Test (Unity) kiểm chứng toàn bộ FSM, JSON codec, chống lặp `seq` và CLI |

---

## 4. Đặc tả Giao thức JSON qua ESP-NOW

### 4.1. Gói Telemetry gửi đi (MCU $\rightarrow$ Peer/Gateway)
Kích thước thực tế ~40 bytes (nằm gọn trong giới hạn 250 bytes/frame của ESP-NOW):
```json
{"id":1,"stock":1,"servo":0,"seq":1}
```
- `id` (`1..3`): Định danh ngăn hàng.
- `stock` (`0 | 1`): `0` = hết hàng (`>= 200 mm` suốt 3 giây), `1` = còn hàng (`< 200 mm`).
- `servo` (`0 | 1`): `0` = đang đóng (`180°`), `1` = đang mở (`90°`).
- `seq` (`uint32`): Số thứ tự gói tin tăng dần mỗi lần phát.

**Các thời điểm phát Telemetry**:
1. Lúc khởi động xong (`BOOT`, gửi đủ 3 ngăn).
2. Ngay khi `stock` của ngăn chuyển trạng thái (`STOCK`).
3. Ngay khi `servo` mở/đóng theo lệnh (`ESPNOW-RX`, `CLI-OPEN`, `CLI-CLOSE`, `CLI-RX`) hoặc khi tự động đóng lại sau 3 giây (`AUTO-CLOSE`).
4. Định kỳ mỗi **5 phút (`300000 ms`)** cho cả 3 ngăn (`HEARTBEAT`).

### 4.2. Gói JSON nhận tới (Gateway/Peer $\rightarrow$ MCU)
Hỗ trợ cả gói lệnh rút gọn lẫn gói đầy đủ có kèm trường `stock`:
```json
{"id":1,"servo":1,"seq":10}
```
**Quy trình xử lý an toàn**:
1. Callback `onDataRecv` trên tiến trình Wi-Fi đẩy bản sao gói tin vào `g_rxRing` (8 phần tử) trong vùng găng `portENTER_CRITICAL`, tuyệt đối không chạm trực tiếp vào I2C/LEDC/Serial trong ngắt Wi-Fi.
2. Tại `loop()`, `parseCommandJson()` kiểm tra cú pháp JSON chuẩn RFC 8259, từ chối khóa lạ, khóa trùng, thiếu trường bắt buộc hoặc giá trị ngoài miền (`id` ngoài `1..3`, `servo` ngoài `0..1`, tràn `uint32`).
3. `SeqDeduplicator::accept(id, seq)` bỏ qua gói bị phát lặp cùng `seq` trên cùng một ngăn.
4. Thực thi mở (`90°`, đặt hẹn giờ tự đóng sau 3s) hoặc đóng ngay (`180°`) cho ngăn `id`, sau đó phát ngay một gói Telemetry xác nhận trạng thái mới.

---

## 5. Hướng dẫn Kiểm thử qua Serial CLI

Mở Serial Monitor ở tốc độ `115200` baud và sử dụng các lệnh sau để kiểm chứng ngay trên mạch (kể cả khi chưa có bo ESP32 thứ 2):

| Lệnh | Tác dụng kiểm thử |
|---|---|
| `status` (hoặc `st`) | In trạng thái tổng hợp của ESP-NOW (MAC nội bộ, Peer MAC, bộ đếm TX/RX) và cả 3 ngăn (`stock`, `servo`, khoảng cách `mm`) |
| `open 1` | Mở Servo ngăn 1 về `90°` (`servo=1`), phát Telemetry mở, và quan sát tự động đóng về `180°` (`servo=0`) kèm phát Telemetry sau đúng 3 giây |
| `close 1` | Đóng ngay Servo ngăn 1 về `180°` |
| `rx {"id":2,"servo":1,"seq":1}` | Giả lập nhận gói JSON từ ESP-NOW cho ngăn 2 (gõ lại lần 2 cùng `seq:1` sẽ thấy cơ chế lọc trùng hoạt động) |
| `tx` (hoặc `tx 1`) | Chủ động phát ngay gói Telemetry của cả 3 ngăn (hoặc ngăn 1) qua ESP-NOW |
| `read` (hoặc `read 1`) | Đọc tức thời cảm biến VL53L0X của cả 3 ngăn (hoặc ngăn 1) |
| `stream on` / `stream off` | Bật/tắt in luồng dữ liệu cảm biến mỗi `100 ms` |

---

## 6. Kết quả Verification

### 6.1. Unit Test trên Host PC (`pio test -e native`)
- **Trạng thái**: `PASSED` (**13 / 13 test cases**, thời gian chạy `1.51s`, biên dịch với cờ `-Wall -Wextra` không cảnh báo).
- **Độ phủ kịch bản**:
  - Khởi tạo mặc định (`stock = 0`, `servo = 0` ở góc `180°`).
  - Chuyển sang còn hàng (`< 200 mm` sau 2 mẫu xác nhận).
  - Giữ trạng thái còn hàng khi `>= 200 mm` mới kéo dài `2999 ms` và chuyển sang khay trống đúng mốc `3000 ms` (cả với `OutOfRange = 8190 mm`).
  - Tự xóa bộ đếm 3 giây khi hàng vẫn còn sau nhiễu thoáng qua; giữ nguyên trạng thái khi cảm biến `Timeout` / `NotReady`.
  - Mở Servo `90°`, tự đóng về `180°` đúng mốc `3000 ms`, gia hạn thời gian mở khi nhận lệnh mở lặp lại và đóng cưỡng bức trước hạn.
  - Mã hóa JSON Telemetry, giải mã JSON Command (đảo thứ tự khóa, khoảng trắng, lỗi cú pháp/ngoài miền) và lọc trùng `seq` độc lập từng ngăn.
  - Phân tích cú pháp toàn bộ tập lệnh CLI mới.

### 6.2. Biên dịch Firmware Đích (`pio run -e esp32-s3-devkitc1-n16r8`)
- **Trạng thái**: `SUCCESS` (`19.95s`, không lỗi, không warning mới).
- **Tài nguyên tiêu thụ**:
  - **RAM nội**: `14.2%` (`46,688 / 327,680 bytes`).
  - **Flash**: `11.2%` (`734,329 / 6,553,600 bytes` trên phân vùng app của `default_16MB.csv`).