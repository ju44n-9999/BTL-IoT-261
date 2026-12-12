import { ReconcileDispense } from "../components/ReconcileDispense";
import { requestId } from "../api";
import { t, useLanguage } from "../i18n";
import { useEffect, useState } from "react";
import { api, type Dispense, type Machine, type Page, type Product, type Slot } from "../api";
import { canOperate, useAuth } from "../auth";
import { dispenseStatus, eventLabel, when } from "../labels";
import { useToast } from "../ui";

export function DispensePage() {
  useLanguage();
  const { user } = useAuth();
  const toast = useToast();
  const [machines, setMachines] = useState<Machine[]>([]);
  const [machine, setMachine] = useState("");
  const [slots, setSlots] = useState<Slot[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [slot, setSlot] = useState("");
  const [history, setHistory] = useState<Dispense[]>([]);
  const [total, setTotal] = useState(0);
  const [confirm, setConfirm] = useState(false);
  const [detail, setDetail] = useState<Dispense | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const allowed = canOperate(user?.role);

  async function load(code = machine) {
    const machinePage = await api<Page<Machine>>("/api/v1/machines");
    code = code || machinePage.items[0]?.machine_code || "";
    setMachines(machinePage.items);
    if (!code) { setMachine(""); setSlots([]); setHistory([]); setTotal(0); return; }
    const [rows, productPage, past] = await Promise.all([
      api<Slot[]>(`/api/v1/machines/${code}/slots`),
      api<Page<Product>>("/api/v1/products?page_size=100"),
      api<Page<Dispense>>(`/api/v1/dispense/history?machine_id=${code}&page_size=20`),
    ]);
    setMachines(machinePage.items);
    setMachine(code);
    setSlots(rows);
    setProducts(productPage.items);
    if (!rows.some((item) => item.slot_code === slot) && rows[0]) setSlot(rows[0].slot_code);
    setHistory(past.items);
    setTotal(past.total);
  }

  useEffect(() => {
    load().catch((err: unknown) => setError(err instanceof Error ? err.message : t("Không tải được")));
  }, []);

  const names = new Map(products.map((item) => [item.id, item.name]));
  const chosen = slots.find((item) => item.slot_code === slot);
  const success = history.filter((item) => item.status === "SUCCESS").length;
  const failed = history.filter((item) => item.status === "FAILED" || item.status === "TIMEOUT").length;

  async function send() {
    setConfirm(false);
    setBusy(true);
    try {
      const body = await api<Dispense>("/api/v1/dispense", {
        method: "POST",
        body: JSON.stringify({ machine_id: machine, slot_code: slot, request_id: requestId() }),
      });
      toast(body.status === "FAILED" ? "danger" : "success", `${body.transaction_code}: ${dispenseStatus(body.status)}`);
      setDetail(body);
      await load(machine);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page">
      {error ? <div className="alert-box"><strong>{t("Lỗi")}</strong><p>{t(error)}</p></div> : null}
      <section className="kpi-grid">
        <article className="kpi purple"><div><span>{t("Tổng giao dịch")}</span><strong>{total}</strong><small className="kpi-scope">{t("Toàn bộ lịch sử của máy đã chọn")}</small></div></article>
        <article className="kpi green"><div><span>{t("Thành công")}</span><strong>{success}</strong><small className="kpi-scope">{history.length} {t("giao dịch gần nhất")}</small></div></article>
        <article className="kpi orange"><div><span>{t("Thất bại hoặc hết thời gian chờ")}</span><strong>{failed}</strong><small className="kpi-scope">{history.length} {t("giao dịch gần nhất")}</small></div></article>
        <article className="kpi blue"><div><span>{t("Tỷ lệ thành công")}</span><strong>{history.length ? Math.round((success / history.length) * 100) : "—"}{history.length ? "%" : ""}</strong><small className="kpi-scope">{history.length} {t("giao dịch gần nhất")}</small></div></article>
      </section>
      {!allowed ? <div className="callout">{t("Bạn đang có quyền xem. Liên hệ quản trị viên nếu cần xuất hàng.")}</div> : null}
      <section className="split">
        <article className="panel">
          <h2>{t("Chọn sản phẩm cần xuất")}</h2>
          <div className="filters" style={{ marginTop: 12 }}>
            <label className="field"><span>{t("Máy")}</span>
              <select value={machine} onChange={(event) => load(event.target.value).catch((err: unknown) => setError(err instanceof Error ? err.message : t("Lỗi")))}>
                {machines.map((item) => <option key={item.id} value={item.machine_code}>{item.machine_code}</option>)}
              </select>
            </label>
            <label className="field"><span>{t("Ngăn")}</span>
              <select value={slot} onChange={(event) => setSlot(event.target.value)}>
                {slots.map((item) => <option key={item.id} value={item.slot_code}>{item.slot_code} {t("· còn")}{" "}{item.current_stock}</option>)}
              </select>
            </label>
          </div>
          <p className="empty">{chosen ? `${names.get(chosen.product_id || "") || t("Hàng")}${t(" · còn ")}${chosen.current_stock}/${chosen.capacity}${chosen.locked ? t(" · đang khóa") : ""}` : t("Chọn ngăn")}</p>
          <button className="btn btn-primary" type="button" disabled={!allowed || busy || !chosen || chosen.locked || chosen.current_stock < 1} onClick={() => setConfirm(true)}>{t("Xuất")}{" "}{slot}</button>
        </article>
        <article className="panel">
          <h2>{t("Lưu ý")}</h2>
          <p className="empty">{t("Sau khi xác nhận, hãy chờ máy trả kết quả. Nếu chưa rõ sản phẩm đã được xuất hay chưa, kiểm tra máy và lịch sử trước khi thử lại.")}</p>
        </article>
      </section>
      <section className="panel">
        <div className="panel-head"><h2>{t("Lịch sử")}</h2></div>
        <table>
          <thead><tr><th>{t("Mã")}</th><th>{t("Máy")}</th><th>{t("Ngăn")}</th><th>{t("Hàng")}</th><th>{t("Lúc yêu cầu")}</th><th>{t("Trạng thái")}</th><th>{t("Lý do")}</th></tr></thead>
          <tbody>
            {history.map((item) => {
              const match = slots.find((row) => row.slot_code === item.slot_code);
              return (
                <tr key={item.transaction_id} onClick={() => setDetail(item)}>
                  <td>{item.transaction_code}</td>
                  <td>{item.machine_code}</td>
                  <td>{item.slot_code}</td>
                  <td>{match?.product_id ? names.get(match.product_id) || "—" : "—"}</td>
                  <td>{when(item.requested_at)}</td>
                  <td><span className={`badge ${item.status === "SUCCESS" ? "ok" : item.status === "FAILED" || item.status === "TIMEOUT" ? "danger" : "warn"}`}>{dispenseStatus(item.status)}</span></td>
                  <td>{item.failure_reason ? eventLabel(item.failure_reason) : "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>
      {confirm ? (
        <div className="modal-backdrop" onClick={() => setConfirm(false)}>
          <div className="modal" onClick={(event) => event.stopPropagation()}>
            <h3>{t("Xuất ngăn")}{" "}{slot}?</h3>
            <p>{t("Bạn sắp xuất một sản phẩm từ máy")} {machine}{t(". Hãy kiểm tra đúng máy và ngăn hàng trước khi xác nhận.")}</p>
            <div className="modal-actions">
              <button className="btn btn-ghost" type="button" onClick={() => setConfirm(false)}>{t("Hủy")}</button>
              <button className="btn btn-primary" type="button" onClick={() => send().catch((err: unknown) => toast("danger", err instanceof Error ? err.message : t("Không gửi được")))}>{t("Xác nhận xuất hàng")}</button>
            </div>
          </div>
        </div>
      ) : null}
      {detail ? (
        <div className="drawer-backdrop" onClick={() => setDetail(null)}>
          <aside className="drawer" onClick={(event) => event.stopPropagation()}>
            <h3>{detail.transaction_code}</h3>
            <p className="empty">{t("Máy")}: {detail.machine_code} · {t("Ngăn")}: {detail.slot_code}</p>
            <ul className="timeline">
              <li><i /><div><strong>{t("Đã tạo yêu cầu")}</strong><small>{when(detail.requested_at)}</small></div></li>
              <li><i /><div><strong>{t("Trạng thái hiện tại")}</strong><small>{dispenseStatus(detail.status)}</small></div></li>
              {detail.completed_at ? <li><i /><div><strong>{t("Đã ghi nhận kết quả")}</strong><small>{when(detail.completed_at)}</small><p>{detail.stock_decremented ? t("Đã cập nhật số lượng trong kho.") : t("Số lượng trong kho chưa thay đổi.")}</p></div></li> : null}
            </ul>
            <ReconcileDispense key={detail.transaction_id} transactionId={detail.transaction_id} status={detail.status}
              description={`${detail.transaction_code} · ${detail.machine_code} / ${detail.slot_code}`} disabled={busy}
              onComplete={async updated => { setDetail(updated); await load(machine); }} />
            <button className="btn btn-ghost" type="button" onClick={() => setDetail(null)}>{t("Đóng")}</button>
          </aside>
        </div>
      ) : null}
    </div>
  );
}
