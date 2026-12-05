import { Link } from "react-router-dom";
import { SlotEditor } from "../components/SlotEditor";
import { t, useLanguage } from "../i18n";
import { useEffect, useState, useRef } from "react";
import { api, type Machine, type Page, type Product, type Slot } from "../api";
import { ProductArt, Ring } from "../components/visuals";
import { canOperate, useAuth } from "../auth";
import { slotTone } from "../labels";
import { useToast } from "../ui";

export function Inventory() {
  const {language}=useLanguage();
  const tx=(vi:string,en:string)=>language==="vi"?vi:en;
  const { user } = useAuth();
  const toast = useToast();
  const [machines, setMachines] = useState<Machine[]>([]);
  const [machine, setMachine] = useState("");
  const [slots, setSlots] = useState<Slot[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [query, setQuery] = useState("");
  const [tone, setTone] = useState("");
  const [editing,setEditing]=useState<Slot|true|null>(null);
  const [restocking,setRestocking]=useState(false);
  const restockGuard=useRef(false);
  const [target, setTarget] = useState<Slot | null>(null);
  const [quantity, setQuantity] = useState("1");
  const [error, setError] = useState("");
  const allowed = canOperate(user?.role);

  async function load(code = machine) {
    const [machinePage, productPage] = await Promise.all([
      api<Page<Machine>>("/api/v1/machines"),
      api<Page<Product>>("/api/v1/products?page_size=100"),
    ]);
    const chosen = code || machinePage.items[0]?.machine_code || "";
    setMachines(machinePage.items);
    setProducts(productPage.items);
    setMachine(chosen);
    setSlots(chosen ? await api<Slot[]>(`/api/v1/machines/${chosen}/slots`) : []);
  }

  useEffect(() => {
    load().catch((err: unknown) => setError(err instanceof Error ? err.message : t("Không tải được tồn kho")));
  }, []);

  const names = new Map(products.map((item) => [item.id, item]));
  const visible = slots.filter((slot) => {
    const product = slot.product_id ? names.get(slot.product_id) : undefined;
    const text = `${slot.slot_code} ${product?.name || ""} ${product?.sku || ""}`.toLowerCase();
    return text.includes(query.toLowerCase()) && (!tone || slotTone(slot) === tone);
  });
  const units = slots.reduce((sum, slot) => sum + slot.current_stock, 0);
  const capacity = slots.reduce((sum, slot) => sum + slot.capacity, 0);

  async function restock() {
    if (!target || restockGuard.current) return;
    const amount = Number(quantity);
    if (!Number.isInteger(amount) || amount < 1) {
      toast("warning", t("Nhập số lượng là số nguyên, ít nhất 1."));
      return;
    }
    if (target.current_stock + amount > target.capacity) {
      toast("warning", t("Vượt sức chứa của ngăn"));
      return;
    }
    restockGuard.current=true;setRestocking(true);
    try {
    await api(`/api/v1/slots/${target.id}/restock`, { method: "POST", body: JSON.stringify({ quantity: amount }) });
    toast("success", `${t("Đã nhập ")}${amount}${t(" vào ")}${target.slot_code}`);
    setTarget(null);
    await load(machine);
    } finally {restockGuard.current=false;setRestocking(false);}
  }

  return (
    <div className="page">
      {error ? <div className="alert-box"><strong>{t("Lỗi")}</strong><p>{t(error)}</p></div> : null}
      <section className="kpi-grid">
        <article className="kpi purple"><div><span>{t("Tổng sản phẩm trong ngăn")}</span><strong>{units}</strong></div></article>
        <article className="kpi blue"><div><span>{t("Sắp hết")}</span><strong>{slots.filter((slot) => slotTone(slot) === "low").length}</strong></div></article>
        <article className="kpi orange"><div><span>{t("Hết hàng")}</span><strong>{slots.filter((slot) => slotTone(slot) === "empty").length}</strong></div></article>
        <article className="kpi green"><div><span>{t("Tỷ lệ lấp đầy")}</span><strong>{capacity ? Math.round((units / capacity) * 100) : 0}%</strong></div></article>
      </section>
      <section className="panel">
        {!allowed ? <p className="permission-hint">{t("Bạn đang có quyền xem. Liên hệ quản trị viên nếu cần bổ sung hàng.")}</p> : null}
        <div className="toolbar">
          <h2>{t("Ngăn hàng")}</h2>
          <button className="btn btn-primary" type="button" disabled={!allowed||!machine} onClick={()=>setEditing(true)}>{tx("Thêm ngăn hàng","Add slot")}</button>
          <div className="filters">
            <select value={machine} disabled={!!editing} onChange={(event) => load(event.target.value).catch((err: unknown) => setError(err instanceof Error ? err.message : t("Lỗi")))}>
              {machines.map((item) => <option key={item.id} value={item.machine_code}>{item.name || item.machine_code} · {item.machine_code}</option>)}
            </select>
            <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t("Tìm ngăn hoặc hàng")} />
            <select value={tone} onChange={(event) => setTone(event.target.value)}>
              <option value="">{t("Mọi mức")}</option>
              <option value="ok">{t("Đủ hàng")}</option>
              <option value="low">{t("Sắp hết")}</option>
              <option value="empty">{t("Hết hàng")}</option>
              <option value="off">{t("Không dùng")}</option>
            </select>
          </div>
        </div>
        <p>{tx("Gán sản phẩm và nhập số lượng thực tế để ngăn xuất hiện đầy đủ trên Tổng quan.","Assign products and enter counted stock to populate Overview.")} <Link to="/overview">{tx("Xem Tổng quan","View Overview")}</Link></p>
        {slots.length===0&&<p className="empty">{tx("Máy chưa có ngăn được cấu hình. Chọn Thêm ngăn hàng để bắt đầu.","No slots configured for this machine. Choose Add slot to get started.")}</p>}
        <div className="slot-grid">
          {visible.map((slot) => {
            const level = slotTone(slot);
            const product = slot.product_id ? names.get(slot.product_id) : undefined;
            return (
              <div key={slot.id} className="inventory-slot-block"><article className={`slot-card ${level}`}>
                <span className="product-art">{product ? <ProductArt sku={product.sku} name={product.name} /> : null}</span>
                <div>
                  <strong>{slot.slot_code}</strong>
                  <span>{product?.name || t("Chưa gán")}</span>
                  <small>{slot.current_stock}/{slot.capacity} {t("· ngưỡng")}{" "}{slot.low_stock_threshold}</small>
                </div>
                <Ring value={slot.current_stock} max={slot.capacity} tone={level} />
              </article><button className="btn btn-ghost" type="button" disabled={!allowed} onClick={()=>setEditing(slot)}>{tx("Cấu hình ngăn","Configure slot")} {slot.slot_code}</button></div>
            );
          })}
        </div>
        <table>
          <thead><tr><th>{t("Hàng")}</th><th>{t("Mã sản phẩm")}</th><th>{t("Ngăn")}</th><th>{t("Còn")}</th><th>{t("Sức chứa")}</th><th>%</th><th>{t("Trạng thái")}</th><th></th></tr></thead>
          <tbody>
            {visible.map((slot) => {
              const product = slot.product_id ? names.get(slot.product_id) : undefined;
              const level = slotTone(slot);
              return (
                <tr key={slot.id}>
                  <td>{product?.name || "—"}</td>
                  <td>{product?.sku || "—"}</td>
                  <td>{slot.slot_code}</td>
                  <td>{slot.current_stock}</td>
                  <td>{slot.capacity}</td>
                  <td>{slot.capacity ? Math.round((slot.current_stock / slot.capacity) * 100) : 0}%</td>
                  <td><span className={`badge ${level === "ok" ? "ok" : level === "low" ? "warn" : level === "empty" ? "danger" : ""}`}>{level === "ok" ? t("Đủ") : level === "low" ? t("Sắp hết") : level === "empty" ? t("Hết") : t("Tắt")}</span></td>
                  <td><button className="btn btn-soft" type="button" disabled={!allowed||!product||slot.current_stock>=slot.capacity} onClick={() => { setTarget(slot); setQuantity("1"); }}>{t("Nhập hàng")}</button></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>
      {editing&&<SlotEditor machine={machine} products={products} slot={editing===true?undefined:editing} onClose={()=>setEditing(null)} onSaved={async()=>{await load(machine);toast("success",tx("Đã lưu cấu hình ngăn","Slot configuration saved"));}}/>}
      {target ? (
        <div className="modal-backdrop" onClick={() => {if(!restocking)setTarget(null);}}>
          <form className="modal" onClick={(event) => event.stopPropagation()} onSubmit={(event) => { event.preventDefault(); restock().catch((err: unknown) => toast("danger", err instanceof Error ? err.message : t("Không nhập được"))); }}>
            <h3>{t("Nhập hàng vào")}{" "}{target.slot_code}</h3>
            <p>{t("Số lượng hiện có")}: {target.current_stock}/{target.capacity}. {t("Có thể thêm tối đa")} {Math.max(0, target.capacity - target.current_stock)} {t("sản phẩm")}.</p>
            <label className="field"><span>{t("Số lượng")}</span><input type="number" min={1} max={target.capacity - target.current_stock} value={quantity} onChange={(event) => setQuantity(event.target.value)} /></label>
            <div className="modal-actions">
              <button className="btn btn-ghost" type="button" onClick={() => {if(!restocking)setTarget(null);}}>{t("Hủy")}</button>
              <button className="btn btn-primary" type="submit" disabled={restocking}>{restocking?tx("Đang lưu…","Saving…"):t("Xác nhận nhập")}</button>
            </div>
          </form>
        </div>
      ) : null}
    </div>
  );
}
