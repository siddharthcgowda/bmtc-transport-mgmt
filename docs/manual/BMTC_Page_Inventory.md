# BMTC TTMC Transport Management System — Page Inventory

Every web page of the application, as defined by the router in `frontend/src/App.tsx`, with its interface, whether a login is needed, the web API endpoints it calls, and the section of the [User & Administrator Manual](BMTC_User_Administrator_Manual.pdf) that documents it.

- **Passenger** pages sit inside `PublicLayout`. They need no login.
- **Admin** pages sit inside `RequireAdmin` + `AdminLayout`, except the login page. The server also checks every `/api/admin/*` call (`@admin_required`: an active account with the ADMIN role).

## Passenger interface (8 pages)

| # | Route path | Page (component) | Auth | API endpoints used | Manual section |
|---|---|---|---|---|---|
| 1 | `/` | Home (`HomePage`) | None | none | 1 |
| 2 | `/routes` | Routes list (`RoutesPage`) | None | `GET /api/public/routes` | 2 |
| 3 | `/routes/:routeNo` | Route details: Stops, Timetable, Typical crowding tabs (`RouteDetailPage`) | None | `GET /api/public/routes/<no>`, `GET …/timetable`, `GET …/crowding` | 3 |
| 4 | `/search` | Plan a journey (`SearchPage`) | None | `GET /api/public/stops`, `GET /api/public/search` | 4 |
| 5 | `/fare` | Fare quote (`FarePage`) | None | `GET /api/public/routes`, `GET /api/public/routes/<no>`, `GET /api/public/fare` | 5 |
| 6 | `/complaints/new` | Complaint or feedback (`ComplaintFormPage`) | None | `GET /api/public/routes`, `POST /api/public/complaints` | 6 |
| 7 | `/complaints/track` and `/complaints/track/:code` | Track a complaint (`TrackComplaintPage`); both paths open the same page | None | `GET /api/public/complaints/<code>` | 7 |
| 8 | `*` (any unknown path outside `/admin`) | Page not found (`NotFoundPage`) | None | none | 8 |

## Administrator interface (12 pages)

| # | Route path | Page (component) | Auth | API endpoints used | Manual section |
|---|---|---|---|---|---|
| 9 | `/admin/login` | Administrator login (`LoginPage`) | None (sign-in page) | `POST /api/auth/login`, `GET /api/auth/me`, `POST /api/auth/logout` (from the top bar) | 9 |
| 10 | `/admin` | Dashboard (`DashboardPage`) | Admin | `GET /api/admin/dashboard` | 10 |
| 11 | `/admin/fleet` | Fleet status (`FleetPage`) | Admin | `GET /api/admin/fleet` | 11 |
| 12 | `/admin/allocations` | Allocations (`AllocationsPage`) | Admin | `GET /api/admin/allocations`, `GET /api/admin/fleet`, `GET /api/public/routes`, `PUT` / `DELETE /api/admin/allocations/<date>/<bus>`, `POST /api/admin/allocations/<date>/swap` | 12 |
| 13 | `/admin/history` | Allocation history (`HistoryPage`) | Admin | `GET /api/admin/allocation-history` | 13 |
| 14 | `/admin/maintenance` | Maintenance and bus lifecycle (`MaintenancePage`) | Admin | `GET /api/admin/buses`, `GET` / `POST /api/admin/maintenance`, `PATCH /api/admin/buses/<id>` | 14 |
| 15 | `/admin/demand` | Demand & crowding (`DemandPage`) | Admin | `GET /api/admin/demand`, `GET /api/admin/overcrowding`, `GET /api/public/routes` | 15 |
| 16 | `/admin/models` | ML models (`ModelsPage`) | Admin | `GET /api/admin/ml/models`, `GET /api/admin/ml/runs/latest`, `GET` / `POST /api/admin/ml/forecasts` | 16 |
| 17 | `/admin/recommendations` | Recommendations list and Generate form (`RecommendationsPage`) | Admin | `GET` / `POST /api/admin/recommendations` | 17 |
| 18 | `/admin/recommendations/:id` | Recommendation details and approval (`RecommendationDetailPage`) | Admin | `GET /api/admin/recommendations/<id>`, `PATCH` / `DELETE …/lines/<bus>`, `POST …/approve`, `POST …/reject`, `GET /api/admin/fleet`, `GET /api/public/routes` | 18 |
| 19 | `/admin/complaints` | Complaints & feedback (`ComplaintsAdminPage`) | Admin | `GET /api/admin/complaints`, `GET` / `PATCH /api/admin/complaints/<code>`, `GET /api/public/routes` | 19 |
| 20 | `/admin/settings` | Policy & fare settings (`SettingsPage`) | Admin | `GET /api/admin/policy`, `PATCH /api/admin/policy/<service>`, `PATCH /api/admin/fare-slabs/<id>` | 20 |
| — | `/admin/*` (any unknown admin path) | No page: redirects to `/admin` (Dashboard) | Admin | — | 8 (note) |

## Dialogs inside pages (documented with their page)

| Dialog | Page | Manual section |
|---|---|---|
| Allocate a bus · Swap two buses · Remove allocation? | Allocations | 12 |
| Retire bus? / Reactivate bus? | Maintenance | 14 |
| Approve recommendation N? · Reject recommendation N? · Take out line | Recommendation details | 18 |
| Complaint details and status update | Complaints & feedback | 19 |

## Totals

- Passenger pages: **8**
- Administrator pages: **12**, including the login page
- Total: **20** pages. Each has its own section in Parts A and B of the manual.
- Not counted: `/api/health`, a server health check with no web page; and the command-line tools (data generator, ML training, optimizer, admin account creation), which are listed in Section 27 of the manual.
