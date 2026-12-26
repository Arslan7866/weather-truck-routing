import { useCallback, useEffect, useRef, useState } from "react";
import TripForm from "./TripForm";
import RouteCards from "./RouteCards";
import CheckpointTable from "./CheckpointTable";
import MapView from "./MapView";
import ForecastBar from "./ForecastBar";
import { toLocalInputValue } from "./risk";
import "./App.css";

const API_BASE = import.meta.env.VITE_API_BASE || "";

export default function App() {
  const [form, setForm] = useState(() => ({
    origin: "Chicago, IL",
    destination: "Denver, CO",
    departure: toLocalInputValue(new Date()),
    load_weight_lbs: "35000",
    interval_miles: 25,
  }));
  const [plan, setPlan] = useState(null);
  const [loading, setLoading] = useState(false);
  const [errors, setErrors] = useState({});
  const [message, setMessage] = useState("");
  const [activeId, setActiveId] = useState(null);
  const [showAllCheckpoints, setShowAllCheckpoints] = useState(false);
  const [hour, setHour] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [mode, setMode] = useState("risk");
  const [heatmapVisible, setHeatmapVisible] = useState(true);
  const requestSeq = useRef(0);

  const submit = useCallback(
    async (override) => {
      const f = override || form;
      const seq = ++requestSeq.current;
      setLoading(true);
      setErrors({});
      setMessage("");
      const departureIso = f.departure ? new Date(f.departure).toISOString() : undefined;
      try {
        const res = await fetch(API_BASE + "/api/plan/", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            origin: f.origin,
            destination: f.destination,
            departure_time: departureIso,
            load_weight_lbs: Number(f.load_weight_lbs) || 0,
            interval_miles: f.interval_miles,
          }),
        });
        const data = await res.json().catch(() => ({}));
        if (seq !== requestSeq.current) return;
        if (!res.ok) {
          if (data.errors) setErrors(data.errors);
          setMessage(data.detail || (data.errors ? "Please check the highlighted fields." : "Request failed."));
          return;
        }
        setPlan(data);
        setActiveId(data.recommended_route_id);
        setHour(0);
        setPlaying(false);
      } catch (err) {
        if (seq === requestSeq.current) setMessage("Could not reach the server. Please try again.");
      } finally {
        if (seq === requestSeq.current) setLoading(false);
      }
    },
    [form]
  );

  useEffect(() => {
    submit();
    // Load the default corridor once on first render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!playing || !plan) return undefined;
    const id = setInterval(() => {
      setHour((h) => {
        if (h >= plan.heatmap.hours.length - 1) {
          setPlaying(false);
          return h;
        }
        return h + 1;
      });
    }, 450);
    return () => clearInterval(id);
  }, [playing, plan]);

  const activeRoute = plan ? plan.routes.find((r) => r.id === activeId) : null;

  return (
    <div className="app">
      <aside className="sidebar">
        <header className="brand">
          <h1>Weather-Aware Truck Routing</h1>
          <p>Compare three routes by weather risk, load weight and travel time.</p>
        </header>
        <TripForm form={form} setForm={setForm} onSubmit={submit} loading={loading} errors={errors} />
        {message && <div className="alert">{message}</div>}
        {plan && plan.warnings && plan.warnings.length > 0 && (
          <div className="alert warn">{plan.warnings.join(" ")}</div>
        )}
        {plan && (
          <>
            <div className="section-title">
              Route options
              <label className="toggle">
                <input
                  type="checkbox"
                  checked={showAllCheckpoints}
                  onChange={(e) => setShowAllCheckpoints(e.target.checked)}
                />
                All checkpoints
              </label>
            </div>
            <RouteCards routes={plan.routes} activeId={activeId} onSelect={setActiveId} />
            <CheckpointTable route={activeRoute} />
          </>
        )}
      </aside>
      <main className="main">
        <MapView
          plan={plan}
          activeId={activeId}
          onSelectRoute={setActiveId}
          showAllCheckpoints={showAllCheckpoints}
          heatmapHour={hour}
          heatmapMode={mode}
          heatmapVisible={heatmapVisible}
        />
        {loading && <div className="loading-overlay">Calculating routes and weather...</div>}
        {plan && (
          <ForecastBar
            hours={plan.heatmap.hours}
            hour={hour}
            setHour={setHour}
            playing={playing}
            setPlaying={setPlaying}
            mode={mode}
            setMode={setMode}
            visible={heatmapVisible}
            setVisible={setHeatmapVisible}
          />
        )}
      </main>
    </div>
  );
}
