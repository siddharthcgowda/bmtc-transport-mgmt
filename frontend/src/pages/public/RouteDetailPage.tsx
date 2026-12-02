import {
  Box,
  Button,
  Chip,
  Link as MuiLink,
  MenuItem,
  Paper,
  Stack,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Tabs,
  TextField,
  Typography,
} from "@mui/material";
import Grid from "@mui/material/Grid2";
import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Link, useParams } from "react-router";
import { publicApi } from "../../api/endpoints";
import type { Crowding, DayType, Direction, RouteStop } from "../../api/types";
import { ReferenceChip, SyntheticChip, SyntheticNotice } from "../../components/DataNotice";
import ErrorAlert from "../../components/ErrorAlert";
import Loading from "../../components/Loading";
import PageHeader from "../../components/PageHeader";
import { AXIS, GRID, SERIES, legendText } from "../../lib/chartColors";
import { directionLabel, fmtNum, fmtPct, humanize } from "../../lib/format";
import { dayTypeOf, groupByHour, nextDepartures, shortTime } from "../../lib/time";
import { useAsync } from "../../lib/useAsync";

const DIRS: Direction[] = ["FROM_TTMC", "TO_TTMC"];

export default function RouteDetailPage() {
  const { routeNo = "" } = useParams();
  const { data, error, loading } = useAsync(() => publicApi.route(routeNo), [routeNo]);
  const [tab, setTab] = useState(0);
  const r = data?.route;

  if (loading) return <Loading />;
  if (error || !r) return <ErrorAlert error={error} />;

  return (
    <>
      <PageHeader
        title={`Route ${r.route_no}`}
        subtitle={`${r.origin} ⇄ ${r.destination}`}
        chips={
          <>
            <Chip size="small" label={r.service_name} color={r.service_type === "ORDINARY" ? "default" : "info"} />
            {Boolean(r.is_ac) && <Chip size="small" label="AC" />}
            <ReferenceChip />
          </>
        }
        actions={
          <Button component={Link} to={`/fare?route=${encodeURIComponent(r.route_no)}`} variant="outlined" size="small">
            Fare quote on this route
          </Button>
        }
      />
      <Stack direction="row" spacing={3} sx={{ mb: 2 }} flexWrap="wrap" useFlexGap>
        <Typography variant="body2">Distance: {fmtNum(r.distance_km)} km</Typography>
        <Typography variant="body2">Round trip: {fmtNum(r.round_trip_min, 0)} min</Typography>
        <Typography variant="body2">
          Provenance: {r.provenance ?? "—"}
          {r.source_url && (
            <>
              {" "}
              (
              <MuiLink href={r.source_url} target="_blank" rel="noreferrer">
                source
              </MuiLink>
              )
            </>
          )}
        </Typography>
      </Stack>
      <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ mb: 2 }}>
        <Tab label="Stops" />
        <Tab label="Timetable" />
        <Tab label="Typical crowding" />
      </Tabs>
      {tab === 0 && (
        <Grid container spacing={2}>
          {DIRS.map((d) => (
            <Grid key={d} size={{ xs: 12, md: 6 }}>
              <StopList direction={d} stops={r.stops[d] ?? []} />
            </Grid>
          ))}
        </Grid>
      )}
      {tab === 1 && <TimetableView routeNo={r.route_no} summary={r.timetable_summary} />}
      {tab === 2 && <CrowdingView routeNo={r.route_no} />}
    </>
  );
}

