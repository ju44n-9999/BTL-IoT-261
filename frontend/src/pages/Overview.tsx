import { t, useLanguage } from "../i18n";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, token, type Alert, type Dispense, type Machine, type Page, type Product, type Slot, type Telemetry } from "../api";
import { ActivityChart, Donut, MachineArt, ProductArt, Ring } from "../components/visuals";
import { Icon } from "../icons";
import { clock, machineStatus, slotTone, eventLabel, operationalMessage, when } from "../labels";
import { deviceUI } from "../device";

type LiveEvent = { id: string; title: string; detail: string; time: string; tone: string };

function eventFromSocket(raw: string): LiveEvent | null {
  try {
    const body = JSON.parse(raw) as { event?: string; machine_id?: string; data?: Record<string, unknown>; emitted_at?: string };
    const name = body.event || "event";
    if (name === "telemetry.received") return null;
    const titles: Record<string, string> = {
      "payment.order_updated": t("Cập nhật thanh toán"),
      "dispense.started": t("Bắt đầu xuất hàng"),
      "dispense.completed": t("Xuất hàng thành công"),
      "dispense.failed": t("Xuất hàng thất bại"),
      "inventory.updated": t("Tồn kho thay đổi"),
      "alert.created": t("Cảnh báo mới"),
      "machine.status_changed": t("Trạng thái máy đổi"),
      "device.offline": t("Thiết bị ngoại tuyến"),
      "ai.prediction_created": t("Nhận định AI"),
      "ota.progress": t("Cập nhật phần mềm"),
    };
    const slot = typeof body.data?.slot_code === "string" ? `${t(" · Ngăn ")}${body.data.slot_code}` : "";
    return {
      id: `${name}-${body.emitted_at || raw}`,
      title: titles[name] || t("Cập nhật từ máy"),
      detail: `${body.machine_id || ""}${slot}`,
      time: clock(body.emitted_at),
      tone: name.includes("fail") || name.includes("offline") ? "danger" : name.includes("alert") ? "warn" : "ok",
    };
  } catch {
    return null;
  }
}

