import { MAX_FILE_MB, partitionFiles } from "./uploads";

const file = (name: string, size = 10) => {
  const f = new File(["x"], name);
  Object.defineProperty(f, "size", { value: size });
  return f;
};

describe("partitionFiles", () => {
  it("rejects unsupported, empty and oversized files", () => {
    const { accepted, rejected } = partitionFiles([
      file("a.pdf"),
      file("b.exe"),
      file("c.md", 0),
      file("d.docx", (MAX_FILE_MB + 1) * 1024 * 1024),
      file("E.PPTX"),
    ]);
    expect(accepted.map((f) => f.name)).toEqual(["a.pdf", "E.PPTX"]);
    expect(rejected.map((r) => r.name)).toEqual(["b.exe", "c.md", "d.docx"]);
  });
});
