import { describe, expect, it } from "vitest";
import { dayTypeOf, groupByHour, nextDepartures, toMinutes } from "./time";

describe("timetable helpers", () => {
  const deps = ["05:15:00", "05:45:00", "06:05:00", "06:35:00", "23:30:00"];
  it("converts times to minutes", () => expect(toMinutes("06:35:00")).toBe(395));
  it("returns the next departures at or after now", () => {
    expect(nextDepartures(deps, new Date(2026, 11, 1, 5, 45), 2)).toEqual(["05:45:00", "06:05:00"]);
    expect(nextDepartures(deps, new Date(2026, 11, 1, 23, 40))).toEqual([]);
  });
  it("maps a date to the timetable day type", () => {
    expect(dayTypeOf(new Date(2026, 11, 1))).toBe("WEEKDAY"); // Tuesday
    expect(dayTypeOf(new Date(2026, 11, 5))).toBe("SATURDAY");
    expect(dayTypeOf(new Date(2026, 11, 6))).toBe("SUNDAY");
  });
  it("groups departures by hour", () => {
    expect(groupByHour(deps.slice(0, 4))).toEqual([
      ["05", ["15", "45"]],
      ["06", ["05", "35"]],
    ]);
  });
});
