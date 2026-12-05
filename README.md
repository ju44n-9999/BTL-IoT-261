# BTL-IoT-261

## 1. Cài dependency UI và build

Từ thư mục gốc repo:

```powershell
cd frontend
npm ci
npm run build
cd ..

# Board controller: servo + cảm biến + ESP-NOW
pio run -d firmware -e esp32-s3-devkitc1-n16r8

# Board gateway: HTTP server C + UI + ESP-NOW
pio run -d firmware/web_gateway -e esp32s3
```

`npm ci` chạy lần đầu, hoặc sau khi `package-lock.json` thay đổi. Không cần
chạy Python script đóng gói bằng tay: khi build/upload gateway, PlatformIO
tự gọi `scripts/prepare.py` rồi `scripts/build_ui.py` để build lại frontend
ở mode `firmware` và nhúng UI vào flash. `npm run build` ở trên kiểm tra riêng
bản web thường; nó không thay cho bước build gateway.

Luồng tạo firmware gateway:

```text
frontend/src + frontend/public/assets
  -> HTML/CSS/JS + ảnh trong firmware/web_gateway/build-ui/
  -> generated/web.bin + inc/web_assets.h
  -> firmware/web_gateway/.pio/build/esp32s3/firmware.bin
```

Firmware controller nằm ở:
`firmware/.pio/build/esp32-s3-devkitc1-n16r8/firmware.bin`.

Hai file `.bin` là hai chương trình cho hai board khác nhau; không nạp lần lượt
hai chương trình vào cùng một board để cộng chức năng. Khi dùng PlatformIO
upload, công cụ tự nạp cả bootloader/partition/application đúng địa chỉ;
không cần tự chọn offset hoặc chạy `uploadfs`.

## 2. Nạp hai board và thử phần cứng không cần backend

Liệt kê cổng USB:

```powershell
pio device list
```

Ví dụ controller là COM5, gateway là COM6; thay bằng cổng thật trên máy:

```powershell
pio run -d firmware -e esp32-s3-devkitc1-n16r8 -t upload --upload-port COM5
pio run -d firmware/web_gateway -e esp32s3 -t upload --upload-port COM6
```

Mở Serial Monitor từng board ở hai terminal riêng:

```powershell
# Terminal 1: lấy Local MAC controller
pio device monitor -d firmware -e esp32-s3-devkitc1-n16r8 -p COM5 -b 115200

# Terminal 2: lấy mã cấu hình gateway
pio device monitor -d firmware/web_gateway -e esp32s3 -p COM6 -b 115200
```

Đóng Serial Monitor trước khi upload lại nếu cổng COM đang bận.

1. Kết nối Wi-Fi **VendoAI-Gateway**, mật khẩu **VendoAI123**.
2. Mở `http://192.168.4.1/hardware` hoặc `http://192.168.4.1/`.
3. Nhập mã cấu hình in trong Serial Monitor gateway. Mã này khác mật khẩu
   Wi-Fi AP và thay đổi khi gateway khởi động lại.
4. Nhập **Local MAC của controller** lấy từ terminal controller; không nhập MAC
   gateway hoặc địa chỉ broadcast. Kênh controller mặc định **1**.
5. Chờ dữ liệu mới rồi thử từng ngăn: mở gửi flag 1, PWM 90°, tự đóng sau
   3 giây; đóng gửi flag 0, PWM 180°. Xem số đo khoảng cách mm và lỗi cảm biến.

Hai board phải cùng kênh Wi-Fi. AP-only mặc định kênh 1; khi bật STA, gateway
chuyển theo kênh router. Đặt router/controller cùng kênh gateway để ESP-NOW
hoạt động. Ô khai báo kênh trên UI không đổi kênh controller từ xa.

UI phân biệt đã gửi, controller xác nhận và timeout. Xác nhận chỉ có nghĩa board
đã xử lý lệnh đặt PWM, không phải đo phản hồi vị trí cơ khí của servo. Dữ liệu
quá cũ hoặc sai kênh sẽ khóa điều khiển. Bản kiểm tra trên máy tính đã có build
và test; liên kết radio, nguồn servo và số đo cần xác minh trên hai board thật.