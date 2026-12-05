import { describe, expect, it } from "vitest";
import { formatTemp, sortTrailers, timeAgo } from "./utils.js";

describe("sortTrailers", () => {
  it("puts alerts first, then warnings, offline, ok", () => {
    const sorted = sortTrailers([
      { trailer_id: "B", status: "OK" },
      { trailer_id: "C", status: "OFFLINE" },
      { trailer_id: "A", status: "ALERT" },
      { trailer_id: "D", status: "WARNING" },
    ]);
    expect(sorted.map((t) => t.status)).toEqual(["ALERT", "WARNING", "OFFLINE", "OK"]);
  });
});

describe("timeAgo", () => {
  it("formats seconds, minutes and hours", () => {
    expect(timeAgo(100, 130)).toBe("30s ago");
    expect(timeAgo(100, 100 + 12 * 60)).toBe("12m ago");
    expect(timeAgo(100, 100 + 3 * 3600)).toBe("3h ago");
  });
});

describe("formatTemp", () => {
  it("handles missing values", () => {
    expect(formatTemp(null)).toBe("—");
    expect(formatTemp(34.567)).toBe("34.6°F");
  });
});
