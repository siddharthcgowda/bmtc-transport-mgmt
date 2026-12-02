/** Response shapes of the Flask API (docs/API.md). Numbers from MySQL DECIMAL arrive as JSON numbers. */

export type Direction = "FROM_TTMC" | "TO_TTMC";
export type DayType = "WEEKDAY" | "SATURDAY" | "SUNDAY";

// ------------------------------------------------------------------ public
export interface RouteSummary {
  route_id: number;
  route_no: string;
  service_type: string;
  service_name: string;
  origin: string;
  destination: string;
  distance_km: number | null;
  round_trip_min: number | null;
  stops: number;
}

export interface RouteStop {
  direction: Direction;
  stop_sequence: number;
  stop_id: number;
  stop_name: string;
  latitude: number | null;
  longitude: number | null;
  is_ttmc: number | boolean;
  distance_from_origin_km: number | null;
  scheduled_offset_min: number | null;
}

export interface TimetableSummaryRow {
  direction: Direction;
  day_type: DayType;
  departures: number;
  first: string;
  last: string;
}

export interface RouteDetail extends Omit<RouteSummary, "stops"> {
  is_ac: number | boolean;
  provenance: string | null;
  source_url: string | null;
  stops: Record<Direction, RouteStop[]>;
  timetable_summary: TimetableSummaryRow[];
}

export interface Timetable {
  route_no: string;
  day_type: DayType;
  departures: Record<Direction, string[]>;
  note: string;
}

export interface CrowdingBand {
  band_code: string;
  direction: Direction;
  trips: number;
  share_with_standees: number | null;
  avg_peak_load: number | null;
  seats: number | null;
  level: string;
}

export interface Crowding {
  route_no: string;
  bands: CrowdingBand[];
  note: string;
}

export interface StopMatch {
  stop_name: string;
  routes: number;
}

export interface SearchOption {
  route_no: string;
  service_type: string;
  direction: Direction;
  board_at: string;
  alight_at: string;
  stop_intervals: number;
  distance_km: number | null;
  scheduled_minutes: number | null;
  fare_inr: number | null;
}

export interface SearchResult {
  from: string;
  to: string;
  options: SearchOption[];
}

export interface FareQuote {
  fare: {
    route_no: string;
    direction: Direction;
    board_at: string;
    alight_at: string;
    stop_intervals: number;
    fare_slab_id: number;
    fare_inr: number;
  };
  note: string;
}

export const COMPLAINT_CATEGORIES = [
  "OVERCROWDING",
  "DELAY",
  "SKIPPED_STOP",
  "STAFF_BEHAVIOUR",
  "BUS_CONDITION",
  "CLEANLINESS",
  "SAFETY",
  "FARE_TICKETING",
  "OTHER",
] as const;
export type ComplaintCategory = (typeof COMPLAINT_CATEGORIES)[number];
export const COMPLAINT_STATUSES = ["OPEN", "IN_PROGRESS", "RESOLVED", "REJECTED"] as const;
export type ComplaintStatus = (typeof COMPLAINT_STATUSES)[number];
export type ComplaintKind = "COMPLAINT" | "FEEDBACK";

export interface ComplaintIn {
  kind?: ComplaintKind;
  category: ComplaintCategory;
  description: string;
  route_no?: string;
  bus_registration?: string;
  incident_date?: string;
  rating?: number;
  contact?: { name?: string; phone?: string; email?: string };
}

export interface StatusEntry {
  status: ComplaintStatus;
  at: string;
  note?: string;
  by_user_id?: number;
}

export interface PublicComplaint {
  tracking_code: string;
  kind: ComplaintKind;
  category: ComplaintCategory;
  status: ComplaintStatus;
  created_at: string;
  updated_at: string;
  refs?: { route_no?: string };
  status_history: StatusEntry[];
}

export interface AdminComplaint extends PublicComplaint {
  description: string;
  data_origin: string;
  refs?: { route_id?: number; route_no?: string; bus_id?: number; stop_id?: number };
  incident_at?: string;
  rating?: number;
  details?: Record<string, unknown>;
  contact?: { name?: string; phone?: string; email?: string };
}

export interface ComplaintList {
  total: number;
  page: number;
  per_page: number;
  complaints: AdminComplaint[];
  summary: { status: ComplaintStatus; category: ComplaintCategory; count: number }[];
}

// ------------------------------------------------------------------ auth
export interface User {
  user_id: number;
  username: string;
  full_name: string;
  role: string;
  last_login_at?: string | null;
}

// ------------------------------------------------------------------ admin
export interface Dashboard {
  date: string;
  fleet: { availability: string; buses: number; allocated: number | null }[];
  demand: { passengers: number | null; trips: number | null; standee_trips: number | null; overcrowded_trips: number | null };
  most_crowded_routes: { route_no: string; total_boarded: number; standee_trips: number; overcrowded_trip_share: number | null }[];
  pending_recommendations: number;
  allocation_conflicts: number;
  complaints_by_status: Partial<Record<ComplaintStatus, number>>;
}

export interface FleetBus {
  bus_id: number;
  registration_no: string;
  model_name: string;
  seating_capacity: number;
  availability: string;
  reason: string | null;
  allocated_route_no: string | null;
  allocation_source: string | null;
}

export interface Fleet {
  date: string;
  buses: FleetBus[];
}

