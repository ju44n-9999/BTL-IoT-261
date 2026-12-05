import { t, useLanguage } from "./i18n";
import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import { Shell } from "./layout/Shell";
import { Alerts } from "./pages/Alerts";
import { Assistant } from "./pages/Assistant";
import { DispensePage } from "./pages/Dispense";
import { Inventory } from "./pages/Inventory";
import { Login } from "./pages/Login";
import { Machines } from "./pages/Machines";
import { Overview } from "./pages/Overview";
import { Products } from "./pages/Products";
import { Payments } from "./pages/Payments";
import { Wifi } from "./pages/Wifi";
import { SandboxPay } from "./pages/SandboxPay";
import { Shop } from "./pages/Shop";
import { deviceUI } from "./device";

function Gate() {
  useLanguage();
  const { user, ready } = useAuth();
  if (!ready) return <div className="callout">{t("Đang tải tài khoản…")}</div>;
  if (!user) return <Navigate to="/login" replace />;
  if (user.role === "CUSTOMER") return <Navigate to="/shop" replace />;
  return <Shell />;
}

export function App() {
  useLanguage();
  return (
    <Routes>
      <Route path="/wifi" element={<Wifi />} />
      {deviceUI && <Route path="/" element={<Navigate to="/overview" replace />} />}
      <Route path="/sandbox/pay" element={<SandboxPay />} />
      <Route path="/shop" element={<Shop />} />
      <Route path="/login" element={<Login />} />
      <Route element={<Gate />}>
        {!deviceUI && <Route index element={<Navigate to="/overview" replace />} />}
        <Route path="/overview" element={<Overview />} />
        <Route path="/machines" element={<Machines />} />
        <Route path="/inventory" element={<Inventory />} />
        <Route path="/dispense" element={<DispensePage />} />
        <Route path="/alerts" element={<Alerts />} />
        <Route path="/products" element={<Products />} />
        <Route path="/payments" element={<Payments />} />
        <Route path="/assistant" element={<Assistant />} />
      </Route>
      <Route path="*" element={<Navigate to="/overview" replace />} />
    </Routes>
  );
}
