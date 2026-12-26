export const RISK_LEVELS = [
  { score: 1, key: "low", label: "Low", color: "#16a34a" },
  { score: 2, key: "moderate", label: "Moderate", color: "#eab308" },
  { score: 3, key: "high", label: "High", color: "#f97316" },
  { score: 4, key: "severe", label: "Severe", color: "#dc2626" },
  { score: 5, key: "no_travel", label: "No Travel", color: "#6b21a8" },
];

export function riskColor(score) {
  return RISK_LEVELS[Math.max(1, Math.min(5, score)) - 1].color;
}

export function riskLabel(score) {
  return RISK_LEVELS[Math.max(1, Math.min(5, score)) - 1].label;
}

export function formatDuration(hours) {
  const total = Math.round(hours * 60);
  const h = Math.floor(total / 60);
  const m = total % 60;
  return h + "h " + String(m).padStart(2, "0") + "m";
}

export function formatMiles(miles) {
  return Math.round(miles).toLocaleString("en-US") + " mi";
}

export function formatEta(iso, withDate = true) {
  const d = new Date(iso);
  const opts = withDate
    ? { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }
    : { hour: "2-digit", minute: "2-digit", hour12: false };
  return d.toLocaleString("en-US", opts);
}

export function formatUtc(iso) {
  const d = new Date(iso);
  return (
    d.toISOString().slice(0, 10) + " " + d.toISOString().slice(11, 16) + " UTC"
  );
}

export function toLocalInputValue(date) {
  const pad = (n) => String(n).padStart(2, "0");
  return (
    date.getFullYear() +
    "-" +
    pad(date.getMonth() + 1) +
    "-" +
    pad(date.getDate()) +
    "T" +
    pad(date.getHours()) +
    ":" +
    pad(date.getMinutes())
  );
}
