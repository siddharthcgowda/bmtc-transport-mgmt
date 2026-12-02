import { Alert, Button, Chip, MenuItem, Paper, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Typography } from "@mui/material";
import Grid from "@mui/material/Grid2";
import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, ComposedChart, ErrorBar, Legend, Scatter, Tooltip, XAxis, YAxis } from "recharts";
import { ApiError } from "../../api/client";
import { adminApi } from "../../api/endpoints";
import type { ForecastRow, MlRun } from "../../api/types";
import ChartCard from "../../components/ChartCard";
import { SyntheticChip, SyntheticNotice } from "../../components/DataNotice";
import DateInput from "../../components/DateInput";
import ErrorAlert from "../../components/ErrorAlert";
import Loading from "../../components/Loading";
import PageHeader from "../../components/PageHeader";
import { AXIS, GRID, SERIES, legendText } from "../../lib/chartColors";
import { fmtDate, fmtDateTime, fmtInt, fmtNum, fmtPct, humanize } from "../../lib/format";
import { toApiError, useAsync } from "../../lib/useAsync";

interface SplitMetrics {
  mae?: number;
  rmse?: number;
  r2?: number;
  wape?: number;
  n?: number;
}
interface ModelMetrics {
  model_version_id?: number;
  algorithm?: string;
  validation?: SplitMetrics;
  test?: SplitMetrics;
  test_by_segment?: (SplitMetrics & { segment: string })[];
  test_by_route?: (SplitMetrics & { route_no: string })[];
}

/** Normalises feature importances (list of {feature, importance} or a {feature: value} map), largest first. */
export function importances(run: MlRun | undefined): { feature: string; importance: number }[] {
  const fi = run?.feature_importances;
  if (!fi) return [];
  const list = Array.isArray(fi) ? fi : Object.entries(fi).map(([feature, importance]) => ({ feature, importance: Number(importance) }));
  return [...list].sort((a, b) => b.importance - a.importance);
}

