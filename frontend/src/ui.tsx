import { t, useLanguage } from "./i18n";
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";

type Toast = { id: number; kind: "success" | "warning" | "danger"; text: string };
type ToastApi = (kind: Toast["kind"], text: string) => void;

const ToastContext = createContext<ToastApi>(() => undefined);

export function ToastProvider({ children }: { children: ReactNode }) {
  useLanguage();
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback<ToastApi>((kind, text) => {
    const id = Date.now() + Math.random();
    setItems((current) => [...current, { id, kind, text }]);
    window.setTimeout(() => setItems((current) => current.filter((item) => item.id !== id)), 4200);
  }, []);
  const value = useMemo(() => push, [push]);
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="toast-stack" role="status">
        {items.map((item) => (
          <div key={item.id} className={`toast toast-${item.kind}`}>
            {t(item.text)}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastApi {
  return useContext(ToastContext);
}

export function Modal({
  title,
  body,
  confirmLabel,
  onConfirm,
  onClose,
}: {
  title: string;
  body: string;
  confirmLabel: string;
  onConfirm: () => void;
  onClose: () => void;
}) {
  useLanguage();
  return (
    <div className="modal-backdrop" role="presentation" onClick={onClose}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title" onClick={(event) => event.stopPropagation()}>
        <h3 id="modal-title">{title}</h3>
        <p>{body}</p>
        <div className="modal-actions">
          <button className="btn btn-ghost" type="button" onClick={onClose}>{t("Hủy")}</button>
          <button className="btn btn-primary" type="button" onClick={onConfirm}>{confirmLabel}</button>
        </div>
      </div>
    </div>
  );
}
