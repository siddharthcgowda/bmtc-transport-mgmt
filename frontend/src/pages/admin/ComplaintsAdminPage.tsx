import {
  Button,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  MenuItem,
  Paper,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TablePagination,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { ApiError } from "../../api/client";
import { EMPTY_SELECT } from "../../lib/selectProps";
import { adminApi, publicApi } from "../../api/endpoints";
import { COMPLAINT_CATEGORIES, COMPLAINT_STATUSES, type ComplaintStatus } from "../../api/types";
import { SyntheticChip } from "../../components/DataNotice";
import ErrorAlert from "../../components/ErrorAlert";
import Loading from "../../components/Loading";
import PageHeader from "../../components/PageHeader";
import StatusChip from "../../components/StatusChip";
import { fmtDateTime, fmtInt, humanize } from "../../lib/format";
import { toApiError, useAsync } from "../../lib/useAsync";

/** Allowed status changes; mirrors the API workflow (D31) so the UI only offers valid moves. */
export const TRANSITIONS: Record<ComplaintStatus, ComplaintStatus[]> = {
  OPEN: ["IN_PROGRESS", "RESOLVED", "REJECTED"],
  IN_PROGRESS: ["RESOLVED", "REJECTED"],
  RESOLVED: [],
  REJECTED: [],
};

const FILTERS = ["status", "category", "kind", "route_no", "data_origin"] as const;

export default function ComplaintsAdminPage() {
  const [params, setParams] = useSearchParams();
  const f = Object.fromEntries(FILTERS.map((k) => [k, params.get(k) ?? ""])) as Record<(typeof FILTERS)[number], string>;
  const page = Number(params.get("page") ?? "1");
  const perPage = 25;
  const list = useAsync(
    () => adminApi.complaints({ ...Object.fromEntries(Object.entries(f).filter(([, v]) => v)), page, per_page: perPage }),
    [params.toString()],
  );
  const routes = useAsync(() => publicApi.routes(), []);
  const [open, setOpen] = useState<string | null>(null);

  const set = (k: string, v: string) => {
    const n = new URLSearchParams(params);
    if (v) n.set(k, v);
    else n.delete(k);
    if (k !== "page") n.delete("page");
    setParams(n, { replace: true });
  };

  const byStatus = useMemo(() => {
    const out: Record<string, number> = {};
    for (const s of list.data?.summary ?? []) out[s.status] = (out[s.status] ?? 0) + s.count;
    return out;
  }, [list.data]);

  return (
    <>
      <PageHeader
        title="Complaints & feedback"
        subtitle="Stored in MongoDB. Seeded complaints are synthetic; ones submitted through the passenger site are marked user_submitted."
        chips={<SyntheticChip label="Mostly synthetic" />}
      />
      <Stack direction="row" spacing={1.5} sx={{ mb: 2 }} flexWrap="wrap" useFlexGap>
        <Sel label="Status" value={f.status} onChange={(v) => set("status", v)} options={COMPLAINT_STATUSES as unknown as string[]} />
        <Sel label="Category" value={f.category} onChange={(v) => set("category", v)} options={COMPLAINT_CATEGORIES as unknown as string[]} />
        <Sel label="Kind" value={f.kind} onChange={(v) => set("kind", v)} options={["COMPLAINT", "FEEDBACK"]} />
        <Sel label="Route" value={f.route_no} onChange={(v) => set("route_no", v)} options={(routes.data?.routes ?? []).map((r) => r.route_no)} raw />
        <Sel label="Origin" value={f.data_origin} onChange={(v) => set("data_origin", v)} options={["synthetic", "user_submitted"]} raw />
      </Stack>
      {list.data && (
        <Stack direction="row" spacing={1} sx={{ mb: 1 }} alignItems="center">
          <Typography variant="body2">{fmtInt(list.data.total)} matching:</Typography>
          {Object.entries(byStatus).map(([s, n]) => (
            <Chip key={s} size="small" label={`${humanize(s)} ${fmtInt(n)}`} />
          ))}
        </Stack>
      )}
      <ErrorAlert error={list.error} />
      {list.loading && !list.data ? (
        <Loading />
      ) : (
        list.data && (
          <TableContainer component={Paper} variant="outlined">
            <Table size="small" aria-label="Complaints">
              <TableHead>
                <TableRow>
                  <TableCell>Tracking code</TableCell>
                  <TableCell>Submitted</TableCell>
                  <TableCell>Kind</TableCell>
                  <TableCell>Category</TableCell>
                  <TableCell>Route</TableCell>
                  <TableCell>Status</TableCell>
                  <TableCell>Origin</TableCell>
                  <TableCell>Description</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {list.data.complaints.map((c) => (
                  <TableRow key={c.tracking_code} hover sx={{ cursor: "pointer" }} onClick={() => setOpen(c.tracking_code)}>
                    <TableCell>
                      <Button size="small" onClick={() => setOpen(c.tracking_code)}>
                        {c.tracking_code}
                      </Button>
                    </TableCell>
                    <TableCell>{fmtDateTime(c.created_at)}</TableCell>
                    <TableCell>{humanize(c.kind)}</TableCell>
                    <TableCell>{humanize(c.category)}</TableCell>
                    <TableCell>{c.refs?.route_no ?? "—"}</TableCell>
                    <TableCell>
                      <StatusChip status={c.status} />
                    </TableCell>
                    <TableCell>{c.data_origin}</TableCell>
                    <TableCell sx={{ maxWidth: 320, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{c.description}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            <TablePagination
              component="div"
              count={list.data.total}
              page={page - 1}
              rowsPerPage={perPage}
              rowsPerPageOptions={[perPage]}
              onPageChange={(_, p) => set("page", String(p + 1))}
            />
          </TableContainer>
        )
      )}
      {open && <ComplaintDialog code={open} onClose={() => setOpen(null)} onChanged={list.reload} />}
    </>
  );
}

function Sel({ label, value, onChange, options, raw }: { label: string; value: string; onChange: (v: string) => void; options: string[]; raw?: boolean }) {
  return (
    <TextField select size="small" label={label} value={value} onChange={(e) => onChange(e.target.value)} sx={{ minWidth: 150 }} slotProps={EMPTY_SELECT}>
      <MenuItem value="">All</MenuItem>
      {options.map((o) => (
        <MenuItem key={o} value={o}>
          {raw ? o : humanize(o)}
        </MenuItem>
      ))}
    </TextField>
  );
}

function ComplaintDialog({ code, onClose, onChanged }: { code: string; onClose: () => void; onChanged: () => void }) {
  const doc = useAsync(() => adminApi.complaint(code), [code]);
  const [next, setNext] = useState<ComplaintStatus | "">("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const c = doc.data?.complaint;
  const allowed = c ? TRANSITIONS[c.status] : [];

  const save = async () => {
    if (!next) return;
    setBusy(true);
    setErr(null);
    try {
      await adminApi.updateComplaint(code, next, note.trim() || undefined);
      setNext("");
      setNote("");
      doc.reload();
      onChanged();
    } catch (e) {
      setErr(toApiError(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>
        {code} {c && <StatusChip status={c.status} />}
      </DialogTitle>
      <DialogContent dividers>
        <ErrorAlert error={doc.error} />
        {!c ? (
          <Loading />
        ) : (
          <Stack spacing={1.5}>
            <Typography variant="body2">
              {humanize(c.kind)} · {humanize(c.category)} · submitted {fmtDateTime(c.created_at)} · origin {c.data_origin}
            </Typography>
            <Paper variant="outlined" sx={{ p: 1.5, whiteSpace: "pre-wrap" }}>
              {c.description}
            </Paper>
            <Typography variant="body2">
              Route: {c.refs?.route_no ?? "—"} · bus id: {c.refs?.bus_id ?? "—"} · stop id: {c.refs?.stop_id ?? "—"} · incident: {fmtDateTime(c.incident_at)} · rating:{" "}
              {c.rating ?? "—"}
            </Typography>
            <Typography variant="body2">
              Contact: {c.contact ? [c.contact.name, c.contact.phone, c.contact.email].filter(Boolean).join(" · ") || "—" : "—"}
            </Typography>
            <Typography variant="subtitle2">Status history</Typography>
            <Table size="small">
              <TableBody>
                {c.status_history.map((h, i) => (
                  <TableRow key={i}>
                    <TableCell>{fmtDateTime(h.at)}</TableCell>
                    <TableCell>
                      <StatusChip status={h.status} />
                    </TableCell>
                    <TableCell>{h.by_user_id ? `admin #${h.by_user_id}` : ""}</TableCell>
                    <TableCell>{h.note ?? ""}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            {allowed.length > 0 ? (
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <TextField select size="small" label="New status" value={next} onChange={(e) => setNext(e.target.value as ComplaintStatus)} sx={{ minWidth: 180 }}>
                  {allowed.map((s) => (
                    <MenuItem key={s} value={s}>
                      {humanize(s)}
                    </MenuItem>
                  ))}
                </TextField>
                <TextField size="small" label="Note (optional)" value={note} onChange={(e) => setNote(e.target.value)} sx={{ flex: 1 }} slotProps={{ htmlInput: { maxLength: 1000 } }} />
                <Button variant="contained" onClick={save} disabled={!next || busy}>
                  {busy ? "Saving…" : "Update status"}
                </Button>
              </Stack>
            ) : (
              <Typography variant="body2" color="text.secondary">
                This complaint is closed; its status can no longer change.
              </Typography>
            )}
            <ErrorAlert error={err} />
          </Stack>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Close</Button>
      </DialogActions>
    </Dialog>
  );
}