export default function ModelsPage() {
  const models = useAsync(() => adminApi.models(), []);
  const run = useAsync(() => adminApi.latestRun(), []);
  const metrics = (run.data?.run.metrics ?? {}) as Record<string, ModelMetrics>;
  const deployedKey = Object.keys(metrics).find((k) => metrics[k].model_version_id === run.data?.run.model_version_id);
  const deployed = deployedKey ? metrics[deployedKey] : undefined;
  const fi = useMemo(() => importances(run.data?.run), [run.data]);

  return (
    <>
      <PageHeader title="ML demand models" subtitle="One-day-ahead forecasts of daily passengers per route." chips={<SyntheticChip label="Trained on synthetic data" />} />
      <SyntheticNotice>
        Models are trained and evaluated on <strong>synthetic</strong> data. The accuracy shows that the pipeline works; it is not evidence of
        accuracy on real BMTC operations.
      </SyntheticNotice>
      <ErrorAlert error={models.error ?? run.error} />
      {(models.loading || run.loading) && <Loading />}
      {run.data && (
        <Grid container spacing={2} sx={{ mb: 3 }}>
          <Grid size={12}>
            <Paper variant="outlined" sx={{ p: 2 }}>
              <Typography variant="subtitle1">Latest training run</Typography>
              <Typography variant="body2">
                Deployed model: <strong>{run.data.run.algorithm}</strong> (version {run.data.run.model_version_id}) · selection rule:{" "}
                {run.data.run.selection_rule ?? "—"} · trained {fmtDateTime(run.data.run.created_at)}
              </Typography>
              {run.data.run.splits && (
                <Typography variant="body2" color="text.secondary">
                  {Object.entries(run.data.run.splits as Record<string, { start: string; end: string; rows: number }>)
                    .map(([k, v]) => `${humanize(k)} ${fmtDate(v.start)} – ${fmtDate(v.end)} (${fmtInt(v.rows)} rows)`)
                    .join(" · ")}
                </Typography>
              )}
            </Paper>
          </Grid>
          <Grid size={{ xs: 12, lg: 7 }}>
            <TableContainer component={Paper} variant="outlined">
              <Typography variant="subtitle1" sx={{ p: 1.5, pb: 0 }}>
                Model comparison (validation = October, test = November)
              </Typography>
              <Table size="small" aria-label="Model comparison">
                <TableHead>
                  <TableRow>
                    <TableCell>Model</TableCell>
                    <TableCell align="right">Val. MAE</TableCell>
                    <TableCell align="right">Test MAE</TableCell>
                    <TableCell align="right">Test RMSE</TableCell>
                    <TableCell align="right">Test WAPE</TableCell>
                    <TableCell align="right">Test R²</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {Object.entries(metrics).map(([k, m]) => (
                    <TableRow key={k} selected={k === deployedKey}>
                      <TableCell>
                        {m.algorithm ?? humanize(k)} {k === deployedKey && <Chip size="small" color="primary" label="deployed" />}
                      </TableCell>
                      <TableCell align="right">{fmtNum(m.validation?.mae, 0)}</TableCell>
                      <TableCell align="right">{fmtNum(m.test?.mae, 0)}</TableCell>
                      <TableCell align="right">{fmtNum(m.test?.rmse, 0)}</TableCell>
                      <TableCell align="right">{fmtPct(m.test?.wape)}</TableCell>
                      <TableCell align="right">{fmtNum(m.test?.r2, 3)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              {deployed?.test_by_segment && (
                <Typography variant="body2" sx={{ p: 1.5 }}>
                  Deployed model on the test month:{" "}
                  {deployed.test_by_segment.map((s) => `${s.segment} MAE ${fmtNum(s.mae, 0)} (WAPE ${fmtPct(s.wape)})`).join(" · ")}
                </Typography>
              )}
            </TableContainer>
          </Grid>
          <Grid size={{ xs: 12, lg: 5 }}>
            <ChartCard title="Feature importance (deployed model)" height={360}>
              <BarChart data={fi.slice(0, 12)} layout="vertical" margin={{ left: 10 }}>
                <CartesianGrid stroke={GRID} horizontal={false} />
                <XAxis type="number" tick={AXIS} />
                <YAxis type="category" dataKey="feature" tick={AXIS} width={150} interval={0} />
                <Tooltip formatter={(v: number) => fmtNum(v, 1)} />
                <Bar dataKey="importance" name="Importance" fill={SERIES[0]} radius={[0, 4, 4, 0]} />
              </BarChart>
            </ChartCard>
          </Grid>
          {deployed?.test_by_route && (
            <Grid size={12}>
              <TableContainer component={Paper} variant="outlined" sx={{ maxHeight: 320 }}>
                <Typography variant="subtitle1" sx={{ p: 1.5, pb: 0 }}>
                  Test-month error by route (deployed model)
                </Typography>
                <Table size="small" stickyHeader aria-label="Test error by route">
                  <TableHead>
                    <TableRow>
                      <TableCell>Route</TableCell>
                      <TableCell align="right">Test MAE</TableCell>
                      <TableCell align="right">RMSE</TableCell>
                      <TableCell align="right">WAPE</TableCell>
                      <TableCell align="right">R²</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {deployed.test_by_route.map((r) => (
                      <TableRow key={r.route_no}>
                        <TableCell>{r.route_no}</TableCell>
                        <TableCell align="right">{fmtNum(r.mae, 0)}</TableCell>
                        <TableCell align="right">{fmtNum(r.rmse, 0)}</TableCell>
                        <TableCell align="right">{fmtPct(r.wape)}</TableCell>
                        <TableCell align="right">{fmtNum(r.r2, 3)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>
            </Grid>
          )}
        </Grid>
      )}
      {models.data && (
        <TableContainer component={Paper} variant="outlined" sx={{ mb: 3 }}>
          <Typography variant="subtitle1" sx={{ p: 1.5, pb: 0 }}>
            Registered model versions
          </Typography>
          <Table size="small" aria-label="Model versions">
            <TableHead>
              <TableRow>
                <TableCell>Version</TableCell>
                <TableCell>Algorithm</TableCell>
                <TableCell>Training period</TableCell>
                <TableCell align="right">Test MAE</TableCell>
                <TableCell align="right">WAPE</TableCell>
                <TableCell align="right">R²</TableCell>
                <TableCell>Registered</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {models.data.models.map((m) => (
                <TableRow key={m.model_version_id}>
                  <TableCell>
                    {m.model_version_id} {m.model_version_id === models.data!.deployed_model_version_id && <Chip size="small" color="primary" label="deployed" />}
                  </TableCell>
                  <TableCell>{m.algorithm}</TableCell>
                  <TableCell>
                    {fmtDate(m.train_start)} – {fmtDate(m.train_end)}
                  </TableCell>
                  <TableCell align="right">{fmtNum(m.mae, 0)}</TableCell>
                  <TableCell align="right">{fmtPct(m.wape)}</TableCell>
                  <TableCell align="right">{fmtNum(m.r2, 3)}</TableCell>
                  <TableCell>{fmtDateTime(m.created_at)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}
      <ForecastSection models={models.data?.models.map((m) => ({ id: m.model_version_id, label: `${m.model_version_id} — ${m.algorithm}` })) ?? []} deployed={models.data?.deployed_model_version_id ?? null} />
    </>
  );
}

export function forecastChartData(rows: ForecastRow[]) {
  return rows.map((r) => ({
    route_no: r.route_no,
    predicted: Number(r.predicted_demand),
    actual: r.actual == null ? null : Number(r.actual),
    range: [Number(r.predicted_demand) - Number(r.lower_bound ?? r.predicted_demand), Number(r.upper_bound ?? r.predicted_demand) - Number(r.predicted_demand)],
  }));
}

function ForecastSection({ models, deployed }: { models: { id: number; label: string }[]; deployed: number | null }) {
  const [date, setDate] = useState("");
  const [mv, setMv] = useState<number | "">("");
  const fc = useAsync(() => adminApi.forecasts(date || undefined, mv === "" ? undefined : mv), [date, mv]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const [msg, setMsg] = useState("");
  const rows = fc.data?.forecasts ?? [];
  const observed = rows.filter((r) => r.actual != null);
  const mae = observed.length ? observed.reduce((s, r) => s + Math.abs(Number(r.actual) - Number(r.predicted_demand)), 0) / observed.length : null;

  const effDate = date || fc.data?.date || "";
  const runForecast = async () => {
    if (!effDate) return;
    setBusy(true);
    setErr(null);
    setMsg("");
    try {
      const r = await adminApi.runForecast(effDate);
      setMsg(`Forecast stored for ${fmtDate(r.date)} (${r.forecasts.length} routes).`);
      fc.reload();
    } catch (e) {
      setErr(toApiError(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Typography variant="h6" gutterBottom>
        Forecasts vs actuals
      </Typography>
      <Stack direction="row" spacing={2} alignItems="center" sx={{ mb: 2 }} flexWrap="wrap" useFlexGap>
        <DateInput value={date || fc.data?.date || ""} onChange={setDate} />
        <TextField select size="small" label="Model version" value={mv === "" ? (fc.data?.model_version_id ?? "") : mv} onChange={(e) => setMv(Number(e.target.value))} sx={{ minWidth: 260 }}>
          {models.map((m) => (
            <MenuItem key={m.id} value={m.id}>
              {m.label}
              {m.id === deployed ? " (deployed)" : ""}
            </MenuItem>
          ))}
        </TextField>
        <Button variant="outlined" onClick={runForecast} disabled={!effDate || busy}>
          {busy ? "Forecasting…" : "Run deployed model for this date"}
        </Button>
      </Stack>
      <Typography variant="caption" color="text.secondary" component="p" sx={{ mb: 1 }}>
        Running a forecast needs observed demand for the previous day (one-day-ahead model). It writes predictions only; allocations are not changed.
      </Typography>
      <ErrorAlert error={err} onClose={() => setErr(null)} />
      {msg && (
        <Alert severity="success" onClose={() => setMsg("")} sx={{ mb: 1 }}>
          {msg}
        </Alert>
      )}
      <ErrorAlert error={fc.error} />
      {fc.loading && !fc.data ? (
        <Loading />
      ) : (
        fc.data && (
          <Grid container spacing={2}>
            <Grid size={12}>
              <ChartCard
                title={`Predicted demand per route on ${fmtDate(fc.data.date)} (model ${fc.data.model_version_id})`}
                extra={<Typography variant="body2" color="text.secondary">{mae != null ? `MAE vs actual: ${fmtInt(mae)}` : "actuals not observed yet"}</Typography>}
                height={320}
              >
                <ComposedChart data={forecastChartData(rows)}>
                  <CartesianGrid stroke={GRID} vertical={false} />
                  <XAxis dataKey="route_no" tick={AXIS} interval={0} angle={-35} textAnchor="end" height={60} />
                  <YAxis tick={AXIS} tickFormatter={(v) => fmtInt(v)} width={70} />
                  <Tooltip formatter={(v: number | number[]) => (Array.isArray(v) ? "" : fmtInt(v))} />
                  <Legend verticalAlign="top" formatter={legendText} />
                  <Bar dataKey="predicted" name="Predicted (10–90 % band)" fill={SERIES[0]} radius={[4, 4, 0, 0]}>
                    <ErrorBar dataKey="range" width={4} stroke="#666666" />
                  </Bar>
                  {observed.length > 0 && <Scatter dataKey="actual" name="Actual" fill={SERIES[1]} shape="diamond" />}
                </ComposedChart>
              </ChartCard>
            </Grid>
            <Grid size={12}>
              <TableContainer component={Paper} variant="outlined">
                <Table size="small" aria-label="Forecasts">
                  <TableHead>
                    <TableRow>
                      <TableCell>Route</TableCell>
                      <TableCell align="right">Predicted</TableCell>
                      <TableCell align="right">Lower (10 %)</TableCell>
                      <TableCell align="right">Upper (90 %)</TableCell>
                      <TableCell align="right">Actual</TableCell>
                      <TableCell align="right">Error</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {rows.map((r) => (
                      <TableRow key={r.route_no}>
                        <TableCell>{r.route_no}</TableCell>
                        <TableCell align="right">{fmtInt(r.predicted_demand)}</TableCell>
                        <TableCell align="right">{fmtInt(r.lower_bound)}</TableCell>
                        <TableCell align="right">{fmtInt(r.upper_bound)}</TableCell>
                        <TableCell align="right">{fmtInt(r.actual)}</TableCell>
                        <TableCell align="right">{r.actual != null ? fmtInt(Number(r.actual) - Number(r.predicted_demand)) : "—"}</TableCell>
                      </TableRow>
                    ))}
                    {rows.length === 0 && (
                      <TableRow>
                        <TableCell colSpan={6}>No predictions for this date and model.</TableCell>
                      </TableRow>
                    )}
                  </TableBody>
                </Table>
              </TableContainer>
            </Grid>
          </Grid>
        )
      )}
    </>
  );
}
