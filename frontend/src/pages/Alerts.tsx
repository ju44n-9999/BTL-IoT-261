import { t, useLanguage } from "../i18n";
import { useEffect, useState } from "react";
import { api, type Alert, type Page } from "../api";
import { canOperate, useAuth } from "../auth";
import { alertStatus, severityLabel, eventLabel, operationalMessage, when } from "../labels";
import { useToast } from "../ui";

export function Alerts() {
  useLanguage();
  const { user } = useAuth();
  const toast = useToast();
  const [page, setPage] = useState<Page<Alert> | null>(null);
  const [status, setStatus] = useState("");
  const [severity, setSeverity] = useState("");
  const [selected, setSelected] = useState<Alert | null>(null);
  const [error, setError] = useState("");
  const allowed = canOperate(user?.role);

  async function load(nextStatus = status, nextPage = 1) {
    const query = new URLSearchParams({ page: String(nextPage), page_size: "10" });
    if (nextStatus) query.set("status", nextStatus);
    setPage(await api<Page<Alert>>(`/api/v1/alerts?${query}`));
    setStatus(nextStatus);
  }

  useEffect(() => {
    load().catch((err: unknown) => setError(err instanceof Error ? err.message : t("Không tải được cảnh báo")));
  }, []);

  const items = (page?.items || []).filter((item) => !severity || item.severity === severity);
  const pages = page ? Math.max(1, Math.ceil(page.total / page.page_size)) : 1;

  async function act(id: string, action: "acknowledge" | "resolve") {
    await api(`/api/v1/alerts/${id}/${action}`, { method: "POST" });
    toast("success", action === "acknowledge" ? t("Đã ghi nhận") : t("Đã xử lý"));
    setSelected(null);
    await load(status, page?.page || 1);
  }

  function badge(item: Alert): string {
    if (item.status === "RESOLVED") return "ok";
    if (item.severity === "CRITICAL") return "danger";
    if (item.severity === "WARNING") return "warn";
    return "info";
  }

  return (
    <div className="page">
      {error ? <div className="alert-box"><strong>{t("Lỗi")}</strong><p>{t(error)}</p></div> : null}
      <section className="kpi-grid">
        <article className="kpi orange"><div><span>{t("Nghiêm trọng chưa xử lý")}</span><strong>{items.filter((item) => item.severity === "CRITICAL" && item.status !== "RESOLVED").length}</strong></div></article>
        <article className="kpi blue"><div><span>{t("Cần chú ý")}</span><strong>{items.filter((item) => item.severity === "WARNING").length}</strong></div></article>
        <article className="kpi purple"><div><span>{t("Cảnh báo đang hiển thị")}</span><strong>{items.length}</strong></div></article>
        <article className="kpi green"><div><span>{t("Đã xử lý")}</span><strong>{items.filter((item) => item.status === "RESOLVED").length}</strong></div></article>
      </section>
      <p className="stats-scope">{t("Các chỉ số được tính từ")} {items.length} {t("cảnh báo trong danh sách bên dưới.")}</p>
      <section className="panel">
        <div className="toolbar">
          <h2>{t("Danh sách")}</h2>
          <div className="filters">
            <select value={status} onChange={(event) => load(event.target.value).catch((err: unknown) => setError(err instanceof Error ? err.message : t("Lỗi")))}>
              <option value="">{t("Mọi trạng thái")}</option>
              <option value="OPEN">{t("Đang mở")}</option>
              <option value="ACKNOWLEDGED">{t("Đã ghi nhận")}</option>
              <option value="RESOLVED">{t("Đã xử lý")}</option>
            </select>
            <select value={severity} onChange={(event) => setSeverity(event.target.value)}>
              <option value="">{t("Mọi mức")}</option>
              <option value="CRITICAL">{t("Nghiêm trọng")}</option>
              <option value="WARNING">{t("Cảnh báo")}</option>
              <option value="INFO">{t("Thông tin")}</option>
            </select>
          </div>
        </div>
        <table>
          <thead><tr><th>{t("Loại")}</th><th>{t("Mức")}</th><th>{t("Nội dung")}</th><th>{t("Trạng thái")}</th><th>{t("Lúc")}</th><th></th></tr></thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.id}>
                <td>{eventLabel(item.alert_type)}</td>
                <td><span className={`badge ${badge(item)}`}>{severityLabel(item.severity)}</span></td>
                <td>{operationalMessage(item.message)}</td>
                <td>{alertStatus(item.status)}</td>
                <td>{when(item.created_at)}</td>
                <td className="inline">
                  <button className="btn btn-ghost" type="button" onClick={() => setSelected(item)}>{t("Chi tiết")}</button>
                  <button className="btn btn-ghost" type="button" disabled={!allowed || item.status !== "OPEN"} onClick={() => act(item.id, "acknowledge").catch((err: unknown) => toast("danger", err instanceof Error ? err.message : t("Lỗi")))}>{t("Ghi nhận")}</button>
                  <button className="btn btn-soft" type="button" disabled={!allowed || item.status === "RESOLVED"} onClick={() => act(item.id, "resolve").catch((err: unknown) => toast("danger", err instanceof Error ? err.message : t("Lỗi")))}>{t("Xử lý")}</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {items.length === 0 ? <p className="empty">{t("Không có cảnh báo phù hợp với bộ lọc đã chọn.")}</p> : null}
        <footer className="pager">
          <span>{page ? `${page.total}${t(" bản ghi")}` : ""}</span>
          <div>
            <button type="button" disabled={!page || page.page <= 1} onClick={() => load(status, (page?.page || 1) - 1)}>‹</button>
            <button type="button">{page?.page || 1}/{pages}</button>
            <button type="button" disabled={!page || page.page >= pages} onClick={() => load(status, (page?.page || 1) + 1)}>›</button>
          </div>
        </footer>
      </section>
      {selected ? (
        <div className="drawer-backdrop" onClick={() => setSelected(null)}>
          <aside className="drawer" onClick={(event) => event.stopPropagation()}>
            <h3>{eventLabel(selected.alert_type)}</h3>
            <p>{operationalMessage(selected.message)}</p>
            <div className="facts">
              <div><span>{t("Mức")}</span><strong>{severityLabel(selected.severity)}</strong></div>
              <div><span>{t("Trạng thái")}</span><strong>{alertStatus(selected.status)}</strong></div>
              <div><span>{t("Lúc tạo")}</span><strong>{when(selected.created_at)}</strong></div>
            </div>
            <button className="btn btn-ghost" type="button" onClick={() => setSelected(null)}>{t("Đóng")}</button>
          </aside>
        </div>
      ) : null}
    </div>
  );
}
