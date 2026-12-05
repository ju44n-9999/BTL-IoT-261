import { requestId } from "../api";
import { useEffect, useRef, useState } from "react";
import { ApiError, api, apiBlob, type Machine, type Page, type Product, type PurchaseOrder, type SandboxTransfer, type Slot } from "../api";
import { canOperate, useAuth } from "../auth";
import { getLocale, t, useLanguage } from "../i18n";
import { dispenseStatus, when } from "../labels";
import { Modal, useToast } from "../ui";

const orderLabels: Record<string, string> = {
  WAITING_PAYMENT: "Chờ chuyển khoản", PAID: "Đã nhận tiền mô phỏng", DISPENSING: "Đang xuất hàng",
  COMPLETED: "Đã hoàn tất", EXPIRED: "Đã hết hạn", CANCELLED: "Đã hủy", REVIEW_REQUIRED: "Cần xác minh kết quả",
  REFUND_REQUIRED: "Cần hoàn tiền mô phỏng", REFUNDED: "Đã hoàn tiền mô phỏng",
};
const transferLabels: Record<string, string> = {
  MATCHED: "Đã khớp đơn hàng", AMOUNT_MISMATCH: "Sai số tiền", REFERENCE_MISMATCH: "Sai nội dung chuyển khoản",
  LATE: "Chuyển tiền sau khi đơn đóng", DUPLICATE_PAYMENT: "Khoản chuyển thêm",
};
const activeStatuses = ["WAITING_PAYMENT", "PAID", "DISPENSING", "REVIEW_REQUIRED"];
const qrClosedLabels: Record<string, string> = {
  PAID: "Đã nhận tiền. Máy đang xử lý yêu cầu xuất hàng.",
  DISPENSING: "Đã nhận tiền. Máy đang xử lý yêu cầu xuất hàng.",
  COMPLETED: "Đã hoàn tất. Vui lòng nhận sản phẩm.",
  EXPIRED: "Đơn đã hết hạn. Tạo đơn mới để tiếp tục.",
  CANCELLED: "Đơn đã hủy.",
  REVIEW_REQUIRED: "Đang chờ xác minh kết quả xuất hàng.",
  REFUND_REQUIRED: "Đang chờ hoàn tiền mô phỏng.",
  REFUNDED: "Khoản chuyển đã được hoàn trong mô phỏng.",
};
const money = (amount: number) => new Intl.NumberFormat(getLocale(), { style: "currency", currency: "VND", maximumFractionDigits: 0 }).format(amount);

