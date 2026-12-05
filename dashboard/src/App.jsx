import { useCallback, useEffect, useState } from "react";
import { DEMO_MODE, fetchTrailers } from "./api.js";
import TrailerDetail from "./components/TrailerDetail.jsx";
import { formatTemp, sortTrailers, timeAgo } from "./utils.js";

const REFRESH_MS = 10_000;
const STATUSES = ["ALERT", "WARNING", "OFFLINE", "OK"];

export default function App() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [filter, setFilter] = useState("ALL");

  const load = useCallback(() => {
    fetchTrailers()
      .then((d) => {
        setData(d);
        setError(null);
      })
      .catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    load();
    const id = setInterval(load, REFRESH_MS);
    return () => clearInterval(id);
  }, [load]);

  const trailers = data ? sortTrailers(data.trailers) : [];
  const visible = filter === "ALL" ? trailers : trailers.filter((t) => t.status === filter);
  const selected = trailers.find((t) => t.trailer_id === selectedId);

  return (
    <main>
      <header className="top">
        <h1>Reefer Cold-Chain Monitor</h1>
        <span className="muted">
          {DEMO_MODE ? "Demo data" : "Live"} · refreshes every {REFRESH_MS / 1000}s
          {data && ` · updated ${timeAgo(data.generated_at)}`}
        </span>
      </header>

      {error && <p className="error">Connection problem: {error}. Retrying…</p>}

      <div className="tiles">
        {STATUSES.map((s) => (
          <button
            key={s}
            className={`tile tile-${s.toLowerCase()} ${filter === s ? "active" : ""}`}
            onClick={() => setFilter(filter === s ? "ALL" : s)}
            aria-pressed={filter === s}
          >
            <span className="tile-count">{data?.counts?.[s] ?? 0}</span>
            <span className="tile-label">{s}</span>
          </button>
        ))}
      </div>

      {selected && <TrailerDetail trailer={selected} onClose={() => setSelectedId(null)} />}

      <table className="trailers">
        <thead>
          <tr>
            <th>Trailer</th>
            <th>Status</th>
            <th>Temp</th>
            <th className="hide-sm">Allowed</th>
            <th className="hide-sm">Door</th>
            <th>Last seen</th>
          </tr>
        </thead>
        <tbody>
          {visible.map((t) => (
            <tr
              key={t.trailer_id}
              onClick={() => setSelectedId(t.trailer_id)}
              className={t.trailer_id === selectedId ? "selected" : ""}
            >
              <td>
                <strong>{t.trailer_id}</strong>
                <div className="muted small">{t.profile}</div>
              </td>
              <td>
                <span className={`badge badge-${t.status.toLowerCase()}`}>{t.status}</span>
              </td>
              <td className={t.temp_f < t.allowed_min_f || t.temp_f > t.allowed_max_f ? "hot" : ""}>
                {formatTemp(t.temp_f)}
              </td>
              <td className="hide-sm">
                {t.allowed_min_f}–{t.allowed_max_f}°F
              </td>
              <td className="hide-sm">{t.door_open ? "Open" : "Closed"}</td>
              <td>{timeAgo(t.last_seen)}</td>
            </tr>
          ))}
          {data && visible.length === 0 && (
            <tr>
              <td colSpan={6} className="muted">No trailers with this status.</td>
            </tr>
          )}
        </tbody>
      </table>
    </main>
  );
}
