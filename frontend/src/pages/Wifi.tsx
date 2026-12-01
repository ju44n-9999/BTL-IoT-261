import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { LanguageSwitch, useLanguage } from "../i18n";
import { Icon } from "../icons";

type Network = { ap_ssid: string; ap_ip: string; ssid: string; backend_url: string; sta_connected: boolean; sta_ip: string };

export function Wifi() {
  const { language } = useLanguage();
  const text = (vi: string, en: string) => language === "vi" ? vi : en;
  const [key, setKey] = useState("");
  const [network, setNetwork] = useState<Network | null>(null);
  const [ssid, setSsid] = useState("");
  const [password, setPassword] = useState("");
  const [backend, setBackend] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  async function request(method = "GET"): Promise<Network> {
    const response = await fetch("/device/network", {
      method, headers: { "X-Setup-Key": key, "Content-Type": "application/json" },
      body: method === "POST" ? JSON.stringify({ ssid: ssid.trim(), password, backend_url: backend.trim().replace(/\/+$/, "") }) : undefined,
    });
    if (!response.ok) throw new Error(response.status === 403
      ? text("Mã cấu hình không đúng. Xem mã trong Serial Monitor của thiết bị.", "Incorrect setup key. Check the device Serial Monitor.")
      : text("Không lưu được cấu hình. Kiểm tra tên Wi-Fi, mật khẩu và địa chỉ backend.", "Could not save. Check the Wi-Fi name, password and backend address."));
    return response.json() as Promise<Network>;
  }
  async function submit(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError(""); setSaved(false);
    try {
      const result = await request(network ? "POST" : "GET");
      if (!network) { setSsid(result.ssid); setBackend(result.backend_url); }
      else { setSaved(true); setPassword(""); }
      setNetwork(result);
    } catch (err) { setError(err instanceof Error ? err.message : text("Không kết nối được thiết bị.", "Cannot reach the device.")); }
    finally { setBusy(false); }
  }
  useEffect(() => {
    if (!network) return;
    let stopped = false;
    const timer = window.setInterval(() => {
      request().then(result => { if (!stopped) { setNetwork(result); setError(""); } })
        .catch(() => { if (!stopped) setError(text("Mất kết nối thiết bị. Kết nối lại Wi-Fi của máy để tiếp tục.", "Device disconnected. Rejoin its Wi-Fi to continue.")); });
    }, 5000);
    return () => { stopped = true; window.clearInterval(timer); };
  // Only connection status is polled; form edits must not be replaced.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [network !== null, key, language]);

  return <main className="login-screen">
    <div className="login-language"><LanguageSwitch /></div>
    <section className="login-card">
      <div className="login-aside">
        <span className="brand-mark"><Icon name="mark" size={22} /></span>
        <h1>VendoAI</h1>
        <p>{text("Kết nối máy với Wi-Fi để sử dụng giao diện quản lý và đồng bộ dữ liệu.", "Connect the device to Wi-Fi to use the dashboard and sync data.")}</p>
        {network && <p>{network.ap_ssid}<br />{network.ap_ip}<br />{network.sta_connected
          ? text(`Đã kết nối Wi-Fi · ${network.sta_ip}`, `Wi-Fi connected · ${network.sta_ip}`)
          : text("Chưa kết nối Wi-Fi bên ngoài. Bạn vẫn có thể cấu hình qua mạng của máy.", "Not connected to an external Wi-Fi network. Setup remains available on the device network.")}</p>}
      </div>
      <form className="login-form" onSubmit={submit}>
        <h2>{text("Kết nối Wi-Fi", "Wi-Fi setup")}</h2>
        {!network ? <>
          <p>{text("Nhập mã cấu hình hiển thị trong Serial Monitor sau khi bật máy.", "Enter the setup key shown in Serial Monitor after powering on the device.")}</p>
          <label className="field"><span>{text("Mã cấu hình", "Setup key")}</span><input type="password" autoComplete="off" value={key} onChange={e => setKey(e.target.value)} required /></label>
        </> : <>
          <label className="field"><span>{text("Tên Wi-Fi", "Wi-Fi name")}</span><input maxLength={32} value={ssid} onChange={e => setSsid(e.target.value)} autoComplete="off" /></label>
          <label className="field"><span>{text("Mật khẩu Wi-Fi (nhập lại khi lưu)", "Wi-Fi password (re-enter to save)")}</span><input type="password" maxLength={63} minLength={8} value={password} onChange={e => setPassword(e.target.value)} autoComplete="new-password" /></label>
          <label className="field"><span>{text("Địa chỉ backend", "Backend address")}</span><input type="url" placeholder="http://192.168.1.100:8000" maxLength={191} value={backend} onChange={e => setBackend(e.target.value)} /></label>
          <p>{text("Dùng IP máy chạy backend trong cùng mạng, không dùng localhost. Để trống tên Wi-Fi nếu chỉ muốn dùng mạng AP của thiết bị.", "Use the backend computer's LAN IP, not localhost. Leave the Wi-Fi name empty to use only the device AP.")}</p>
        </>}
        {error && <p className="form-error" role="alert">{error}</p>}
        {saved && <p role="status">{text("Đã lưu. Máy đang thử kết nối; trạng thái sẽ tự cập nhật.", "Saved. The device is connecting; status will update automatically.")}</p>}
        <button className="btn btn-primary" disabled={busy}>{busy ? text("Đang xử lý…", "Working…") : network ? text("Lưu kết nối", "Save connection") : text("Tiếp tục", "Continue")}</button>
        <Link className="btn" to="/hardware">{text("Điều khiển servo và cảm biến", "Servo and sensor control")}</Link>
        <Link className="btn" to="/login">{text("Mở giao diện quản lý", "Open dashboard")}</Link>
      </form>
    </section>
  </main>;
}
