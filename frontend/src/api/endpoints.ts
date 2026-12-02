/** One function per REST endpoint used by the interface (docs/API.md). */
import { api } from "./client";
import type {
  AdminComplaint,
  Allocations,
  Bus,
  ComplaintIn,
  ComplaintList,
  ComplaintStatus,
  Crowding,
  Dashboard,
  DayType,
  DemandRow,
  Direction,
  FareQuote,
  Fleet,
  Forecasts,
  GenerateResult,
  HistoryRow,
  MaintenanceIn,
  MaintenanceRecord,
  MlRun,
  ModelVersion,
  Overcrowding,
  Policy,
  PublicComplaint,
  RecommendationDetail,
  RecommendationHeader,
  RecommendationSummary,
  RouteDetail,
  RouteSummary,
  SearchResult,
  StopMatch,
  Timetable,
  User,
} from "./types";

const enc = encodeURIComponent;

// ------------------------------------------------------------------ public
export const publicApi = {
  health: () => api.get<{ status: string }>("/health"),
  routes: () => api.get<{ routes: RouteSummary[] }>("/public/routes"),
  route: (routeNo: string) => api.get<{ route: RouteDetail }>(`/public/routes/${enc(routeNo)}`),
  timetable: (routeNo: string, dayType: DayType) =>
    api.get<Timetable>(`/public/routes/${enc(routeNo)}/timetable`, { day_type: dayType }),
  crowding: (routeNo: string) => api.get<Crowding>(`/public/routes/${enc(routeNo)}/crowding`),
  stops: (q: string) => api.get<{ stops: StopMatch[] }>("/public/stops", { q }),
  search: (from: string, to: string) => api.get<SearchResult>("/public/search", { from, to }),
  fare: (route: string, direction: Direction, board: string, alight: string) =>
    api.get<FareQuote>("/public/fare", { route, direction, board, alight }),
  submitComplaint: (body: ComplaintIn) => api.post<{ tracking_code: string; status: string }>("/public/complaints", body),
  trackComplaint: (code: string) => api.get<{ complaint: PublicComplaint }>(`/public/complaints/${enc(code.trim())}`),
};

// ------------------------------------------------------------------ auth
export const authApi = {
  login: (username: string, password: string) => api.post<{ user: User }>("/auth/login", { username, password }),
  logout: () => api.post<{ ok: boolean }>("/auth/logout"),
  me: () => api.get<{ user: User }>("/auth/me"),
};

// ------------------------------------------------------------------ admin
type Range = { from?: string; to?: string };

export const adminApi = {
  dashboard: (date?: string) => api.get<Dashboard>("/admin/dashboard", { date }),
  fleet: (date?: string) => api.get<Fleet>("/admin/fleet", { date }),
  allocations: (date?: string) => api.get<Allocations>("/admin/allocations", { date }),
  setAllocation: (date: string, busId: number, routeId: number) =>
    api.put<{ ok: boolean }>(`/admin/allocations/${enc(date)}/${busId}`, { route_id: routeId }),
  removeAllocation: (date: string, busId: number) => api.del<{ ok: boolean }>(`/admin/allocations/${enc(date)}/${busId}`),
  swap: (date: string, busA: number, busB: number) =>
    api.post<{ ok: boolean }>(`/admin/allocations/${enc(date)}/swap`, { bus_a: busA, bus_b: busB }),
  history: (date?: string) => api.get<{ date: string; history: HistoryRow[] }>("/admin/allocation-history", { date }),
  demand: (r: Range & { route_no?: string }) => api.get<{ from: string; to: string; rows: DemandRow[] }>("/admin/demand", r),
  overcrowding: (r: Range) => api.get<Overcrowding>("/admin/overcrowding", r),
  buses: () => api.get<{ buses: Bus[] }>("/admin/buses"),
  updateBus: (busId: number, lifecycle: Bus["lifecycle"]) => api.patch<{ ok: boolean }>(`/admin/buses/${busId}`, { lifecycle }),
  maintenance: (r: Range) => api.get<{ maintenance: MaintenanceRecord[] }>("/admin/maintenance", r),
  addMaintenance: (body: MaintenanceIn) =>
    api.post<{ maintenance_id: number; allocation_conflicts: { cal_date: string; bus_id: number; route_no: string; conflict: string }[] }>(
      "/admin/maintenance",
      body,
    ),
  policy: () => api.get<Policy>("/admin/policy"),
  updatePolicy: (serviceType: string, body: { max_headway_min?: number; default_reserve_fraction?: number }) =>
    api.patch<{ ok: boolean }>(`/admin/policy/${enc(serviceType)}`, body),
  updateFareSlab: (id: number, fare: number) => api.patch<{ ok: boolean }>(`/admin/fare-slabs/${id}`, { fare_inr: fare }),

  // ML
  models: () => api.get<{ models: ModelVersion[]; deployed_model_version_id: number | null }>("/admin/ml/models"),
  latestRun: () => api.get<{ run: MlRun }>("/admin/ml/runs/latest"),
  forecasts: (date?: string, modelVersionId?: number) =>
    api.get<Forecasts>("/admin/ml/forecasts", { date, model_version_id: modelVersionId }),
  runForecast: (targetDate: string) => api.post<{ date: string; forecasts: unknown[] }>("/admin/ml/forecasts", { target_date: targetDate }),

  // recommendations
  generateRecommendation: (body: { target_date: string; reserve_fraction?: number; forecast?: boolean }) =>
    api.post<GenerateResult>("/admin/recommendations", body),
  recommendations: (q: { status?: string; date?: string; page?: number; per_page?: number }) =>
    api.get<{ total: number; page: number; per_page: number; recommendations: RecommendationSummary[] }>("/admin/recommendations", q),
  recommendation: (id: number) => api.get<RecommendationDetail>(`/admin/recommendations/${id}`),
  editLine: (id: number, busId: number, routeId: number) =>
    api.patch<{ ok: boolean }>(`/admin/recommendations/${id}/lines/${busId}`, { route_id: routeId }),
  removeLine: (id: number, busId: number) => api.del<{ ok: boolean }>(`/admin/recommendations/${id}/lines/${busId}`),
  approve: (id: number) => api.post<{ recommendation: RecommendationHeader }>(`/admin/recommendations/${id}/approve`),
  reject: (id: number, note?: string) =>
    api.post<{ recommendation: RecommendationHeader }>(`/admin/recommendations/${id}/reject`, note ? { note } : {}),

  // complaints
  complaints: (q: { status?: string; category?: string; kind?: string; route_no?: string; data_origin?: string; page?: number; per_page?: number }) =>
    api.get<ComplaintList>("/admin/complaints", q),
  complaint: (code: string) => api.get<{ complaint: AdminComplaint }>(`/admin/complaints/${enc(code)}`),
  updateComplaint: (code: string, status: ComplaintStatus, note?: string) =>
    api.patch<{ complaint: AdminComplaint }>(`/admin/complaints/${enc(code)}`, note ? { status, note } : { status }),
};
