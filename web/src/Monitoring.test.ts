import { describe, expect, it, vi } from "vitest";
import { monitoringSummary } from "./Monitoring";
import { languages } from "./i18n";

vi.mock("./desktopData", () => ({ native: vi.fn(), request: vi.fn() }));

describe("monitoring conclusions", () => {
  const missed = { verdict: "echoOnly", attempts: 120, replied: 0, ok: 120, errors: 0 };
  languages.forEach((lang, index) => {
    it(`keeps website availability ahead of echo evidence in ${lang}`, () => {
      const all = ["均未收到", "すべて無応答", "No ICMP"][index];
      const some = ["部分 ICMP", "一部の ICMP", "Some ICMP"][index];
      const full = monitoringSummary(lang, "public", missed);
      expect(full).toMatch(/HTTPS.*120.*ICMP/);
      expect(full).toContain(all);
      expect(full).not.toContain(some);
      const mixed = monitoringSummary(lang, "public", {
        ...missed, verdict: "mixed", replied: 2, ok: 117, errors: 3,
      });
      expect(mixed).toMatch(/HTTPS.*117.*3.*ICMP/);
      expect(mixed).toContain(some);
      expect(mixed).not.toContain(all);
      expect(monitoringSummary(lang, "public", {
        ...missed, verdict: "limited", attempts: 0,
      })).not.toContain("ICMP");
      for (const scope of ["loopback", "gateway"]) {
        const local = monitoringSummary(lang, scope, missed);
        expect(local).not.toContain("HTTPS");
        expect(local).toContain(all);
      }
    });
  });
});