function StopList({ direction, stops }: { direction: Direction; stops: RouteStop[] }) {
  return (
    <Paper variant="outlined">
      <Typography variant="subtitle1" sx={{ p: 1.5, pb: 0 }}>
        {directionLabel(direction)} ({stops.length} stops)
      </Typography>
      <Table size="small" aria-label={`Stops ${directionLabel(direction)}`}>
        <TableHead>
          <TableRow>
            <TableCell>#</TableCell>
            <TableCell>Stop</TableCell>
            <TableCell align="right">km</TableCell>
            <TableCell align="right">min</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {stops.map((s) => (
            <TableRow key={`${s.stop_sequence}-${s.stop_id}`}>
              <TableCell>{s.stop_sequence}</TableCell>
              <TableCell>
                {s.stop_name}
                {Boolean(s.is_ttmc) && <Chip size="small" label="TTMC" color="primary" sx={{ ml: 1 }} />}
              </TableCell>
              <TableCell align="right">{fmtNum(s.distance_from_origin_km)}</TableCell>
              <TableCell align="right">{fmtNum(s.scheduled_offset_min, 0)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </Paper>
  );
}

function TimetableView({ routeNo, summary }: { routeNo: string; summary: { direction: Direction; day_type: DayType; departures: number; first: string; last: string }[] }) {
  const today = useMemo(() => new Date(), []);
  const [dayType, setDayType] = useState<DayType>(dayTypeOf(today));
  const { data, error, loading } = useAsync(() => publicApi.timetable(routeNo, dayType), [routeNo, dayType]);
  const isToday = dayType === dayTypeOf(today);

  return (
    <Box>
      <Stack direction="row" spacing={2} alignItems="center" sx={{ mb: 2 }}>
        <TextField select size="small" label="Day" value={dayType} onChange={(e) => setDayType(e.target.value as DayType)} sx={{ minWidth: 160 }}>
          <MenuItem value="WEEKDAY">Weekday</MenuItem>
          <MenuItem value="SATURDAY">Saturday</MenuItem>
          <MenuItem value="SUNDAY">Sunday</MenuItem>
        </TextField>
        <ReferenceChip label="Published timetable (reference data)" />
      </Stack>
      <ErrorAlert error={error} />
      {loading || !data ? (
        <Loading />
      ) : (
        <Grid container spacing={2}>
          {DIRS.map((d) => {
            const deps = data.departures[d] ?? [];
            const s = summary.find((x) => x.direction === d && x.day_type === dayType);
            const next = isToday ? nextDepartures(deps, new Date(), 3) : [];
            return (
              <Grid key={d} size={{ xs: 12, md: 6 }}>
                <Paper variant="outlined" sx={{ p: 1.5 }}>
                  <Typography variant="subtitle1">{directionLabel(d)}</Typography>
                  <Typography variant="body2" color="text.secondary">
                    {deps.length} departures{s ? `, first ${shortTime(s.first)}, last ${shortTime(s.last)}` : ""}
                  </Typography>
                  {isToday && (
                    <Typography variant="body2" sx={{ my: 1 }} data-testid={`next-${d}`}>
                      Next departures: {next.length ? next.map(shortTime).join(", ") : "no more departures today"}
                    </Typography>
                  )}
                  {deps.length === 0 ? (
                    <Typography variant="body2">No scheduled departures.</Typography>
                  ) : (
                    <Table size="small">
                      <TableBody>
                        {groupByHour(deps).map(([h, mins]) => (
                          <TableRow key={h}>
                            <TableCell sx={{ width: 48, fontWeight: 600 }}>{h}</TableCell>
                            <TableCell>{mins.join("  ")}</TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  )}
                </Paper>
              </Grid>
            );
          })}
        </Grid>
      )}
    </Box>
  );
}

export function crowdingChartData(c: Crowding) {
  const bands: string[] = [];
  for (const b of c.bands) if (!bands.includes(b.band_code)) bands.push(b.band_code);
  return bands.map((band) => {
    const row: Record<string, string | number> = { band: humanize(band) };
    for (const d of DIRS) {
      const x = c.bands.find((b) => b.band_code === band && b.direction === d);
      row[d] = x?.share_with_standees != null ? Math.round(Number(x.share_with_standees) * 1000) / 10 : 0;
    }
    return row;
  });
}

function CrowdingView({ routeNo }: { routeNo: string }) {
  const { data, error, loading } = useAsync(() => publicApi.crowding(routeNo), [routeNo]);
  if (loading) return <Loading />;
  if (error || !data) return <ErrorAlert error={error} />;
  return (
    <Box>
      <SyntheticNotice>
        Typical crowding is computed from <strong>synthetic</strong> trip data over the last 28 operated days. It illustrates the feature and
        does not describe real buses.
      </SyntheticNotice>
      <Paper variant="outlined" sx={{ p: 2, mb: 2 }}>
        <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1 }}>
          <Typography variant="subtitle1">Share of trips with standing passengers (%)</Typography>
          <SyntheticChip />
        </Stack>
        <Box sx={{ height: 280 }}>
          <ResponsiveContainer>
            <BarChart data={crowdingChartData(data)} barGap={2}>
              <CartesianGrid stroke={GRID} vertical={false} />
              <XAxis dataKey="band" tick={AXIS} />
              <YAxis unit="%" tick={AXIS} />
              <Tooltip />
              <Legend formatter={legendText} />
              <Bar dataKey="FROM_TTMC" name={directionLabel("FROM_TTMC")} fill={SERIES[0]} radius={[4, 4, 0, 0]} />
              <Bar dataKey="TO_TTMC" name={directionLabel("TO_TTMC")} fill={SERIES[1]} radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </Box>
      </Paper>
      <Paper variant="outlined">
        <Table size="small" aria-label="Crowding by time band">
          <TableHead>
            <TableRow>
              <TableCell>Time band</TableCell>
              <TableCell>Direction</TableCell>
              <TableCell>Typical crowding</TableCell>
              <TableCell align="right">Trips with standees</TableCell>
              <TableCell align="right">Avg. peak load</TableCell>
              <TableCell align="right">Seats</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {data.bands.map((b) => (
              <TableRow key={`${b.band_code}-${b.direction}`}>
                <TableCell>{humanize(b.band_code)}</TableCell>
                <TableCell>{directionLabel(b.direction)}</TableCell>
                <TableCell>
                  <Chip
                    size="small"
                    label={b.level}
                    color={b.level === "often crowded" ? "error" : b.level === "sometimes crowded" ? "warning" : "success"}
                  />
                </TableCell>
                <TableCell align="right">{fmtPct(b.share_with_standees)}</TableCell>
                <TableCell align="right">{fmtNum(b.avg_peak_load)}</TableCell>
                <TableCell align="right">{b.seats ?? "—"}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Paper>
    </Box>
  );
}
