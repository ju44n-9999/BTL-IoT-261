# BTL-IoT-261 — VendoAI

Hệ thống gồm master YoloUNO, slave ESP32-S3 gắn servo/cảm biến, gateway Python trên PC, backend FastAPI/PostgreSQL và frontend React.

## Build và nạp firmware

Chạy từ thư mục gốc repo, cài Node.js/npm và PlatformIO trước:

```powershell
npm --prefix frontend ci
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
docker compose up -d --build backend web ai-service
```

Chỉ copy `.env` lần đầu, không ghi đè cấu hình đang dùng. Nếu đã build firmware bằng key local, giữ cùng key khi chạy backend. Backend tự chạy Alembic migration trước khi khởi động. PostgreSQL và MQTT nằm trong Docker; máy thành viên không cần cài PostgreSQL.

- Web: http://localhost:8080
- Swagger: http://localhost:8000/docs
- Admin: `admin / admin123`
- Customer: `customer / customer123`

Chỉ có ADMIN và CUSTOMER. Admin quản trị; mọi người đều có thể cấu hình Wi-Fi trực tiếp tại thiết bị, không cần đăng nhập. Customer đăng nhập vào `/shop` để mua hàng và xem đơn của mình. Các tài khoản operator/viewer cũ được vô hiệu hóa, lịch sử tham chiếu vẫn giữ lại. Các mật khẩu trên là mặc định cho môi trường đồ án, chỉnh được trong `.env`.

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

Kết nối AP `VendoAI-Gateway` (mật khẩu `VendoAI123`), mở `http://192.168.4.1/wifi`, nhập SSID, mật khẩu và địa chỉ máy chủ (ví dụ `http://192.168.2.167:8080`), rồi chọn Lưu và kết nối Wi-Fi. Không cần tài khoản, mã phiên, file ký hoặc khóa provisioning. ADMIN, CUSTOMER và người chưa đăng nhập đều cấu hình được. Thiết bị lưu NVS, tự nối lại mạng đã lưu sau reboot và luôn giữ AP để cấu hình lại. Các chức năng quản trị, điều khiển và mua hàng vẫn kiểm tra quyền qua backend.

ESP32 cần truy cập được backend bằng IP LAN, không dùng localhost. Nếu cần mở backend HTTP cho ESP32, đổi bind `127.0.0.1:8000:8000` sang bind LAN phù hợp và cho phép cổng 8000 qua firewall trong mạng tin cậy. ESP-NOW mặc định kênh 1; khi master kết nối router, slave phải dùng cùng kênh router.

Chi tiết webserver và Wi-Fi: [firmwareMaster/web_gateway](firmwareMaster/web_gateway/README.md). Không commit `.env`, `Secrets.h`, `secrets_local.py` hay `provisioning_secret.h`.

## Mua hàng và thanh toán

Thanh toán hiện dùng sandbox chuyển khoản, không có tiền thật. Backend xác thực số tiền/nội dung theo đơn trước khi phát lệnh cấp hàng. Giao diện phân biệt thanh toán đã nhận, đang cấp hàng, hoàn tất, cần hoàn tiền và cần xác minh. Chỉ kết quả cấp hàng thành công mới trừ tồn kho; không tự phát lại chuyển động khi chưa rõ kết quả.

Việc build/test không thay thế kiểm chứng với mạch thật. AI/chat còn các kiểm thử nâng cấp chưa hoàn tất; các module đang làm dở không nằm trong lần hợp nhất này.

## Ứng dụng AI tư vấn mua hàng trên gateway local

Customer mở `/shop`, chọn máy, mô tả mong muốn hoặc dùng bộ lọc giá/đường/caffeine. Ollama trên PC gateway hiểu nhu cầu; backend chọn tối đa 3 sản phẩm từ danh mục đang có, rồi customer chọn để vào luồng QR sandbox. Model không tạo giá, mã sản phẩm hay xác nhận thanh toán.

### Chuẩn bị model và chạy

```powershell
ollama pull qwen3:0.6b
docker compose up -d --build backend web
```

