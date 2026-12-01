import { getLocale, t, useLanguage } from "../i18n";

export function TelemetryReadings({ payload }: { payload: Record<string, unknown> }) {
  useLanguage();
  const readings: { label: string; value: string }[] = [];
  const number = new Intl.NumberFormat(getLocale(), { maximumFractionDigits: 2 });
  if (typeof payload.door_open === "boolean") {
    readings.push({ label: t("Cửa máy"), value: payload.door_open ? t("Đang mở") : t("Đã đóng") });
  }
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
