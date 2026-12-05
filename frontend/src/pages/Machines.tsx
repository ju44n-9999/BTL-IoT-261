import { t, useLanguage } from "../i18n";
import { useEffect, useState } from "react";
import { api, type Device, type Dispense, type Machine, type MachineStatus, type Page, type Telemetry } from "../api";
import { MachineArt } from "../components/visuals";
import { TelemetryReadings } from "../components/TelemetryReadings";
import { canOperate, useAuth } from "../auth";
import { deviceName, deviceType, connectionLabel, machineStatus, dispenseStatus, when } from "../labels";
import { useToast } from "../ui";

const tabs = ["Tổng quan", "Thiết bị", "Dữ liệu máy", "Giao dịch", "Bảo trì", "Phiên bản phần mềm"] as const;

export function Machines() {
  useLanguage();
  const { user } = useAuth();
  const toast = useToast();
  const [rows, setRows] = useState<Machine[]>([]);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [selected, setSelected] = useState<MachineStatus | null>(null);
  const [tab, setTab] = useState<(typeof tabs)[number]>("Tổng quan");
  const [telemetry, setTelemetry] = useState<Telemetry[]>([]);
  const [history, setHistory] = useState<Dispense[]>([]);
  const [error, setError] = useState("");

  async function load(code?: string) {
    const page = await api<Page<Machine>>("/api/v1/machines?page_size=100");
    setRows(page.items);
    const target = code || page.items[0]?.machine_code;
    if (!target) return;
    const detail = await api<MachineStatus>(`/api/v1/machines/${target}/status`);
    setSelected(detail);
    const [latest, past] = await Promise.all([
      api<Telemetry[]>(`/api/v1/telemetry/latest?machine_id=${target}&limit=8`),
      api<Page<Dispense>>(`/api/v1/dispense/history?machine_id=${target}&page_size=8`),
    ]);
    setTelemetry(latest);
    setHistory(past.items);
  }

  useEffect(() => {
    load().catch((err: unknown) => setError(err instanceof Error ? err.message : t("Không tải được máy")));
  }, []);

  const visible = rows.filter((item) => {
    const text = `${item.machine_code} ${item.name} ${item.location_label}`.toLowerCase();
    return text.includes(query.toLowerCase()) && (!status || item.status === status);
  });
  const online = rows.filter((item) => item.status === "ONLINE").length;

  async function toggleMaintenance() {
    if (!selected) return;
    await api(`/api/v1/machines/${selected.machine.id}`, {
      method: "PATCH",
      body: JSON.stringify({ maintenance_mode: !selected.machine.maintenance_mode }),
    });
    toast("success", selected.machine.maintenance_mode ? t("Đã tắt bảo trì") : t("Đã bật bảo trì"));
    await load(selected.machine.machine_code);
  }

  return (
    <div className="page">
      {error ? <div className="alert-box"><strong>{t("Lỗi")}</strong><p>{t(error)}</p></div> : null}
      <section className="kpi-grid">
        <article className="kpi purple"><div><span>{t("Tổng máy")}</span><strong>{rows.length}</strong></div></article>
        <article className="kpi green"><div><span>{t("Trực tuyến")}</span><strong>{online}</strong></div></article>
        <article className="kpi orange"><div><span>{t("Ngoại tuyến")}</span><strong>{rows.length - online}</strong></div></article>
        <article className="kpi blue"><div><span>{t("Cảnh báo của máy đã chọn")}</span><strong>{selected?.open_alerts ?? 0}</strong></div></article>
      </section>
      <section className="split">
        <article className="panel">
          <div className="toolbar">
            <h2>{t("Danh sách")}</h2>
            <div className="filters">
              <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t("Tìm máy")} />
              <select value={status} onChange={(event) => setStatus(event.target.value)}>
                <option value="">{t("Mọi trạng thái")}</option>
                <option value="ONLINE">{t("Trực tuyến")}</option>
                <option value="OFFLINE">{t("Ngoại tuyến")}</option>
                <option value="MAINTENANCE">{t("Bảo trì")}</option>
                <option value="ERROR">{t("Lỗi")}</option>
              </select>
            </div>
          </div>
          <div className="machine-grid">
            {visible.map((item) => (
              <button key={item.id} className="machine-tile" type="button" onClick={() => load(item.machine_code).catch((err: unknown) => setError(err instanceof Error ? err.message : t("Lỗi")))}>
                <MachineArt />
                <div className="machine-copy">
                  <strong className="machine-code">{item.name || item.machine_code}</strong><small>{item.machine_code}</small>
                  <span className="machine-location">{item.location_label || t("Chưa gắn vị trí")}</span>
                  <small>{t("Phiên bản")}: {item.firmware_version || t("Chưa có thông tin phiên bản")}</small>
                  <small>{t("Cập nhật")}: {when(item.last_seen_at)}</small>
                </div>
                <span className={`badge ${item.status === "ONLINE" ? "ok" : "danger"}`}>{machineStatus(item.status)}</span>
              </button>
            ))}
          </div>
          {visible.length === 0 ? <p className="empty">{t("Không tìm thấy máy phù hợp. Hãy thử đổi từ khóa hoặc bộ lọc.")}</p> : null}
        </article>
        <article className="panel">
          <h2>{selected?.machine.name || selected?.machine.machine_code || t("Chi tiết")}</h2>
          <div className="tabs">
            {tabs.map((name) => <button key={name} className={tab === name ? "active" : ""} type="button" onClick={() => setTab(name)}>{t(name)}</button>)}
          </div>
          {tab === "Tổng quan" && selected ? (
            <div className="facts">
              <div><span>{t("Tên")}</span><strong>{selected.machine.name}</strong></div>
              <div><span>{t("Vị trí")}</span><strong>{selected.machine.location_label || "—"}</strong></div>
              <div><span>{t("Cập nhật gần nhất")}</span><strong>{when(selected.machine.last_seen_at)}</strong></div>
              <div><span>{t("Ngăn sắp hết hàng")}</span><strong>{selected.slots_low_stock}</strong></div>
            </div>
          ) : null}
          {tab === "Thiết bị" ? (
            <ul className="event-list">
              {(selected?.devices || []).map((device: Device) => (
                <li key={device.id}>
                  <span className="event-icon" />
                  <div><strong>{deviceName(device)}</strong><small>{device.device_code}</small><small>{deviceType(device.device_type)} · {connectionLabel(device.connection_type)}</small></div>
                  <span className={`badge ${device.status === "ONLINE" ? "ok" : "danger"}`}>{machineStatus(device.status)}</span>
                </li>
              ))}
            </ul>
          ) : null}
          {tab === "Dữ liệu máy" ? (
            telemetry.length === 0 ? <p className="empty">{t("Chưa nhận được dữ liệu từ máy.")}</p> : (
              <ul className="event-list">
                {telemetry.map((item) => (
                  <li key={item.id}><span className="event-icon" /><div><strong>{t("Cập nhật từ máy")}</strong><TelemetryReadings payload={item.payload} /></div><time>{when(item.received_at)}</time></li>
                ))}
              </ul>
            )
          ) : null}
          {tab === "Giao dịch" ? (
            history.length === 0 ? <p className="empty">{t("Chưa có giao dịch.")}</p> : (
              <ul className="event-list">
                {history.map((item) => <li key={item.transaction_id}><span className="event-icon" /><div><strong>{item.slot_code}</strong><small>{dispenseStatus(item.status)}</small></div><time>{when(item.requested_at)}</time></li>)}
              </ul>
            )
          ) : null}
          {tab === "Bảo trì" ? (
            <div>
              <p className="empty">{selected?.machine.maintenance_mode ? t("Chế độ bảo trì đang bật. Bạn có thể mở cửa máy để kiểm tra hoặc bổ sung hàng.") : t("Bật chế độ bảo trì trước khi mở cửa máy để kiểm tra hoặc bổ sung hàng.")}</p>
              <button className="btn btn-primary" type="button" disabled={!canOperate(user?.role) || !selected} onClick={() => toggleMaintenance().catch((err: unknown) => toast("danger", err instanceof Error ? err.message : t("Không đổi được")))}>
                {selected?.machine.maintenance_mode ? t("Tắt bảo trì") : t("Bật bảo trì")}
              </button>
            </div>
          ) : null}
          {tab === "Phiên bản phần mềm" ? (
            <div className="facts">
              <div><span>{t("Máy")}</span><strong>{selected?.machine.firmware_version || t("Chưa báo")}</strong></div>
              {(selected?.devices || []).map((device) => <div key={device.id}><span>{deviceName(device)}</span><strong>{device.firmware_version || t("Chưa báo")}</strong></div>)}
            </div>
          ) : null}
        </article>
      </section>
    </div>
  );
}
