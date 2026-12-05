import { t, useLanguage, LanguageSwitch } from "../i18n";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api, type Alert, type Page, type Ready } from "../api";
import { useAuth } from "../auth";
import { Icon } from "../icons";
import { roleLabel, eventLabel, operationalMessage, when } from "../labels";
import { deviceUI, gatewayFetch } from "../device";

const links = [
  { to: "/overview", label: "Tổng quan", icon: "overview" },
  { to: "/machines", label: "Máy", icon: "machine" },
  { to: "/inventory", label: "Tồn kho", icon: "stock" },
  { to: "/dispense", label: "Xuất hàng", icon: "dispense" },
  { to: "/products", label: "Sản phẩm", icon: "product" },
  { to: "/payments", label: "Thanh toán", icon: "payment" },
  { to: "/alerts", label: "Cảnh báo", icon: "alert" },
  { to: "/assistant", label: "Trợ lý AI", icon: "assistant" },
];

const titles: Record<string, { title: string; subtitle: string }> = {
  "/overview": { title: "Tổng quan máy", subtitle: "Giám sát và quản lý hệ thống máy bán hàng thông minh VendoAI" },
  "/machines": { title: "Máy", subtitle: "Theo dõi kết nối, thiết bị và bảo trì máy" },
  "/inventory": { title: "Tồn kho", subtitle: "Theo dõi số lượng và bổ sung hàng cho từng ngăn" },
  "/dispense": { title: "Xuất hàng", subtitle: "Xuất sản phẩm từ máy và theo dõi kết quả" },
  "/products": { title: "Sản phẩm", subtitle: "Quản lý sản phẩm, giá bán và trạng thái kinh doanh" },
  "/payments": { title: "Thanh toán", subtitle: "Thử chuyển khoản và theo dõi kết quả xuất hàng" },
  "/alerts": { title: "Cảnh báo", subtitle: "Theo dõi những vấn đề cần chú ý và xử lý" },
  "/assistant": { title: "Trợ lý AI", subtitle: "Tra cứu tình trạng máy và nhận gợi ý vận hành" },
};

export function Shell() {
  useLanguage();
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const [profile, setProfile] = useState(false);
  const [notes, setNotes] = useState(false);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [alertTotal, setAlertTotal] = useState(0);
  const [ready, setReady] = useState<Ready | null>(null);
  const meta = titles[location.pathname] || titles["/overview"];

  useEffect(() => {
    let stop = false;
    const load = () => {
      api<Page<Alert>>("/api/v1/alerts?status=OPEN&page_size=5")
        .then((page) => {
          if (stop) return;
          setAlerts(page.items);
          setAlertTotal(page.total);
        })
        .catch(() => undefined);
      gatewayFetch("/health/ready")
        .then((response) => {
          if (!response.ok) throw new Error("Health unavailable");
          return response.json();
        })
        .then((body: Ready) => {
          if (!stop) setReady(body);
        })
        .catch(() => { if (!stop) setReady(null); });
    };
    load();
    const timer = window.setInterval(load, 15000);
    return () => {
      stop = true;
      window.clearInterval(timer);
    };
  }, []);

  const online = ready?.components?.database === "up" && ready?.components?.mqtt === "up";
  const initials = (user?.username || "?").slice(0, 2).toUpperCase();

  return (
    <div className={`shell ${open ? "drawer-open" : ""}`}>
      <button className="backdrop" type="button" aria-label={t("Đóng menu")} onClick={() => setOpen(false)} />
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark"><Icon name="mark" size={20} /></span>
          <span>
            <strong>VendoAI</strong>
            <small>Gateway</small>
          </span>
        </div>
        <nav>
          {[...links, ...(user?.role === "ADMIN" ? [{to:"/wifi",label:"Wi-Fi",icon:"machine"}] : [])].map((link) => (
            <NavLink key={link.to} to={link.to} className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`} onClick={() => setOpen(false)}>
              <Icon name={link.icon} size={18} />
              <span>{t(link.label)}</span>
              {link.to === "/alerts" && alertTotal > 0 ? <b className="nav-badge">{alertTotal}</b> : null}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-foot">
          <div className={`gateway-pill ${online ? "online" : ""}`}>
            <i />
            {online ? t("Hệ thống sẵn sàng") : t("Kết nối hệ thống bị gián đoạn")}
          </div>
          <div className="version">v1.0.0</div>
        </div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <div>
            <button className="icon-btn menu-btn" type="button" aria-label={t("Mở menu")} onClick={() => setOpen(true)}>
              <Icon name="menu" size={16} />
            </button>
            <h1>{t(meta.title)}</h1>
            <p>{t(meta.subtitle)}</p>
          </div>
          <div className="top-actions">
            <LanguageSwitch />
            <div className="popover">
              <button className="bell" type="button" aria-label={t("Cảnh báo đang mở")} onClick={() => { setNotes((value) => !value); setProfile(false); }}>
                <Icon name="bell" size={22} />
                {alertTotal > 0 ? <b>{alertTotal}</b> : null}
              </button>
              {notes ? (
                <div className="menu">
                  {alerts.length === 0 ? <button type="button">{t("Không có cảnh báo mở")}</button> : alerts.map((item) => (
                    <button key={item.id} type="button" onClick={() => { setNotes(false); navigate("/alerts"); }}>
                      {eventLabel(item.alert_type)}
                      <small>{operationalMessage(item.message)} · {when(item.created_at)}</small>
                    </button>
                  ))}
                </div>
              ) : null}
            </div>
            <div className="popover">
              <button className="avatar-btn" type="button" onClick={() => { setProfile((value) => !value); setNotes(false); }}>
                <span className="avatar">{initials}</span>
                <span>
                  <strong>{user?.username}</strong>
                  <small>{roleLabel(user?.role || "")}</small>
                </span>
              </button>
              {profile ? (
                <div className="menu">
                  {deviceUI && <button type="button" onClick={() => { setProfile(false); navigate("/hardware"); }}>{t("Điều khiển thiết bị")}</button>}
                  {deviceUI && <button type="button" onClick={() => { setProfile(false); navigate("/wifi"); }}>{t("Kết nối Wi-Fi")}</button>}
                  <button type="button" onClick={() => { logout(); navigate("/login"); }}>{t("Thoát")}</button>
                </div>
              ) : null}
            </div>
          </div>
        </header>
        <Outlet />
      </div>
    </div>
  );
}