export function Overview() {
  useLanguage();
  const [selectedCode,setSelectedCode]=useState("");
  const [machines, setMachines] = useState<Machine[]>([]);
  const [slots, setSlots] = useState<Slot[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [alerts, setAlerts] = useState<Page<Alert> | null>(null);
  const [history, setHistory] = useState<Dispense[]>([]);
  const [points, setPoints] = useState<number[] | null>(null);
  const [events, setEvents] = useState<LiveEvent[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    let stop = false;
    async function load() {
      try {
        const machinePage = await api<Page<Machine>>("/api/v1/machines");
        const code = machinePage.items.find(m=>m.machine_code===selectedCode)?.machine_code || machinePage.items[0]?.machine_code;
        const [slotRows, productPage, alertPage, dispensePage, telemetryPage] = await Promise.all([
          code ? api<Slot[]>(`/api/v1/machines/${code}/slots`) : Promise.resolve([]),
          api<Page<Product>>("/api/v1/products?page_size=100"),
          api<Page<Alert>>("/api/v1/alerts?status=OPEN&page_size=5"),
          api<Page<Dispense>>("/api/v1/dispense/history?page_size=100"),
          code ? api<Page<Telemetry>>(`/api/v1/telemetry/history?machine_id=${code}&page_size=100`) : Promise.resolve({ items: [], total: 0, page: 1, page_size: 100 }),
        ]);
        if (stop) return;
        setError("");
        setMachines(machinePage.items);
        setSlots(slotRows);
        setProducts(productPage.items);
        setAlerts(alertPage);
        const start = new Date();
        start.setHours(0, 0, 0, 0);
        setHistory(dispensePage.items.filter((item) => new Date(item.requested_at).getTime() >= start.getTime()));
        const buckets = Array.from({ length: 24 }, () => 0);
        telemetryPage.items.filter(item => item.payload.demo !== true && item.payload.mock !== true && item.payload.simulated !== true).forEach((item) => {
          const ageHours = Math.floor((Date.now() - new Date(item.received_at).getTime()) / 3600000);
          if (ageHours >= 0 && ageHours < 24) buckets[23 - ageHours] += 1;
        });
        setPoints(telemetryPage.items.length ? buckets : []);
        setEvents((current) => current.length ? current : alertPage.items.map((item) => ({
          id: item.id,
          title: item.alert_type,
          detail: item.message,
          time: clock(item.created_at),
          tone: item.severity === "CRITICAL" ? "danger" : "warn",
        })));
      } catch (err) {
        if (!stop) setError(err instanceof Error ? err.message : t("Không tải được tổng quan"));
      }
    }
    load();
    const timer = window.setInterval(load, 15000);
    return () => {
      stop = true;
      window.clearInterval(timer);
    };
  }, [selectedCode]);

  useEffect(() => {
    const code = machines.find(m=>m.machine_code===selectedCode)?.machine_code || machines[0]?.machine_code;
    const access = token();
    if (!code || !access || deviceUI) return;
    const socket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/v1/machines/${code}?token=${encodeURIComponent(access)}`);
    socket.onmessage = (message) => {
      const next = eventFromSocket(String(message.data));
      if (!next) return;
      setEvents((current) => [next, ...current.filter((item) => item.id !== next.id)].slice(0, 6));
    };
    return () => socket.close();
  }, [machines,selectedCode]);

  const machine = machines.find(m=>m.machine_code===selectedCode) || machines[0];
  const online = machines.filter((item) => item.status === "ONLINE").length;
  const low = slots.filter((slot) => slotTone(slot) === "low" || slotTone(slot) === "empty");
  const names = new Map(products.map((item) => [item.id, item]));
  const counts = {
    ok: slots.filter((slot) => slotTone(slot) === "ok").length,
    low: slots.filter((slot) => slotTone(slot) === "low").length,
    empty: slots.filter((slot) => slotTone(slot) === "empty").length,
    off: slots.filter((slot) => slotTone(slot) === "off").length,
  };

  return (
    <div className="page">
      {error ? <div className="alert-box"><strong>{t("Không tải được dữ liệu")}</strong><p>{t(error)}</p></div> : null}
      <section className="kpi-grid">
        <article className="kpi purple"><span className="kpi-icon"><Icon name="machine" size={18} /></span><div><span>{t("Máy trực tuyến")}</span><strong>{online}/{machines.length || 0}</strong></div></article>
        <article className="kpi blue"><span className="kpi-icon"><Icon name="stock" size={18} /></span><div><span>{t("Ngăn cần bổ sung hàng")}</span><strong>{low.length}</strong></div></article>
        <article className="kpi orange"><span className="kpi-icon"><Icon name="alert" size={18} /></span><div><span>{t("Cảnh báo mở")}</span><strong>{alerts?.total ?? 0}</strong></div></article>
        <article className="kpi green"><span className="kpi-icon"><Icon name="dispense" size={18} /></span><div><span>{t("Giao dịch hôm nay")}</span><strong>{history.length}</strong></div></article>
      </section>
      <section className="split">
        <article className="panel">
          <div className="panel-head"><h2>{t("Máy chính")}</h2><select aria-label={t("Chọn máy hiển thị")} value={machine?.machine_code||""} onChange={e=>{setSelectedCode(e.target.value);setEvents([]);}}>{machines.map(m=><option key={m.id} value={m.machine_code}>{m.name||m.machine_code}</option>)}</select></div>
          {machine ? (
            <div className="machine-hero">
              <MachineArt />
              <div>
                <div className="machine-id">{machine.name || machine.machine_code}</div>
                <div className="status-line"><i className={`dot ${machine.status === "ONLINE" ? "" : "danger"}`} />{machineStatus(machine.status)}</div>
                <div className="status-line">{machine.location_label || t("Chưa gắn vị trí")}</div>
                <div className="status-line">{machine.firmware_version || t("Chưa có thông tin phiên bản")} {t("· cập nhật")}{" "}{when(machine.last_seen_at)}</div>
                <div className="status-line">{t("Bảo trì:")}{" "}{machine.maintenance_mode ? t("đang bật") : t("tắt")}</div>
                <div className="hero-actions">
                  <Link className="btn btn-primary" to="/dispense">{t("Điều khiển")}</Link>
                  <Link className="btn btn-ghost" to="/machines">{t("Chi tiết")}</Link>
                </div>
              </div>
              <div className="chart-box">
                <header><span>{t("Cập nhật từ máy trong 24 giờ")}</span></header>
                {points && points.some((value) => value > 0) ? <ActivityChart points={points} /> : <p className="empty">{t("Chưa có đủ dữ liệu để hiển thị biểu đồ. Các cập nhật mới từ máy sẽ xuất hiện tại đây.")}</p>}
                <div className="axis"><span>{t("24 giờ trước")}</span><span>{t("12 giờ")}</span><span>{t("Bây giờ")}</span></div>
              </div>
            </div>
          ) : <p className="empty">{t("Chưa có máy.")}</p>}
        </article>
        <article className="panel">
          <div className="panel-head"><h2>{t("Sự kiện trực tiếp")}</h2><Link className="linkish" to="/alerts">{t("Xem tất cả")}</Link></div>
          {events.length === 0 ? <p className="empty">{t("Chưa có hoạt động mới. Các cảnh báo và lần xuất hàng sẽ xuất hiện tại đây.")}</p> : (
            <ul className="event-list">
              {events.map((event) => (
                <li key={event.id}>
                  <span className={`event-icon ${event.tone}`}><Icon name={event.tone === "danger" ? "alert" : "overview"} size={16} /></span>
                  <div><strong>{t(eventLabel(event.title))}</strong><small>{operationalMessage(event.detail)}</small></div>
                  <time>{event.time}</time>
                </li>
              ))}
            </ul>
          )}
        </article>
      </section>
      <section className="split">
        <article className="panel">
          <div className="panel-head">
            <h2>{t("Tồn kho theo ngăn")}</h2>
            <div className="legend">
              <span><i style={{ background: "#18B86A" }} />{t("Đủ hàng (")}{" "}{counts.ok})</span>
              <span><i style={{ background: "#F6B923" }} />{t("Sắp hết (")}{" "}{counts.low})</span>
              <span><i style={{ background: "#F05261" }} />{t("Hết hàng (")}{" "}{counts.empty})</span>
            </div>
          </div>
          <div className="slot-grid">
            {slots.map((slot) => {
              const tone = slotTone(slot);
              const product = slot.product_id ? names.get(slot.product_id) : undefined;
              return (
                <article key={slot.id} className={`slot-card ${tone}`}>
                  <span className="product-art">{product ? <ProductArt sku={product.sku} name={product.name} /> : null}</span>
                  <div>
                    <strong>{slot.slot_code}</strong>
                    <span>{product?.name || t("Chưa gán hàng")}</span>
                    <small>{slot.current_stock} / {slot.capacity}</small>
                  </div>
                  <Ring value={slot.current_stock} max={slot.capacity} tone={tone} />
                </article>
              );
            })}
          </div>
        </article>
        <article className="panel">
          <div className="panel-head"><h2>{t("Tổng quan tồn kho")}</h2></div>
          <Donut parts={[
            { label: t("Đủ hàng"), value: counts.ok, color: "#18B86A" },
            { label: t("Sắp hết"), value: counts.low, color: "#F6B923" },
            { label: t("Hết hàng"), value: counts.empty, color: "#F05261" },
            { label: t("Không sử dụng"), value: counts.off, color: "#D5D8E6" },
          ]} />
        </article>
      </section>
    </div>
  );
}
