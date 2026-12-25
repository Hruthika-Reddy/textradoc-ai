import { describe, expect, it } from "vitest";

import { formatClock, scoreLabel, scoreTone } from "./shared";

describe("practice helpers", () => {
  it("formats a countdown", () => {
    expect(formatClock(245)).toBe("4:05");
    expect(formatClock(0)).toBe("0:00");
    expect(formatClock(-3)).toBe("0:00");
  });
  it("grades scores", () => {
    expect(scoreTone(85)).toBe("text-success");
    expect(scoreTone(60)).toBe("text-amber-700 dark:text-amber-400");
    expect(scoreTone(20)).toBe("text-destructive");
    expect(scoreLabel(95)).toBe("Excellent!");
  });
});
