import { MenuItem, Paper, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Typography } from "@mui/material";
import { EMPTY_SELECT } from "../../lib/selectProps";
import Grid from "@mui/material/Grid2";
import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, Tooltip, XAxis, YAxis } from "recharts";
import ChartCard from "../../components/ChartCard";
import { adminApi, publicApi } from "../../api/endpoints";
import type { DemandRow } from "../../api/types";
import { SyntheticChip, SyntheticNotice } from "../../components/DataNotice";
import DateInput from "../../components/DateInput";
import ErrorAlert from "../../components/ErrorAlert";
import Loading from "../../components/Loading";
import PageHeader from "../../components/PageHeader";
import { AXIS, GRID, SERIES } from "../../lib/chartColors";
import { directionLabel, fmtDate, fmtInt, fmtNum, fmtPct, humanize } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";

/** Sum the per-route rows into one point per day (passengers and standee-trips). */
export function dailyTotals(rows: DemandRow[]): { date: string; passengers: number; standee_trips: number }[] {
  const by = new Map<string, { date: string; passengers: number; standee_trips: number }>();
  for (const r of rows) {
    const k = r.cal_date;
    const cur = by.get(k) ?? { date: k, passengers: 0, standee_trips: 0 };
    cur.passengers += Number(r.total_boarded) || 0;
    cur.standee_trips += Number(r.standee_trips) || 0;
    by.set(k, cur);
  }
  return [...by.values()].sort((a, b) => a.date.localeCompare(b.date));
}

const shortDate = (d: string) => d.slice(5);