export interface Allocation {
  bus_id: number;
  registration_no: string;
  route_id: number;
  route_no: string;
  source: string;
  recommendation_id: number | null;
  assigned_by: number | null;
  assigned_at: string | null;
}

export interface Allocations {
  date: string;
  /** Trips have already operated on this day: the database refuses allocation changes. */
  day_operated: boolean;
  allocations: Allocation[];
  by_route: { route_no: string; buses: number; min_buses: number }[];
}

export interface HistoryRow {
  history_id: number;
  bus_id: number;
  action: string;
  old_route: string | null;
  new_route: string | null;
  source: string | null;
  changed_by: string | null;
  changed_at: string;
}

export interface DemandRow {
  route_no: string;
  cal_date: string;
  day_of_week: number | string;
  is_weekend: number | boolean;
  total_boarded: number;
  trips_operated: number;
  buses_allocated: number;
  standee_trips: number;
  overcrowded_trip_share: number | null;
}

export interface Overcrowding {
  from: string;
  to: string;
  routes: {
    route_no: string;
    passengers: number;
    trips: number;
    standee_trips: number;
    overcrowded_trips: number;
    overcrowded_share: number | null;
    avg_buses: number | null;
  }[];
  band_profile: { band_id: number; band_code: string; direction: Direction; avg_alpha: number | null; avg_demand_share: number | null }[];
}

export interface Bus {
  bus_id: number;
  registration_no: string;
  model_name: string;
  seating_capacity: number;
  rated_capacity: number;
  crush_capacity: number;
  commissioned_on: string | null;
  lifecycle: "ACTIVE" | "RETIRED";
}

export interface MaintenanceRecord {
  maintenance_id: number;
  bus_id: number;
  registration_no: string;
  maint_type: "SCHEDULED" | "BREAKDOWN";
  start_date: string;
  end_date: string;
  cost_inr: number | null;
  notes: string | null;
}

export interface MaintenanceIn {
  bus_id: number;
  maint_type: "SCHEDULED" | "BREAKDOWN";
  start_date: string;
  end_date: string;
  cost_inr?: number;
  notes?: string;
}

export interface Policy {
  service_policy: { service_type: string; display_name: string; max_headway_min: number; default_reserve_fraction: number; is_ac?: number | boolean; [k: string]: unknown }[];
  min_service: { route_no: string; service_type: string; cycle_min: number; max_headway_min: number; min_buses: number }[];
  bus_types: { bus_type_id: number; model_name: string; seating_capacity: number; rated_capacity: number; crush_capacity: number; [k: string]: unknown }[];
  fare_slabs: { fare_slab_id: number; min_intervals: number; max_intervals: number | null; fare_inr: number; [k: string]: unknown }[];
  time_bands: { band_id: number; band_code: string; start_time: string; end_time: string; [k: string]: unknown }[];
}

// ------------------------------------------------------------------ ML
export interface ModelVersion {
  model_version_id: number;
  algorithm: string;
  train_start: string | null;
  train_end: string | null;
  mae: number | null;
  rmse: number | null;
  wape: number | null;
  r2: number | null;
  artifact_path: string | null;
  mongo_run_id: string | null;
  created_at: string;
}

export interface MlRun {
  run_id: string;
  model_version_id: number;
  algorithm: string;
  features: string[] | null;
  hyperparameters: Record<string, unknown> | null;
  metrics: Record<string, unknown> | null;
  feature_importances: Record<string, number> | { feature: string; importance: number }[] | null;
  selection_rule: string | null;
  splits: Record<string, unknown> | null;
  created_at: string | null;
}

export interface ForecastRow {
  route_no: string;
  predicted_demand: number;
  lower_bound: number | null;
  upper_bound: number | null;
  actual: number | null;
}

export interface Forecasts {
  date: string;
  model_version_id: number;
  forecasts: ForecastRow[];
}

// ------------------------------------------------------------------ recommendations
export type RecStatus = "PENDING" | "APPROVED" | "REJECTED" | "SUPERSEDED";

export interface RecommendationSummary {
  recommendation_id: number;
  target_date: string;
  status: RecStatus;
  expected_standee_trips: number | null;
  buses_used: number | null;
  changes_vs_current: number | null;
  min_service_shortfall: number | null;
  created_at: string;
  reviewed_at: string | null;
}

export interface RecommendationHeader extends RecommendationSummary {
  model_version_id: number | null;
  algorithm: string | null;
  reserve_fraction: number | null;
  solver_status: string | null;
  mongo_run_id: string | null;
  created_by: string | null;
  reviewed_by: string | null;
  review_note: string | null;
}

export interface RecRouteRow {
  route_id: number;
  route_no: string;
  predicted_demand: number | null;
  min_service_buses: number;
  current_buses: number;
  recommended_buses: number;
  current_standee_trips: number | null;
  recommended_standee_trips: number | null;
  min_service_shortfall: number | null;
}

export interface RecLine {
  bus_id: number;
  registration_no: string;
  route_id: number;
  route_no: string;
  is_admin_edit: number | boolean;
}

export interface RecommendationDetail {
  recommendation: RecommendationHeader;
  /** Trips have already operated on the target date: approval would be refused. */
  day_operated: boolean;
  routes: RecRouteRow[];
  lines: RecLine[];
  explanation: Record<string, unknown> | null;
}

export interface GenerateResult {
  recommendation_id: number;
  totals?: Record<string, unknown>;
  solver_status: string;
  runtime_s: number;
  [k: string]: unknown;
}
