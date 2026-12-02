import AddIcon from "@mui/icons-material/Add";
import DeleteIcon from "@mui/icons-material/Delete";
import SwapHorizIcon from "@mui/icons-material/SwapHoriz";
import {
  Alert,
  Autocomplete,
  Button,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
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
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import { ApiError } from "../../api/client";
import { adminApi, publicApi } from "../../api/endpoints";
import type { Allocation, FleetBus, RouteSummary } from "../../api/types";
import ConfirmDialog from "../../components/ConfirmDialog";
import { SyntheticChip } from "../../components/DataNotice";
import DateInput from "../../components/DateInput";
import ErrorAlert from "../../components/ErrorAlert";
import Loading from "../../components/Loading";
import PageHeader from "../../components/PageHeader";
import { useAdminDate } from "../../components/useAdminDate";
import { fmtDate, humanize } from "../../lib/format";
import { toApiError, useAsync } from "../../lib/useAsync";

export default function AllocationsPage() {
  const [date, setDate] = useAdminDate();
  const alloc = useAsync(() => adminApi.allocations(date || undefined), [date]);
  const day = alloc.data?.date ?? "";
  const fleet = useAsync(() => adminApi.fleet(day), [day], Boolean(day));
  const routes = useAsync(() => publicApi.routes(), []);
  const [err, setErr] = useState<ApiError | null>(null);
  const [toast, setToast] = useState("");
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState<Allocation | null>(null);
  const [adding, setAdding] = useState(false);
  const [swapping, setSwapping] = useState(false);

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    setErr(null);
    try {
      await fn();
      setToast(ok);
      alloc.reload();
      fleet.reload();
      return true;
    } catch (e) {
      setErr(toApiError(e));
      return false;
    } finally {
      setBusy(false);
    }
  };

  const routeList = routes.data?.routes ?? [];
  const allocations = alloc.data?.allocations ?? [];
  const operated = Boolean(alloc.data?.day_operated);
  const availability = useMemo(() => new Map((fleet.data?.buses ?? []).map((b) => [b.bus_id, b.availability])), [fleet.data]);
  const unavailable = allocations.filter((a) => (availability.get(a.bus_id) ?? "AVAILABLE") !== "AVAILABLE");

  return (
    <>
      <PageHeader
        title="Allocations"
        subtitle={day ? `Official bus-to-route allocation for ${fmtDate(day)}. Manual changes are checked by database triggers and recorded in the allocation history.` : undefined}
        chips={<SyntheticChip />}
        actions={
          <>
            <DateInput value={date || day} onChange={setDate} />
            <Button startIcon={<AddIcon />} variant="contained" onClick={() => setAdding(true)} disabled={!day || operated}>
              Allocate bus
            </Button>
            <Button startIcon={<SwapHorizIcon />} variant="outlined" onClick={() => setSwapping(true)} disabled={!day || operated || allocations.length < 2}>
              Swap buses
            </Button>
            <Button component={Link} to={`/admin/history?date=${day}`} disabled={!day}>
              History
            </Button>
          </>
        }
      />
      <ErrorAlert error={alloc.error ?? routes.error} />
      {operated && (
        <Alert severity="info" sx={{ mb: 2 }} data-testid="day-operated">
          Trips have already operated on {fmtDate(day)}. This allocation is a historical record; the database refuses changes to it.
        </Alert>
      )}
      {!operated && unavailable.length > 0 && (
        <Alert severity="warning" sx={{ mb: 2 }} data-testid="unavailable-allocated">
          {unavailable.length} allocated bus{unavailable.length === 1 ? " is" : "es are"} no longer available on {fmtDate(day)} (
          {unavailable.map((a) => `${a.registration_no}: ${humanize(availability.get(a.bus_id))}`).join(", ")}). Move or remove{" "}
          {unavailable.length === 1 ? "it" : "them"}.
        </Alert>
      )}
      <ErrorAlert error={err} onClose={() => setErr(null)} />
      {alloc.loading && !alloc.data ? (
        <Loading />
      ) : (
        alloc.data && (
          <Grid container spacing={2}>
            <Grid size={{ xs: 12, md: 4 }}>
              <Paper variant="outlined">
                <Typography variant="subtitle1" sx={{ p: 1.5, pb: 0 }}>
                  Buses per route vs minimum service
                </Typography>
                <Table size="small" aria-label="Buses per route">
                  <TableHead>
                    <TableRow>
                      <TableCell>Route</TableCell>
                      <TableCell align="right">Buses</TableCell>
                      <TableCell align="right">Minimum</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {alloc.data.by_route.map((r) => (
                      <TableRow key={r.route_no} sx={r.buses < r.min_buses ? { bgcolor: "#fdecea" } : undefined}>
                        <TableCell>{r.route_no}</TableCell>
                        <TableCell align="right">{r.buses}</TableCell>
                        <TableCell align="right">
                          {r.min_buses}
                          {r.buses < r.min_buses && <Chip size="small" color="error" label="below" sx={{ ml: 1 }} />}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </Paper>
            </Grid>
            <Grid size={{ xs: 12, md: 8 }}>
              {allocations.length === 0 && <Alert severity="info">No buses are allocated on this day yet.</Alert>}
              <TableContainer component={Paper} variant="outlined" sx={{ maxHeight: "72vh" }}>
                <Table size="small" stickyHeader aria-label="Allocations">
                  <TableHead>
                    <TableRow>
                      <TableCell>Bus</TableCell>
                      <TableCell>Route</TableCell>
                      <TableCell>Source</TableCell>
                      <TableCell>Change route</TableCell>
                      <TableCell />
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {allocations.map((a) => (
                      <TableRow key={a.bus_id}>
                        <TableCell>
                          {a.registration_no} <Typography variant="caption">#{a.bus_id}</Typography>
                          {(availability.get(a.bus_id) ?? "AVAILABLE") !== "AVAILABLE" && (
                            <Chip size="small" color="error" label={humanize(availability.get(a.bus_id))} sx={{ ml: 1 }} />
                          )}
                        </TableCell>
                        <TableCell>
                          <strong>{a.route_no}</strong>
                        </TableCell>
                        <TableCell>
                          {humanize(a.source)}
                          {a.recommendation_id ? ` (rec. ${a.recommendation_id})` : ""}
                        </TableCell>
                        <TableCell>
                          <TextField
                            select
                            size="small"
                            value={a.route_id}
                            disabled={busy || operated}
                            onChange={(e) =>
                              void run(() => adminApi.setAllocation(day, a.bus_id, Number(e.target.value)), `Bus ${a.registration_no} moved`)
                            }
                            slotProps={{ select: { SelectDisplayProps: { "aria-label": `Route for ${a.registration_no}` } as React.HTMLAttributes<HTMLDivElement> } }}
                            sx={{ minWidth: 120 }}
                          >
                            {routeList.map((r) => (
                              <MenuItem key={r.route_id} value={r.route_id}>
                                {r.route_no}
                              </MenuItem>
                            ))}
                          </TextField>
                        </TableCell>
                        <TableCell>
                          <Tooltip title="Remove allocation">
                            <IconButton size="small" aria-label={`Remove ${a.registration_no}`} onClick={() => setRemoving(a)} disabled={busy || operated}>
                              <DeleteIcon fontSize="small" />
                            </IconButton>
                          </Tooltip>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>
            </Grid>
          </Grid>
        )
      )}

      <ConfirmDialog
        open={Boolean(removing)}
        title="Remove allocation?"
        confirmLabel="Remove"
        confirmColor="error"
        busy={busy}
        onCancel={() => setRemoving(null)}
        onConfirm={async () => {
          const a = removing!;
          await run(() => adminApi.removeAllocation(day, a.bus_id), `Allocation of ${a.registration_no} removed`);
          setRemoving(null);
        }}
      >
        Bus {removing?.registration_no} will no longer serve route {removing?.route_no} on {fmtDate(day)}. The database refuses this if the
        bus has already operated trips that day.
      </ConfirmDialog>

      <AllocateDialog
        open={adding}
        busy={busy}
        buses={fleet.data?.buses ?? []}
        routes={routeList}
        onClose={() => setAdding(false)}
        onSubmit={async (busId, routeId) => {
          if (await run(() => adminApi.setAllocation(day, busId, routeId), `Bus ${busId} allocated`)) setAdding(false);
        }}
        error={adding ? err : null}
      />
      <SwapDialog
        open={swapping}
        busy={busy}
        allocations={allocations}
        onClose={() => setSwapping(false)}
        onSubmit={async (a, b) => {
          if (await run(() => adminApi.swap(day, a, b), "Buses swapped")) setSwapping(false);
        }}
        error={swapping ? err : null}
      />
      <Snackbar open={Boolean(toast)} autoHideDuration={3000} onClose={() => setToast("")} message={toast} />
    </>
  );
}

function busLabel(b: FleetBus) {
  return `${b.registration_no} (#${b.bus_id}) — ${humanize(b.availability)}${b.allocated_route_no ? `, on ${b.allocated_route_no}` : ""}`;
}

function AllocateDialog({
  open,
  busy,
  buses,
  routes,
  onClose,
  onSubmit,
  error,
}: {
  open: boolean;
  busy: boolean;
  buses: FleetBus[];
  routes: RouteSummary[];
  onClose: () => void;
  onSubmit: (busId: number, routeId: number) => void;
  error: ApiError | null;
}) {
  const [bus, setBus] = useState<FleetBus | null>(null);
  const [routeId, setRouteId] = useState<number | "">("");
  useEffect(() => {
    if (open) {
      setBus(null);
      setRouteId("");
    }
  }, [open]);
  const sorted = useMemo(
    () => [...buses].sort((a, b) => Number(Boolean(a.allocated_route_no)) - Number(Boolean(b.allocated_route_no)) || a.bus_id - b.bus_id),
    [buses],
  );
  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>Allocate a bus</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          <Autocomplete
            options={sorted}
            value={bus}
            onChange={(_, v) => setBus(v)}
            getOptionLabel={busLabel}
            renderInput={(p) => <TextField {...p} label="Bus" size="small" />}
          />
          <TextField select size="small" label="Route" value={routeId} onChange={(e) => setRouteId(Number(e.target.value))}>
            {routes.map((r) => (
              <MenuItem key={r.route_id} value={r.route_id}>
                {r.route_no} — {r.destination}
              </MenuItem>
            ))}
          </TextField>
          <Typography variant="caption" color="text.secondary">
            Unavailable buses are listed too: the database trigger will refuse them and the message is shown here.
          </Typography>
          <ErrorAlert error={error} />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={!bus || routeId === "" || busy} onClick={() => bus && routeId !== "" && onSubmit(bus.bus_id, routeId)}>
          Allocate
        </Button>
      </DialogActions>
    </Dialog>
  );
}

function SwapDialog({
  open,
  busy,
  allocations,
  onClose,
  onSubmit,
  error,
}: {
  open: boolean;
  busy: boolean;
  allocations: Allocation[];
  onClose: () => void;
  onSubmit: (a: number, b: number) => void;
  error: ApiError | null;
}) {
  const [a, setA] = useState<Allocation | null>(null);
  const [b, setB] = useState<Allocation | null>(null);
  useEffect(() => {
    if (open) {
      setA(null);
      setB(null);
    }
  }, [open]);
  const label = (x: Allocation) => `${x.registration_no} (#${x.bus_id}) on ${x.route_no}`;
  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>Swap two buses</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          <Typography variant="body2">The two buses exchange routes in one transaction (stored procedure sp_swap_buses).</Typography>
          <Autocomplete options={allocations} value={a} onChange={(_, v) => setA(v)} getOptionLabel={label} renderInput={(p) => <TextField {...p} label="Bus A" size="small" />} />
          <Autocomplete
            options={allocations.filter((x) => x.bus_id !== a?.bus_id)}
            value={b}
            onChange={(_, v) => setB(v)}
            getOptionLabel={label}
            renderInput={(p) => <TextField {...p} label="Bus B" size="small" />}
          />
          <ErrorAlert error={error} />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={!a || !b || busy} onClick={() => a && b && onSubmit(a.bus_id, b.bus_id)}>
          Swap
        </Button>
      </DialogActions>
    </Dialog>
  );
}
