import { toLocalInputValue } from "./risk";

export const CORRIDOR_PRESETS = [
  { label: "Chicago to Denver", origin: "Chicago, IL", destination: "Denver, CO" },
  { label: "Seattle to Salt Lake City", origin: "Seattle, WA", destination: "Salt Lake City, UT" },
  { label: "Buffalo to Boston", origin: "Buffalo, NY", destination: "Boston, MA" },
];

const LOAD_PRESETS = [20000, 35000, 45000];
const INTERVALS = [10, 25, 50];

export default function TripForm({ form, setForm, onSubmit, loading, errors }) {
  const update = (patch) => setForm((f) => ({ ...f, ...patch }));
  const load = Number(form.load_weight_lbs) || 0;

  return (
    <form
      className="trip-form"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
    >
      <div className="field-row">
        <label className="field">
          <span>Origin</span>
          <input
            value={form.origin}
            onChange={(e) => update({ origin: e.target.value })}
            placeholder="Chicago, IL"
            autoComplete="off"
          />
          {errors.origin && <em className="error">{errors.origin}</em>}
        </label>
        <label className="field">
          <span>Destination</span>
          <input
            value={form.destination}
            onChange={(e) => update({ destination: e.target.value })}
            placeholder="Denver, CO"
            autoComplete="off"
          />
          {errors.destination && <em className="error">{errors.destination}</em>}
        </label>
      </div>

      <label className="field">
        <span>Departure date &amp; time</span>
        <div className="inline">
          <input
            type="datetime-local"
            value={form.departure}
            onChange={(e) => update({ departure: e.target.value })}
          />
          <button
            type="button"
            className="ghost small"
            onClick={() => update({ departure: toLocalInputValue(new Date()) })}
          >
            Now
          </button>
        </div>
        {errors.departure_time && <em className="error">{errors.departure_time}</em>}
      </label>

      <div className="field">
        <span>
          Load weight <strong>{load.toLocaleString("en-US")} lb</strong>
        </span>
        <div className="inline">
          <input
            type="range"
            min="0"
            max="80000"
            step="500"
            value={Math.min(load, 80000)}
            onChange={(e) => update({ load_weight_lbs: e.target.value })}
            aria-label="Load weight slider"
          />
          <input
            type="number"
            className="number"
            min="0"
            max="120000"
            step="500"
            value={form.load_weight_lbs}
            onChange={(e) => update({ load_weight_lbs: e.target.value })}
            aria-label="Load weight in pounds"
          />
        </div>
        <div className="chips">
          {LOAD_PRESETS.map((lb) => (
            <button
              type="button"
              key={lb}
              className={"chip" + (load === lb ? " active" : "")}
              onClick={() => update({ load_weight_lbs: String(lb) })}
            >
              {lb.toLocaleString("en-US")} lb
            </button>
          ))}
        </div>
        <small className="hint">Over 30,000 lb and over 40,000 lb trigger the wind load rules.</small>
        {errors.load_weight_lbs && <em className="error">{errors.load_weight_lbs}</em>}
      </div>

      <div className="field">
        <span>Weather sampling interval</span>
        <div className="segmented" role="radiogroup" aria-label="Sampling interval">
          {INTERVALS.map((mi) => (
            <button
              type="button"
              key={mi}
              role="radio"
              aria-checked={form.interval_miles === mi}
              className={form.interval_miles === mi ? "active" : ""}
              onClick={() => update({ interval_miles: mi })}
            >
              {mi} mi
            </button>
          ))}
        </div>
        {errors.interval_miles && <em className="error">{errors.interval_miles}</em>}
      </div>

      <button type="submit" className="primary" disabled={loading}>
        {loading ? "Planning route..." : "Plan routes"}
      </button>

      <div className="presets">
        <span>Quick corridors</span>
        <div className="chips">
          {CORRIDOR_PRESETS.map((p) => (
            <button
              type="button"
              key={p.label}
              className="chip"
              onClick={() => {
                const next = { ...form, origin: p.origin, destination: p.destination };
                setForm(next);
                onSubmit(next);
              }}
            >
              {p.label}
            </button>
          ))}
        </div>
      </div>
    </form>
  );
}
