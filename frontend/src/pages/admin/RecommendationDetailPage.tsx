import AddIcon from "@mui/icons-material/Add";
import CheckIcon from "@mui/icons-material/Check";
import CloseIcon from "@mui/icons-material/Close";
import DeleteIcon from "@mui/icons-material/Delete";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Alert,
  AlertTitle,
  Autocomplete,
  Button,
  Checkbox,
  Chip,
  FormControlLabel,
  IconButton,
  MenuItem,
  Paper,
  Snackbar,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Tooltip,
  Typography,
} from "@mui/material";
import Grid from "@mui/material/Grid2";
import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, Tooltip as RTooltip, XAxis, YAxis } from "recharts";
import { Link, useParams } from "react-router";
import { ApiError } from "../../api/client";
import { adminApi, publicApi } from "../../api/endpoints";
import type { FleetBus, RecLine, RecRouteRow } from "../../api/types";
import ChartCard from "../../components/ChartCard";
import ConfirmDialog from "../../components/ConfirmDialog";
import { SyntheticChip } from "../../components/DataNotice";
import ErrorAlert from "../../components/ErrorAlert";
import Loading from "../../components/Loading";
import PageHeader from "../../components/PageHeader";
import StatCard from "../../components/StatCard";
import StatusChip from "../../components/StatusChip";
import { AXIS, GRID, SERIES, legendText } from "../../lib/chartColors";
import { directionLabel, fmtDate, fmtDateTime, fmtInt, fmtNum, humanize } from "../../lib/format";
import { toApiError, useAsync } from "../../lib/useAsync";

/** Buses per route in the recommendation as it stands now (after any admin edits). */
export function busesPerRoute(lines: RecLine[]): Record<string, number> {
  const out: Record<string, number> = {};
  for (const l of lines) out[l.route_no] = (out[l.route_no] ?? 0) + 1;
  return out;
}

interface ExplRoute {
  route_no: string;
  marginal_benefit_next_bus?: number;
  current_buses?: number;
  recommended_buses?: number;
  bands?: { band_code: string; direction: string; expected_load: number; seat_trips: number; standee_trips: number }[];
}
interface Explanation {
  parameters?: Record<string, unknown>;
  solver?: Record<string, unknown>;
  totals?: Record<string, number>;
  what_if?: Record<string, unknown>[];
  routes?: ExplRoute[];
}

