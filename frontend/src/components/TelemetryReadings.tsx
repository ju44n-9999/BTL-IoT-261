import { getLocale, t, useLanguage } from "../i18n";

export function TelemetryReadings({ payload }: { payload: Record<string, unknown> }) {
  useLanguage();
  if (payload.demo === true || payload.mock === true || payload.simulated === true) return <p className="empty">{t("Chưa có dữ liệu đo thực tế.")}</p>;
  const readings: { label: string; value: string }[] = [];
  const number = new Intl.NumberFormat(getLocale(), { maximumFractionDigits: 2 });
  if (typeof payload.door_open === "boolean") {
    readings.push({ label: t("Cửa máy"), value: payload.door_open ? t("Đang mở") : t("Đã đóng") });
  }
  if (typeof payload.sensor_online === "boolean") readings.push({ label: t("Kết nối cảm biến"), value: payload.sensor_online ? t("Đang kết nối") : t("Mất kết nối") });
  if (typeof payload.distance_mm === "number" && payload.sensor_online !== false) readings.push({ label: t("Khoảng cách"), value: `${number.format(payload.distance_mm)} mm` });
  if (typeof payload.sensor_status === "string" && payload.sensor_status !== "OK") readings.push({ label: t("Cảm biến"), value: t(({ OFFLINE: "Mất kết nối", TIMEOUT: "Cảm biến không phản hồi", OUT_OF_RANGE: "Ngoài phạm vi đo", NOT_READY: "Cảm biến chưa sẵn sàng" } as Record<string, string>)[payload.sensor_status] || "—") });
  if (payload.sensor_online !== false && typeof payload.stock === "number") readings.push({ label: t("Phát hiện sản phẩm"), value: payload.stock === 1 ? t("Có sản phẩm") : t("Không phát hiện sản phẩm") });
  if (typeof payload.angle_deg === "number") readings.push({ label: t("Góc điều khiển servo"), value: `${payload.angle_deg}°` });
  if (Array.isArray(payload.distances_mm)) payload.distances_mm.forEach((value, i) => {
    if (typeof value === "number" && Number.isFinite(value)) readings.push({ label: `A${String(i + 1).padStart(2, "0")}`, value: `${number.format(value)} mm` });
  });
  const measurements = [
    ["weight_g", "Khối lượng đo được", "g"],
    ["temperature_c", "Nhiệt độ", "°C"],
    ["humidity_pct", "Độ ẩm", "%"],
    ["motor_current_ma", "Dòng điện động cơ", "mA"],
  ];
  for (const [key, label, unit] of measurements) {
    const value = payload[key];
    if (typeof value === "number" && Number.isFinite(value)) readings.push({ label: t(label), value: `${number.format(value)} ${unit}` });
  }
  if (typeof payload.slot_code === "string") readings.push({ label: t("Ngăn"), value: payload.slot_code });
  if (typeof payload.current_stock === "number") readings.push({ label: t("Số lượng còn lại"), value: number.format(payload.current_stock) });
  if (typeof payload.drop_detected === "boolean") readings.push({ label: t("Đã nhận sản phẩm"), value: payload.drop_detected ? t("có") : t("không") });
  return readings.length ? (
    <dl className="machine-readings">
      {readings.map(({ label, value }) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
    </dl>
  ) : <p className="empty">{t("Đã nhận cập nhật từ máy. Chưa có thông số để hiển thị.")}</p>;
}
