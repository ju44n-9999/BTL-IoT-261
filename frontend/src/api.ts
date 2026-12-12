import { t } from "./i18n";
import { deviceUI, gatewayFetch } from "./device";
const ACCESS = "vendoai.access";
const REFRESH = "vendoai.refresh";

export function token(): string | null {
  return sessionStorage.getItem(ACCESS);
}

export function setTokens(access: string, refresh: string): void {
  sessionStorage.setItem(ACCESS, access);
  sessionStorage.setItem(REFRESH, refresh);
}

export function clearTokens(): void {
  sessionStorage.removeItem(ACCESS);
  sessionStorage.removeItem(REFRESH);
}

export class ApiError extends Error {
  code: string;
  status: number;

  constructor(message: string, code: string, status: number) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

let refreshInFlight: Promise<boolean> | null = null;

async function refreshAccess(): Promise<boolean> {
  const refresh = sessionStorage.getItem(REFRESH);
  if (!refresh) return false;
  if (!refreshInFlight) {
    refreshInFlight = gatewayFetch("/api/v1/auth/refresh", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: refresh }),
    })
      .then(async (response) => {
        if (!response.ok) return false;
        const body = (await response.json()) as { access_token: string; refresh_token: string };
        setTokens(body.access_token, body.refresh_token);
        return true;
      })
      .catch(() => false)
      .finally(() => {
        refreshInFlight = null;
      });
  }
  return refreshInFlight;
}

export async function api<T>(path: string, options: RequestInit = {}, retry = true, format: "json" | "blob" = "json"): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const access = token();
  if (access) headers.set("Authorization", `Bearer ${access}`);
  let response: Response;
  try { response = await gatewayFetch(path, { ...options, headers }); }
  catch { throw new ApiError(t("Kết nối thất bại"), "NETWORK_ERROR", 0); }
  if (response.status === 401 && retry && !path.endsWith("/auth/login") && !path.endsWith("/auth/refresh")) {
    const ok = await refreshAccess();
    if (ok) return api<T>(path, options, false, format);
    clearTokens();
    if (!window.location.pathname.startsWith("/login") && !(deviceUI && ["/hardware", "/wifi"].includes(window.location.pathname))) window.location.assign("/login");
  }
  if (response.status === 204) return undefined as T;
  if (response.ok && format === "blob") return await response.blob() as T;
  const text = await response.text();
  let body: { error?: { code?: string; message?: string } } | null = null;
  try { body = text ? JSON.parse(text) : null; }
  catch { throw new ApiError(t("Hệ thống tạm thời chưa phản hồi. Vui lòng thử lại sau."), "INVALID_RESPONSE", response.status); }
  if (!response.ok) {
    const code = body?.error?.code || "HTTP_ERROR";
    const messages: Record<string, string> = {
      BACKEND_UNAVAILABLE: "Chưa kết nối được hệ thống. Hãy kiểm tra kết nối trong phần Wi-Fi.",
      GATEWAY_BUSY: "Thiết bị đang xử lý yêu cầu khác. Vui lòng thử lại sau.",
      PAYMENT_SANDBOX_DISABLED: "Thanh toán mô phỏng chưa được bật.",
      CHAT_SESSION_NOT_FOUND: "Cuộc trò chuyện này không còn trong lịch sử.",
      ORDER_NOT_FOUND: "Không tìm thấy đơn hàng.",
      ORDER_NOT_CANCELLABLE: "Chỉ có thể hủy đơn đang chờ thanh toán.",
      ORDER_QR_INACTIVE: "Mã QR của đơn này không còn hiệu lực.",
      SLOT_CONFIGURATION_BUSY: "Ngăn đang có đơn hoặc lần xuất hàng chưa hoàn tất. Hãy xử lý xong trước khi đổi cấu hình.",
      SLOT_STOCK_CHANGED: "Số lượng đã thay đổi. Đóng biểu mẫu, tải lại tồn kho rồi cấu hình lại.",
      SLOT_PRODUCT_REQUIRED: "Gán sản phẩm vào ngăn trước khi nhập hàng.",
      SLOT_RECOUNT_REQUIRED: "Cần nhập lại số lượng thực tế khi đổi sản phẩm.",
      SLOT_UNAVAILABLE: "Ngăn này chưa sẵn sàng hoặc đã hết hàng.",
      INVALID_VND_PRICE: "Giá sản phẩm phải là số tiền VND nguyên lớn hơn 0.",
      REFUND_REQUIRES_REVIEW: "Cần xác minh kết quả xuất hàng trước khi hoàn tiền.",
      STOCK_RESERVED: "Sản phẩm đang được giữ cho một đơn chờ thanh toán.",
      CHECKOUT_BUSY: "Máy đang xử lý một đơn hàng khác.",
      INVALID_CREDENTIALS: "Tên đăng nhập hoặc mật khẩu không đúng",
      TOKEN_EXPIRED: "Phiên đăng nhập đã hết hạn", TOKEN_INVALID: "Phiên đăng nhập đã hết hạn",
      INVALID_REFRESH: "Phiên đăng nhập đã hết hạn", UNAUTHORIZED: "Phiên đăng nhập đã hết hạn",
      FORBIDDEN: "Bạn không có quyền thực hiện thao tác này",
      PRODUCT_EXISTS: "Mã SKU đã tồn tại", SLOT_EXISTS: "Mã ngăn đã tồn tại trên máy",
      INVALID_STOCK: "Số lượng tồn kho không hợp lệ hoặc vượt sức chứa",
      MACHINE_MAINTENANCE: "Máy đang bảo trì", MACHINE_UNAVAILABLE: "Máy chưa sẵn sàng",
      SLOT_LOCKED: "Ngăn đang khóa hoặc đã tắt", SLOT_EMPTY: "Ngăn đã hết hàng",
      SLOT_BUSY: "Ngăn đang thực hiện một lệnh xuất hàng", NO_CONTROL_NODE: "Máy chưa sẵn sàng xuất hàng. Vui lòng liên hệ người phụ trách.",
    };
    const key = messages[code] || (response.status === 404 ? "Không tìm thấy dữ liệu" : response.status === 429 ? "Hệ thống đang bận, vui lòng thử lại sau" : response.status === 422 ? "Thông tin nhập chưa hợp lệ" : "Không thể xử lý yêu cầu");
    throw new ApiError(t(key), code, response.status);
  }
  return body as T;
}

