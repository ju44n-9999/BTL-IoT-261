let token = "";
let socket;

async function api(path, options = {}) {
  const headers = Object.assign({"Content-Type": "application/json"}, options.headers || {});
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(path, Object.assign({}, options, {headers}));
  const text = await response.text();
  const body = text ? JSON.parse(text) : null;
  if (!response.ok) {
    const message = body && body.error ? body.error.message : response.statusText;
    throw new Error(message);
  }
  return body;
}

function show(id, value) {
  document.getElementById(id).textContent = typeof value === "string" ? value : JSON.stringify(value, null, 2);
}

async function refreshHealth() {
  const ready = await fetch("/health/ready").then((response) => response.json());
  const components = ready.components || {};
  const health = document.getElementById("health");
  health.replaceChildren();
  Object.entries(components).forEach(([name, status]) => {
    const card = document.createElement("div");
    card.className = "card";
    const label = document.createElement("strong");
    label.textContent = name;
    card.append(label, document.createTextNode(String(status)));
    health.append(card);
  });
  const notes = [];
  if (components.ollama === "disabled") notes.push("Ollama is disabled until a local model is configured.");
  if (components.coreiot === "disabled") notes.push("CoreIOT is disabled until the platform token is configured.");
  document.getElementById("banner").textContent = notes.join(" ");
}

async function refreshMachines() {
  const page = await api("/api/v1/machines");
  const host = document.getElementById("machines");
  host.replaceChildren();
  for (const machine of page.items) {
    const slots = await api(`/api/v1/machines/${machine.machine_code}/slots`);
    const alerts = await api(`/api/v1/alerts?machine_id=${machine.machine_code}&status=OPEN`);
    const title = document.createElement("h3");
    title.textContent = `${machine.machine_code} · ${machine.status} · ${machine.location_label}`;
    const table = document.createElement("table");
    const head = document.createElement("tr");
    ["Slot", "Stock", "Threshold", "Locked"].forEach((name) => {
      const cell = document.createElement("th");
      cell.textContent = name;
      head.append(cell);
    });
    table.append(head);
    slots.forEach((slot) => {
      const row = document.createElement("tr");
      [slot.slot_code, String(slot.current_stock), String(slot.low_stock_threshold), String(slot.locked)].forEach((value) => {
        const cell = document.createElement("td");
        cell.textContent = value;
        row.append(cell);
      });
      table.append(row);
    });
    const note = document.createElement("p");
    note.textContent = `Open alerts: ${alerts.total}`;
    host.append(title, table, note);
  }
}

function connectEvents(machineCode) {
  if (socket) socket.close();
  const protocol = location.protocol === "https:" ? "wss" : "ws";
  socket = new WebSocket(`${protocol}://${location.host}/ws/v1/machines/${machineCode}?token=${encodeURIComponent(token)}`);
  socket.onmessage = (event) => {
    const box = document.getElementById("events");
    box.textContent = `${event.data}\n${box.textContent}`.slice(0, 4000);
  };
}

document.getElementById("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  document.getElementById("login-error").textContent = "";
  try {
    const body = await api("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({
        username: document.getElementById("username").value,
        password: document.getElementById("password").value,
      }),
    });
    token = body.access_token;
    document.getElementById("login-panel").hidden = true;
    document.getElementById("app").hidden = false;
    await refreshHealth();
    await refreshMachines();
    connectEvents(document.getElementById("dispense-machine").value);
  } catch (error) {
    document.getElementById("login-error").textContent = error.message;
  }
});

document.getElementById("dispense-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const body = await api("/api/v1/dispense", {
      method: "POST",
      body: JSON.stringify({
        machine_id: document.getElementById("dispense-machine").value,
        slot_code: document.getElementById("dispense-slot").value,
        request_id: crypto.randomUUID(),
      }),
    });
    show("dispense-result", body);
    await refreshMachines();
  } catch (error) {
    show("dispense-result", error.message);
  }
});

document.getElementById("chat-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const body = await api("/api/v1/assistant/chat", {
      method: "POST",
      body: JSON.stringify({
        message: document.getElementById("chat-message").value,
        machine_id: document.getElementById("dispense-machine").value,
      }),
    });
    show("chat-result", body);
  } catch (error) {
    show("chat-result", error.message);
  }
});
