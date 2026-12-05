import { t, useLanguage } from "../i18n";
const assetUrl = (path: string) => `${import.meta.env.BASE_URL}assets/${path}`;

export function MachineArt() {
  useLanguage();
  return <img className="machine-art" src={assetUrl("machines/vending-machine.png")} alt={t("Máy bán hàng VendoAI")} />;
}

// Match both catalog SKUs and display names, including Vietnamese names.
export function ProductArt({ sku, name = "" }: { sku: string; name?: string }) {
  useLanguage();
  const key = `${sku} ${name}`.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, " ");
  const products: [RegExp, string][] = [
    [/pepsi|cola blue|blue cola/, "cola-blue"],
    [/coca|coke|cola red|red cola|\bcola\b/, "cola-red"],
    [/water|nuoc suoi|nuoc khoang|lavie|aquafina|dasani/, "mineral-water"],
    [/red bull|redbull|energy|tang luc|sting/, "energy-drink"],
    [/green tea|tra xanh|c2|khong do/, "green-tea"],
    [/chips|snack|lays|lay s|khoai tay/, "potato-chips"],
  ];
  const product = products.find(([pattern]) => pattern.test(key));
  const path = product ? `products/${product[1]}.png` : "states/empty-inventory.svg";
  return <img src={assetUrl(path)} alt={name || sku} />;
}

export function Ring({ value, max, tone }: { value: number; max: number; tone: "ok" | "low" | "empty" | "off" }) {
  useLanguage();
  const pct = max > 0 ? Math.max(0, Math.min(1, value / max)) : 0;
  const radius = 18;
  const circ = 2 * Math.PI * radius;
  const color = tone === "ok" ? "#18B86A" : tone === "low" ? "#F6B923" : tone === "empty" ? "#F05261" : "#C5C8D8";
  return (
    <svg className="ring" viewBox="0 0 54 54" aria-hidden="true">
      <circle cx="27" cy="27" r={radius} fill="none" stroke="#EEF0F8" strokeWidth="5" />
      <circle
        cx="27"
        cy="27"
        r={radius}
        fill="none"
        stroke={color}
        strokeWidth="5"
        strokeLinecap="round"
        strokeDasharray={`${circ * pct} ${circ}`}
        transform="rotate(-90 27 27)"
      />
      <text x="27" y="31" textAnchor="middle">{Math.round(pct * 100)}%</text>
    </svg>
  );
}

export function ActivityChart({ points }: { points: number[] }) {
  useLanguage();
  const max = Math.max(1, ...points);
  const width = 360;
  const height = 120;
  const step = points.length > 1 ? width / (points.length - 1) : width;
  const coords = points.map((value, index) => {
    const x = index * step;
    const y = height - 12 - (value / max) * (height - 28);
    return [x, y] as const;
  });
  const line = coords.map(([x, y]) => `${x},${y}`).join(" ");
  const area = `0,${height} ${line} ${width},${height}`;
  return (
    <svg className="activity-chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={t("Biểu đồ cập nhật từ máy trong 24 giờ")}>
      <defs>
        <linearGradient id="areaGreen" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#18B86A" stopOpacity="0.35" />
          <stop offset="100%" stopColor="#18B86A" stopOpacity="0.02" />
        </linearGradient>
      </defs>
      {[0.25, 0.5, 0.75].map((mark) => (
        <line key={mark} x1="0" x2={width} y1={height * mark} y2={height * mark} stroke="#EEF0F8" />
      ))}
      <polygon points={area} fill="url(#areaGreen)" />
      <polyline points={line} fill="none" stroke="#18B86A" strokeWidth="2.5" />
    </svg>
  );
}

export function Donut({
  parts,
}: {
  parts: { label: string; value: number; color: string }[];
}) {
  useLanguage();
  const total = parts.reduce((sum, part) => sum + part.value, 0);
  const radius = 42;
  const circ = 2 * Math.PI * radius;
  let offset = 0;
  return (
    <div className="donut">
      <svg viewBox="0 0 120 120" aria-hidden="true">
        <circle cx="60" cy="60" r={radius} fill="none" stroke="#F1F2FA" strokeWidth="14" />
        {parts.map((part) => {
          const length = total ? (part.value / total) * circ : 0;
          const dash = `${length} ${circ - length}`;
          const circle = (
            <circle
              key={part.label}
              cx="60"
              cy="60"
              r={radius}
              fill="none"
              stroke={part.color}
              strokeWidth="14"
              strokeDasharray={dash}
              strokeDashoffset={-offset}
              transform="rotate(-90 60 60)"
            />
          );
          offset += length;
          return circle;
        })}
        <text x="60" y="56" textAnchor="middle" className="donut-total">{total}</text>
        <text x="60" y="74" textAnchor="middle" className="donut-caption">{t("ngăn")}</text>
      </svg>
      <ul>
        {parts.map((part) => (
          <li key={part.label}>
            <i style={{ background: part.color }} />
            <span>{part.label}</span>
            <strong>{part.value} {t("ngăn (")}{" "}{total ? Math.round((part.value / total) * 100) : 0}%)</strong>
          </li>
        ))}
      </ul>
    </div>
  );
}
