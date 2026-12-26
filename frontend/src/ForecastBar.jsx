import { RISK_LEVELS, formatEta, formatUtc } from "./risk";

const MODES = [
  { key: "risk", label: "Composite risk" },
  { key: "wind", label: "Wind" },
  { key: "rain", label: "Rain" },
  { key: "snow", label: "Snow" },
];

const LEGENDS = {
  risk: RISK_LEVELS.map((l) => ({ color: l.color, label: l.label })),
  wind: [
    { color: "#38bdf8", label: "<15" },
    { color: "#22c55e", label: "15" },
    { color: "#eab308", label: "25" },
    { color: "#f97316", label: "35" },
    { color: "#dc2626", label: "45" },
    { color: "#6b21a8", label: "55+ mph" },
  ],
  rain: [
    { color: "#bfdbfe", label: "0" },
    { color: "#60a5fa", label: "0.10" },
    { color: "#2563eb", label: "0.25" },
    { color: "#f97316", label: "0.50" },
    { color: "#dc2626", label: "1.00" },
    { color: "#6b21a8", label: ">1 in/hr" },
  ],
  snow: [
    { color: "#e0f2fe", label: "0" },
    { color: "#7dd3fc", label: "0.5" },
    { color: "#3b82f6", label: "1.0" },
    { color: "#f97316", label: "2.0" },
    { color: "#dc2626", label: "3.0" },
    { color: "#6b21a8", label: ">3 in/hr" },
  ],
};

export default function ForecastBar({
  hours,
  hour,
  setHour,
  playing,
  setPlaying,
  mode,
  setMode,
  visible,
  setVisible,
}) {
  const max = Math.max(0, hours.length - 1);
  const current = hours[hour];
  return (
    <div className="forecast-bar">
      <div className="forecast-top">
        <button
          type="button"
          className="play"
          onClick={() => setPlaying(!playing)}
          aria-label={playing ? "Pause forecast" : "Play forecast"}
        >
          {playing ? "❚❚" : "▶"}
        </button>
        <div className="forecast-time">
          <strong>+{hour}h</strong>
          {current && (
            <span>
              {formatEta(current)} <small>({formatUtc(current)})</small>
            </span>
          )}
        </div>
        <div className="segmented modes" role="radiogroup" aria-label="Heatmap layer">
          {MODES.map((m) => (
            <button
              type="button"
              key={m.key}
              role="radio"
              aria-checked={mode === m.key}
              className={mode === m.key ? "active" : ""}
              onClick={() => setMode(m.key)}
            >
              {m.label}
            </button>
          ))}
        </div>
        <label className="toggle">
          <input type="checkbox" checked={visible} onChange={(e) => setVisible(e.target.checked)} />
          Heatmap
        </label>
      </div>
      <div className="forecast-slider">
        <span>+0h</span>
        <input
          type="range"
          min="0"
          max={max}
          step="1"
          value={hour}
          onChange={(e) => {
            setPlaying(false);
            setHour(Number(e.target.value));
          }}
          aria-label="Forecast hour"
        />
        <span>+{max}h</span>
      </div>
      <div className="legend">
        {LEGENDS[mode].map((l) => (
          <span key={l.label}>
            <i style={{ background: l.color }} />
            {l.label}
          </span>
        ))}
      </div>
    </div>
  );
}