export function apiBlob(path: string): Promise<Blob> { return api<Blob>(path, {}, true, "blob"); }

export type User = {
  id: string;
  username: string;
  email: string;
  role: string;
  is_active: boolean;
};

export type Page<T> = { items: T[]; total: number; page: number; page_size: number };

export type Machine = {
  id: string;
  machine_code: string;
  name: string;
  location_label: string;
  status: string;
  maintenance_mode: boolean;
  last_seen_at: string | null;
  firmware_version: string | null;
};

export type Device = {
  id: string;
  device_code: string;
  device_type: string;
  connection_type: string;
  firmware_version: string | null;
  status: string;
  last_seen_at: string | null;
  heartbeat_age_seconds?: number | null;
};

export type MachineStatus = {
  machine: Machine;
  devices: Device[];
  open_alerts: number;
  slots_low_stock: number;
};

export type ProductFacts = {
  category: "water" | "coffee" | "tea" | "soft_drink" | "energy_drink" | "snack" | "other" | null;
  volume_ml: number | null; sugar_g: number | null; caffeine_mg: number | null;
  ingredients: string | null; attributes_source: string | null; attributes_verified: boolean;
};

export type Product = ProductFacts & {
  id: string;
  sku: string;
  name: string;
  description: string | null;
  price: number;
  is_active: boolean;
};

export type Slot = {
  id: string;
  machine_id: string;
  slot_code: string;
  product_id: string | null;
  capacity: number;
  current_stock: number;
  low_stock_threshold: number;
  is_enabled: boolean;
  locked: boolean;
  machine_code?: string;
};

export type Dispense = {
  transaction_id: string;
  transaction_code: string;
  command_id: string;
  status: string;
  machine_code: string;
  slot_code: string;
  request_id: string;
  failure_reason: string | null;
  stock_decremented: boolean;
  requested_at: string;
  completed_at: string | null;
};

export type Alert = {
  id: string;
  machine_id: string;
  alert_type: string;
  severity: string;
  message: string;
  status: string;
  created_at: string;
};

export type Telemetry = {
  id: string;
  telemetry_type: string;
  payload: Record<string, unknown>;
  received_at: string;
};

export type Ready = {
  status: string;
  components: Record<string, string>;
};

export type ChatReply = {
  session_id: string | null;
  answer: string;
  grounded: boolean;
  ollama_status: string;
  tools_used: string[];
  data: Record<string, unknown>;
  advisory_only: boolean;
};

export type ChatSessionSummary = { id: string; title: string; created_at: string; updated_at: string };
export type ChatSessionDetail = ChatSessionSummary & {
  messages: { id: string; sequence: number; role: "user" | "assistant"; content: string; ollama_status: string | null; created_at: string }[];
};

export type PurchaseOrder = {
  id: string; code: string; sandbox: boolean; method: string; machine_id: string; slot_code: string;
  product_name: string; amount: number; currency: string; reference: string; qr_text: string; qr_svg_url: string;
  status: string; payment_status: string; refund_status: string; dispense_transaction_id: string | null;
  dispense_status: string | null; dispense_failure_reason?: string | null; revision: number; expires_at: string; created_at: string;
};
export type SandboxTransfer = {
  id: string; transfer_id: string; order_id: string; amount: number; reference: string; status: string;
  requires_refund: boolean; refund_reference: string | null; refunded_at: string | null;
};

// getRandomValues also works on HTTP LAN origins, unlike randomUUID.
export function requestId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
}