export default function DemandPage() {
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [routeNo, setRouteNo] = useState("");
  const routes = useAsync(() => publicApi.routes(), []);
  const demand = useAsync(() => adminApi.demand({ from: from || undefined, to: to || undefined, route_no: routeNo || undefined }), [from, to, routeNo]);
  const over = useAsync(() => adminApi.overcrowding({ from: from || undefined, to: to || undefined }), [from, to]);
  const series = useMemo(() => dailyTotals(demand.data?.rows ?? []), [demand.data]);

  return (
    <>
      <PageHeader
        title="Demand & overcrowding"
        subtitle={demand.data ? `${fmtDate(demand.data.from)} – ${fmtDate(demand.data.to)} (default: the last 28 days of data)` : undefined}
        chips={<SyntheticChip />}
      />
      <Stack direction="row" spacing={2} sx={{ mb: 2 }} flexWrap="wrap" useFlexGap>
        <DateInput label="From" value={from} onChange={setFrom} />
        <DateInput label="To" value={to} onChange={setTo} />
        <TextField select size="small" label="Route (daily charts)" value={routeNo} onChange={(e) => setRouteNo(e.target.value)} sx={{ minWidth: 180 }} slotProps={EMPTY_SELECT}>
          <MenuItem value="">All routes</MenuItem>
          {(routes.data?.routes ?? []).map((r) => (
            <MenuItem key={r.route_id} value={r.route_no}>
              {r.route_no}
            </MenuItem>
          ))}
        </TextField>
      </Stack>
      <SyntheticNotice />
      <ErrorAlert error={demand.error ?? over.error} />
      {demand.loading && !demand.data ? (
        <Loading />
      ) : (
        <Grid container spacing={2}>
          <Grid size={{ xs: 12, lg: 6 }}>
            <ChartCard title={`Passengers per day${routeNo ? ` — route ${routeNo}` : " — all routes"}`}>
              <LineChart data={series}>
                <CartesianGrid stroke={GRID} vertical={false} />
                <XAxis dataKey="date" tickFormatter={shortDate} tick={AXIS} />
                <YAxis tick={AXIS} tickFormatter={(v) => fmtInt(v)} width={70} />
                <Tooltip formatter={(v: number) => fmtInt(v)} labelFormatter={(l) => fmtDate(String(l))} />
                <Line type="monotone" dataKey="passengers" name="Passengers" stroke={SERIES[0]} strokeWidth={2} dot={false} />
              </LineChart>
            </ChartCard>
          </Grid>
          <Grid size={{ xs: 12, lg: 6 }}>
            <ChartCard title={`Standee-trips per day${routeNo ? ` — route ${routeNo}` : " — all routes"}`}>
              <LineChart data={series}>
                <CartesianGrid stroke={GRID} vertical={false} />
                <XAxis dataKey="date" tickFormatter={shortDate} tick={AXIS} />
                <YAxis tick={AXIS} tickFormatter={(v) => fmtInt(v)} width={70} />
                <Tooltip formatter={(v: number) => fmtInt(v)} labelFormatter={(l) => fmtDate(String(l))} />
                <Line type="monotone" dataKey="standee_trips" name="Standee-trips" stroke={SERIES[1]} strokeWidth={2} dot={false} />
              </LineChart>
            </ChartCard>
          </Grid>
          {over.data && (
            <>
              <Grid size={{ xs: 12, lg: 6 }}>
                <ChartCard title="Standee-trips by route (whole period)" height={420}>
                  <BarChart data={over.data.routes} layout="vertical" margin={{ left: 10 }}>
                    <CartesianGrid stroke={GRID} horizontal={false} />
                    <XAxis type="number" tick={AXIS} tickFormatter={(v) => fmtInt(v)} />
                    <YAxis type="category" dataKey="route_no" tick={AXIS} width={70} interval={0} />
                    <Tooltip formatter={(v: number) => fmtInt(v)} />
                    <Bar dataKey="standee_trips" name="Standee-trips" fill={SERIES[1]} radius={[0, 4, 4, 0]} />
                  </BarChart>
                </ChartCard>
              </Grid>
              <Grid size={{ xs: 12, lg: 6 }}>
                <TableContainer component={Paper} variant="outlined" sx={{ maxHeight: 470 }}>
                  <Table size="small" stickyHeader aria-label="Overcrowding by route">
                    <TableHead>
                      <TableRow>
                        <TableCell>Route</TableCell>
                        <TableCell align="right">Passengers</TableCell>
                        <TableCell align="right">Trips</TableCell>
                        <TableCell align="right">Standee-trips</TableCell>
                        <TableCell align="right">Overcrowded</TableCell>
                        <TableCell align="right">Avg. buses</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {over.data.routes.map((r) => (
                        <TableRow key={r.route_no}>
                          <TableCell>{r.route_no}</TableCell>
                          <TableCell align="right">{fmtInt(r.passengers)}</TableCell>
                          <TableCell align="right">{fmtInt(r.trips)}</TableCell>
                          <TableCell align="right">{fmtInt(r.standee_trips)}</TableCell>
                          <TableCell align="right">{fmtPct(r.overcrowded_share)}</TableCell>
                          <TableCell align="right">{fmtNum(r.avg_buses)}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </TableContainer>
              </Grid>
              <Grid size={12}>
                <Paper variant="outlined">
                  <Typography variant="subtitle1" sx={{ p: 1.5, pb: 0 }}>
                    Time-band profile (average over routes; used by the optimizer)
                  </Typography>
                  <Table size="small" aria-label="Time-band profile">
                    <TableHead>
                      <TableRow>
                        <TableCell>Band</TableCell>
                        <TableCell>Direction</TableCell>
                        <TableCell align="right">Share of daily demand</TableCell>
                        <TableCell align="right">Critical-load ratio α</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {over.data.band_profile.map((b) => (
                        <TableRow key={`${b.band_id}-${b.direction}`}>
                          <TableCell>{humanize(b.band_code)}</TableCell>
                          <TableCell>{directionLabel(b.direction)}</TableCell>
                          <TableCell align="right">{fmtPct(b.avg_demand_share)}</TableCell>
                          <TableCell align="right">{fmtNum(b.avg_alpha, 3)}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </Paper>
              </Grid>
            </>
          )}
        </Grid>
      )}
    </>
  );
}
