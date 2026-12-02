import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Route, Routes } from "react-router";
import { AuthProvider } from "../auth/AuthContext";
import RequireAdmin from "../auth/RequireAdmin";
import LoginPage from "../pages/admin/LoginPage";
import RecommendationDetailPage from "../pages/admin/RecommendationDetailPage";
import RecommendationsPage from "../pages/admin/RecommendationsPage";
import AllocationsPage from "../pages/admin/AllocationsPage";
import ComplaintFormPage from "../pages/public/ComplaintFormPage";
import FarePage from "../pages/public/FarePage";
import RoutesPage from "../pages/public/RoutesPage";
import { apiError, mockFetch, renderAt } from "./utils";

afterEach(() => vi.unstubAllGlobals());

const ROUTES = {
  routes: [
    { route_id: 1, route_no: "375-D", service_type: "ORDINARY", service_name: "Ordinary", origin: "Banashankari Bus Station", destination: "Kengeri Bus Stand", distance_km: 12.42, round_trip_min: 67.3, stops: 23 },
    { route_id: 2, route_no: "V-500CA", service_type: "VAJRA", service_name: "Vajra", origin: "Banashankari Bus Station", destination: "ITPL", distance_km: 30, round_trip_min: 140, stops: 40 },
  ],
};

const stop = (direction: string, seq: number, name: string) => ({
  direction, stop_sequence: seq, stop_id: seq, stop_name: name, latitude: null, longitude: null, is_ttmc: seq === 1 ? 1 : 0, distance_from_origin_km: seq, scheduled_offset_min: seq * 2,
});
const ROUTE_DETAIL = {
  route: {
    ...ROUTES.routes[0], is_ac: 0, provenance: "verified", source_url: null, timetable_summary: [],
    stops: { FROM_TTMC: [stop("FROM_TTMC", 1, "Banashankari Bus Station"), stop("FROM_TTMC", 2, "Kadirenahalli Cross")], TO_TTMC: [] },
  },
};

describe("passenger pages", () => {
  it("route list shows routes from the API and filters them", async () => {
    mockFetch({ "GET /public/routes": ROUTES });
    renderAt(<RoutesPage />, { path: "/routes", route: "/routes" });
    expect(await screen.findByText("375-D")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Filter routes"), "itpl");
    expect(screen.queryByText("375-D")).not.toBeInTheDocument();
    expect(screen.getByText("V-500CA")).toBeInTheDocument();
  });

  it("fare page quotes a fare and labels it synthetic", async () => {
    const { calls } = mockFetch({
      "GET /public/routes": ROUTES,
      "GET /public/routes/375-D": ROUTE_DETAIL,
      "GET /public/fare": { fare: { route_no: "375-D", direction: "FROM_TTMC", board_at: "Banashankari Bus Station", alight_at: "Kadirenahalli Cross", stop_intervals: 1, fare_slab_id: 1, fare_inr: 10 }, note: "Illustrative synthetic stop-count fare (not BMTC fare rules)." },
    });
    renderAt(<FarePage />, { path: "/fare", route: "/fare?route=375-D&direction=FROM_TTMC&board=Banashankari%20Bus%20Station&alight=Kadirenahalli%20Cross" });
    const result = await screen.findByTestId("fare-result");
    expect(result).toHaveTextContent("₹10");
    expect(within(result).getByText("Synthetic fare")).toBeInTheDocument();
    expect(screen.getByTestId("fare-notice")).toBeInTheDocument();
    const fare = calls.find((c) => c.url.startsWith("/api/public/fare"))!;
    expect(fare.url).toContain("board=Banashankari+Bus+Station");
  });

  it("fare page shows the database message on 409", async () => {
    mockFetch({
      "GET /public/routes": ROUTES,
      "GET /public/routes/375-D": ROUTE_DETAIL,
      "GET /public/fare": apiError(409, "The destination stop must come after the boarding stop"),
    });
    renderAt(<FarePage />, { path: "/fare", route: "/fare?route=375-D&direction=FROM_TTMC&board=Kadirenahalli%20Cross&alight=Banashankari%20Bus%20Station" });
    expect(await screen.findByText("The destination stop must come after the boarding stop")).toBeInTheDocument();
    expect(screen.getByText("Rejected by a database rule")).toBeInTheDocument();
  });

  it("complaint form submits and shows the tracking code", async () => {
    const { calls } = mockFetch({
      "GET /public/routes": ROUTES,
      "POST /public/complaints": () => ({ status: 201, body: { tracking_code: "CMP-20261202-ABC123", status: "OPEN" } }),
    });
    renderAt(<ComplaintFormPage />, { path: "/c", route: "/c" });
    const submit = screen.getByRole("button", { name: "Submit" });
    expect(submit).toBeDisabled();
    await userEvent.click(screen.getByLabelText(/Category/));
    await userEvent.click(await screen.findByRole("option", { name: "Overcrowding" }));
    await userEvent.type(screen.getByLabelText(/Description/), "Too crowded in the morning peak");
    await userEvent.click(submit);
    expect(await screen.findByText("CMP-20261202-ABC123")).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST")!;
    expect(post.body).toEqual({ kind: "COMPLAINT", category: "OVERCROWDING", description: "Too crowded in the morning peak" });
  });
});

describe("admin authentication", () => {
  const admin = (
    <AuthProvider>
      <Routes>
        <Route path="login" element={<LoginPage />} />
        <Route element={<RequireAdmin />}>
          <Route index element={<div>secret dashboard</div>} />
        </Route>
      </Routes>
    </AuthProvider>
  );

  it("redirects to login without a session, and shows the API error for bad credentials", async () => {
    mockFetch({
      "GET /auth/me": apiError(401, "Authentication required", "unauthorized"),
      "POST /auth/login": apiError(401, "Invalid username or password", "invalid_credentials"),
    });
    renderAt(admin, { path: "/admin/*", route: "/admin" });
    expect(await screen.findByText("Administrator login")).toBeInTheDocument();
    expect(screen.queryByText("secret dashboard")).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/Username/), "alice");
    await userEvent.type(screen.getByLabelText(/Password/), "wrong");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Invalid username or password")).toBeInTheDocument();
  });

  it("logs in and opens the protected page", async () => {
    mockFetch({
      "GET /auth/me": apiError(401, "Authentication required", "unauthorized"),
      "POST /auth/login": { user: { user_id: 1, username: "alice", full_name: "Alice", role: "ADMIN" } },
    });
    renderAt(admin, { path: "/admin/*", route: "/admin" });
    await userEvent.type(await screen.findByLabelText(/Username/), "alice");
    await userEvent.type(screen.getByLabelText(/Password/), "a-long-password");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("secret dashboard")).toBeInTheDocument();
  });
});

