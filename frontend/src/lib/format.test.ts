import { describe, expect, it } from "vitest";
import { addDays, directionLabel, fmtDate, fmtInr, fmtInt, fmtNum, fmtPct, humanize, isIsoDate } from "./format";

describe("format helpers", () => {
  it("formats numbers with Indian grouping and handles nulls", () => {
    expect(fmtInt(211302)).toBe("2,11,302");
    expect(fmtInt(null)).toBe("—");
    expect(fmtNum(1518.14)).toBe("1,518.1");
    expect(fmtNum(undefined)).toBe("—");
  });
  it("formats shares, fares and codes", () => {
    expect(fmtPct(0.126)).toBe("12.6 %");
    expect(fmtInr(10)).toBe("₹10");
    expect(fmtInr(12.5)).toBe("₹12.50");
    expect(humanize("IN_PROGRESS")).toBe("In progress");
    expect(directionLabel("TO_TTMC")).toBe("To Banashankari TTMC");
  });
  it("formats and shifts dates without time-zone drift", () => {
    expect(fmtDate("2026-12-01")).toBe("1 Dec 2026");
    expect(addDays("2026-11-30", 1)).toBe("2026-12-01");
    expect(addDays("2026-03-01", -1)).toBe("2026-02-28");
    expect(isIsoDate("2026-12-01")).toBe(true);
    expect(isIsoDate("01/12/2026")).toBe(false);
  });
});
