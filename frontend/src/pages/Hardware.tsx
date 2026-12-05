import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { LanguageSwitch, useLanguage } from "../i18n";
import { Icon } from "../icons";

type Slot = { id: number; online: boolean; age_ms?: number; servo?: number; angle_deg?: number; stock?: number; distance_mm?: number | null; sensor_status?: string; command_status: string; command_seq: number; requested_flag: number | null };
type Status = { gateway_mac: string; peer_mac: string; channel: number; expected_channel: number; slots: Slot[] };

export function Hardware() {
  const { language } = useLanguage();
  const tr = (vi: string, en: string) => language === "vi" ? vi : en;
  const [key, setKey] = useState("");
  const [unlocked, setUnlocked] = useState(false);
  const [data, setData] = useState<Status | null>(null);
  const [mac, setMac] = useState("");
  const [channel, setChannel] = useState(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [drawer, setDrawer] = useState(false);
  const errors: Record<string, string> = {
    SETUP_KEY_INVALID: tr("Mã truy cập không đúng. Xem mã trong Serial Monitor của gateway.", "Incorrect access key. Check the gateway Serial Monitor."),
    INVALID_PEER: tr("MAC hoặc kênh của board điều khiển không hợp lệ.", "Invalid controller MAC or channel."),
    INVALID_COMMAND: tr("Lệnh điều khiển không hợp lệ.", "Invalid control command."),
    PEER_NOT_CONFIGURED: tr("Lưu MAC của board điều khiển trước.", "Save the controller MAC first."),
    RADIO_CHANNEL_MISMATCH: tr("Hai board đang khác kênh Wi-Fi.", "The two boards are on different Wi-Fi channels."),
    CONTROLLER_OFFLINE: tr("Chưa nhận được dữ liệu mới từ board điều khiển.", "No fresh data from the controller."),
    COMMAND_PENDING: tr("Đang chờ phản hồi cho lệnh trước.", "Waiting for the previous command acknowledgement."),
    RADIO_SEND_FAILED: tr("Chưa gửi được lệnh qua ESP-NOW.", "Could not send the ESP-NOW command."),
    NETWORK: tr("Mất kết nối gateway. Kết nối lại Wi-Fi của máy.", "Gateway disconnected. Rejoin the device Wi-Fi."),
  };
  async function request(path = "/device/control", body?: unknown): Promise<Status> {
    const response = await fetch(path, { method: body ? "POST" : "GET", headers: { "X-Setup-Key": key, "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined, signal: AbortSignal.timeout(8000) });
    const json = await response.json();
    if (!response.ok) throw new Error(json.error?.code || "NETWORK");
    return json as Status;
  }
  async function unlock(event: FormEvent) {
    event.preventDefault();setBusy(true);setError("");
    try { const status = await request();setData(status);setMac(status.peer_mac);setChannel(status.expected_channel);setUnlocked(true); }
    catch (err) { setError(err instanceof Error && errors[err.message] ? err.message : "NETWORK"); }
    finally { setBusy(false); }
  }
  useEffect(() => {
    if (!unlocked) return;
    let stopped = false; let timer: number;
    async function poll() {
      try { const status = await request(); if (!stopped) { setData(status);setError(previous => previous === "NETWORK" ? "" : previous); } }
      catch (err) { if (!stopped) { setData(null);if (err instanceof Error && err.message === "SETUP_KEY_INVALID") { setUnlocked(false);setError(err.message); } else setError("NETWORK"); } }
      finally { if (!stopped) timer = window.setTimeout(poll, 1000); }
    }
    poll(); return () => { stopped=true;window.clearTimeout(timer); };
  }, [unlocked, key]);
  async function save(event: FormEvent) {
    event.preventDefault();setBusy(true);setError("");
    try { setData(await request("/device/control/peer", { mac: mac.trim(), channel })); }
    catch (err) { setError(err instanceof Error && errors[err.message] ? err.message : "NETWORK"); }
    finally { setBusy(false); }
  }
  async function send(id: number, servo: number) {
    setBusy(true);setError("");
    try { setData(await request("/device/control/command", { id, servo })); }
    catch (err) { setError(err instanceof Error && errors[err.message] ? err.message : "NETWORK"); }
    finally { setBusy(false); }
  }
  const commandLabels: Record<string, string> = {
    idle: tr("Chưa gửi lệnh", "No command sent"), sent: tr("Đã gửi · đang chờ board phản hồi", "Sent · waiting for controller"),
    confirmed: tr("Board đã xác nhận xử lý lệnh", "Controller acknowledged the command"),
    timeout: tr("Chưa nhận xác nhận · kiểm tra board trước khi gửi lại", "No acknowledgement · check the controller before retrying"),
    send_failed: tr("Gửi lệnh thất bại", "Command send failed"),
  };
  const sensorLabels: Record<string, string> = { OK: tr("Đang đo", "Measuring"), OUT_OF_RANGE: tr("Ngoài phạm vi đo", "Out of range"), TIMEOUT: tr("Cảm biến không phản hồi", "Sensor timeout"), NOT_READY: tr("Cảm biến chưa sẵn sàng", "Sensor not ready") };
  const matched = !!data && data.channel === data.expected_channel;
  return <div className={`shell ${drawer ? "drawer-open" : ""}`}>
    <button className="backdrop" type="button" aria-label={tr("Đóng menu", "Close menu")} onClick={() => setDrawer(false)} />
    <aside className="sidebar">
      <div className="brand"><span className="brand-mark"><Icon name="mark" size={20} /></span><span><strong>VendoAI</strong><small>Gateway</small></span></div>
      <nav>
        <Link className="nav-item active" to="/hardware" onClick={() => setDrawer(false)}><Icon name="machine" size={18} /><span>{tr("Điều khiển thiết bị", "Device control")}</span></Link>
        <Link className="nav-item" to="/wifi"><Icon name="stock" size={18} /><span>{tr("Kết nối Wi-Fi", "Wi-Fi setup")}</span></Link>
        <Link className="nav-item" to="/overview"><Icon name="overview" size={18} /><span>{tr("Tổng quan", "Overview")}</span></Link>
      </nav>
      <div className="sidebar-foot"><div className="version">{tr("Điều khiển trực tiếp tại máy", "Local device control")}</div></div>
    </aside>
    <div className="workspace">
      <header className="topbar"><div><button className="icon-btn menu-btn" type="button" onClick={() => setDrawer(true)} aria-label={tr("Mở menu", "Open menu")}><Icon name="menu" size={16} /></button><h1>{tr("Điều khiển thiết bị", "Device control")}</h1><p>{tr("Điều khiển servo và theo dõi cảm biến khoảng cách của 3 ngăn", "Control servos and monitor distance sensors across 3 slots")}</p></div><div className="top-actions"><LanguageSwitch /></div></header>
      <div className="page">
        {error && <div className="alert-box" role="alert">{errors[error] || errors.NETWORK}</div>}
        {!unlocked ? <form className="panel device-access" onSubmit={unlock}><div className="panel-head"><h2>{tr("Truy cập thiết bị", "Access device")}</h2></div><p>{tr("Nhập mã cấu hình in trong Serial Monitor của gateway. Không cần đăng nhập backend để điều khiển tại máy.", "Enter the setup key printed in the gateway Serial Monitor. Local control does not require a backend login.")}</p><label className="field"><span>{tr("Mã truy cập", "Access key")}</span><input type="password" required value={key} onChange={e => setKey(e.target.value)} autoComplete="off" /></label><button className="btn btn-primary" disabled={busy}>{tr("Kết nối thiết bị", "Connect to device")}</button></form> : <>
          <form className="panel device-access" onSubmit={save}><div className="panel-head"><h2>{tr("Board điều khiển", "Controller board")}</h2></div><p>{tr("Nhập Local MAC từ Serial Monitor của board đang gắn servo và cảm biến.", "Enter the Local MAC from the Serial Monitor of the board wired to the servos and sensors.")}</p><div className="device-peer-fields"><label className="field"><span>{tr("MAC board điều khiển", "Controller MAC")}</span><input required pattern="([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}" placeholder="24:6F:28:12:34:56" value={mac} onChange={e => setMac(e.target.value)} /></label><label className="field"><span>{tr("Kênh của board điều khiển", "Controller channel")}</span><input required type="number" min={1} max={13} step={1} value={channel} onChange={e => setChannel(Number(e.target.value))} /></label><button className="btn btn-primary" disabled={busy}>{tr("Lưu kết nối", "Save connection")}</button></div><p>{tr("Kênh hiện tại của gateway", "Gateway's current channel")}: {data?.channel ?? "—"}</p>{data && !matched && <div className="alert-box" role="alert">{tr("Hai board phải cùng kênh. Đổi kênh router hoặc ESPNOW_WIFI_CHANNEL của controller cho khớp gateway; ô cấu hình này chỉ khai báo kênh của controller.", "Both boards must share a channel. Change the router channel or the controller's ESPNOW_WIFI_CHANNEL to match the gateway; this field only declares the controller channel.")}</div>}</form>
          <section className="device-slots">
            {(data?.slots || [1,2,3].map(id => ({id,online:false,command_status:"idle",command_seq:0,requested_flag:null}) as Slot)).map(slot => <article className="panel" key={slot.id}>
              <div className="panel-head"><h2>{tr("Ngăn", "Slot")} {slot.id}</h2><span className={`tag ${slot.online ? "ok" : ""}`}>{slot.online ? tr("Đang nhận dữ liệu", "Receiving data") : tr("Chưa có dữ liệu mới", "No fresh data")}</span></div>
              <dl className="machine-readings">
                <div><dt>{tr("Khoảng cách", "Distance")}</dt><dd>{slot.online && slot.sensor_status === "OK" && slot.distance_mm != null ? `${slot.distance_mm} mm` : "—"}</dd></div>
                <div><dt>{tr("Cảm biến", "Sensor")}</dt><dd>{slot.online ? sensorLabels[slot.sensor_status || ""] || "—" : tr("Chưa xác định", "Unknown")}</dd></div>
                <div><dt>{tr("Góc PWM đang đặt", "PWM target angle")}</dt><dd>{slot.online && slot.angle_deg != null ? `${slot.angle_deg}°` : "—"}</dd></div>
                <div><dt>{tr("Trạng thái hàng", "Stock detection")}</dt><dd>{!slot.online ? "—" : slot.stock ? tr("Có hàng", "Item detected") : tr("Khay trống", "Empty tray")}</dd></div>
              </dl>
              <div className="device-buttons"><button type="button" className="btn btn-primary" disabled={busy || !slot.online || !matched || slot.command_status === "sent"} onClick={() => send(slot.id,1)}>{tr("Mở", "Open")} 90°</button><button type="button" className="btn" disabled={busy || !slot.online || !matched || slot.command_status === "sent"} onClick={() => send(slot.id,0)}>{tr("Đóng", "Close")} 180°</button></div>
              <p className="device-command" role="status">{commandLabels[slot.command_status] || "—"}</p>
            </article>)}
          </section>
          <div className="panel"><p>{tr("Lệnh mở gửi flag 1 và tự đóng sau 3 giây; lệnh đóng gửi flag 0. Xác nhận nghĩa là board đã đặt PWM, chưa phải phản hồi vị trí cơ khí của servo.", "Open sends flag 1 and auto-closes after 3 seconds; close sends flag 0. An acknowledgement confirms that the controller set PWM, not the physical servo position.")}</p></div>
        </>}
      </div>
    </div>
  </div>;
}
