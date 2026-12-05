import { mockReadings, mockTrailers } from "./mockData.js";

const API_URL = import.meta.env.VITE_API_URL?.replace(/\/$/, "");

/** True when no backend is configured; the dashboard then runs on fake data. */
export const DEMO_MODE = !API_URL;

async function getJson(path) {
  const resp = await fetch(`${API_URL}${path}`);
  if (!resp.ok) throw new Error(`API ${resp.status}: ${await resp.text()}`);
  return resp.json();
}

export function fetchTrailers() {
  return DEMO_MODE ? Promise.resolve(mockTrailers()) : getJson("/trailers");
}

export function fetchReadings(trailerId, minutes = 120) {
  return DEMO_MODE
    ? Promise.resolve(mockReadings(trailerId, minutes))
    : getJson(`/trailers/${encodeURIComponent(trailerId)}/readings?minutes=${minutes}`);
}
