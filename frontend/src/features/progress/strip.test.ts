import { describe, expect, it } from "vitest";

import { studyStrip } from "./strip";

describe("studyStrip", () => {
  it("lists the last 14 days, oldest first, with activity marked", () => {
    const strip = studyStrip(["2026-12-12", "2026-12-01"], new Date("2026-12-12T10:00:00Z"));
    expect(strip).toHaveLength(14);
    expect(strip[0]?.date).toBe("2026-11-29");
    expect(strip[13]).toMatchObject({ date: "2026-12-12", active: true });
    expect(strip.filter((d) => d.active).map((d) => d.date)).toEqual(["2026-12-01", "2026-12-12"]);
  });
});
