import { Chip, InputAdornment, Paper, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField } from "@mui/material";
import SearchIcon from "@mui/icons-material/Search";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import { publicApi } from "../../api/endpoints";
import type { RouteSummary } from "../../api/types";
import { ReferenceChip } from "../../components/DataNotice";
import ErrorAlert from "../../components/ErrorAlert";
import Loading from "../../components/Loading";
import PageHeader from "../../components/PageHeader";
import { fmtNum } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";

export function filterRoutes(routes: RouteSummary[], q: string): RouteSummary[] {
  const s = q.trim().toLowerCase();
  if (!s) return routes;
  return routes.filter((r) => [r.route_no, r.origin, r.destination, r.service_name].some((x) => x?.toLowerCase().includes(s)));
}

export default function RoutesPage() {
  const { data, error, loading } = useAsync(() => publicApi.routes(), []);
  const [q, setQ] = useState("");
  const nav = useNavigate();
  const rows = useMemo(() => filterRoutes(data?.routes ?? [], q), [data, q]);

  return (
    <>
      <PageHeader
        title="Routes"
        subtitle="Routes that start or end at Banashankari TTMC (shown in the source data as “Banashankari Bus Station”)."
        chips={<ReferenceChip />}
      />
      <TextField
        size="small"
        placeholder="Filter by route number or place"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        sx={{ mb: 2, minWidth: 320 }}
        slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchIcon /></InputAdornment> }, htmlInput: { "aria-label": "Filter routes" } }}
      />
      <ErrorAlert error={error} />
      {loading ? (
        <Loading />
      ) : (
        <TableContainer component={Paper} variant="outlined">
          <Table size="small" aria-label="Routes">
            <TableHead>
              <TableRow>
                <TableCell>Route</TableCell>
                <TableCell>Service</TableCell>
                <TableCell>From</TableCell>
                <TableCell>To</TableCell>
                <TableCell align="right">Stops</TableCell>
                <TableCell align="right">Distance (km)</TableCell>
                <TableCell align="right">Round trip (min)</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {rows.map((r) => (
                <TableRow key={r.route_id} hover sx={{ cursor: "pointer" }} onClick={() => nav(`/routes/${encodeURIComponent(r.route_no)}`)}>
                  <TableCell>
                    <Link to={`/routes/${encodeURIComponent(r.route_no)}`} onClick={(e) => e.stopPropagation()}>
                      <strong>{r.route_no}</strong>
                    </Link>
                  </TableCell>
                  <TableCell>
                    <Chip size="small" label={r.service_name} color={r.service_type === "ORDINARY" ? "default" : "info"} />
                  </TableCell>
                  <TableCell>{r.origin}</TableCell>
                  <TableCell>{r.destination}</TableCell>
                  <TableCell align="right">{r.stops}</TableCell>
                  <TableCell align="right">{fmtNum(r.distance_km)}</TableCell>
                  <TableCell align="right">{fmtNum(r.round_trip_min, 0)}</TableCell>
                </TableRow>
              ))}
              {rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={7}>No routes match “{q}”.</TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </>
  );
}
