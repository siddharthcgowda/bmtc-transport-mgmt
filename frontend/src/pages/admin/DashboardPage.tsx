import { Alert, Button, Paper, Table, TableBody, TableCell, TableHead, TableRow, Typography } from "@mui/material";
import Grid from "@mui/material/Grid2";
import { Link } from "react-router";
import { adminApi } from "../../api/endpoints";
import { SyntheticChip } from "../../components/DataNotice";
import DateInput from "../../components/DateInput";
import ErrorAlert from "../../components/ErrorAlert";
import Loading from "../../components/Loading";
import PageHeader from "../../components/PageHeader";
import StatCard from "../../components/StatCard";
import StatusChip from "../../components/StatusChip";
import { useAdminDate } from "../../components/useAdminDate";
import { fmtDate, fmtInt, fmtPct } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";

export default function DashboardPage() {
  const [date, setDate] = useAdminDate();
  const { data, error, loading } = useAsync(() => adminApi.dashboard(date || undefined), [date]);

  const fleetTotal = (data?.fleet ?? []).reduce((s, f) => s + Number(f.buses), 0);
  const available = data?.fleet.find((f) => f.availability === "AVAILABLE");
  const allocated = (data?.fleet ?? []).reduce((s, f) => s + Number(f.allocated ?? 0), 0);

  return (
    <>
      <PageHeader
        title="Dashboard"
        subtitle={data ? `Operations on ${fmtDate(data.date)}` : undefined}
        chips={<SyntheticChip />}
        actions={<DateInput value={date || data?.date || ""} onChange={setDate} />}
      />
      <ErrorAlert error={error} />
      {loading && !data ? (
        <Loading />
      ) : (
        data && (
          <>
            {data.pending_recommendations > 0 && (
              <Alert
                severity="info"
                sx={{ mb: 2 }}
                action={
                  <Button component={Link} to="/admin/recommendations?status=PENDING" size="small">
                    Review
                  </Button>
                }
              >
                {data.pending_recommendations} allocation recommendation(s) waiting for review.
              </Alert>
            )}
            {data.allocation_conflicts > 0 && (
              <Alert severity="warning" sx={{ mb: 2 }}>
                {data.allocation_conflicts} allocation conflict(s) on this day (e.g. an allocated bus is now under maintenance).
              </Alert>
            )}
            <Grid container spacing={2} sx={{ mb: 2 }}>
              <Grid size={{ xs: 6, md: 3 }}>
                <StatCard label="Fleet" value={fmtInt(fleetTotal)} hint={`${fmtInt(available?.buses)} available, ${fmtInt(allocated)} allocated`} />
              </Grid>
              <Grid size={{ xs: 6, md: 3 }}>
                <StatCard label="Passengers" value={fmtInt(data.demand.passengers)} hint={`${fmtInt(data.demand.trips)} trips operated`} />
              </Grid>
              <Grid size={{ xs: 6, md: 3 }}>
                <StatCard label="Standee-trips" value={fmtInt(data.demand.standee_trips)} hint="Σ standing passengers × trips" color="#e65100" />
              </Grid>
              <Grid size={{ xs: 6, md: 3 }}>
                <StatCard label="Overcrowded trips" value={fmtInt(data.demand.overcrowded_trips)} hint="above rated capacity" color="#c62828" />
              </Grid>
            </Grid>
            <Grid container spacing={2}>
              <Grid size={{ xs: 12, md: 7 }}>
                <Paper variant="outlined">
                  <Typography variant="subtitle1" sx={{ p: 1.5, pb: 0 }}>
                    Most crowded routes
                  </Typography>
                  <Table size="small">
                    <TableHead>
                      <TableRow>
                        <TableCell>Route</TableCell>
                        <TableCell align="right">Passengers</TableCell>
                        <TableCell align="right">Standee-trips</TableCell>
                        <TableCell align="right">Overcrowded share</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {data.most_crowded_routes.map((r) => (
                        <TableRow key={r.route_no}>
                          <TableCell>{r.route_no}</TableCell>
                          <TableCell align="right">{fmtInt(r.total_boarded)}</TableCell>
                          <TableCell align="right">{fmtInt(r.standee_trips)}</TableCell>
                          <TableCell align="right">{fmtPct(r.overcrowded_trip_share)}</TableCell>
                        </TableRow>
                      ))}
                      {data.most_crowded_routes.length === 0 && (
                        <TableRow>
                          <TableCell colSpan={4}>No trips operated on this day.</TableCell>
                        </TableRow>
                      )}
                    </TableBody>
                  </Table>
                </Paper>
              </Grid>
              <Grid size={{ xs: 12, md: 5 }}>
                <Paper variant="outlined" sx={{ mb: 2 }}>
                  <Typography variant="subtitle1" sx={{ p: 1.5, pb: 0 }}>
                    Fleet availability
                  </Typography>
                  <Table size="small">
                    <TableBody>
                      {data.fleet.map((f) => (
                        <TableRow key={f.availability}>
                          <TableCell>
                            <StatusChip status={f.availability} />
                          </TableCell>
                          <TableCell align="right">{fmtInt(f.buses)} buses</TableCell>
                          <TableCell align="right">{fmtInt(f.allocated)} allocated</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </Paper>
                <Paper variant="outlined">
                  <Typography variant="subtitle1" sx={{ p: 1.5, pb: 0 }}>
                    Complaints by status (all time)
                  </Typography>
                  <Table size="small">
                    <TableBody>
                      {Object.entries(data.complaints_by_status).map(([s, n]) => (
                        <TableRow key={s}>
                          <TableCell>
                            <StatusChip status={s} />
                          </TableCell>
                          <TableCell align="right">{fmtInt(n)}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </Paper>
              </Grid>
            </Grid>
          </>
        )
      )}
    </>
  );
}
