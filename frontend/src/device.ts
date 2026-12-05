export const deviceUI = import.meta.env.MODE === "firmware";

// Browser requests may arrive in bursts; keep the MCU's socket/RAM usage bounded.
let active = 0;
const waiting: (() => void)[] = [];
export async function gatewayFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  if (!deviceUI) return fetch(input, init);
  if (active >= 2) await new Promise<void>(resolve => waiting.push(resolve));
  else active += 1;
  try {
    const response = await fetch(input, init);
    const body = await response.arrayBuffer();
    return new Response([204, 205, 304].includes(response.status) ? null : body, {
      status: response.status, statusText: response.statusText, headers: response.headers,
    });
  } finally {
    const next = waiting.shift();
    if (next) next(); else active -= 1;
  }
}
