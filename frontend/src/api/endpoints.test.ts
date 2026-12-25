import { describe, expect, it } from "vitest";

import { filenameFromDisposition } from "./endpoints";

describe("filenameFromDisposition", () => {
  it("prefers the UTF-8 encoded name", () => {
    const header = `attachment; filename="chat.md"; filename*=UTF-8''%E0%B0%B8%E0%B0%B2%E0%B0%B9%E0%B0%BE.md`;
    expect(filenameFromDisposition(header, "x")).toBe("సలహా.md");
  });

  it("falls back to the plain name, then the default", () => {
    expect(filenameFromDisposition('attachment; filename="travel-policy.md"', "x")).toBe("travel-policy.md");
    expect(filenameFromDisposition(null, "chat.md")).toBe("chat.md");
  });

  it("ignores a malformed encoded name", () => {
    expect(filenameFromDisposition(`attachment; filename="a.md"; filename*=UTF-8''%E0%ZZ`, "x")).toBe("a.md");
  });
});
