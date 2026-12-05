// Dependency-free SVG line chart with the allowed band shaded.
const W = 640;
const H = 220;
const PAD = { top: 12, right: 12, bottom: 24, left: 40 };

export default function TempChart({ readings, min, max }) {
  if (!readings.length) return <p className="muted">No readings in this window.</p>;

  const temps = readings.map((r) => r.temp_f);
  const lo = Math.min(min, ...temps) - 2;
  const hi = Math.max(max, ...temps) + 2;
  const t0 = readings[0].ts;
  const t1 = readings[readings.length - 1].ts || t0 + 1;

  const x = (ts) => PAD.left + ((ts - t0) / Math.max(1, t1 - t0)) * (W - PAD.left - PAD.right);
  const y = (t) => PAD.top + ((hi - t) / (hi - lo)) * (H - PAD.top - PAD.bottom);

  const path = readings
    .map((r, i) => `${i ? "L" : "M"}${x(r.ts).toFixed(1)},${y(r.temp_f).toFixed(1)}`)
    .join(" ");

  const ticks = [lo, (lo + hi) / 2, hi].map((v) => Math.round(v));
  const fmtTime = (ts) =>
    new Date(ts * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img"
      aria-label={`Temperature history, allowed range ${min} to ${max} °F`}>
      <rect
        x={PAD.left}
        y={y(max)}
        width={W - PAD.left - PAD.right}
        height={y(min) - y(max)}
        className="chart-band"
      />
      {ticks.map((v) => (
        <g key={v}>
          <line x1={PAD.left} x2={W - PAD.right} y1={y(v)} y2={y(v)} className="chart-grid" />
          <text x={PAD.left - 6} y={y(v) + 4} textAnchor="end" className="chart-label">
            {v}°
          </text>
        </g>
      ))}
      <path d={path} className="chart-line" />
      <text x={PAD.left} y={H - 6} className="chart-label">{fmtTime(t0)}</text>
      <text x={W - PAD.right} y={H - 6} textAnchor="end" className="chart-label">
        {fmtTime(t1)}
      </text>
    </svg>
  );
}
