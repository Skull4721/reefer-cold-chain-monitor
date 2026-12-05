const STATUS_ORDER = { ALERT: 0, WARNING: 1, OFFLINE: 2, OK: 3 };

/** Most urgent trailers first, then by id. */
export function sortTrailers(trailers) {
  return [...trailers].sort(
    (a, b) =>
      (STATUS_ORDER[a.status] ?? 9) - (STATUS_ORDER[b.status] ?? 9) ||
      a.trailer_id.localeCompare(b.trailer_id),
  );
}

/** "45s ago", "12m ago", "3h ago" */
export function timeAgo(epochSeconds, nowSeconds = Date.now() / 1000) {
  const diff = Math.max(0, Math.round(nowSeconds - epochSeconds));
  if (diff < 60) return `${diff}s ago`;
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  return `${Math.floor(diff / 3600)}h ago`;
}

export function formatTemp(t) {
  return t === null || t === undefined ? "—" : `${t.toFixed(1)}°F`;
}
