import { describe, expect, it } from "vitest";
import { displaySections, numeric, pct, segments, staleSnapshot } from "./model";
import { languages, tr } from "./i18n";

describe("observed values", () => {
  it("expires a frozen snapshot even with browser refresh paused", () => {
    const at = "2026-01-01T00:00:00Z",
      now = Date.parse(at);
    expect(staleSnapshot("fresh", at, now + 359999)).toBe(false);
    expect(staleSnapshot("fresh", at, now + 360000)).toBe(true);
    expect(staleSnapshot("stale", at, now)).toBe(true);
    expect(staleSnapshot("unavailable", null, now)).toBe(false);
  });
  it("distinguishes missing values from measured zero", () => {
    expect(pct(null)).toBe("—");
    expect(pct(0)).toBe("0%");
    expect(numeric(0)).toBe("0");
  });
  it("breaks a series at missing, stale and unobserved minutes", () => {
    const p = (n: number, v: number | null, quality = "ok") => ({
      at: new Date(n * 60000).toISOString(),
      value: v,
      quality,
    });
    expect(
      segments(
        [
          p(0, 2),
          p(1, 3),
          p(2, null),
          p(3, 0),
          p(4, 7, "stale"),
          p(8, 4),
          p(11, 5),
        ],
        75000,
      ).map((a) => a.length),
    ).toEqual([2, 1, 1, 1]);
  });
  it("localizes the data and access vocabulary", () => {
    for (const key of [
      "missing",
      "stale",
      "unsupported",
      "notEnabled",
      "unscored",
      "mock",
      "limit",
      "gapNote",
      "availability",
    ]) {
      expect(new Set(languages.map((l) => tr(l, key))).size).toBe(3);
    }
  });
});

it("shows instructions once while preserving citations, counterevidence and archived text",()=>{
  const citation="K-RUNTIME@1#worker";
  const view={title:"r",origin:"test",introduction:[],sections:[
    {key:"checks",title:"Checks",lines:["Compare cycles ["+citation+"]","Counterevidence · E4","Source · manual"]},
    {key:"knowledge",title:"Knowledge",lines:["Counterevidence · E4","["+citation+"] Compare cycles","Source · manual"]}]};
  const result=displaySections(view);
  expect(result[0].lines).toEqual(["Compare cycles ["+citation+"]","Counterevidence · E4"]);
  expect(result[1].lines).toEqual(["Counterevidence · E4",citation,"Source · manual"]);
  expect(view.sections[0].lines).toHaveLength(3);
});
