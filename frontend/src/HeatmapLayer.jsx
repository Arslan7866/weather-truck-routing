import { useEffect, useRef } from "react";
import { useMap } from "react-leaflet";
import L from "leaflet";

// Colour ramps for each layer mode. Each stop is [value, [r, g, b]].
const RAMPS = {
  risk: [
    [1, [22, 163, 74]],
    [2, [234, 179, 8]],
    [3, [249, 115, 22]],
    [4, [220, 38, 38]],
    [5, [107, 33, 168]],
  ],
  wind: [
    [0, [56, 189, 248]],
    [15, [34, 197, 94]],
    [25, [234, 179, 8]],
    [35, [249, 115, 22]],
    [45, [220, 38, 38]],
    [55, [107, 33, 168]],
    [70, [76, 5, 120]],
  ],
  rain: [
    [0, [191, 219, 254]],
    [0.1, [96, 165, 250]],
    [0.25, [37, 99, 235]],
    [0.5, [249, 115, 22]],
    [1.0, [220, 38, 38]],
    [1.5, [107, 33, 168]],
  ],
  snow: [
    [0, [224, 242, 254]],
    [0.5, [125, 211, 252]],
    [1.0, [59, 130, 246]],
    [2.0, [249, 115, 22]],
    [3.0, [220, 38, 38]],
    [4.0, [107, 33, 168]],
  ],
};

function rampColor(mode, value) {
  const stops = RAMPS[mode] || RAMPS.risk;
  if (value <= stops[0][0]) return stops[0][1];
  for (let i = 1; i < stops.length; i++) {
    if (value <= stops[i][0]) {
      const [v0, c0] = stops[i - 1];
      const [v1, c1] = stops[i];
      const t = (value - v0) / (v1 - v0 || 1);
      return [
        Math.round(c0[0] + (c1[0] - c0[0]) * t),
        Math.round(c0[1] + (c1[1] - c0[1]) * t),
        Math.round(c0[2] + (c1[2] - c0[2]) * t),
      ];
    }
  }
  return stops[stops.length - 1][1];
}

// Small offscreen sprites, one per colour, reused across frames.
const spriteCache = new Map();
function sprite(rgb, radius) {
  const key = rgb.join(",") + ":" + radius;
  let s = spriteCache.get(key);
  if (s) return s;
  const size = radius * 2;
  s = document.createElement("canvas");
  s.width = size;
  s.height = size;
  const ctx = s.getContext("2d");
  const g = ctx.createRadialGradient(radius, radius, 0, radius, radius, radius);
  const [r, gch, b] = rgb;
  g.addColorStop(0, "rgba(" + r + "," + gch + "," + b + ",0.85)");
  g.addColorStop(0.45, "rgba(" + r + "," + gch + "," + b + ",0.5)");
  g.addColorStop(1, "rgba(" + r + "," + gch + "," + b + ",0)");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, size, size);
  if (spriteCache.size > 4000) spriteCache.clear();
  spriteCache.set(key, s);
  return s;
}

/**
 * Canvas overlay that paints soft radial blobs for the corridor forecast.
 * All 49 hourly slices are already in memory, so changing the hour only
 * redraws the canvas; nothing is fetched.
 */
export default function HeatmapLayer({ heatmap, hourIndex, mode, visible }) {
  const map = useMap();
  const canvasRef = useRef(null);
  const stateRef = useRef({ heatmap, hourIndex, mode, visible });
  stateRef.current = { heatmap, hourIndex, mode, visible };
  const frameRef = useRef(0);

  useEffect(() => {
    const canvas = L.DomUtil.create("canvas", "weather-heatmap-canvas");
    canvas.style.position = "absolute";
    canvas.style.pointerEvents = "none";
    canvas.style.zIndex = 350;
    let pane = map.getPane("heatmap");
    if (!pane) {
      // Above the base tiles (200) and below route lines and markers (400).
      pane = map.createPane("heatmap");
      pane.style.zIndex = 350;
      pane.style.pointerEvents = "none";
    }
    pane.appendChild(canvas);
    canvasRef.current = canvas;

    const draw = () => {
      frameRef.current = 0;
      const { heatmap: hm, hourIndex: idx, mode: m, visible: vis } = stateRef.current;
      const size = map.getSize();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      if (canvas.width !== size.x * dpr || canvas.height !== size.y * dpr) {
        canvas.width = size.x * dpr;
        canvas.height = size.y * dpr;
        canvas.style.width = size.x + "px";
        canvas.style.height = size.y + "px";
      }
      const topLeft = map.containerPointToLayerPoint([0, 0]);
      L.DomUtil.setPosition(canvas, topLeft);
      const ctx = canvas.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, size.x, size.y);
      if (!hm || !vis || !hm.points.length) return;

      const zoom = map.getZoom();
      const radius = Math.round(Math.max(28, Math.min(110, 26 * Math.pow(1.35, zoom - 4))));
      const pts = hm.points.map((p) => {
        const cp = map.latLngToContainerPoint([p.lat, p.lng]);
        const value = m === "risk" ? p.risk[idx] : p[m][idx];
        return { x: cp.x, y: cp.y, value };
      });

      // Blend neighbouring values with inverse-distance weights on a coarse
      // grid, then stamp soft sprites. This gives a smooth corridor field.
      ctx.globalCompositeOperation = "source-over";
      for (const p of pts) {
        if (p.x < -radius || p.y < -radius || p.x > size.x + radius || p.y > size.y + radius) continue;
        const rgb = rampColor(m, p.value);
        const intensity = m === "risk" ? 0.55 + 0.1 * p.value : p.value <= 0 && m !== "wind" ? 0.25 : 0.8;
        ctx.globalAlpha = Math.min(1, intensity);
        ctx.drawImage(sprite(rgb, radius), p.x - radius, p.y - radius);
      }
      ctx.globalAlpha = 1;
    };

    const schedule = () => {
      if (!frameRef.current) frameRef.current = requestAnimationFrame(draw);
    };

    canvas._redraw = schedule;
    map.on("move zoom viewreset resize zoomanim", schedule);
    schedule();

    return () => {
      map.off("move zoom viewreset resize zoomanim", schedule);
      if (frameRef.current) cancelAnimationFrame(frameRef.current);
      canvas.remove();
    };
  }, [map]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (canvas && canvas._redraw) canvas._redraw();
  }, [heatmap, hourIndex, mode, visible]);

  return null;
}
