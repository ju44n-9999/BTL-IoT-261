# VendoAI — Yêu cầu cập nhật backend cho gateway

**Mục tiêu:** backend theo dõi đúng từng lần nhả hàng, xử lý được lệnh trùng và chỉ tự động trừ kho khi có xác nhận hàng rơi. Bản demo cần hiển thị riêng kết quả mô phỏng sau 2 giây.

## 1. Việc cần làm trước

**Backend có thể triển khai ngay**

- Trong [gateway_service.py](../backend/app/services/gateway_service.py), kiểm tra cả ACK và kết quả. Đối chiếu mã máy trên topic, `machine_id` trong payload và máy sở hữu `command_id` trong DB. Lệnh lạ hoặc sai máy phải được ghi log và bỏ qua.
- Trong [dispense_service.py](../backend/app/services/dispense_service.py), chặn nhánh tự động gọi `_mark_success` nếu bản tin MQTT `SUCCESS` thiếu `drop_detected: true`. Dùng boolean nghiêm ngặt trong [schemas.py](../backend/app/integrations/mqtt/schemas.py) để tránh nhận nhầm chuỗi hoặc số. Giữ đường đối soát thủ công có quyền và nhật ký.
- Ghi trạng thái giao dịch và cập nhật kho trong cùng transaction. Khóa bản ghi hoặc cập nhật có điều kiện để hai kết quả đến đồng thời chỉ trừ kho một lần. Chống trùng theo máy và `command_id` vì gateway tạo `message_id` mới mỗi lần gửi lại.
- Chuyển `control/result-ack` sang sau commit trong [handlers.py](../backend/app/integrations/mqtt/handlers.py). Kiểm thử rollback và gửi trùng khi triển khai.
- Kiểm tra [payment_service.py](../backend/app/services/payment_service.py) đồng bộ trạng thái đơn theo bảng dưới. Giữ nguyên quy tắc đối soát đối với đơn đã hoàn tiền.

## 2. Kết quả cần thấy

| Tín hiệu | Giao dịch / đơn hàng | Tồn kho |
|---|---|---|
| ACK `accepted: true` | `IN_PROGRESS` / `DISPENSING`, chờ kết quả | Giữ nguyên |
| ACK `accepted: false` hoặc kết quả `FAILED` rõ ràng | `FAILED` / `REFUND_REQUIRED` với đơn đã thanh toán | Giữ nguyên |
| Thiếu ACK hoặc hết hạn chờ kết quả | `TIMEOUT` hoặc `UNKNOWN` / `REVIEW_REQUIRED` | Giữ nguyên |
| `SIMULATED_SUCCESS` | `SIMULATED_SUCCESS` / `SIMULATED_COMPLETED` với đơn sandbox đủ điều kiện, còn lại cần đối soát | Giữ nguyên |
| `SUCCESS` thiếu bằng chứng rơi hàng, giao dịch đang chờ | `UNKNOWN` / `REVIEW_REQUIRED`, lưu lý do | Giữ nguyên |
| `SUCCESS` và `drop_detected: true` đúng lệnh, đơn hợp lệ | `SUCCESS` / `COMPLETED` | Trừ đúng 1 ở khay đã đặt |
| Mở servo thủ công bằng `setServo` trên CoreIoT | Chỉ cập nhật trạng thái servo | Giữ nguyên |

Timeout mặc định của backend là 8 giây chờ ACK và 20 giây chờ kết quả. Gateway chờ phản hồi USB tối đa 6 giây. Khi chưa rõ kết quả, giữ đơn để đối soát, tránh phát lại lệnh nhả hoặc tạo lệnh mới cho cùng đơn. Sau khi kiểm tra thực tế, dùng API `POST /api/v1/dispense/{transaction_id}/reconcile` với `outcome` và `reason`.

## 3. Giao tiếp MQTT đang chạy

Backend dùng broker VendoAI local. Ví dụ với máy `VENDO_01`, các topic bên dưới có tiền tố `vendoai/v1/VENDO_01/`. Dùng QoS 1, `retain=false`. CoreIoT dùng kết nối riêng.

| Topic | Bên gửi | Nội dung |
|---|---|---|
| `control/command` | Backend | Lệnh nhả đã được duyệt |
| `control/ack` | Gateway | `command_id`, `accepted` kiểu boolean |
| `control/result` | Gateway | Kết quả có `command_id`, `status`, `duration_ms` và lý do nếu thất bại |
| `control/result-ack` | Backend | `command_id`, `status: "RECEIVED"` |
| `sensor/telemetry` | Gateway | Trạng thái cảm biến từng khay |

