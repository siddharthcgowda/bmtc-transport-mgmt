import { Alert, Autocomplete, Button, MenuItem, Paper, Snackbar, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Typography } from "@mui/material";
import { useState, type FormEvent } from "react";
import { ApiError } from "../../api/client";
import { adminApi } from "../../api/endpoints";
import type { Bus, MaintenanceIn } from "../../api/types";
import ConfirmDialog from "../../components/ConfirmDialog";
import { SyntheticChip } from "../../components/DataNotice";
import DateInput from "../../components/DateInput";
import ErrorAlert from "../../components/ErrorAlert";
import Loading from "../../components/Loading";
import PageHeader from "../../components/PageHeader";
import StatusChip from "../../components/StatusChip";
import { fmtDate, fmtInr, humanize } from "../../lib/format";
import { toApiError, useAsync } from "../../lib/useAsync";

export default function MaintenancePage() {
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const list = useAsync(() => adminApi.maintenance({ from: from || undefined, to: to || undefined }), [from, to]);
  const buses = useAsync(() => adminApi.buses(), []);
  const [toast, setToast] = useState("");
  const [conflicts, setConflicts] = useState<{ cal_date: string; bus_id: number; route_no: string; conflict: string }[] | null>(null);
  const [lifecycleBus, setLifecycleBus] = useState<Bus | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirmLifecycle, setConfirmLifecycle] = useState(false);

  return (
    <>
      <PageHeader
        title="Maintenance"
        subtitle="A new record marks the bus unavailable for those days (database trigger). Allocations it makes stale are listed so you can fix them."
        chips={<SyntheticChip />}
      />
      <MaintenanceForm
        buses={buses.data?.buses ?? []}
        onSaved={(id, c) => {
          setToast(`Maintenance record ${id} saved`);
          setConflicts(c);
          list.reload();
        }}
      />
      {conflicts && conflicts.length > 0 && (
        <Alert severity="warning" sx={{ my: 2 }} onClose={() => setConflicts(null)}>
          This record conflicts with existing allocations — review them on the Allocations page:
          <ul style={{ margin: 0 }}>
            {conflicts.map((c, i) => (
              <li key={i}>
                {fmtDate(c.cal_date)}: bus #{c.bus_id} on route {c.route_no} — {c.conflict}
              </li>
            ))}
          </ul>
        </Alert>
      )}
      <Stack direction="row" spacing={2} alignItems="center" sx={{ my: 2 }}>
        <Typography variant="subtitle1">Records</Typography>
        <DateInput label="From" value={from} onChange={setFrom} />
        <DateInput label="To" value={to} onChange={setTo} />
        <Typography variant="caption" color="text.secondary">
          Default: the 28 days up to the latest operated day.
        </Typography>
      </Stack>
      <ErrorAlert error={list.error ?? buses.error} />
      {list.loading && !list.data ? (
        <Loading />
      ) : (
        <TableContainer component={Paper} variant="outlined" sx={{ maxHeight: "50vh", mb: 3 }}>
          <Table size="small" stickyHeader aria-label="Maintenance records">
            <TableHead>
              <TableRow>
                <TableCell>#</TableCell>
                <TableCell>Bus</TableCell>
                <TableCell>Type</TableCell>
                <TableCell>From</TableCell>
                <TableCell>To</TableCell>
                <TableCell align="right">Cost</TableCell>
                <TableCell>Notes</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {(list.data?.maintenance ?? []).map((m) => (
                <TableRow key={m.maintenance_id}>
                  <TableCell>{m.maintenance_id}</TableCell>
                  <TableCell>{m.registration_no}</TableCell>
                  <TableCell>
                    <StatusChip status={m.maint_type} />
                  </TableCell>
                  <TableCell>{fmtDate(m.start_date)}</TableCell>
                  <TableCell>{fmtDate(m.end_date)}</TableCell>
                  <TableCell align="right">{fmtInr(m.cost_inr)}</TableCell>
                  <TableCell>{m.notes}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}

      <Typography variant="subtitle1" gutterBottom>
        Bus lifecycle
      </Typography>
      <Paper variant="outlined" sx={{ p: 2 }}>
        <Stack direction="row" spacing={2} alignItems="center">
          <Autocomplete
            sx={{ minWidth: 320 }}
            options={buses.data?.buses ?? []}
            getOptionLabel={(b) => `${b.registration_no} (#${b.bus_id}) — ${humanize(b.lifecycle)}`}
            value={lifecycleBus}
            onChange={(_, v) => setLifecycleBus(v)}
            renderInput={(p) => <TextField {...p} size="small" label="Bus" />}
          />
          {lifecycleBus && <StatusChip status={lifecycleBus.lifecycle} />}
          <Button variant="outlined" disabled={!lifecycleBus} onClick={() => setConfirmLifecycle(true)} data-testid="lifecycle-toggle">
            {lifecycleBus?.lifecycle === "RETIRED" ? "Reactivate…" : "Retire…"}
          </Button>
        </Stack>
      </Paper>
      <ConfirmDialog
        open={confirmLifecycle && Boolean(lifecycleBus)}
        title={lifecycleBus?.lifecycle === "RETIRED" ? "Reactivate bus?" : "Retire bus?"}
        confirmLabel={lifecycleBus?.lifecycle === "RETIRED" ? "Reactivate" : "Retire"}
        confirmColor={lifecycleBus?.lifecycle === "RETIRED" ? "primary" : "error"}
        busy={busy}
        onCancel={() => {
          setConfirmLifecycle(false);
          setErr(null);
        }}
        onConfirm={async () => {
          if (!lifecycleBus) return;
          setBusy(true);
          setErr(null);
          const next = lifecycleBus.lifecycle === "RETIRED" ? "ACTIVE" : "RETIRED";
          try {
            await adminApi.updateBus(lifecycleBus.bus_id, next);
            setToast(`Bus ${lifecycleBus.registration_no} is now ${humanize(next).toLowerCase()}`);
            setLifecycleBus(null);
            setConfirmLifecycle(false);
            buses.reload();
          } catch (e) {
            setErr(toApiError(e));
          } finally {
            setBusy(false);
          }
        }}
      >
        {lifecycleBus?.lifecycle === "RETIRED"
          ? `Bus ${lifecycleBus?.registration_no} becomes part of the active fleet again.`
          : `Bus ${lifecycleBus?.registration_no} is taken out of the fleet. Database rules decide whether existing allocations allow this.`}
        <ErrorAlert error={err} />
      </ConfirmDialog>
      <Snackbar open={Boolean(toast)} autoHideDuration={3000} onClose={() => setToast("")} message={toast} />
    </>
  );
}

function MaintenanceForm({ buses, onSaved }: { buses: Bus[]; onSaved: (id: number, conflicts: { cal_date: string; bus_id: number; route_no: string; conflict: string }[]) => void }) {
  const [bus, setBus] = useState<Bus | null>(null);
  const [type, setType] = useState<MaintenanceIn["maint_type"]>("SCHEDULED");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [cost, setCost] = useState("");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!bus) return;
    setBusy(true);
    setErr(null);
    const body: MaintenanceIn = { bus_id: bus.bus_id, maint_type: type, start_date: start, end_date: end };
    if (cost) body.cost_inr = Number(cost);
    if (notes.trim()) body.notes = notes.trim();
    try {
      const r = await adminApi.addMaintenance(body);
      onSaved(r.maintenance_id, r.allocation_conflicts);
      setNotes("");
      setCost("");
    } catch (e2) {
      setErr(toApiError(e2));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Paper variant="outlined" component="form" onSubmit={submit} sx={{ p: 2 }} aria-label="Record maintenance">
      <Typography variant="subtitle1" gutterBottom>
        Record maintenance or a breakdown
      </Typography>
      <Stack direction={{ xs: "column", md: "row" }} spacing={2} flexWrap="wrap" useFlexGap>
        <Autocomplete
          sx={{ minWidth: 240 }}
          options={buses.filter((b) => b.lifecycle === "ACTIVE")}
          getOptionLabel={(b) => `${b.registration_no} (#${b.bus_id})`}
          value={bus}
          onChange={(_, v) => setBus(v)}
          renderInput={(p) => <TextField {...p} size="small" label="Bus" required />}
        />
        <TextField select size="small" label="Type" value={type} onChange={(e) => setType(e.target.value as MaintenanceIn["maint_type"])} sx={{ minWidth: 150 }}>
          <MenuItem value="SCHEDULED">Scheduled</MenuItem>
          <MenuItem value="BREAKDOWN">Breakdown</MenuItem>
        </TextField>
        <DateInput label="Start" value={start} onChange={setStart} />
        <DateInput label="End" value={end} onChange={setEnd} min={start || undefined} />
        <TextField size="small" type="number" label="Cost (₹, optional)" value={cost} onChange={(e) => setCost(e.target.value)} sx={{ width: 160 }} />
        <TextField size="small" label="Notes (optional)" value={notes} onChange={(e) => setNotes(e.target.value)} sx={{ flex: 1, minWidth: 200 }} />
        <Button type="submit" variant="contained" disabled={!bus || !start || !end || busy}>
          {busy ? "Saving…" : "Save"}
        </Button>
      </Stack>
      <ErrorAlert error={err} />
    </Paper>
  );
}
