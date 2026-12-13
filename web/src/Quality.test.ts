import { describe, it, expect, vi } from "vitest";
import { hourlyCost, localInput } from "./Quality";

vi.mock("./desktopData", () => ({ native: vi.fn(), request: vi.fn() }));

describe("quality consent", () => {
  it("includes every lane without scaling an indefinite grant", () => {
    expect(hourlyCost(2, "", "", false)).toBe(7200);
    expect(hourlyCost(1, "9.9.9.9", "https://example.org", true)).toBe(14520);
    expect(hourlyCost(5, "", "https://example.org", false)).toBe(5100);
  });
  it("round trips the operator's local time to a scheduled second", () => {
    expect(new Date(localInput(1797000000)).getTime()).toBe(1797000000000);
  });
});