`SHOP_ADVISOR_MODEL=qwen3:0.6b` dùng riêng cho tư vấn; `OLLAMA_MODEL` của chatbot được giữ nguyên. `OLLAMA_ENABLED=true` và `OLLAMA_BASE_URL` phải trỏ đến Ollama của PC gateway. Timeout tư vấn mặc định 25 giây, đổi được bằng `SHOP_ADVISOR_TIMEOUT_SECONDS` (tối đa 60). Không có model hoặc hết timeout thì UI ghi rõ kết quả chỉ từ bộ lọc danh mục. Trạng thái được kiểm tra lại mỗi 30 giây. Health check chỉ đọc trạng thái, không tự nạp model; bấm tư vấn mới chạy suy luận.

### Dữ liệu sản phẩm cần nhập

Admin vào Sản phẩm → Sửa → Thông tin cho tư vấn AI:

- Chọn loại hàng: nước suối/cà phê/trà/nước ngọt/tăng lực/snack/khác.
- Nhập đường (g), caffeine (mg) cho **toàn bộ sản phẩm bán ra**, dung tích và thành phần nếu có.
- Ghi nguồn nhãn đã kiểm tra, rồi đánh dấu đã đối chiếu. Để trống giá trị chưa biết; không dùng số 0 thay cho dữ liệu thiếu.

Migration không tự điền dinh dưỡng cho sản phẩm cũ. Chỉ dữ liệu đã đối chiếu mới được dùng để khẳng định 0 g đường/0 mg caffeine. Lọc “ít ngọt” dùng ngưỡng ứng dụng ≤5 g đường mỗi sản phẩm và hiển thị rõ ngưỡng đã hiểu; không phải tuyên bố phân loại dinh dưỡng trên nhãn. Các yêu cầu dị ứng/y tế/thuộc tính chưa hỗ trợ được trả về để làm rõ, không suy đoán.

### Cách thử

1. Đảm bảo máy online, ngăn được bật/còn hàng và không đang phục vụ một checkout khác.
2. Đăng nhập `customer / customer123`, nhập “đồ uống không caffeine, dưới 20.000đ” hoặc “Tôi đang khát, chọn thứ gì không có chất kích thích”.
3. Kiểm tra điều kiện đã hiểu, nguồn nhãn và sản phẩm được chọn. Đổi ngôn ngữ để thử VI/EN.
4. Bấm Chọn mua; chỉ lúc này mới tạo đơn. Giá/tồn kho/sản phẩm/nhãn được kiểm tra lại. Nếu thay đổi, cần lấy gợi ý mới. Nhãn thay đổi sau khi tạo đơn sẽ được kiểm tra trước dispatch.
5. Tắt Ollama hoặc đặt OLLAMA_ENABLED=false để kiểm tra fallback. Kết quả cũ hết hạn sau 60 giây trên UI; lời khuyên không giữ hàng.

API: `GET /api/v1/shop/advisor/health`, `POST /api/v1/shop/advisor`. Body gồm machine_id, message (tối đa 500 ký tự), language (vi/en), preferences. API không gửi danh tính, lịch sử mua hàng hay danh mục sản phẩm vào model; chỉ gửi câu hỏi hiện tại. Audit chỉ lưu trạng thái model, các ngăn được gợi ý và độ trễ, không lưu câu hỏi thô.

Web YoloUNO dùng cùng component tư vấn React. Model chạy trên PC gateway, không chạy trên ESP32. Script Arduino theo dõi hash của blob UI để thay đổi frontend được đưa thật vào firmware.bin. Cần nạp lại firmware để nhận UI mới trên board.

