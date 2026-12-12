import { useId, useRef, useState, type FormEvent } from "react";
import { createPortal } from "react-dom";
import { api, type Dispense } from "../api";
import { useAuth } from "../auth";
import { t, useLanguage } from "../i18n";
import { useToast } from "../ui";

type Props = {
  transactionId: string | null;
  status: string | null;
  description: string;
  disabled?: boolean;
  onComplete: (updated: Dispense) => Promise<void>;
};

export function ReconcileDispense({ transactionId, status, description, disabled, onComplete }: Props) {
  useLanguage();
  const { user } = useAuth();
  const toast = useToast();
  const titleId = useId();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [verified, setVerified] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const guard = useRef(false);
  if (user?.role !== "ADMIN" || !transactionId || !["UNKNOWN", "TIMEOUT"].includes(status || "")) return null;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (guard.current || !verified || reason.trim().length < 3) return;
    guard.current = true; setBusy(true); setError("");
    try {
      const updated = await api<Dispense>(`/api/v1/dispense/${transactionId}/reconcile`, {
        method: "POST", body: JSON.stringify({ outcome: "SUCCESS", reason: reason.trim() }),
      });
      setOpen(false);
      toast("success", t("Đã xác nhận sản phẩm được trả thành công."));
      try { await onComplete(updated); }
      catch { toast("warning", t("Đã lưu xác nhận. Hãy tải lại trang để cập nhật dữ liệu.")); }
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Chưa thể lưu xác nhận. Vui lòng thử lại."));
    } finally { guard.current = false; setBusy(false); }
  }

  return <>
    <button className="btn btn-primary" type="button" disabled={disabled || busy}
      onClick={() => { setOpen(true); setReason(""); setVerified(false); setError(""); }}>
      {t("Xác nhận đã trả hàng")}
    </button>
    {open && createPortal(<div className="modal-backdrop" style={{ zIndex: 60 }}
      onClick={() => { if (!guard.current) setOpen(false); }}>
      <form className="modal" role="dialog" aria-modal="true" aria-labelledby={titleId}
        onClick={event => event.stopPropagation()} onSubmit={submit}>
        <h3 id={titleId}>{t("Xác nhận cấp hàng thành công")}</h3>
        <p><strong>{description}</strong></p>
        <p>{t("Thao tác này ghi nhận kết quả và cập nhật tồn kho, không gửi lại lệnh mở máy.")}</p>
        <label className="field" style={{ marginTop: 16 }}>
          <span>{t("Ghi chú xác minh")}</span>
          <textarea autoFocus required minLength={3} maxLength={255} rows={3} value={reason}
            disabled={busy} onChange={event => setReason(event.target.value)} />
        </label>
        <label className="inline" style={{ marginTop: 12 }}>
          <input type="checkbox" required checked={verified} disabled={busy}
            onChange={event => setVerified(event.target.checked)} />
          {t("Tôi đã kiểm tra và xác nhận khách đã nhận sản phẩm.")}
        </label>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="modal-actions">
          <button className="btn btn-ghost" type="button" disabled={busy} onClick={() => setOpen(false)}>{t("Hủy")}</button>
          <button className="btn btn-primary" type="submit" disabled={busy || !verified || reason.trim().length < 3}>
            {t(busy ? "Đang lưu…" : "Xác nhận thành công")}
          </button>
        </div>
      </form>
    </div>, document.body)}
  </>;
}
