import { passwordProblem } from "./password";

describe("passwordProblem", () => {
  it("mirrors the backend rule", () => {
    expect(passwordProblem("short1")).toMatch(/8 characters/);
    expect(passwordProblem("onlyletters")).toMatch(/letter and one digit/);
    expect(passwordProblem("12345678")).toMatch(/letter and one digit/);
    expect(passwordProblem("goodpass1")).toBeNull();
  });
});