Ví dụ lệnh trên `control/command`. Khi chạy, thay `issued_at` bằng giờ UTC hiện tại và cấp `command_id` mới cho mỗi lần nhả độc lập.

```json
{"schema_version":1,"machine_id":"VENDO_01","command_id":"cmd_001","slot_code":"A02","action":"DISPENSE","issued_at":"2026-12-12T07:00:00Z","transaction_code":"txn_001"}
```

Gateway nhận `A01/A02/A03` tương ứng khay 1/2/3. `command_id` dài 1–32 ký tự thuộc `[A-Za-z0-9_-]`, được chuyển thành `order_id` qua USB. Gateway từ chối lệnh mới quá 8 giây hoặc có giờ tương lai quá 5 giây. Đồng bộ đồng hồ hai máy.

Ví dụ firmware từ chối vì khay trống và backend xác nhận đã lưu kết quả:

```json
{"schema_version":1,"machine_id":"VENDO_01","message_id":"msg_01","command_id":"cmd_001","status":"FAILED","failure_reason":"empty","duration_ms":350}
```

```json
{"schema_version":1,"machine_id":"VENDO_01","command_id":"cmd_001","status":"RECEIVED"}
```

Gateway gửi lại kết quả đã lưu mỗi 2 giây cho đến khi nhận `RECEIVED`. Với `sensor/telemetry`, đọc `stock=1` là còn hàng, `0` là hết, `null` là chưa xác định. Ưu tiên trạng thái offline khi `sensor_online=false`. Giữ nguyên `current_stock` khi `inventory_authoritative=false`. Tín hiệu tồn khay không đủ để xác nhận một món đã rơi.

## 4. Kết quả mô phỏng

Slave mô phỏng mở servo 2 giây rồi trả `simulated_success` qua master. Gateway gửi `SIMULATED_SUCCESS` qua `control/result`. Riêng `servo_cycle_completed` vẫn chờ đối soát theo timeout.

Dùng backend từ commit `d807afc` có hỗ trợ `SIMULATED_SUCCESS`. Backend cũ sẽ bỏ qua kết quả này và gateway tiếp tục gửi lại.

```json
{"schema_version":1,"machine_id":"VENDO_01","message_id":"msg_02","command_id":"cmd_002","status":"SIMULATED_SUCCESS","duration_ms":2150}
```

1. Với đơn sandbox đã thanh toán và `refund_status=NONE`, backend lưu `SIMULATED_SUCCESS` và chuyển đơn sang `SIMULATED_COMPLETED`. Trường hợp không đủ điều kiện cần đối soát. Kho giữ nguyên.
2. Gateway kiểm tra `request_id`, `order_id` và khay, sau đó lưu và gửi kết quả theo cơ chế gửi lại hiện có. Bản tin mô phỏng không có trường `drop_detected`.
3. **Phần cứng thật:** muốn tự động hoàn tất đơn cần thêm cảm biến đường rơi và chuyển bằng chứng theo đúng lệnh từ slave qua master, gateway đến backend.

## 5. Checklist nghiệm thu

- [ ] Thử cả ba khay. Đối chiếu `command_id`, máy, khay, giao dịch, trạng thái đơn và tồn kho trước/sau.
- [ ] ACK dương tính rồi mất USB, chỉ hoàn thành chu kỳ servo, hoặc kết quả thiếu bằng chứng đều đi tới đối soát. Không nhả lần hai.
- [ ] Khay trống trả `FAILED`. Đơn đã thanh toán chuyển sang xử lý hoàn tiền.
- [ ] Bản tin sai máy, lệnh lạ hoặc `drop_detected: "true"` không thể hoàn tất đơn.
- [ ] Gửi hai kết quả hợp lệ trùng lệnh với `message_id` khác nhau, kể cả đồng thời. Kho chỉ giảm một lần. Mất ACK hoặc restart không gây trừ thêm.
- [ ] Ép rollback DB, kiểm tra không phát `RECEIVED` trước khi lưu thành công.
- [ ] UI hiện kết quả mô phỏng trước timeout, doanh thu và tồn kho giữ nguyên.