Model và structured outputs: [Qwen3 0.6B](https://ollama.com/library/qwen3:0.6b), [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs).

Khởi tạo sử dụng thực tế mặc định đặt `SEED_DEMO=false`: chỉ tạo tài khoản và định danh máy/thiết bị, không tạo sản phẩm, tồn kho, vị trí hoặc phiên bản giả. Thêm sản phẩm và cấu hình ngăn theo máy thực tế trước khi sử dụng. Không đổi mã `VENDO_01`/mã node nếu chưa đồng bộ cấu hình gateway và firmware.

### Qu?t QR b?ng ?i?n tho?i ?? thanh to?n sandbox

??t hai bi?n trong `.env` theo IP Wi-Fi/LAN c?a m?y ch?y Docker, v? d?:

```dotenv
SANDBOX_PUBLIC_BASE_URL=http://192.168.2.167:8080
WEB_BIND_ADDRESS=192.168.2.167
```

Ch?y `docker compose up -d --build backend web`. ?i?n tho?i v? m?y ch? ph?i truy c?p ???c nhau tr?n c?ng m?ng; m? c?ng TCP 8080 cho m?ng LAN n?u firewall ch?n. M? dashboard b?ng ??a ch? LAN tr?n, t?o ??n m?i, d?ng camera ?i?n tho?i qu?t QR v? m? ???ng d?n. Trang ?i?n tho?i kh?ng c?n ??ng nh?p; ki?m tra ??n r?i b?m **X?c nh?n thanh to?n th? nghi?m**. Kh?ng chuy?n ti?n th?t. Qu?t/m? link kh?ng t? thanh to?n. M? QR ch? c?p quy?n x?c nh?n ??ng ??n ?? v? c? h?n; kh?ng chia s? QR c?a ??n ?ang ch?.

Backend t? l?y s? ti?n/n?i dung t? ??n, kh?ng tin s? ti?n do ?i?n tho?i g?i. X?c nh?n tr?ng kh?ng t?o l?n xu?t h?ng th? hai. Dashboard t? c?p nh?t. Thanh to?n ???c x?c nh?n v? xu?t h?ng th?nh c?ng l? hai tr?ng th?i kh?c nhau; gateway/firmware v?n ph?i c? lu?ng DISPENSE v? ph?n h?i k?t qu? th?t. ??n c? d?ng m? `vendoai-sandbox://` c?n h?y v? t?o l?i ?? c? QR ???ng d?n m?i. Thay IP khi ??i m?ng v? t?o l?i ??n. B?n web nh?ng firmware d?ng c?ng trang thanh to?n n?y; c?n build/n?p firmware m?i khi c?p nh?t UI.

Nếu Windows chặn điện thoại, chạy PowerShell **Administrator** (thay IP/subnet theo mạng của bạn):

```powershell
New-NetFirewallRule -DisplayName "VendoAI sandbox phone (Wi-Fi LAN)" -Direction Inbound -Action Allow -Protocol TCP -LocalAddress 192.168.2.167 -LocalPort 8080 -RemoteAddress 192.168.2.0/24 -InterfaceAlias "Wi-Fi" -Profile Any
```

### Gán sản phẩm vào ngăn và nhập hàng

Admin tạo sản phẩm trong **Sản phẩm**, mở **Tồn kho**, chọn máy và **Thêm ngăn hàng** hoặc **Cấu hình ngăn**. Nhập đúng mã ngăn thực tế, chọn sản phẩm, sức chứa, số lượng đã kiểm đếm và ngưỡng cảnh báo rồi lưu. Mở **Tổng quan**, chọn đúng máy để xem sản phẩm và tồn kho. Lần bổ sung tiếp theo dùng **Nhập hàng** để cộng thêm số lượng. Khi đổi sản phẩm, số cũ không tự chuyển sang mặt hàng mới; phải lấy hàng cũ và kiểm đếm lại.

Backend chặn đổi cấu hình khi ngăn đang có đơn/phiên xuất chưa giải quyết, kiểm tra sức chứa và từ chối ghi đè nếu tồn kho đã thay đổi kể từ lúc mở form. Kết quả xuất `SUCCESS` trừ một đơn vị ở đúng ngăn, cờ `stock_decremented` chống trừ lặp; xác nhận thanh toán hoặc ACK lệnh chưa làm giảm tồn. Chức năng này cần firmware/gateway gửi kết quả thật về backend.
