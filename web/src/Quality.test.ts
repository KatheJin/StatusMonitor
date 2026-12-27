import { describe, it, expect, vi } from "vitest";
import { evidenceInterval, hourlyCost, localInput, qualityPeriod } from "./Quality";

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

it("uses the full retained session by default, with explicit relative windows",()=>{
  const s={id:"fixture",start:10000,end:70000};
  expect(qualityPeriod(s)).toMatchObject({start:10000,end:70000,single:true});
  expect([4,5,7].map(i=>qualityPeriod(s,i).start)).toEqual([69100,66400,70000-604800]);
  const now=new Date(2026,4,6,11).getTime()/1000;
  expect(qualityPeriod(s,6,now)).toMatchObject({start:new Date(2026,4,6).getTime()/1000,end:now,single:false});
  expect(qualityPeriod({...s,end:4000000}).start).toBe(4000000-30*86400);
});

it("keeps the chosen seconds inside one closed session without widening the grant",()=>{
  const session={start:100.25,end:180.75};
  expect(evidenceInterval(session,100,181)).toEqual({start:100.25,end:180.75});
  expect(evidenceInterval(session,111,140)).toEqual({start:111,end:140});
  expect(evidenceInterval(session,0,100)).toBeNull();
  expect(evidenceInterval({...session,end:null},100,180)).toBeNull();
});
