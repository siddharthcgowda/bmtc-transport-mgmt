import {
  Alert,
  Button,
  Checkbox,
  FormControlLabel,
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
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { ApiError } from "../../api/client";
import { EMPTY_SELECT } from "../../lib/selectProps";
import { adminApi } from "../../api/endpoints";
import DateInput from "../../components/DateInput";
import ErrorAlert from "../../components/ErrorAlert";
import Loading from "../../components/Loading";
import PageHeader from "../../components/PageHeader";
import StatusChip from "../../components/StatusChip";
import { fmtDate, fmtDateTime, fmtInt, fmtNum } from "../../lib/format";
import { toApiError, useAsync } from "../../lib/useAsync";

export default function RecommendationsPage() {
  const [params, setParams] = useSearchParams();
  const status = params.get("status") ?? "";
  const date = params.get("date") ?? "";
  const page = Number(params.get("page") ?? "1");
  const perPage = 25;
  const list = useAsync(() => adminApi.recommendations({ status: status || undefined, date: date || undefined, page, per_page: perPage }), [status, date, page]);

  const setParam = (k: string, v: string) => {
    const n = new URLSearchParams(params);
    if (v) n.set(k, v);
    else n.delete(k);
    if (k !== "page") n.delete("page");
    setParams(n, { replace: true });
  };

  return (
    <>
      <PageHeader title="Allocation recommendations" subtitle="Optimizer proposals for a day's bus-to-route allocation. They are advisory until an administrator approves one." />
      <GenerateForm />
      <Stack direction="row" spacing={2} sx={{ my: 2 }} alignItems="center">
        <Typography variant="subtitle1">Recommendations</Typography>
        <TextField select size="small" label="Status" value={status} onChange={(e) => setParam("status", e.target.value)} sx={{ minWidth: 160 }} slotProps={EMPTY_SELECT}>
          <MenuItem value="">All</MenuItem>
          <MenuItem value="PENDING">Pending</MenuItem>
          <MenuItem value="APPROVED">Approved</MenuItem>
          <MenuItem value="REJECTED">Rejected</MenuItem>
          <MenuItem value="SUPERSEDED">Superseded</MenuItem>
        </TextField>
        <DateInput label="Target date" value={date} onChange={(v) => setParam("date", v)} />
      </Stack>
      <ErrorAlert error={list.error} />
      {list.loading && !list.data ? (
        <Loading />
      ) : (
        list.data && (
          <TableContainer component={Paper} variant="outlined">
            <Table size="small" aria-label="Recommendations">
              <TableHead>
                <TableRow>
                  <TableCell>#</TableCell>
                  <TableCell>Target date</TableCell>
                  <TableCell>Status</TableCell>
                  <TableCell align="right">Expected standee-trips</TableCell>
                  <TableCell align="right">Buses used</TableCell>
                  <TableCell align="right">Changes vs current</TableCell>
                  <TableCell align="right">Min-service shortfall</TableCell>
                  <TableCell>Created</TableCell>
                  <TableCell>Reviewed</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {list.data.recommendations.map((r) => (
                  <TableRow key={r.recommendation_id} hover>
                    <TableCell>
                      <Link to={`/admin/recommendations/${r.recommendation_id}`}>
                        <strong>{r.recommendation_id}</strong>
                      </Link>
                    </TableCell>
                    <TableCell>{fmtDate(r.target_date)}</TableCell>
                    <TableCell>
                      <StatusChip status={r.status} />
                    </TableCell>
                    <TableCell align="right">{fmtNum(r.expected_standee_trips)}</TableCell>
                    <TableCell align="right">{fmtInt(r.buses_used)}</TableCell>
                    <TableCell align="right">{fmtInt(r.changes_vs_current)}</TableCell>
                    <TableCell align="right">{fmtInt(r.min_service_shortfall)}</TableCell>
                    <TableCell>{fmtDateTime(r.created_at)}</TableCell>
                    <TableCell>{fmtDateTime(r.reviewed_at)}</TableCell>
                  </TableRow>
                ))}
                {list.data.recommendations.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={9}>No recommendations match.</TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
            <TablePagination
              component="div"
              count={list.data.total}
              page={page - 1}
              rowsPerPage={perPage}
              rowsPerPageOptions={[perPage]}
              onPageChange={(_, p) => setParam("page", String(p + 1))}
            />
          </TableContainer>
        )
      )}
    </>
  );
}

function GenerateForm() {
  const nav = useNavigate();
  const [target, setTarget] = useState("");
  const [reserve, setReserve] = useState("0");
  const [forecast, setForecast] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);

  const reserveNum = Number(reserve);
  const reserveOk = reserve !== "" && reserveNum >= 0 && reserveNum <= 0.5;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const r = await adminApi.generateRecommendation({ target_date: target, reserve_fraction: reserveNum, forecast });
      nav(`/admin/recommendations/${r.recommendation_id}`);
    } catch (e2) {
      setErr(toApiError(e2));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Paper variant="outlined" component="form" onSubmit={submit} sx={{ p: 2 }}>
      <Typography variant="subtitle1" gutterBottom>
        Generate a recommendation
      </Typography>
      <Stack direction={{ xs: "column", md: "row" }} spacing={2} alignItems={{ md: "center" }}>
        <DateInput label="Target date" value={target} onChange={setTarget} />
        <TextField
          size="small"
          type="number"
          label="Reserve fraction (0–0.5)"
          value={reserve}
          onChange={(e) => setReserve(e.target.value)}
          error={!reserveOk}
          slotProps={{ htmlInput: { min: 0, max: 0.5, step: 0.05 } }}
          sx={{ width: 200 }}
        />
        <FormControlLabel control={<Checkbox checked={forecast} onChange={(e) => setForecast(e.target.checked)} />} label="Run the ML forecast first" />
        <Button type="submit" variant="contained" disabled={!target || !reserveOk || busy}>
          {busy ? "Optimizing…" : "Generate"}
        </Button>
      </Stack>
      <Alert severity="info" variant="outlined" sx={{ mt: 2 }}>
        Generating runs the optimizer and stores a <strong>PENDING</strong> recommendation. It never changes the official allocation; only an
        explicit approval does.
      </Alert>
      <ErrorAlert error={err} />
    </Paper>
  );
}
