import { SSEParser } from "./sse";

describe("SSEParser", () => {
  it("parses events split across chunks", () => {
    const parser = new SSEParser();
    expect(parser.push("event: token\ndata: {\"te")).toEqual([]);
    expect(parser.push("xt\":\"Hi\"}\n\nevent: done\r\ndata: {}\r\n\r\n")).toEqual([
      { event: "token", data: '{"text":"Hi"}' },
      { event: "done", data: "{}" },
    ]);
  });

  it("ignores comments and joins multi-line data", () => {
    const parser = new SSEParser();
    expect(parser.push(": ping\n\ndata: a\ndata: b\n\n")).toEqual([{ event: "message", data: "a\nb" }]);
  });
});
