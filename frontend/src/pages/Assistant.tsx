import { t, useLanguage, getLocale } from "../i18n";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { clock, readableAssistantAnswer, when } from "../labels";
import { api, type ChatReply, type ChatSessionDetail, type ChatSessionSummary, type Machine, type Page } from "../api";
import { canOperate, useAuth } from "../auth";
import { Modal, useToast } from "../ui";

type Turn = { role: "user" | "assistant"; content: string; at: string; status?: string };

const prompts = [
  "Tóm tắt tình trạng máy hôm nay",
  "Ngăn nào đang sắp hết hàng?",
  "Phân tích các lần xuất hàng thất bại",
  "Có cảnh báo nào cần xử lý?",
  "Đề xuất lịch bảo trì máy",
];

function nowLabel(): string {
  return new Intl.DateTimeFormat(getLocale(), { hour: "2-digit", minute: "2-digit" }).format(new Date());
}

export function Assistant() {
  const { language } = useLanguage();
  const { user } = useAuth();
  const toast = useToast();
  const [machineCode, setMachineCode] = useState("");
  useEffect(() => { api<Page<Machine>>("/api/v1/machines?page_size=100").then(p => setMachineCode(p.items[0]?.machine_code || "")).catch(() => undefined); }, []);
  const [message, setMessage] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const [sessions, setSessions] = useState<ChatSessionSummary[]>([]);
  const [activeSession, setActiveSession] = useState<string | null>(null);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [deleting, setDeleting] = useState(false);
  const selectionVersion = useRef(0);
  const chatLog = useRef<HTMLUListElement | null>(null);
  const conversationList = useRef<HTMLDivElement | null>(null);
  const [health, setHealth] = useState("loading");
  const [checkedAt, setCheckedAt] = useState<number | null>(null);
  const [checkingHealth, setCheckingHealth] = useState(false);
  const refreshHealth = useRef<() => Promise<void>>(async () => {});
  const allowed = canOperate(user?.role);
  const selectionKey = `vendoai.chat.selection.${user?.id}`;
  useEffect(() => { if (chatLog.current) chatLog.current.scrollTop = chatLog.current.scrollHeight; }, [turns, busy]);

  function rememberSelection(id: string | null) {
    try { localStorage.setItem(selectionKey, id || "new"); } catch { /* Optional preference. */ }
  }

  function savedTurns(body: ChatSessionDetail): Turn[] {
    return body.messages.map((item) => ({ role: item.role,
      content: item.role === "assistant" ? readableAssistantAnswer(item.content) : item.content,
      at: clock(item.created_at), status: item.ollama_status || undefined }));
  }

  async function openSession(id: string) {
    const version = ++selectionVersion.current;
    setHistoryLoading(true);
    try {
      const body = await api<ChatSessionDetail>(`/api/v1/assistant/sessions/${id}`);
      if (version !== selectionVersion.current) return;
      setActiveSession(id);
      setTurns(savedTurns(body));
      setMessage("");
      rememberSelection(id);
    } catch (err) {
      if (version === selectionVersion.current) toast("danger", err instanceof Error ? err.message : t("Không tải được cuộc trò chuyện."));
    } finally {
      if (version === selectionVersion.current) setHistoryLoading(false);
    }
  }

  function newConversation() {
    ++selectionVersion.current;
    setActiveSession(null);
    setTurns([]);
    setMessage("");
    if (conversationList.current) conversationList.current.scrollTop = 0;
    rememberSelection(null);
  }

  useEffect(() => {
    let stopped = false;
    ++selectionVersion.current;
    setTurns([]);
    setSessions([]);
    setActiveSession(null);
    setHistoryLoading(true);
    api<ChatSessionSummary[]>("/api/v1/assistant/sessions")
      .then((rows) => {
        if (stopped) return;
        setSessions(rows);
        let selected: string | null = null;
        try { selected = localStorage.getItem(selectionKey); } catch { /* Optional preference. */ }
        const target = selected === "new" ? undefined : rows.find((item) => item.id === selected) || rows[0];
        if (target) void openSession(target.id);
        else setHistoryLoading(false);
      })
      .catch((err: unknown) => {
        if (!stopped) {
          setHistoryLoading(false);
          toast("danger", err instanceof Error ? err.message : t("Không tải được lịch sử trò chuyện."));
        }
      });
    return () => { stopped = true; ++selectionVersion.current; };
  }, [user?.id]);

  async function deleteConversation() {
    if (!activeSession) return;
    setDeleting(false);
    setHistoryLoading(true);
    try {
      await api(`/api/v1/assistant/sessions/${activeSession}`, { method: "DELETE" });
      setDeleting(false);
      newConversation();
      setSessions(await api<ChatSessionSummary[]>("/api/v1/assistant/sessions"));
    } catch (err) {
      toast("danger", err instanceof Error ? err.message : t("Không xóa được cuộc trò chuyện."));
    } finally { setHistoryLoading(false); }
  }

  useEffect(() => {
    let stopped = false;
    let checking = false;
    let request: AbortController | null = null;
    async function checkHealth() {
      if (checking) return;
      checking = true;
      setCheckingHealth(true);
      request = new AbortController();
      const timeout = window.setTimeout(() => request?.abort(), 7000);
      try {
        const body = await api<{ status: string; model: string | null }>("/api/v1/assistant/health", {
          cache: "no-store", signal: request.signal,
        });
        if (!stopped) {
          setHealth(body.status);
          setCheckedAt(Date.now());
        }
      } catch {
        if (!stopped) {
          setHealth("unavailable");
          setCheckedAt(Date.now());
        }
      } finally {
        window.clearTimeout(timeout);
        checking = false;
        if (!stopped) setCheckingHealth(false);
      }
    }
    refreshHealth.current = checkHealth;
    void checkHealth();
    const timer = window.setInterval(checkHealth, 5000);
    window.addEventListener("focus", checkHealth);
    const onVisible = () => {
      if (document.visibilityState === "visible") void checkHealth();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      stopped = true;
      request?.abort();
      window.clearInterval(timer);
      window.removeEventListener("focus", checkHealth);
      document.removeEventListener("visibilitychange", onVisible);
      refreshHealth.current = async () => {};
    };
  }, []);

  async function ask(event?: FormEvent, preset?: string) {
    event?.preventDefault();
    const text = (preset ?? message).trim();
    if (!text || !allowed || busy || historyLoading) return;
    let sessionId = activeSession;
    const previousTurns = turns;
    setMessage("");
    setTurns((current) => [...current, { role: "user", content: text, at: nowLabel() }]);
    setBusy(true);
    try {
      if (!sessionId) {
        const created = await api<ChatSessionSummary>("/api/v1/assistant/sessions", { method: "POST" });
        sessionId = created.id;
        setActiveSession(created.id);
        rememberSelection(created.id);
      }
      const reply = await api<ChatReply>("/api/v1/assistant/chat", {
        method: "POST",
        body: JSON.stringify({ message: text, machine_id: machineCode || undefined, session_id: sessionId, language }),
      });
      setTurns((current) => [...current, { role: "assistant", content: readableAssistantAnswer(reply.answer), at: nowLabel(), status: reply.ollama_status }]);
      // A previous chat response does not describe the model's current state.
      void refreshHealth.current();
      if (reply.ollama_status !== "used") toast("warning", t("AI tạm thời chưa trả lời được. Bạn vẫn có thể xem thông tin đã ghi nhận."));
      const [detail, list] = await Promise.allSettled([
        api<ChatSessionDetail>(`/api/v1/assistant/sessions/${sessionId}`),
        api<ChatSessionSummary[]>("/api/v1/assistant/sessions"),
      ]);
      if (detail.status === "fulfilled") setTurns(savedTurns(detail.value));
      if (list.status === "fulfilled") setSessions(list.value);
      else toast("warning", t("Câu trả lời đã được lưu. Chưa tải lại được danh sách trò chuyện."));
    } catch (err) {
      setTurns(previousTurns);
      setMessage(text);
      if (sessionId) {
        try { setTurns(savedTurns(await api<ChatSessionDetail>(`/api/v1/assistant/sessions/${sessionId}`))); } catch { /* Keep the draft for retry. */ }
      }
      toast("danger", err instanceof Error ? err.message : t("Trợ lý không trả lời"));
    } finally {
      setBusy(false);
    }
  }

  const healthLabels: Record<string, string> = {
    up: "AI đã được nạp", idle: "AI chưa được nạp", loading: "Đang kiểm tra",
    unavailable: "Mất kết nối với AI", model_missing: "AI chưa được thiết lập",
    disabled: "AI đã tắt", timeout: "AI chưa phản hồi kịp",
  };
  const healthLabel = t(healthLabels[health] || "Chưa sẵn sàng");

  return (
    <div className="chat-layout">
      <aside className="chat-side">
        <button className="btn btn-primary" type="button" disabled={busy || historyLoading} onClick={newConversation}>{t("Cuộc trò chuyện mới")}</button>
        {activeSession ? <button className="btn btn-ghost" type="button" disabled={busy || historyLoading} onClick={() => setDeleting(true)}>{t("Xóa cuộc trò chuyện")}</button> : null}
        <div className="assistant-status">
          <span className={`badge ${health === "up" ? "ok" : "warn"}`} role="status" aria-live="polite">{healthLabel}</span>
          <button className="icon-btn" type="button" disabled={checkingHealth} onClick={() => void refreshHealth.current()} title={t("Kiểm tra lại trạng thái AI")} aria-label={t("Kiểm tra lại trạng thái AI")}>
            <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d="M20 7v5h-5M4 17v-5h5" /><path d="M6 7a7 7 0 0 1 12-1l2 3M4 15l2 3a7 7 0 0 0 12-1" /></svg>
          </button>
        </div>
        {checkedAt ? <small className="assistant-checked-at">{t("Kiểm tra lúc")} {new Intl.DateTimeFormat(getLocale(), { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).format(checkedAt)}</small> : null}
        {health === "idle" ? <p className="empty">{t("AI sẽ khởi động khi bạn gửi câu hỏi. Lần trả lời đầu tiên có thể lâu hơn một chút.")}</p> : null}
        <p className="empty">{t("Lưu 10 cuộc trò chuyện gần nhất của bạn.")}</p>
        <div className="conversation-list" ref={conversationList} aria-label={t("Lịch sử trò chuyện")}>
          {sessions.length === 0 && !historyLoading ? <p className="empty">{t("Bạn chưa có cuộc trò chuyện nào.")}</p> : null}
          {sessions.map((item) => <button key={item.id} type="button" disabled={busy || historyLoading}
            className={activeSession === item.id ? "selected" : ""} aria-pressed={activeSession === item.id} onClick={() => void openSession(item.id)}>
            <strong>{item.title || t("Cuộc trò chuyện mới")}</strong><small>{when(item.updated_at)}</small>
          </button>)}
        </div>
        {!allowed ? <div className="callout">{t("Bạn cần quyền vận hành để trò chuyện với trợ lý.")}</div> : null}
      </aside>
      <section className="chat-main">
        <ul className="chat-log" ref={chatLog}>
          {historyLoading ? <li className="empty">{t("Đang tải cuộc trò chuyện…")}</li> : null}
          {!historyLoading && turns.length === 0 ? <li className="empty">{t("Bạn muốn kiểm tra điều gì? Chọn một gợi ý bên dưới hoặc nhập câu hỏi về máy bán hàng.")}</li> : null}
          {turns.map((turn, index) => (
            <li key={`${turn.role}-${index}`} className={`bubble ${turn.role}`}>
              <span>{turn.role === "user" ? t("Bạn") : t("Trợ lý")} · {turn.at}</span>
              <p>{turn.content}</p>
            </li>
          ))}
          {busy ? <li className="bubble assistant"><span>{t("Trợ lý")}</span><p>{t("Đang suy nghĩ…")}</p></li> : null}
        </ul>
        <div className="prompt-list">
          {prompts.map((prompt) => (
            <button key={prompt} type="button" disabled={!allowed || busy || historyLoading} onClick={() => ask(undefined, t(prompt))}>{t(prompt)}</button>
          ))}
        </div>
        <form className="composer" onSubmit={(event) => ask(event)}>
          <label className="field">
            <span>{t("Câu hỏi mới")}</span>
            <input value={message} onChange={(event) => setMessage(event.target.value)} placeholder={t("Nhập câu hỏi về máy, tồn kho hoặc cảnh báo")} disabled={!allowed || busy || historyLoading} />
          </label>
          <button className="btn btn-primary" type="submit" disabled={!allowed || busy || historyLoading || !message.trim()}>{t("Gửi")}</button>
        </form>
        <p className="assistant-help">{t("Trợ lý giúp bạn tra cứu thông tin và nhận gợi ý.")} {t("Để xuất sản phẩm, mở mục")} <Link to="/dispense">{t("Xuất hàng")}</Link>.</p>
      </section>
      {deleting ? <Modal title={t("Xóa cuộc trò chuyện?")} body={t("Toàn bộ nội dung cuộc trò chuyện này sẽ được xóa.")}
        confirmLabel={t("Xóa cuộc trò chuyện")} onClose={() => setDeleting(false)} onConfirm={() => void deleteConversation()} /> : null}
    </div>
  );
}
