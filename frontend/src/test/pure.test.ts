import { describe, expect, it } from "vitest";
import type { Crowding, DemandRow, RecLine, RouteSummary } from "../api/types";
import { dailyTotals } from "../pages/admin/DemandPage";
import { TRANSITIONS } from "../pages/admin/ComplaintsAdminPage";
import { forecastChartData, importances } from "../pages/admin/ModelsPage";
import { busesPerRoute } from "../pages/admin/RecommendationDetailPage";
import { buildComplaint } from "../pages/public/ComplaintFormPage";
import { crowdingChartData } from "../pages/public/RouteDetailPage";
import { filterRoutes } from "../pages/public/RoutesPage";

const route = (route_no: string, destination: string): RouteSummary => ({
  route_id: 1, route_no, service_type: "ORDINARY", service_name: "Ordinary", origin: "Banashankari Bus Station", destination, distance_km: 10, round_trip_min: 60, stops: 20,
});

describe("page helpers", () => {
  it("filters routes by number or place, case-insensitively", () => {
    const rs = [route("375-D", "Kengeri Bus Stand"), route("410-FA", "Yeshwanthapura")];
    expect(filterRoutes(rs, "kengeri").map((r) => r.route_no)).toEqual(["375-D"]);
    expect(filterRoutes(rs, " 410 ").map((r) => r.route_no)).toEqual(["410-FA"]);
    expect(filterRoutes(rs, "")).toHaveLength(2);
  });

  it("shapes crowding bands for the chart, one row per band in API order", () => {
    const c: Crowding = {
      route_no: "375-D", note: "",
      bands: [
        { band_code: "EARLY", direction: "FROM_TTMC", trips: 1, share_with_standees: 0.11, avg_peak_load: 27, seats: 40, level: "" },
        { band_code: "EARLY", direction: "TO_TTMC", trips: 1, share_with_standees: 0.023, avg_peak_load: 17, seats: 40, level: "" },
        { band_code: "AM_PEAK", direction: "TO_TTMC", trips: 1, share_with_standees: null, avg_peak_load: 20, seats: 40, level: "" },
      ],
    };
    expect(crowdingChartData(c)).toEqual([
      { band: "Early", FROM_TTMC: 11, TO_TTMC: 2.3 },
      { band: "AM peak", FROM_TTMC: 0, TO_TTMC: 0 },
    ]);
  });

  it("sums demand rows per day in date order", () => {
    const row = (cal_date: string, total_boarded: number, standee_trips: number) => ({ cal_date, total_boarded, standee_trips }) as DemandRow;
    expect(dailyTotals([row("2026-11-02", 10, 1), row("2026-11-01", 5, 2), row("2026-11-02", 7, 3)])).toEqual([
      { date: "2026-11-01", passengers: 5, standee_trips: 2 },
      { date: "2026-11-02", passengers: 17, standee_trips: 4 },
    ]);
  });

  it("counts buses per route in the current recommendation lines", () => {
    const l = (bus_id: number, route_no: string) => ({ bus_id, route_no }) as RecLine;
    expect(busesPerRoute([l(1, "12"), l(2, "12"), l(3, "13")])).toEqual({ "12": 2, "13": 1 });
  });

  it("builds a complaint body without empty optional fields", () => {
    const base = { kind: "COMPLAINT" as const, category: "DELAY" as const, description: "  Bus was 40 minutes late  ", routeNo: "", bus: "", incidentDate: "", rating: null, name: "", phone: "", email: "" };
    expect(buildComplaint(base)).toEqual({ kind: "COMPLAINT", category: "DELAY", description: "Bus was 40 minutes late" });
    expect(buildComplaint({ ...base, routeNo: "12", bus: "syn-bus-0001", rating: 2, email: "a@b.in" })).toEqual({
      kind: "COMPLAINT", category: "DELAY", description: "Bus was 40 minutes late", route_no: "12", bus_registration: "SYN-BUS-0001", rating: 2, contact: { email: "a@b.in" },
    });
  });

  it("normalises feature importances from either shape", () => {
    const run = (fi: unknown) => ({ feature_importances: fi }) as never;
    expect(importances(run({ a: 1, b: 3 }))).toEqual([{ feature: "b", importance: 3 }, { feature: "a", importance: 1 }]);
    expect(importances(run([{ feature: "x", importance: 2 }]))).toEqual([{ feature: "x", importance: 2 }]);
    expect(importances(undefined)).toEqual([]);
  });

  it("turns forecast bounds into error-bar offsets", () => {
    expect(forecastChartData([{ route_no: "12", predicted_demand: 100, lower_bound: 90, upper_bound: 130, actual: null }])).toEqual([
      { route_no: "12", predicted: 100, actual: null, range: [10, 30] },
    ]);
  });

  it("only offers the complaint transitions the API allows (D31)", () => {
    expect(TRANSITIONS.OPEN).toEqual(["IN_PROGRESS", "RESOLVED", "REJECTED"]);
    expect(TRANSITIONS.IN_PROGRESS).toEqual(["RESOLVED", "REJECTED"]);
    expect(TRANSITIONS.RESOLVED).toEqual([]);
  });
});
