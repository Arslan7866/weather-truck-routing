import { formatEta, formatUtc } from "./risk";

export default function CheckpointTable({ route }) {
  if (!route) return null;
  return (
    <div className="checkpoints">
      <div className="section-title">
        {route.name} checkpoints
        <small>{route.checkpoints.length} points</small>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Mile</th>
              <th>ETA</th>
              <th>Wind</th>
              <th>Rain</th>
              <th>Snow</th>
              <th>Risk</th>
            </tr>
          </thead>
          <tbody>
            {route.checkpoints.map((cp) => (
              <tr key={cp.mile} className={cp.load_escalated ? "escalated" : ""}>
                <td>{Math.round(cp.mile)}</td>
                <td title={formatUtc(cp.eta)}>{formatEta(cp.eta)}</td>
                <td>{cp.wind_mph.toFixed(0)}</td>
                <td>{cp.rain_in_hr.toFixed(2)}</td>
                <td>{cp.snow_in_hr.toFixed(2)}</td>
                <td>
                  <span className={"pill risk-bg-" + cp.risk_score}>{cp.risk}</span>
                  {cp.load_escalated && <span className="esc-flag" title="Escalated by load rule">L</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <small className="hint">Wind in mph, rain and snow in in/hr. ETA shown in your local time.</small>
    </div>
  );
}
