import type { ReactNode } from "react";

type IconProps = { name: string; size?: number };

export function Icon({ name, size = 19 }: IconProps) {
  if (name === "machine" || name === "mark") {
    const path = name === "mark" ? "branding/vendoai-logo.svg" : "machines/vending-machine.svg";
    return <img className="asset-icon" src={`${import.meta.env.BASE_URL}assets/${path}`} width={size} height={size} alt="" aria-hidden="true" />;
  }
  const props = {
    width: size,
    height: size,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.7,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
    "aria-hidden": true,
  };
  const paths: Record<string, ReactNode> = {
    payment: <><rect x="3" y="3" width="6" height="6" rx="1" /><rect x="15" y="3" width="6" height="6" rx="1" /><rect x="3" y="15" width="6" height="6" rx="1" /><path d="M15 15h3v3h3v3h-6v-3M12 3v3M3 12h6M12 12h3M21 12v3M12 18v3" /></>,
    bell: <><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9" /><path d="M10 21h4" /></>,
    overview: <><rect x="3" y="3" width="7" height="7" rx="1.5" /><rect x="14" y="3" width="7" height="7" rx="1.5" /><rect x="3" y="14" width="7" height="7" rx="1.5" /><rect x="14" y="14" width="7" height="7" rx="1.5" /></>,
    machine: <><rect x="6" y="2" width="12" height="20" rx="2" /><path d="M9 6h6M9 10h6M9 14h3" /></>,
    stock: <><path d="M3 7h18M6 7v12h12V7" /><path d="M9 11h6" /></>,
    dispense: <><path d="M12 3v12" /><path d="M7 11l5 5 5-5" /><path d="M5 21h14" /></>,
    alert: <><path d="M12 4l8 14H4L12 4z" /><path d="M12 10v4M12 16.5v.5" /></>,
    product: <><path d="M4 8l8-4 8 4-8 4-8-4z" /><path d="M4 12l8 4 8-4M4 16l8 4 8-4" /></>,
    assistant: <><path d="M6 18V8a6 6 0 0 1 12 0v10" /><path d="M6 14H4a2 2 0 0 0 0 4h2M18 14h2a2 2 0 0 1 0 4h-2" /></>,
    logout: <path d="M10 6H6v12h4M10 12h9M16 9l3 3-3 3" />,
    menu: <path d="M4 7h16M4 12h16M4 17h16" />,
    mark: <><rect x="6" y="3" width="12" height="18" rx="2" /><path d="M9 8h6M9 12h6M9 16h4" /></>,
  };
  return <svg {...props}>{paths[name] || paths.overview}</svg>;
}
