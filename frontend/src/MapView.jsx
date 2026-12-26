import { useEffect, useMemo } from "react";
import {
  CircleMarker,
  MapContainer,
  Marker,
  Polyline,
  Popup,
  TileLayer,
  Tooltip,
  useMap,
} from "react-leaflet";
import L from "leaflet";
import HeatmapLayer from "./HeatmapLayer";
import { formatEta, formatUtc, riskColor } from "./risk";

function FitBounds({ routes }) {
  const map = useMap();
  useEffect(() => {
    if (!routes || !routes.length) return;
    const bounds = L.latLngBounds([]);
    routes.forEach((r) => r.geometry.forEach((p) => bounds.extend(p)));
    if (bounds.isValid()) map.fitBounds(bounds, { padding: [40, 40] });
  }, [routes, map]);
  return null;
}

function endpointIcon(label, cls) {
  return L.divIcon({
    className: "endpoint-icon " + cls,
    html: "<span>" + label + "</span>",
    iconSize: [26, 26],
    iconAnchor: [13, 13],
  });
}

function CheckpointPopup({ cp }) {
  return (
    <div className="cp-popup">
      <div className="cp-title">
        Mile {Math.round(cp.mile)}
        <span className={"pill risk-bg-" + cp.risk_score}>{cp.risk}</span>
      </div>
      <dl>
        <dt>ETA (local)</dt>
        <dd>{formatEta(cp.eta)}</dd>
        <dt>ETA (UTC)</dt>
        <dd>{formatUtc(cp.eta)}</dd>
        <dt>Wind</dt>
        <dd>
          {cp.wind_mph.toFixed(1)} mph <small>(gusts {cp.wind_gust_mph.toFixed(0)})</small>
        </dd>
        <dt>Rain</dt>
        <dd>{cp.rain_in_hr.toFixed(2)} in/hr</dd>
        <dt>Snow</dt>
        <dd>{cp.snow_in_hr.toFixed(2)} in/hr</dd>
        {cp.temperature_f !== null && (
          <>
            <dt>Temp</dt>
            <dd>{cp.temperature_f.toFixed(0)} °F</dd>
          </>
        )}
      </dl>
      <ul className="reasons">
        {cp.risk_reasons.map((r, i) => (
          <li key={i} className={cp.load_escalated && r.startsWith("Load rule") ? "load" : ""}>
            {r}
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function MapView({
  plan,
  activeId,
  onSelectRoute,
  showAllCheckpoints,
  heatmapHour,
  heatmapMode,
  heatmapVisible,
}) {
  const routes = plan ? plan.routes : [];
  const ordered = useMemo(() => {
    // Draw inactive routes first so the active one sits on top.
    return [...routes].sort((a, b) => (a.id === activeId ? 1 : 0) - (b.id === activeId ? 1 : 0));
  }, [routes, activeId]);

  const checkpointRoutes = showAllCheckpoints ? routes : routes.filter((r) => r.id === activeId);

  return (
    <MapContainer
      center={[39.5, -98.35]}
      zoom={4}
      className="map"
      preferCanvas
      zoomControl={true}
    >
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        maxZoom={19}
      />
      {plan && (
        <HeatmapLayer
          heatmap={plan.heatmap}
          hourIndex={heatmapHour}
          mode={heatmapMode}
          visible={heatmapVisible}
        />
      )}
      <FitBounds routes={routes} />

      {ordered.map((route) => {
        const active = route.id === activeId;
        return (
          <Polyline
            key={route.id}
            positions={route.geometry}
            pathOptions={{
              color: active ? route.color : "#64748b",
              weight: active ? 6 : 4,
              opacity: active ? 0.95 : 0.6,
              dashArray: active ? undefined : "8 6",
            }}
            eventHandlers={{ click: () => onSelectRoute(route.id) }}
          >
            <Tooltip sticky>
              {route.name} · {Math.round(route.total_miles)} mi
              {route.recommended ? " · Recommended" : ""}
            </Tooltip>
          </Polyline>
        );
      })}

      {checkpointRoutes.map((route) =>
        route.checkpoints.map((cp, i) => {
          const isEnd = i === 0 || i === route.checkpoints.length - 1;
          if (isEnd && route.id !== activeId && !showAllCheckpoints) return null;
          return (
            <CircleMarker
              key={route.id + "-" + cp.mile}
              center={[cp.lat, cp.lng]}
              radius={route.id === activeId ? 7 : 5}
              pathOptions={{
                color: "#ffffff",
                weight: cp.load_escalated ? 3 : 2,
                fillColor: riskColor(cp.risk_score),
                fillOpacity: route.id === activeId ? 1 : 0.75,
                className: cp.load_escalated ? "cp-escalated" : "",
              }}
            >
              <Popup>
                <CheckpointPopup cp={cp} />
              </Popup>
            </CircleMarker>
          );
        })
      )}

      {plan && (
        <>
          <Marker
            position={[plan.origin.lat, plan.origin.lng]}
            icon={endpointIcon("A", "origin")}
            zIndexOffset={1000}
          >
            <Tooltip direction="top" offset={[0, -12]}>
              {plan.origin.name}
            </Tooltip>
          </Marker>
          <Marker
            position={[plan.destination.lat, plan.destination.lng]}
            icon={endpointIcon("B", "destination")}
            zIndexOffset={1000}
          >
            <Tooltip direction="top" offset={[0, -12]}>
              {plan.destination.name}
            </Tooltip>
          </Marker>
        </>
      )}
    </MapContainer>
  );
}