export function Payments() {
  useLanguage();
  const { user } = useAuth();
  const allowed = canOperate(user?.role);
  const toast = useToast();
  const [machines, setMachines] = useState<Machine[]>([]);
  const [machine, setMachine] = useState("");
  const [products, setProducts] = useState<Product[]>([]);
  const [slots, setSlots] = useState<Slot[]>([]);
  const [slot, setSlot] = useState("");
  const [orders, setOrders] = useState<Page<PurchaseOrder> | null>(null);
  const [page, setPage] = useState(1);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [order, setOrder] = useState<PurchaseOrder | null>(null);
  const [transfers, setTransfers] = useState<SandboxTransfer[]>([]);
  const [qrUrl, setQrUrl] = useState("");
  const [amount, setAmount] = useState("");
  const [reference, setReference] = useState("");
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const [error, setError] = useState("");
  const [enabled, setEnabled] = useState(true);
  const [now, setNow] = useState(Date.now());
  const [confirm, setConfirm] = useState<"transfer" | SandboxTransfer | null>(null);
  const createAttempt = useRef<{ key: string; id: string } | null>(null);
  const creditAttempt = useRef<{ key: string; id: string } | null>(null);
  const refundAttempts = useRef(new Map<string, string>());
  const names = new Map(products.map((item) => [item.id, item.name]));
  const chosenMachine = machines.find((item) => item.machine_code === machine);
  const chosenSlot = slots.find((item) => item.slot_code === slot);
  const remaining = order ? Math.max(0, Math.ceil((new Date(order.expires_at).getTime() - now) / 1000)) : 0;

  useEffect(() => {
    let stopped = false;
    Promise.all([api<Page<Machine>>("/api/v1/machines?page_size=100"), api<Page<Product>>("/api/v1/products?page_size=100")])
      .then(([machineRows, productRows]) => {
        if (!stopped) { setMachines(machineRows.items); setProducts(productRows.items); setMachine(machineRows.items[0]?.machine_code || ""); }
      }).catch((err: unknown) => { if (!stopped) setError(err instanceof Error ? err.message : t("Không tải được dữ liệu")); });
    return () => { stopped = true; };
  }, []);

  async function refreshList() {
    if (machine) setOrders(await api<Page<PurchaseOrder>>(`/api/v1/orders?machine_id=${encodeURIComponent(machine)}&page=${page}&page_size=20`));
  }

  useEffect(() => {
    if (!machine) return;
    let stopped = false;
    setOrders(null); setSlots([]); setSlot(""); setSelectedId(null); setOrder(null); setTransfers([]); setError("");
    const load = async () => {
      if (busyRef.current) return;
      try {
        const [past, stock] = await Promise.all([
          api<Page<PurchaseOrder>>(`/api/v1/orders?machine_id=${encodeURIComponent(machine)}&page=${page}&page_size=20`),
          api<Slot[]>(`/api/v1/machines/${encodeURIComponent(machine)}/slots`),
        ]);
        if (!stopped && !busyRef.current) {
          setOrders(past); setSlots(stock); setEnabled(true);
          setSlot((current) => stock.some((item) => item.slot_code === current) ? current : stock[0]?.slot_code || "");
        }
      } catch (err) {
        if (!stopped) {
          if (err instanceof ApiError && err.code === "PAYMENT_SANDBOX_DISABLED") setEnabled(false);
          setError(err instanceof Error ? err.message : t("Không tải được dữ liệu"));
        }
      }
    };
    void load();
    const timer = window.setInterval(load, 5000);
    return () => { stopped = true; window.clearInterval(timer); };
  }, [machine, page]);

  useEffect(() => {
    if (!selectedId) return;
    let stopped = false;
    const load = async () => {
      if (busyRef.current) return;
      try {
        const [current, credits] = await Promise.all([api<PurchaseOrder>(`/api/v1/orders/${selectedId}`),
          api<SandboxTransfer[]>(`/api/v1/payments/sandbox/orders/${selectedId}/transfers`)]);
        if (!stopped && !busyRef.current) {
          setOrder((previous) => previous?.id === current.id && previous.revision > current.revision ? previous : current);
          setTransfers(credits);
        }
      } catch (err) { if (!stopped) setError(err instanceof Error ? err.message : t("Không tải được đơn hàng.")); }
    };
    void load();
    const timer = window.setInterval(load, 3000);
    return () => { stopped = true; window.clearInterval(timer); };
  }, [selectedId]);

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    setQrUrl("");
    if (!order || order.status !== "WAITING_PAYMENT" || new Date(order.expires_at).getTime() <= Date.now()) return;
    let stopped = false;
    let objectUrl = "";
    apiBlob(order.qr_svg_url).then((blob) => {
      if (!stopped) { objectUrl = URL.createObjectURL(blob); setQrUrl(objectUrl); }
    }).catch((err: unknown) => { if (!stopped) setError(err instanceof Error ? err.message : t("Không tải được mã QR.")); });
    return () => { stopped = true; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [order?.id, order?.status, order?.qr_svg_url]);

  async function act(work: () => Promise<void>) {
    if (busyRef.current) return;
    busyRef.current = true; setBusy(true); setError("");
    try { await work(); }
    catch (err) { setError(err instanceof Error ? err.message : t("Không thể xử lý yêu cầu")); }
    finally { busyRef.current = false; setBusy(false); }
  }

  function selectOrder(current: PurchaseOrder) {
    setQrUrl(""); setSelectedId(current.id); setOrder(current); setTransfers([]);
    setAmount(String(current.amount)); setReference(current.reference); creditAttempt.current = null;
  }

  async function createOrder() {
    await act(async () => {
      const key = `${machine}/${slot}`;
      if (createAttempt.current?.key !== key) createAttempt.current = { key, id: requestId() };
      const created = await api<PurchaseOrder>("/api/v1/orders", { method: "POST", body: JSON.stringify({
        machine_id: machine, slot_code: slot, request_id: createAttempt.current.id, method: "BANK_TRANSFER",
      }) });
      createAttempt.current = null; selectOrder(created); await refreshList();
    });
  }

  async function refreshOrder(id: string) {
    const [current, credits] = await Promise.all([api<PurchaseOrder>(`/api/v1/orders/${id}`),
      api<SandboxTransfer[]>(`/api/v1/payments/sandbox/orders/${id}/transfers`)]);
    setOrder(current); setTransfers(credits); await refreshList();
  }

  async function simulateTransfer() {
    if (!order) return;
    const value = Number(amount);
    if (!Number.isInteger(value) || value <= 0 || !reference.trim()) { setError(t("Nhập số tiền nguyên lớn hơn 0 và nội dung chuyển khoản.")); return; }
    setConfirm(null);
    await act(async () => {
      const key = `${order.id}/${value}/${reference.trim()}`;
      if (creditAttempt.current?.key !== key) creditAttempt.current = { key, id: requestId() };
      const receipt = await api<SandboxTransfer>(`/api/v1/payments/sandbox/orders/${order.id}/transfers`, {
        method: "POST", body: JSON.stringify({ transfer_id: creditAttempt.current.id, amount: value, reference: reference.trim(), method: "BANK_TRANSFER", currency: "VND" }),
      });
      creditAttempt.current = null;
      toast(receipt.status === "MATCHED" ? "success" : "warning", t(transferLabels[receipt.status] || "Đã ghi nhận khoản chuyển mô phỏng."));
      await refreshOrder(order.id);
    });
  }

  async function refund(transfer: SandboxTransfer) {
    setConfirm(null);
    await act(async () => {
      if (!refundAttempts.current.has(transfer.id)) refundAttempts.current.set(transfer.id, requestId());
      await api(`/api/v1/payments/sandbox/transfers/${transfer.id}/refund`, { method: "POST",
        body: JSON.stringify({ refund_reference: refundAttempts.current.get(transfer.id) }) });
      await refreshOrder(transfer.order_id); toast("success", t("Đã hoàn tiền mô phỏng"));
    });
  }

  const hasActiveOrder = (order?.machine_id === machine && activeStatuses.includes(order.status)) || orders?.items.some((item) => activeStatuses.includes(item.status));
  return <div className="page payments-page">
    <div className="callout">{t("Thanh toán thử nghiệm · Không dùng tiền thật. Máy chỉ xuất hàng sau khi thanh toán được xác nhận.")}</div>
    {error ? <div className="alert-box" role="alert"><strong>{t("Chưa thể hoàn tất")}</strong><p>{t(error)}</p></div> : null}
    <section className="payment-layout">
      <article className="panel payment-create">
        <div className="panel-head"><h2>{t("Tạo đơn thử nghiệm")}</h2></div>
        <label className="field"><span>{t("Máy")}</span><select value={machine} disabled={busy} onChange={(event) => { setMachine(event.target.value); setPage(1); }}>
          {machines.map((item) => <option key={item.id} value={item.machine_code}>{item.machine_code}</option>)}
        </select></label>
        <label className="field"><span>{t("Ngăn")}</span><select value={slot} disabled={busy} onChange={(event) => setSlot(event.target.value)}>
          {slots.map((item) => <option key={item.id} value={item.slot_code} disabled={!item.is_enabled || item.locked || item.current_stock < 1}>
            {item.slot_code} · {names.get(item.product_id || "") || t("Chưa gán hàng")} · {t("Còn")} {item.current_stock}
          </option>)}
        </select></label>
        <p className="empty">{t("Phương thức")}: {t("Chuyển khoản mô phỏng")}</p>
        <button className="btn btn-primary" type="button" disabled={!allowed || !enabled || busy || !orders || !chosenSlot || chosenSlot.current_stock < 1 || chosenSlot.locked || !chosenSlot.is_enabled || !chosenMachine || chosenMachine.status !== "ONLINE" || chosenMachine.maintenance_mode || hasActiveOrder} onClick={() => void createOrder()}>{t("Tạo đơn và mã QR")}</button>
        {hasActiveOrder ? <p className="empty">{t("Máy có đơn chưa hoàn tất. Chọn đơn trong danh sách để tiếp tục.")}</p> : null}
        {!allowed ? <p className="permission-hint">{t("Bạn đang có quyền xem. Cần quyền vận hành để thử thanh toán.")}</p> : null}
      </article>
      <article className="panel">
        <div className="panel-head"><h2>{t("Chi tiết thanh toán")}</h2>{order ? <span className={`badge ${order.status === "COMPLETED" ? "ok" : "warn"}`}>{t(orderLabels[order.status] || "Chưa rõ")}</span> : null}</div>
        {!order ? <p className="empty">{t("Tạo đơn mới hoặc chọn một đơn trong danh sách bên dưới.")}</p> : <>
          <div className="payment-detail">
            <div className="payment-qr">
              {order.status === "WAITING_PAYMENT" && remaining > 0 ? qrUrl ? <img src={qrUrl} alt={t("Mã QR thanh toán mô phỏng")} /> : <p className="empty">{t("Đang tải mã QR…")}</p> : <p className="empty">{t(qrClosedLabels[order.status] || "Đơn đã hết hạn. Tạo đơn mới để tiếp tục.")}</p>}
              <strong className="sandbox-label">{t("Mô phỏng · Không dùng tiền thật")}</strong>
              {order.status === "WAITING_PAYMENT" ? <span className="empty">{t("Thời gian còn lại")}: {Math.floor(remaining / 60)}:{String(remaining % 60).padStart(2, "0")}</span> : null}
            </div>
            <dl className="payment-facts">
              <div><dt>{t("Sản phẩm")}</dt><dd>{order.product_name}</dd></div>
              <div><dt>{t("Máy / ngăn")}</dt><dd>{order.machine_id} / {order.slot_code}</dd></div>
              <div><dt>{t("Số tiền")}</dt><dd className="payment-amount">{money(order.amount)}</dd></div>
              <div><dt>{t("Nội dung chuyển khoản")}</dt><dd>{order.reference}</dd></div>
              <div><dt>{t("Thanh toán")}</dt><dd>{t(order.payment_status === "PAID" ? "Đã nhận tiền mô phỏng" : "Chưa nhận tiền")}</dd></div>
              {order.dispense_status ? <div><dt>{t("Xuất hàng")}</dt><dd>{dispenseStatus(order.dispense_status)}</dd></div> : null}
            </dl>
          </div>
          <div className="inline payment-actions">
            <button className="btn btn-ghost" type="button" disabled={!allowed || busy} onClick={() => void act(async () => { await api(`/api/v1/orders/${order.id}/display`, { method: "POST" }); await refreshOrder(order.id); toast("success", t("Đã gửi yêu cầu hiển thị tới máy.")); })}>{t("Gửi lại tới màn hình máy")}</button>
            {order.status === "WAITING_PAYMENT" ? <button className="btn btn-ghost" type="button" disabled={!allowed || busy} onClick={() => void act(async () => { await api(`/api/v1/orders/${order.id}/cancel`, { method: "POST" }); await refreshOrder(order.id); })}>{t("Hủy đơn")}</button> : null}
          </div>
          {order.status === "REVIEW_REQUIRED" ? <div className="callout">{t("Chưa xác định được kết quả xuất hàng. Kiểm tra máy trước khi xuất lại hoặc hoàn tiền.")}</div> : null}
        </>}
      </article>
    </section>
    {order ? <section className="panel">
      <div className="panel-head"><h2>{t("Giả lập chuyển khoản")}</h2></div>
      <div className="payment-simulation">
        <label className="field"><span>{t("Số tiền")}</span><input type="number" min="1" step="1" value={amount} disabled={!allowed || busy} onChange={(event) => setAmount(event.target.value)} /></label>
        <label className="field"><span>{t("Nội dung chuyển khoản")}</span><input value={reference} maxLength={64} disabled={!allowed || busy} onChange={(event) => setReference(event.target.value)} /></label>
        <button className="btn btn-primary" type="button" disabled={!allowed || busy || !amount || !reference.trim()} onClick={() => setConfirm("transfer")}>{t("Giả lập chuyển khoản")}</button>
      </div>
      <p className="empty">{t("Bạn có thể đổi số tiền hoặc nội dung để thử trường hợp chuyển khoản không khớp. Chuyển thêm lần nữa sẽ được ghi nhận là khoản riêng.")}</p>
      {transfers.length ? <div className="table-scroll"><table><thead><tr><th>{t("Khoản chuyển")}</th><th>{t("Số tiền")}</th><th>{t("Kết quả")}</th><th>{t("Hoàn tiền mô phỏng")}</th></tr></thead><tbody>
        {transfers.map((item, index) => <tr key={item.id}><td>{index + 1}</td><td>{money(item.amount)}</td><td>{t(transferLabels[item.status] || "Chưa rõ")}</td><td>
          {item.refunded_at ? <span className="badge ok">{t("Đã hoàn tiền mô phỏng")}</span> : item.requires_refund ? user?.role === "ADMIN" ? <button className="btn btn-soft" type="button" disabled={busy} onClick={() => setConfirm(item)}>{t("Hoàn tiền mô phỏng")}</button> : <span>{t("Chờ quản trị viên xử lý")}</span> : "—"}
        </td></tr>)}
      </tbody></table></div> : <p className="empty">{t("Chưa có khoản chuyển nào.")}</p>}
    </section> : null}
    <section className="panel">
      <div className="panel-head"><h2>{t("Đơn hàng thử nghiệm")}</h2><button className="linkish" type="button" disabled={busy} onClick={() => void act(refreshList)}>{t("Làm mới")}</button></div>
      <div className="table-scroll"><table><thead><tr><th>{t("Mã đơn")}</th><th>{t("Sản phẩm")}</th><th>{t("Số tiền")}</th><th>{t("Trạng thái")}</th><th>{t("Lúc tạo")}</th></tr></thead><tbody>
        {(orders?.items || []).map((item) => <tr key={item.id}><td><button className="linkish order-code" type="button" disabled={busy} aria-pressed={selectedId === item.id} onClick={() => selectOrder(item)}>{item.code}</button></td><td>{item.product_name}</td><td>{money(item.amount)}</td><td>{t(orderLabels[item.status] || "Chưa rõ")}</td><td>{when(item.created_at)}</td></tr>)}
      </tbody></table></div>
      {orders?.items.length === 0 ? <p className="empty">{t("Chưa có đơn thử nghiệm cho máy này.")}</p> : null}
      {orders && orders.total > orders.page_size ? <footer className="pager"><span>{page}/{Math.ceil(orders.total / orders.page_size)}</span><div><button type="button" disabled={page <= 1 || busy} onClick={() => setPage(page - 1)} aria-label={t("Trang trước")}>‹</button><button type="button" disabled={page * orders.page_size >= orders.total || busy} onClick={() => setPage(page + 1)} aria-label={t("Trang sau")}>›</button></div></footer> : null}
    </section>
    {confirm ? <Modal title={t(confirm === "transfer" ? "Ghi nhận chuyển khoản mô phỏng?" : "Hoàn tiền mô phỏng?")}
      body={t(confirm === "transfer" ? "Nếu số tiền và nội dung khớp đơn, máy sẽ nhận yêu cầu xuất hàng." : "Thao tác này chỉ ghi nhận hoàn tiền thử nghiệm, không chuyển tiền thật.")}
      confirmLabel={t("Xác nhận")} onClose={() => setConfirm(null)} onConfirm={() => void (confirm === "transfer" ? simulateTransfer() : refund(confirm))} /> : null}
  </div>;
}
