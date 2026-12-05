import { Link } from "react-router-dom";
import { t, useLanguage, getLocale } from "../i18n";
import { useEffect, useState, type FormEvent } from "react";
import { ApiError, api, type Page, type Product } from "../api";
import { ProductArt } from "../components/visuals";
import { useAuth } from "../auth";
import { useToast } from "../ui";


import { ProductFactsEditor, emptyProductFacts, facts } from "../components/ProductFactsEditor";

const empty = { ...emptyProductFacts, sku: "", name: "", price: "10", description: "" };

export function Products() {
  const { language } = useLanguage();
  const formatPrice = new Intl.NumberFormat(getLocale(), { style: "currency", currency: "VND", maximumFractionDigits: 2 });
  const { user } = useAuth();
  const toast = useToast();
  const [rows, setRows] = useState<Product[]>([]);
  const [query, setQuery] = useState("");
  const [onlyActive, setOnlyActive] = useState("");
  const [form, setForm] = useState(empty);
  const [editing, setEditing] = useState<Product | null>(null);
  const [creating, setCreating] = useState(false);
  const [removing, setRemoving] = useState<Product | null>(null);
  const [error, setError] = useState("");
  const admin = user?.role === "ADMIN";

  async function load() {
    const page = await api<Page<Product>>("/api/v1/products?page_size=100");
    setRows(page.items);
  }

  useEffect(() => {
    load().catch((err: unknown) => setError(err instanceof Error ? err.message : t("Không tải được sản phẩm")));
  }, []);

  const visible = rows
    .filter((item) => `${item.sku} ${item.name}`.toLowerCase().includes(query.toLowerCase()))
    .filter((item) => !onlyActive || String(item.is_active) === onlyActive)
    .slice()
    .sort((a, b) => a.name.localeCompare(b.name, "vi"));

  async function create(event: FormEvent) {
    event.preventDefault();
    try {
      await api("/api/v1/products", { method: "POST", body: JSON.stringify({ sku: form.sku.trim(), name: form.name.trim(), price: Number(form.price), description: form.description, ...facts(form) }) });
      setCreating(false);
      setForm(empty);
      toast("success", t("Đã thêm sản phẩm"));
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("Không thêm được"));
    }
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!editing) return;
    try {
      await api(`/api/v1/products/${editing.id}`, { method: "PATCH", body: JSON.stringify({ name: editing.name, price: Number(editing.price), description: editing.description, is_active: editing.is_active, ...facts(editing) }) });
      setEditing(null);
      toast("success", t("Đã lưu sản phẩm"));
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("Không lưu được"));
    }
  }

  async function remove() {
    if (!removing) return;
    await api(`/api/v1/products/${removing.id}`, { method: "DELETE" });
    setRemoving(null);
    toast("success", t("Đã ngừng sản phẩm"));
    await load();
  }

  return (
    <div className="page">
      {error ? <div className="alert-box"><strong>{t("Lỗi")}</strong><p>{t(error)}</p></div> : null}
      <section className="panel products-panel">
        <p>{t("Sau khi thêm sản phẩm, gán vào ngăn tại mục Tồn kho để hiển thị trên Tổng quan.")} <Link to="/inventory">{t("Mở Tồn kho")}</Link></p>
        {!admin ? <p className="permission-hint">{t("Bạn có thể xem danh mục. Chỉ quản trị viên được thêm hoặc sửa sản phẩm.")}</p> : null}
        <div className="toolbar products-toolbar">
          <h2>{visible.length} {language === "en" && visible.length === 1 ? "product" : t("sản phẩm")}</h2>
          <div className="filters products-filters">
            <input value={query} onChange={(event) => setQuery(event.target.value)} aria-label={t("Tìm sản phẩm")} placeholder={t("Tìm tên hoặc mã sản phẩm")} />
            <select aria-label={t("Trạng thái sản phẩm")} value={onlyActive} onChange={(event) => setOnlyActive(event.target.value)}>
              <option value="">{t("Mọi trạng thái")}</option>
              <option value="true">{t("Đang bán")}</option>
              <option value="false">{t("Ngừng")}</option>
            </select>
            <button className="btn btn-primary" type="button" disabled={!admin} onClick={() => { setCreating(true); setError(""); }}>{t("Thêm sản phẩm")}</button>
          </div>
        </div>
        <div className="product-grid">
          {visible.map((item) => (
            <article key={item.id} className="catalog-card">
              <div className="product-card-top">
                <span className="product-art"><ProductArt sku={item.sku} name={item.name} /></span>
                <span className={`badge ${item.is_active ? "ok" : ""}`}>{item.is_active ? t("Đang bán") : t("Ngừng bán")}</span>
              </div>
              <div className="product-card-info">
                <h3>{item.name}</h3>
                <p className="product-sku">{t("Mã sản phẩm:")} <span>{item.sku}</span></p>
              </div>
              <div className="product-price">
                <span>{t("Giá bán")}</span>
                <strong>{formatPrice.format(item.price)}</strong>
              </div>
              <div className="inline product-card-actions">
                <button className="btn btn-ghost" type="button" disabled={!admin} onClick={() => setEditing(item)}>{t("Sửa")}</button>
                <button className="btn btn-ghost" type="button" disabled={!admin || !item.is_active} onClick={() => setRemoving(item)}>{t("Ngừng bán")}</button>
              </div>
            </article>
          ))}
        </div>
        {visible.length === 0 ? <p className="empty">{t("Không tìm thấy sản phẩm. Hãy thử đổi từ khóa hoặc bộ lọc.")}</p> : null}
      </section>
      {creating ? (
        <div className="modal-backdrop" onClick={() => setCreating(false)}>
          <form className="modal" onClick={(event) => event.stopPropagation()} onSubmit={create}>
            <h3>{t("Thêm sản phẩm")}</h3>
            <label className="field"><span>{t("Mã sản phẩm")}</span><input value={form.sku} onChange={(event) => setForm({ ...form, sku: event.target.value })} required pattern="[A-Za-z0-9_-]{1,64}" /></label>
            <label className="field"><span>{t("Tên")}</span><input value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} required /></label>
            <label className="field"><span>{t("Giá")}</span><input type="number" min={0} step="0.01" value={form.price} onChange={(event) => setForm({ ...form, price: event.target.value })} required /></label>
            <label className="field"><span>{t("Mô tả")}</span><textarea value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></label>
            <ProductFactsEditor value={form} onChange={change=>setForm({...form,...change})} />
            <div className="modal-actions"><button className="btn btn-ghost" type="button" onClick={() => setCreating(false)}>{t("Hủy")}</button><button className="btn btn-primary" type="submit">{t("Lưu")}</button></div>
          </form>
        </div>
      ) : null}
      {editing ? (
        <div className="modal-backdrop" onClick={() => setEditing(null)}>
          <form className="modal" onClick={(event) => event.stopPropagation()} onSubmit={save}>
            <h3>{t("Sửa")}{" "}{editing.sku}</h3>
            <label className="field"><span>{t("Tên")}</span><input value={editing.name} onChange={(event) => setEditing({ ...editing, name: event.target.value })} required /></label>
            <label className="field"><span>{t("Giá")}</span><input type="number" min={0} step="0.01" value={editing.price} onChange={(event) => setEditing({ ...editing, price: Number(event.target.value) })} required /></label>
            <label className="field"><span>{t("Mô tả")}</span><textarea value={editing.description || ""} onChange={(event) => setEditing({ ...editing, description: event.target.value })} /></label>
            <label className="inline"><input type="checkbox" checked={editing.is_active} onChange={(event) => setEditing({ ...editing, is_active: event.target.checked })} /> {t("Đang bán")}</label>
            <ProductFactsEditor value={editing} onChange={change=>setEditing({...editing,...change})} />
            <div className="modal-actions"><button className="btn btn-ghost" type="button" onClick={() => setEditing(null)}>{t("Hủy")}</button><button className="btn btn-primary" type="submit">{t("Lưu")}</button></div>
          </form>
        </div>
      ) : null}
      {removing ? (
        <div className="modal-backdrop" onClick={() => setRemoving(null)}>
          <div className="modal" onClick={(event) => event.stopPropagation()}>
            <h3>{t("Ngừng bán")}{" "}{removing.name}?</h3>
            <p>{t("Sản phẩm sẽ chuyển sang trạng thái ngừng bán. Lịch sử giao dịch vẫn được giữ lại.")}</p>
            <div className="modal-actions"><button className="btn btn-ghost" type="button" onClick={() => setRemoving(null)}>{t("Hủy")}</button><button className="btn btn-primary" type="button" onClick={() => remove().catch((err: unknown) => toast("danger", err instanceof Error ? err.message : t("Không ngừng được")))}>{t("Xác nhận")}</button></div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