export default function RecommendationDetailPage() {
  const id = Number(useParams().id);
  const rec = useAsync(() => adminApi.recommendation(id), [id]);
  const target = rec.data?.recommendation.target_date ?? "";
  const routes = useAsync(() => publicApi.routes(), []);
  const fleet = useAsync(() => adminApi.fleet(target), [target], Boolean(target));
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState("");
  const [approveOpen, setApproveOpen] = useState(false);
  const [reviewed, setReviewed] = useState(false);
  const [rejectOpen, setRejectOpen] = useState(false);
  const [note, setNote] = useState("");
  const [removeLine, setRemoveLine] = useState<RecLine | null>(null);

  const h = rec.data?.recommendation;
  const pending = h?.status === "PENDING";
  const lines = rec.data?.lines ?? [];
  const now = useMemo(() => busesPerRoute(lines), [lines]);
  const expl = (rec.data?.explanation ?? null) as Explanation | null;
  const edited = lines.some((l) => Boolean(l.is_admin_edit));
  const operated = Boolean(rec.data?.day_operated);
  const availability = useMemo(() => new Map((fleet.data?.buses ?? []).map((b) => [b.bus_id, b.availability])), [fleet.data]);
  const unavailable = lines.filter((l) => (availability.get(l.bus_id) ?? "AVAILABLE") !== "AVAILABLE");

  const act = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    setErr(null);
    try {
      await fn();
      setToast(ok);
      rec.reload();
      return true;
    } catch (e) {
      setErr(toApiError(e));
      return false;
    } finally {
      setBusy(false);
    }
  };

  if (rec.loading && !rec.data) return <Loading />;
  if (!rec.data || !h) return <ErrorAlert error={rec.error} />;

  return (
    <>
      <PageHeader
        title={`Recommendation ${h.recommendation_id}`}
        subtitle={`For ${fmtDate(h.target_date)} · created ${fmtDateTime(h.created_at)}${h.created_by ? ` by ${h.created_by}` : " by the optimizer CLI"} · forecast model ${h.model_version_id ?? "—"} (${h.algorithm ?? "—"})`}
        chips={
          <>
            <StatusChip status={h.status} />
            <SyntheticChip />
          </>
        }
        actions={
          pending && (
            <>
              <Button
                variant="contained"
                color="success"
                startIcon={<CheckIcon />}
                disabled={operated}
                onClick={() => {
                  setReviewed(false);
                  setErr(null);
                  setApproveOpen(true);
                }}
              >
                Approve…
              </Button>
              <Button variant="outlined" color="error" startIcon={<CloseIcon />} onClick={() => setRejectOpen(true)}>
                Reject…
              </Button>
            </>
          )
        }
      />
      {!pending && (
        <Alert severity={h.status === "APPROVED" ? "success" : "info"} sx={{ mb: 2 }}>
          {humanize(h.status)}
          {h.reviewed_by ? ` by ${h.reviewed_by}` : ""} {h.reviewed_at ? `on ${fmtDateTime(h.reviewed_at)}` : ""}
          {h.review_note ? ` — “${h.review_note}”` : ""}. It can no longer be edited.
          {h.status === "APPROVED" && (
            <>
              {" "}
              <Link to={`/admin/allocations?date=${h.target_date}`}>View the official allocation</Link>
            </>
          )}
        </Alert>
      )}
      {pending && !operated && (
        <Alert severity="info" variant="outlined" sx={{ mb: 2 }}>
          This recommendation is advisory. The official allocation for {fmtDate(h.target_date)} changes only if you approve it.
        </Alert>
      )}
      {pending && operated && (
        <Alert severity="warning" sx={{ mb: 2 }} data-testid="rec-day-operated">
          Trips have already operated on {fmtDate(h.target_date)}, so this recommendation can only be compared, not approved. Reject it
          when you are done.
        </Alert>
      )}
      {pending && !operated && unavailable.length > 0 && (
        <Alert severity="warning" sx={{ mb: 2 }} data-testid="rec-unavailable">
          {unavailable.length} bus{unavailable.length === 1 ? " is" : "es are"} in this recommendation but no longer available on{" "}
          {fmtDate(h.target_date)} ({unavailable.map((l) => `${l.registration_no}: ${humanize(availability.get(l.bus_id))}`).join(", ")}).
          Approval will be refused until {unavailable.length === 1 ? "it is" : "they are"} taken out.
        </Alert>
      )}
      <ErrorAlert error={err} onClose={() => setErr(null)} />

      <Grid container spacing={2} sx={{ mb: 2 }}>
        <Grid size={{ xs: 6, md: 3 }}>
          <StatCard label="Expected standee-trips" value={fmtNum(h.expected_standee_trips)} hint={expl?.totals ? `current allocation: ${fmtNum(expl.totals.current_standee_trips)}` : undefined} />
        </Grid>
        <Grid size={{ xs: 6, md: 3 }}>
          <StatCard label="Buses used" value={fmtInt(h.buses_used)} hint={expl?.totals ? `${fmtInt(expl.totals.available_buses)} available, ${fmtInt(expl.totals.current_buses)} currently` : undefined} />
        </Grid>
        <Grid size={{ xs: 6, md: 3 }}>
          <StatCard label="Changes vs current" value={fmtInt(h.changes_vs_current)} hint={`now ${lines.length} lines${edited ? ", with admin edits" : ""}`} />
        </Grid>
        <Grid size={{ xs: 6, md: 3 }}>
          <StatCard label="Min-service shortfall" value={fmtInt(h.min_service_shortfall)} hint={`solver ${h.solver_status ?? "—"} · reserve ${fmtNum(Number(h.reserve_fraction ?? 0) * 100, 0)} %`} />
        </Grid>
      </Grid>

      <RouteComparison rows={rec.data.routes} now={now} edited={edited} />
      <ExplanationPanel expl={expl} />

      <Typography variant="h6" sx={{ mt: 3, mb: 1 }}>
        Bus lines ({lines.length})
      </Typography>
      {pending && (
        <AddLine
          fleet={fleet.data?.buses ?? []}
          lines={lines}
          routes={routes.data?.routes.map((r) => ({ id: r.route_id, no: r.route_no })) ?? []}
          busy={busy}
          onAdd={(busId, routeId) => act(() => adminApi.editLine(id, busId, routeId), `Bus ${busId} added`)}
        />
      )}
      <TableContainer component={Paper} variant="outlined" sx={{ maxHeight: "60vh" }}>
        <Table size="small" stickyHeader aria-label="Recommendation lines">
          <TableHead>
            <TableRow>
              <TableCell>Bus</TableCell>
              <TableCell>Route</TableCell>
              <TableCell>Edited</TableCell>
              {pending && <TableCell />}
            </TableRow>
          </TableHead>
          <TableBody>
            {lines.map((l) => (
              <TableRow key={l.bus_id}>
                <TableCell>
                  {l.registration_no} <Typography variant="caption">#{l.bus_id}</Typography>
                  {pending && (availability.get(l.bus_id) ?? "AVAILABLE") !== "AVAILABLE" && (
                    <Chip size="small" color="error" label={humanize(availability.get(l.bus_id))} sx={{ ml: 1 }} />
                  )}
                </TableCell>
                <TableCell>
                  {pending ? (
                    <TextField
                      select
                      size="small"
                      value={l.route_id}
                      disabled={busy}
                      onChange={(e) => void act(() => adminApi.editLine(id, l.bus_id, Number(e.target.value)), `Bus ${l.registration_no} moved`)}
                      slotProps={{ select: { SelectDisplayProps: { "aria-label": `Route for ${l.registration_no}` } as React.HTMLAttributes<HTMLDivElement> } }}
                      sx={{ minWidth: 120 }}
                    >
                      {(routes.data?.routes ?? []).map((r) => (
                        <MenuItem key={r.route_id} value={r.route_id}>
                          {r.route_no}
                        </MenuItem>
                      ))}
                    </TextField>
                  ) : (
                    l.route_no
                  )}
                </TableCell>
                <TableCell>{l.is_admin_edit ? <Chip size="small" label="admin edit" color="info" /> : ""}</TableCell>
                {pending && (
                  <TableCell>
                    <Tooltip title="Take out (bus stays in reserve)">
                      <IconButton size="small" aria-label={`Remove line ${l.registration_no}`} onClick={() => setRemoveLine(l)} disabled={busy}>
                        <DeleteIcon fontSize="small" />
                      </IconButton>
                    </Tooltip>
                  </TableCell>
                )}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>

      <ConfirmDialog
        open={approveOpen}
        title={`Approve recommendation ${h.recommendation_id}?`}
        confirmLabel="Approve and replace allocation"
        confirmColor="success"
        busy={busy}
        disabled={!reviewed}
        onCancel={() => setApproveOpen(false)}
        onConfirm={async () => {
          if (await act(() => adminApi.approve(id), `Recommendation ${id} approved; the official allocation was replaced`)) setApproveOpen(false);
        }}
      >
        <Typography gutterBottom>
          Approving <strong>replaces the official allocation for {fmtDate(h.target_date)}</strong> with these {lines.length} bus lines, in one
          database transaction (<code>sp_approve_recommendation</code>). If any rule fails — for example a bus has broken down since, or the day
          has already operated — nothing changes and the database message is shown.
        </Typography>
        <FormControlLabel
          control={<Checkbox checked={reviewed} onChange={(e) => setReviewed(e.target.checked)} />}
          label="I have reviewed the per-route comparison and the bus lines."
        />
        <ErrorAlert error={err} />
      </ConfirmDialog>

      <ConfirmDialog
        open={rejectOpen}
        title={`Reject recommendation ${h.recommendation_id}?`}
        confirmLabel="Reject"
        confirmColor="error"
        busy={busy}
        onCancel={() => setRejectOpen(false)}
        onConfirm={async () => {
          if (await act(() => adminApi.reject(id, note.trim() || undefined), `Recommendation ${id} rejected`)) setRejectOpen(false);
        }}
      >
        <Typography gutterBottom>The official allocation is not changed.</Typography>
        <TextField fullWidth label="Note (optional)" value={note} onChange={(e) => setNote(e.target.value)} slotProps={{ htmlInput: { maxLength: 255 } }} />
        <ErrorAlert error={err} />
      </ConfirmDialog>

      <ConfirmDialog
        open={Boolean(removeLine)}
        title="Take this bus out of the recommendation?"
        confirmLabel="Take out"
        busy={busy}
        onCancel={() => setRemoveLine(null)}
        onConfirm={async () => {
          const l = removeLine!;
          await act(() => adminApi.removeLine(id, l.bus_id), `Bus ${l.registration_no} taken out`);
          setRemoveLine(null);
        }}
      >
        Bus {removeLine?.registration_no} (now on {removeLine?.route_no}) stays in reserve on {fmtDate(h.target_date)}.
      </ConfirmDialog>
      <Snackbar open={Boolean(toast)} autoHideDuration={3500} onClose={() => setToast("")} message={toast} />
    </>
  );
}

function RouteComparison({ rows, now, edited }: { rows: RecRouteRow[]; now: Record<string, number>; edited: boolean }) {
  const chart = rows.map((r) => ({ route_no: r.route_no, current: Number(r.current_standee_trips ?? 0), recommended: Number(r.recommended_standee_trips ?? 0) }));
  return (
    <Grid container spacing={2}>
      <Grid size={{ xs: 12, lg: 5 }}>
        <ChartCard title="Expected standee-trips per route" height={460}>
          <BarChart data={chart} layout="vertical" margin={{ left: 10 }} barGap={2}>
            <CartesianGrid stroke={GRID} horizontal={false} />
            <XAxis type="number" tick={AXIS} />
            <YAxis type="category" dataKey="route_no" tick={AXIS} width={70} interval={0} />
            <RTooltip formatter={(v: number) => fmtNum(v)} />
            <Legend verticalAlign="top" formatter={legendText} />
            <Bar dataKey="current" name="Current allocation" fill={SERIES[1]} radius={[0, 4, 4, 0]} />
            <Bar dataKey="recommended" name="Recommended" fill={SERIES[0]} radius={[0, 4, 4, 0]} />
          </BarChart>
        </ChartCard>
      </Grid>
      <Grid size={{ xs: 12, lg: 7 }}>
        <TableContainer component={Paper} variant="outlined" sx={{ maxHeight: 520 }}>
          <Table size="small" stickyHeader aria-label="Per-route comparison">
            <TableHead>
              <TableRow>
                <TableCell>Route</TableCell>
                <TableCell align="right">Predicted demand</TableCell>
                <TableCell align="right">Min. buses</TableCell>
                <TableCell align="right">Current buses</TableCell>
                <TableCell align="right">Recommended</TableCell>
                <TableCell align="right">After edits</TableCell>
                <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>Standee-trips now → rec.</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {rows.map((r) => {
                const after = now[r.route_no] ?? 0;
                const diff = r.recommended_buses - r.current_buses;
                return (
                  <TableRow key={r.route_id}>
                    <TableCell>{r.route_no}</TableCell>
                    <TableCell align="right">{fmtInt(r.predicted_demand)}</TableCell>
                    <TableCell align="right">{r.min_service_buses}</TableCell>
                    <TableCell align="right">{r.current_buses}</TableCell>
                    <TableCell align="right">
                      {r.recommended_buses}{" "}
                      {diff !== 0 && <Typography component="span" variant="caption" color={diff > 0 ? "success.main" : "warning.main"}>({diff > 0 ? `+${diff}` : diff})</Typography>}
                    </TableCell>
                    <TableCell align="right" sx={after !== r.recommended_buses ? { fontWeight: 700, color: after < r.min_service_buses ? "error.main" : "info.main" } : undefined}>
                      {after}
                    </TableCell>
                    <TableCell align="right">
                      {fmtNum(r.current_standee_trips)} → {fmtNum(r.recommended_standee_trips)}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </TableContainer>
        {edited && (
          <Typography variant="caption" color="text.secondary">
            Standee-trip estimates are the optimizer's figures for its original proposal; “After edits” counts the current lines. Bold values differ
            from the optimizer; red is below minimum service.
          </Typography>
        )}
      </Grid>
    </Grid>
  );
}

function ExplanationPanel({ expl }: { expl: Explanation | null }) {
  if (!expl) return <Alert severity="info" sx={{ mt: 2 }}>No optimizer explanation stored (MongoDB document missing).</Alert>;
  const routes = expl.routes ?? [];
  return (
    <Accordion variant="outlined" sx={{ mt: 2 }} defaultExpanded={false}>
      <AccordionSummary expandIcon={<ExpandMoreIcon />}>
        <Typography variant="subtitle1">Optimizer explanation</Typography>
      </AccordionSummary>
      <AccordionDetails>
        <Grid container spacing={2}>
          <Grid size={{ xs: 12, md: 6 }}>
            <KeyValues title="Parameters" data={expl.parameters} />
            <KeyValues title="Solver" data={expl.solver} />
          </Grid>
          <Grid size={{ xs: 12, md: 6 }}>
            <KeyValues title="Totals" data={expl.totals} />
            {expl.what_if && expl.what_if.length > 0 && (
              <Alert severity="info" variant="outlined" sx={{ mt: 1 }}>
                <AlertTitle>What-if checks</AlertTitle>
                <ul style={{ margin: 0, paddingLeft: 18 }}>
                  {expl.what_if.map((w, i) => (
                    <li key={i}>
                      {String(w.scenario ?? "scenario")}:{" "}
                      {Object.entries(w)
                        .filter(([k]) => k !== "scenario")
                        .map(([k, v]) => `${humanize(k)} ${typeof v === "number" ? fmtNum(v) : String(v)}`)
                        .join(", ")}
                    </li>
                  ))}
                </ul>
              </Alert>
            )}
          </Grid>
          <Grid size={12}>
            <Typography variant="subtitle2" gutterBottom>
              Per route: marginal benefit of one more bus (standee-trips saved) and expected load by time band
            </Typography>
            {routes.map((r) => (
              <Accordion key={r.route_no} variant="outlined" disableGutters>
                <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                  <Typography variant="body2">
                    <strong>{r.route_no}</strong>: {r.current_buses} → {r.recommended_buses} buses · next bus would save {fmtNum(r.marginal_benefit_next_bus)} standee-trips
                  </Typography>
                </AccordionSummary>
                <AccordionDetails>
                  <Table size="small">
                    <TableHead>
                      <TableRow>
                        <TableCell>Band</TableCell>
                        <TableCell>Direction</TableCell>
                        <TableCell align="right">Expected load</TableCell>
                        <TableCell align="right">Seat-trips supplied</TableCell>
                        <TableCell align="right">Standee-trips</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {(r.bands ?? []).map((b) => (
                        <TableRow key={`${b.band_code}-${b.direction}`}>
                          <TableCell>{humanize(b.band_code)}</TableCell>
                          <TableCell>{directionLabel(b.direction)}</TableCell>
                          <TableCell align="right">{fmtNum(b.expected_load, 0)}</TableCell>
                          <TableCell align="right">{fmtNum(b.seat_trips, 0)}</TableCell>
                          <TableCell align="right">{fmtNum(b.standee_trips)}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </AccordionDetails>
              </Accordion>
            ))}
          </Grid>
        </Grid>
      </AccordionDetails>
    </Accordion>
  );
}

function KeyValues({ title, data }: { title: string; data?: Record<string, unknown> }) {
  if (!data) return null;
  return (
    <Paper variant="outlined" sx={{ mb: 1 }}>
      <Typography variant="subtitle2" sx={{ p: 1, pb: 0 }}>
        {title}
      </Typography>
      <Table size="small">
        <TableBody>
          {Object.entries(data).map(([k, v]) => (
            <TableRow key={k}>
              <TableCell sx={{ width: "45%" }}>{humanize(k)}</TableCell>
              <TableCell>{v === null || v === undefined ? "—" : typeof v === "number" ? fmtNum(v, Number.isInteger(v) ? 0 : 2) : String(v)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </Paper>
  );
}

function AddLine({
  fleet,
  lines,
  routes,
  busy,
  onAdd,
}: {
  fleet: FleetBus[];
  lines: RecLine[];
  routes: { id: number; no: string }[];
  busy: boolean;
  onAdd: (busId: number, routeId: number) => Promise<boolean>;
}) {
  const inRec = new Set(lines.map((l) => l.bus_id));
  const options = fleet.filter((b) => !inRec.has(b.bus_id));
  const [bus, setBus] = useState<FleetBus | null>(null);
  const [routeId, setRouteId] = useState<number | "">("");
  return (
    <Stack direction="row" spacing={2} sx={{ mb: 1 }} alignItems="center" flexWrap="wrap" useFlexGap>
      <Autocomplete
        sx={{ minWidth: 300 }}
        options={options}
        value={bus}
        onChange={(_, v) => setBus(v)}
        getOptionLabel={(b) => `${b.registration_no} (#${b.bus_id}) — ${humanize(b.availability)}`}
        renderInput={(p) => <TextField {...p} size="small" label={`Add a bus not in the recommendation (${options.length})`} />}
      />
      <TextField select size="small" label="Route" value={routeId} onChange={(e) => setRouteId(Number(e.target.value))} sx={{ minWidth: 120 }}>
        {routes.map((r) => (
          <MenuItem key={r.id} value={r.id}>
            {r.no}
          </MenuItem>
        ))}
      </TextField>
      <Button
        startIcon={<AddIcon />}
        variant="outlined"
        disabled={!bus || routeId === "" || busy}
        onClick={async () => {
          if (bus && routeId !== "" && (await onAdd(bus.bus_id, routeId))) {
            setBus(null);
            setRouteId("");
          }
        }}
      >
        Add line
      </Button>
    </Stack>
  );
}
