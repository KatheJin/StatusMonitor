import { describe, it, expect, vi } from "vitest";
import { hourlyCost, localInput, qualityPeriod } from "./Quality";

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

it("uses the chosen connection and its own time bounds for every comparison", () => {
  const s = {id:"campus",start:900000,end:900500};
  expect(qualityPeriod(s)).toMatchObject({key:"campus", start:s.start, end:s.end, single:true});
  expect(qualityPeriod(s, 1)).toMatchObject({key:"campus", begin:19, finish:20, single:false});
  expect(qualityPeriod(s, 2)).toMatchObject({begin:20, finish:19});
  expect(qualityPeriod(s, 3)).toMatchObject({day:"weekend", begin:11, finish:12, start:s.end-604800});
});