const REC = {
  recommendation: {
    recommendation_id: 1, target_date: "2026-12-01", model_version_id: 3, algorithm: "RandomForestRegressor", status: "PENDING", reserve_fraction: 0,
    expected_standee_trips: 1518.1, min_service_shortfall: 0, buses_used: 2, changes_vs_current: 1, solver_status: "Optimal/Optimal", mongo_run_id: "r",
    created_by: null, created_at: "2026-12-02T08:19:05", reviewed_by: null, reviewed_at: null, review_note: null,
  },
  routes: [{ route_id: 1, route_no: "375-D", predicted_demand: 25227.8, min_service_buses: 1, current_buses: 1, recommended_buses: 2, current_standee_trips: 281.7, recommended_standee_trips: 90.1, min_service_shortfall: 0 }],
  lines: [
    { bus_id: 1, registration_no: "SYN-BUS-0001", route_id: 1, route_no: "375-D", is_admin_edit: 0 },
    { bus_id: 2, registration_no: "SYN-BUS-0002", route_id: 1, route_no: "375-D", is_admin_edit: 0 },
  ],
  explanation: { totals: { current_standee_trips: 281.7 }, what_if: [] },
};

describe("recommendations", () => {
  it("approval needs an explicit confirmation and shows a 409 rule message", async () => {
    const { calls } = mockFetch({
      "GET /admin/recommendations/1": REC,
      "GET /public/routes": ROUTES,
      "GET /admin/fleet": { date: "2026-12-01", buses: [] },
      "POST /admin/recommendations/1/approve": apiError(409, "Bus 2 is unavailable on 2026-12-01"),
    });
    renderAt(<RecommendationDetailPage />, { path: "/admin/recommendations/:id", route: "/admin/recommendations/1" });
    await userEvent.click(await screen.findByRole("button", { name: /Approve/ }));
    const dialog = await screen.findByRole("dialog");
    const confirm = within(dialog).getByRole("button", { name: "Approve and replace allocation" });
    expect(confirm).toBeDisabled();
    expect(calls.some((c) => c.url.endsWith("/approve"))).toBe(false);
    await userEvent.click(within(dialog).getByRole("checkbox"));
    await userEvent.click(confirm);
    expect(await within(dialog).findByText("Bus 2 is unavailable on 2026-12-01")).toBeInTheDocument();
    const approve = calls.filter((c) => c.url.endsWith("/approve"));
    expect(approve).toHaveLength(1);
    expect(approve[0].method).toBe("POST");
  });

  it("editing a line sends PATCH with the new route", async () => {
    const { calls } = mockFetch({
      "GET /admin/recommendations/1": REC,
      "GET /public/routes": ROUTES,
      "GET /admin/fleet": { date: "2026-12-01", buses: [] },
      "PATCH /admin/recommendations/1/lines/2": { ok: true },
    });
    renderAt(<RecommendationDetailPage />, { path: "/admin/recommendations/:id", route: "/admin/recommendations/1" });
    await userEvent.click(await screen.findByLabelText("Route for SYN-BUS-0002"));
    await userEvent.click(await screen.findByRole("option", { name: "V-500CA" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    expect(calls.find((c) => c.method === "PATCH")!.body).toEqual({ route_id: 2 });
  });

  it("generating calls only the recommendation endpoint (never an allocation endpoint)", async () => {
    const { calls } = mockFetch({
      "GET /admin/recommendations": { total: 0, page: 1, per_page: 25, recommendations: [] },
      "POST /admin/recommendations": () => ({ status: 201, body: { recommendation_id: 9, solver_status: "Optimal/Optimal", runtime_s: 0.5 } }),
    });
    renderAt(<RecommendationsPage />, { path: "/admin/recommendations", route: "/admin/recommendations" });
    await screen.findByText("No recommendations match.");
    const [target] = screen.getAllByLabelText(/Target date/);
    await userEvent.type(target, "2026-12-01");
    await userEvent.click(screen.getByRole("button", { name: "Generate" }));
    await screen.findByText("other page"); // navigated to the detail route
    const writes = calls.filter((c) => c.method !== "GET");
    expect(writes).toHaveLength(1);
    expect(writes[0].url).toBe("/api/admin/recommendations");
    expect(writes[0].body).toEqual({ target_date: "2026-12-01", reserve_fraction: 0, forecast: false });
    expect(calls.some((c) => c.url.includes("/allocations"))).toBe(false);
  });
});

describe("operated days and unavailable buses (Milestone 7 fixes)", () => {
  const fleetBus = (bus_id: number, availability: string) => ({
    bus_id, registration_no: `SYN-BUS-000${bus_id}`, model_name: "m", seating_capacity: 40, availability, reason: null, allocated_route_no: null, allocation_source: null,
  });

  it("a recommendation for an operated day cannot be approved", async () => {
    mockFetch({
      "GET /admin/recommendations/1": { ...REC, day_operated: true },
      "GET /public/routes": ROUTES,
      "GET /admin/fleet": { date: "2026-12-01", buses: [] },
    });
    renderAt(<RecommendationDetailPage />, { path: "/admin/recommendations/:id", route: "/admin/recommendations/1" });
    expect(await screen.findByTestId("rec-day-operated")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Approve/ })).toBeDisabled();
  });

  it("flags recommendation lines whose bus is no longer available", async () => {
    mockFetch({
      "GET /admin/recommendations/1": REC,
      "GET /public/routes": ROUTES,
      "GET /admin/fleet": { date: "2026-12-01", buses: [fleetBus(1, "AVAILABLE"), fleetBus(2, "BREAKDOWN")] },
    });
    renderAt(<RecommendationDetailPage />, { path: "/admin/recommendations/:id", route: "/admin/recommendations/1" });
    expect(await screen.findByTestId("rec-unavailable")).toHaveTextContent("SYN-BUS-0002: Breakdown");
    expect(screen.getByRole("button", { name: /Approve/ })).toBeEnabled();
  });

  it("allocations of an operated day are read-only", async () => {
    mockFetch({
      "GET /admin/allocations": {
        date: "2026-11-20", day_operated: true, by_route: [{ route_no: "375-D", buses: 1, min_buses: 1 }],
        allocations: [{ bus_id: 1, registration_no: "SYN-BUS-0001", route_id: 1, route_no: "375-D", source: "MANUAL", recommendation_id: null, assigned_by: null, assigned_at: null }],
      },
      "GET /admin/fleet": { date: "2026-11-20", buses: [fleetBus(1, "AVAILABLE")] },
      "GET /public/routes": ROUTES,
    });
    renderAt(<AllocationsPage />, { path: "/admin/allocations", route: "/admin/allocations?date=2026-11-20" });
    expect(await screen.findByTestId("day-operated")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Allocate bus" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Remove SYN-BUS-0001" })).toBeDisabled();
  });
});
