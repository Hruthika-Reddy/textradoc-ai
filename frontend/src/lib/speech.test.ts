import { describe, expect, it } from "vitest";

import { speechLang, toSpeakable } from "./speech";

describe("toSpeakable", () => {
  it("drops citations, markdown syntax and links", () => {
    const text = "## Leave\n- Employees get **20 days** [1][2].\n- See [policy](https://x.test).";
    expect(toSpeakable(text)).toBe("Leave\nEmployees get 20 days.\nSee policy.");
  });

  it("reads tables as comma-separated cells", () => {
    const text = "| A | B |\n|---|---|\n| 1 | 2 |";
    expect(toSpeakable(text)).not.toContain("---");
    expect(toSpeakable(text)).toContain("1 , 2");
  });
});

describe("speechLang", () => {
  it("uses the answer's language, and the browser's own when unknown", () => {
    expect(speechLang("fr")).toBe("fr");
    expect(speechLang("ta")).toBe("ta");
    expect(speechLang(null)).toBe(navigator.language);
  });
});
