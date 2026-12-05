import { t, useLanguage, LanguageSwitch } from "../i18n";
import { useState, type FormEvent } from "react";
import { Link, Navigate } from "react-router-dom";
import { deviceUI } from "../device";
import { ApiError } from "../api";
import { useAuth } from "../auth";
import { Icon } from "../icons";

export function Login() {
  useLanguage();
  const { user, login } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (user) return <Navigate to={user.role === "CUSTOMER" ? "/shop" : "/overview"} replace />;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await login(username.trim(), password);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("Không đăng nhập được"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login-screen">
      <div className="login-language"><LanguageSwitch /></div>
      <section className="login-card">
        <div className="login-aside">
          <span className="brand-mark"><Icon name="mark" size={22} /></span>
          <h1>VendoAI</h1>
          <p>{t("Quản lý máy bán hàng, theo dõi tồn kho và nhận hỗ trợ từ trợ lý AI.")}</p>
        </div>
        <form className="login-form" onSubmit={submit}>
          <h2>{t("Đăng nhập")}</h2>
          <label className="field"><span>{t("Tên đăng nhập")}</span><input value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" required /></label>
          <label className="field"><span>{t("Mật khẩu")}</span><input value={password} onChange={(event) => setPassword(event.target.value)} type="password" autoComplete="current-password" required /></label>
          {error ? <p className="form-error">{t(error)}</p> : null}
          <button className="btn btn-primary" type="submit" disabled={busy}>{busy ? t("Đang kiểm tra") : t("Đăng nhập")}</button>
          {deviceUI && <Link className="btn" to="/hardware">{t("Điều khiển thiết bị")}</Link>}
          {deviceUI && <Link className="btn" to="/wifi">{t("Kết nối Wi-Fi")}</Link>}
        </form>
      </section>
    </main>
  );
}
