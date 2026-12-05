import { useEffect, useState } from "react";
import { fetchReadings } from "../api.js";
import { formatTemp, timeAgo } from "../utils.js";
import TempChart from "./TempChart.jsx";

const WINDOWS = [60, 120, 240, 720, 1440];

export default function TrailerDetail({ trailer, onClose }) {
  const [minutes, setMinutes] = useState(120);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    setError(null);
    fetchReadings(trailer.trailer_id, minutes)
      .then((d) => !cancelled && setData(d))
      .catch((e) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [trailer.trailer_id, trailer.last_seen, minutes]);

  return (
    <section className="detail">
      <header className="detail-head">
        <div>
          <h2>{trailer.trailer_id}</h2>
          <p className="muted">
            {trailer.profile} · allowed {trailer.allowed_min_f}–{trailer.allowed_max_f}°F · now{" "}
            <strong>{formatTemp(trailer.temp_f)}</strong> · seen {timeAgo(trailer.last_seen)}
          </p>
        </div>
        <button className="ghost" onClick={onClose} aria-label="Close detail">✕</button>
      </header>

      <div className="window-picker" role="group" aria-label="Time window">
        {WINDOWS.map((m) => (
          <button key={m} className={m === minutes ? "active" : ""} onClick={() => setMinutes(m)}>
            {m / 60}h
          </button>
        ))}
      </div>

      {error && <p className="error">Could not load readings: {error}</p>}
      {data && (
        <TempChart
          readings={data.readings}
          min={trailer.allowed_min_f}
          max={trailer.allowed_max_f}
        />
      )}
      {trailer.lat != null && (
        <a
          className="map-link"
          href={`https://www.google.com/maps?q=${trailer.lat},${trailer.lon}`}
          target="_blank"
          rel="noreferrer"
        >
          Last known location ↗
        </a>
      )}
    </section>
  );
}
