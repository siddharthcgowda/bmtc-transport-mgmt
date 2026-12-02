import SwapVertIcon from "@mui/icons-material/SwapVert";
import { Alert, Button, Chip, IconButton, Paper, Stack, Table, TableBody, TableCell, TableHead, TableRow, Tooltip } from "@mui/material";
import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router";
import { publicApi } from "../../api/endpoints";
import { FareNotice } from "../../components/DataNotice";
import ErrorAlert from "../../components/ErrorAlert";
import Loading from "../../components/Loading";
import PageHeader from "../../components/PageHeader";
import StopAutocomplete from "../../components/StopAutocomplete";
import { directionLabel, fmtInr, fmtNum } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";

export default function SearchPage() {
  const [params, setParams] = useSearchParams();
  const qFrom = params.get("from") ?? "";
  const qTo = params.get("to") ?? "";
  const [from, setFrom] = useState(qFrom);
  const [to, setTo] = useState(qTo);
  const enabled = Boolean(qFrom && qTo);
  const { data, error, loading } = useAsync(() => publicApi.search(qFrom, qTo), [qFrom, qTo], enabled);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (from.trim() && to.trim()) setParams({ from: from.trim(), to: to.trim() });
  };

  return (
    <>
      <PageHeader title="Plan a journey" subtitle="Find routes that serve both stops in this order. Choose stop names from the suggestions." />
      <Paper variant="outlined" component="form" onSubmit={submit} sx={{ p: 2, mb: 2 }}>
        <Stack direction={{ xs: "column", md: "row" }} spacing={2} alignItems={{ md: "center" }}>
          <StopAutocomplete label="From stop" value={from} onChange={setFrom} />
          <Tooltip title="Swap">
            <IconButton
              aria-label="Swap stops"
              onClick={() => {
                setFrom(to);
                setTo(from);
              }}
            >
              <SwapVertIcon />
            </IconButton>
          </Tooltip>
          <StopAutocomplete label="To stop" value={to} onChange={setTo} />
          <Button type="submit" variant="contained" disabled={!from.trim() || !to.trim()}>
            Search
          </Button>
        </Stack>
      </Paper>
      <ErrorAlert error={error} />
      {enabled && loading && <Loading label="Searching…" />}
      {enabled && !loading && data && (
        <>
          <FareNotice />
          {data.options.length === 0 ? (
            <Alert severity="info">
              No route goes from “{data.from}” to “{data.to}” in that order. Check the exact stop names, or try the reverse direction.
            </Alert>
          ) : (
            <Paper variant="outlined">
              <Table size="small" aria-label="Journey options">
                <TableHead>
                  <TableRow>
                    <TableCell>Route</TableCell>
                    <TableCell>Direction</TableCell>
                    <TableCell align="right">Stops</TableCell>
                    <TableCell align="right">Distance (km)</TableCell>
                    <TableCell align="right">Scheduled time (min)</TableCell>
                    <TableCell align="right">Fare (synthetic)</TableCell>
                    <TableCell />
                  </TableRow>
                </TableHead>
                <TableBody>
                  {data.options.map((o) => (
                    <TableRow key={`${o.route_no}-${o.direction}`}>
                      <TableCell>
                        <Link to={`/routes/${encodeURIComponent(o.route_no)}`}>
                          <strong>{o.route_no}</strong>
                        </Link>{" "}
                        {o.service_type !== "ORDINARY" && <Chip size="small" label={o.service_type.replace("_", " ")} color="info" />}
                      </TableCell>
                      <TableCell>{directionLabel(o.direction)}</TableCell>
                      <TableCell align="right">{o.stop_intervals}</TableCell>
                      <TableCell align="right">{fmtNum(o.distance_km, 2)}</TableCell>
                      <TableCell align="right">{fmtNum(o.scheduled_minutes, 0)}</TableCell>
                      <TableCell align="right">{fmtInr(o.fare_inr)}</TableCell>
                      <TableCell>
                        <Button
                          size="small"
                          component={Link}
                          to={`/fare?${new URLSearchParams({ route: o.route_no, direction: o.direction, board: o.board_at, alight: o.alight_at })}`}
                        >
                          Fare details
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </Paper>
          )}
        </>
      )}
    </>
  );
}
