import { Button, Paper, Snackbar, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Typography } from "@mui/material";
import Grid from "@mui/material/Grid2";
import { useState } from "react";
import { ApiError } from "../../api/client";
import { adminApi } from "../../api/endpoints";
import type { Policy } from "../../api/types";
import { FareNotice, SyntheticChip } from "../../components/DataNotice";
import ErrorAlert from "../../components/ErrorAlert";
import Loading from "../../components/Loading";
import PageHeader from "../../components/PageHeader";
import { fmtInr, humanize } from "../../lib/format";
import { toApiError, useAsync } from "../../lib/useAsync";

export default function SettingsPage() {
  const policy = useAsync(() => adminApi.policy(), []);
  const [err, setErr] = useState<ApiError | null>(null);
  const [toast, setToast] = useState("");

  const save = async (fn: () => Promise<unknown>, ok: string) => {
    setErr(null);
    try {
      await fn();
      setToast(ok);
      policy.reload();
      return true;
    } catch (e) {
      setErr(toApiError(e));
      return false;
    }
  };

  const p = policy.data;
  return (
    <>
      <PageHeader
        title="Policy & fare settings"
        subtitle="Synthetic operating assumptions used by the data generator, the minimum-service rule and the optimizer."
        chips={<SyntheticChip label="Synthetic assumptions" />}
      />
      <ErrorAlert error={policy.error} />
      <ErrorAlert error={err} onClose={() => setErr(null)} />
      {policy.loading && !p ? (
        <Loading />
      ) : (
        p && (
          <Grid container spacing={2}>
            <Grid size={{ xs: 12, lg: 7 }}>
              <Paper variant="outlined" sx={{ mb: 2 }}>
                <Typography variant="subtitle1" sx={{ p: 1.5, pb: 0 }}>
                  Service policy (minimum buses = ⌈cycle ÷ maximum headway⌉)
                </Typography>
                <Table size="small" aria-label="Service policy">
                  <TableHead>
                    <TableRow>
                      <TableCell>Service</TableCell>
                      <TableCell>Max. headway (min)</TableCell>
                      <TableCell>Default reserve fraction</TableCell>
                      <TableCell />
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {p.service_policy.map((s) => (
                      <PolicyRow key={s.service_type} row={s} onSave={(body) => save(() => adminApi.updatePolicy(s.service_type, body), `${s.display_name} policy saved`)} />
                    ))}
                  </TableBody>
                </Table>
              </Paper>
              <TableContainer component={Paper} variant="outlined" sx={{ maxHeight: 420 }}>
                <Typography variant="subtitle1" sx={{ p: 1.5, pb: 0 }}>
                  Minimum service per route
                </Typography>
                <Table size="small" stickyHeader aria-label="Minimum service">
                  <TableHead>
                    <TableRow>
                      <TableCell>Route</TableCell>
                      <TableCell>Service</TableCell>
                      <TableCell align="right">Cycle (min)</TableCell>
                      <TableCell align="right">Max. headway</TableCell>
                      <TableCell align="right">Min. buses</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {p.min_service.map((m) => (
                      <TableRow key={m.route_no}>
                        <TableCell>{m.route_no}</TableCell>
                        <TableCell>{humanize(m.service_type)}</TableCell>
                        <TableCell align="right">{m.cycle_min}</TableCell>
                        <TableCell align="right">{m.max_headway_min}</TableCell>
                        <TableCell align="right">{m.min_buses}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>
            </Grid>
            <Grid size={{ xs: 12, lg: 5 }}>
              <Paper variant="outlined" sx={{ mb: 2 }}>
                <Stack direction="row" spacing={1} alignItems="center" sx={{ p: 1.5, pb: 0 }}>
                  <Typography variant="subtitle1">Fare slabs (stop-count)</Typography>
                  <SyntheticChip label="Synthetic fares" />
                </Stack>
                <Stack sx={{ px: 1.5 }}>
                  <FareNotice />
                </Stack>
                <Table size="small" aria-label="Fare slabs">
                  <TableHead>
                    <TableRow>
                      <TableCell>Stops travelled</TableCell>
                      <TableCell>Fare</TableCell>
                      <TableCell />
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {p.fare_slabs.map((f) => (
                      <FareRow key={f.fare_slab_id} slab={f} onSave={(v) => save(() => adminApi.updateFareSlab(f.fare_slab_id, v), `Fare slab ${f.fare_slab_id} saved`)} />
                    ))}
                  </TableBody>
                </Table>
              </Paper>
              <Paper variant="outlined" sx={{ mb: 2 }}>
                <Typography variant="subtitle1" sx={{ p: 1.5, pb: 0 }}>
                  Bus type (one common type, D12)
                </Typography>
                <Table size="small">
                  <TableBody>
                    {p.bus_types.map((b) => (
                      <TableRow key={b.bus_type_id}>
                        <TableCell>{b.model_name}</TableCell>
                        <TableCell>
                          seats {b.seating_capacity} · rated {b.rated_capacity} · crush {b.crush_capacity}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </Paper>
              <Paper variant="outlined">
                <Typography variant="subtitle1" sx={{ p: 1.5, pb: 0 }}>
                  Time bands
                </Typography>
                <Table size="small">
                  <TableBody>
                    {p.time_bands.map((t) => (
                      <TableRow key={t.band_id}>
                        <TableCell>{humanize(t.band_code)}</TableCell>
                        <TableCell>
                          {t.start_time.slice(0, 5)} – {t.end_time.slice(0, 5)}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </Paper>
            </Grid>
          </Grid>
        )
      )}
      <Snackbar open={Boolean(toast)} autoHideDuration={3000} onClose={() => setToast("")} message={toast} />
    </>
  );
}

function PolicyRow({ row, onSave }: { row: Policy["service_policy"][number]; onSave: (b: { max_headway_min?: number; default_reserve_fraction?: number }) => Promise<boolean> }) {
  const [h, setH] = useState(String(row.max_headway_min));
  const [r, setR] = useState(String(row.default_reserve_fraction));
  const hOk = /^\d+$/.test(h) && Number(h) >= 1 && Number(h) <= 240;
  const rOk = r !== "" && Number(r) >= 0 && Number(r) <= 0.5;
  const changed = Number(h) !== Number(row.max_headway_min) || Number(r) !== Number(row.default_reserve_fraction);
  return (
    <TableRow>
      <TableCell>{row.display_name}</TableCell>
      <TableCell>
        <TextField size="small" type="number" value={h} onChange={(e) => setH(e.target.value)} error={!hOk} sx={{ width: 100 }} slotProps={{ htmlInput: { min: 1, max: 240, "aria-label": `Headway ${row.display_name}` } }} />
      </TableCell>
      <TableCell>
        <TextField size="small" type="number" value={r} onChange={(e) => setR(e.target.value)} error={!rOk} sx={{ width: 100 }} slotProps={{ htmlInput: { min: 0, max: 0.5, step: 0.05 } }} />
      </TableCell>
      <TableCell>
        <Button size="small" variant="outlined" disabled={!changed || !hOk || !rOk} onClick={() => void onSave({ max_headway_min: Number(h), default_reserve_fraction: Number(r) })}>
          Save
        </Button>
      </TableCell>
    </TableRow>
  );
}

function FareRow({ slab, onSave }: { slab: Policy["fare_slabs"][number]; onSave: (v: number) => Promise<boolean> }) {
  const [v, setV] = useState(String(slab.fare_inr));
  const ok = v !== "" && Number(v) >= 0 && Number(v) <= 1000;
  return (
    <TableRow>
      <TableCell>
        {slab.min_intervals}
        {slab.max_intervals == null ? "+" : `–${slab.max_intervals}`}
      </TableCell>
      <TableCell>
        <TextField
          size="small"
          type="number"
          value={v}
          onChange={(e) => setV(e.target.value)}
          error={!ok}
          sx={{ width: 110 }}
          helperText={`now ${fmtInr(slab.fare_inr)}`}
          slotProps={{ htmlInput: { min: 0, max: 1000, step: 1, "aria-label": `Fare slab ${slab.fare_slab_id}` } }}
        />
      </TableCell>
      <TableCell>
        <Button size="small" variant="outlined" disabled={!ok || Number(v) === Number(slab.fare_inr)} onClick={() => void onSave(Number(v))}>
          Save
        </Button>
      </TableCell>
    </TableRow>
  );
}
