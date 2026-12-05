// Fake data so `npm run dev` works with no AWS account (demo mode).
const BANDS = { frozen: [-10, 0], chilled: [33, 38], produce: [34, 45] };
const PROFILES = Object.keys(BANDS);

function seeded(n) {
  const x = Math.sin(n) * 10000;
  return x - Math.floor(x);
}

function tempAt(index, t) {
  const profile = PROFILES[index % 3];
  const [lo, hi] = BANDS[profile];
  const mid = (lo + hi) / 2;
  // Trailer 2 is mid-breach and trailer 7 is warming, so every status shows.
  if (index === 1) return hi + 6 + Math.sin(t / 600);
  if (index === 6) return hi + 0.8;
  return mid + Math.sin(t / 900 + index) * 1.2 + (seeded(t + index) - 0.5) * 0.4;
}

export function mockTrailers() {
  const now = Math.floor(Date.now() / 1000);
  const trailers = Array.from({ length: 12 }, (_, i) => {
    const profile = PROFILES[i % 3];
    const [lo, hi] = BANDS[profile];
    const temp = tempAt(i, now);
    const offline = i === 9;
    let status = "OK";
    if (i === 1) status = "ALERT";
    else if (offline) status = "OFFLINE";
    else if (i === 6 || i === 4) status = "WARNING";
    return {
      trailer_id: `TRL-${1001 + i}`,
      profile,
      allowed_min_f: lo,
      allowed_max_f: hi,
      temp_f: Math.round(temp * 10) / 10,
      door_open: i === 4,
      lat: 44.08 - i * 0.4,
      lon: -103.23 + i * 0.9,
      last_seen: offline ? now - 1800 : now - (i % 4) * 20,
      status,
      out_of_range_since: i === 1 ? now - 1500 : i === 6 ? now - 240 : null,
    };
  });
  const counts = {};
  trailers.forEach((t) => (counts[t.status] = (counts[t.status] || 0) + 1));
  return { generated_at: now, counts, trailers };
}

export function mockReadings(trailerId, minutes) {
  const index = Number(trailerId.split("-")[1]) - 1001;
  const now = Math.floor(Date.now() / 1000);
  const readings = [];
  for (let m = minutes; m >= 0; m--) {
    const ts = now - m * 60;
    // The breaching trailer was fine until 25 minutes ago.
    const temp = index === 1 && m > 25 ? tempAt(7, ts) : tempAt(index, ts); // 7 = a healthy chilled trailer
    readings.push({ ts, temp_f: Math.round(temp * 100) / 100, door_open: false });
  }
  return { trailer_id: trailerId, minutes, readings };
}
