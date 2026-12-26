import { RISK_LEVELS, formatDuration, formatEta, formatMiles } from "./risk";

function RiskBar({ summary, total }) {
  const denom = total || 1;
  return (
    <div className="risk-bar" title="Miles by risk level">
      {RISK_LEVELS.map((lvl) => {
        const miles = summary[lvl.key + "_miles"] || 0;
        if (miles <= 0) return null;
        return (
          <span
            key={lvl.key}
            style={{ width: (miles / denom) * 100 + "%", background: lvl.color }}
            title={lvl.label + ": " + formatMiles(miles)}
          />
        );
      })}
    </div>
  );
}

export default function RouteCards({ routes, activeId, onSelect }) {
  return (
    <div className="route-cards">
      {routes.map((route) => {
        const s = route.summary;
        return (
          <button
            type="button"
            key={route.id}
            className={
              "route-card" +
              (route.id === activeId ? " active" : "") +
              (route.recommended ? " recommended" : "")
            }
            onClick={() => onSelect(route.id)}
            data-route-id={route.id}
          >
            <div className="route-card-head">
              <span className="route-name">
                <i style={{ background: route.color }} />
                {route.name}
              </span>
              {route.recommended && <span className="badge recommended-badge">Recommended</span>}
              <span className="rank">#{route.rank}</span>
            </div>
            <div className="route-stats">
              <div>
                <small>Distance</small>
                <strong>{formatMiles(route.total_miles)}</strong>
              </div>
              <div>
                <small>Drive time</small>
                <strong>{formatDuration(route.duration_hours)}</strong>
              </div>
              <div>
                <small>Avg risk</small>
                <strong>{s.average_risk_score.toFixed(2)}</strong>
              </div>
              <div>
                <small>Max risk</small>
                <strong className={"risk-text risk-" + s.max_risk_score}>{s.max_risk}</strong>
              </div>
            </div>
            <RiskBar summary={s} total={route.total_miles} />
            <div className="risk-miles">
              {RISK_LEVELS.map((lvl) => (
                <span key={lvl.key}>
                  <i style={{ background: lvl.color }} />
                  {lvl.label} {Math.round(s[lvl.key + "_miles"]).toLocaleString("en-US")}
                </span>
              ))}
            </div>
            <div className="route-arrival">Arrives {formatEta(route.arrival_time)}</div>
            {route.recommended && route.recommendation_reason && (
              <p className="reason">{route.recommendation_reason}</p>
            )}
            {s.load_escalated_checkpoints > 0 && (
              <p className="escalation-note">
                {s.load_escalated_checkpoints} checkpoint
                {s.load_escalated_checkpoints > 1 ? "s" : ""} escalated by load weight rules
              </p>
            )}
          </button>
        );
      })}
    </div>
  );
}
