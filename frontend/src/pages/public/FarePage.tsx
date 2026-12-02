import { Alert, Box, Button, MenuItem, Paper, Stack, TextField, Typography } from "@mui/material";
import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router";
import { ApiError } from "../../api/client";
import { publicApi } from "../../api/endpoints";
import type { Direction, FareQuote } from "../../api/types";
import { FareNotice, SyntheticChip } from "../../components/DataNotice";
import ErrorAlert from "../../components/ErrorAlert";
import PageHeader from "../../components/PageHeader";
import { directionLabel, fmtInr } from "../../lib/format";
import { toApiError, useAsync } from "../../lib/useAsync";

export default function FarePage() {
  const [params] = useSearchParams();
  const [route, setRoute] = useState(params.get("route") ?? "");
  const [direction, setDirection] = useState<Direction>((params.get("direction") as Direction) || "FROM_TTMC");
  const [board, setBoard] = useState(params.get("board") ?? "");
  const [alight, setAlight] = useState(params.get("alight") ?? "");
  const [quote, setQuote] = useState<FareQuote | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);

  const routes = useAsync(() => publicApi.routes(), []);
  const detail = useAsync(() => publicApi.route(route), [route], Boolean(route));
  const stops = detail.data?.route.stops[direction] ?? [];

  const doQuote = async (r = route, d = direction, b = board, a = alight) => {
    setBusy(true);
    setErr(null);
    setQuote(null);
    try {
      setQuote(await publicApi.fare(r, d, b, a));
    } catch (e) {
      setErr(toApiError(e));
    } finally {
      setBusy(false);
    }
  };

  // A link from the journey search arrives fully filled in: quote straight away.
  useEffect(() => {
    if (params.get("route") && params.get("direction") && params.get("board") && params.get("alight")) void doQuote();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void doQuote();
  };

  return (
    <>
      <PageHeader
        title="Fare quote"
        subtitle="The fare depends on how many stops you travel on one route and direction (stop-count fare model)."
        chips={<SyntheticChip label="Synthetic fares" />}
      />
      <FareNotice />
      <Paper variant="outlined" component="form" onSubmit={submit} sx={{ p: 2, mb: 2 }}>
        <Stack direction={{ xs: "column", md: "row" }} spacing={2}>
          <TextField
            select
            size="small"
            label="Route"
            value={routes.data ? route : ""}
            onChange={(e) => {
              setRoute(e.target.value);
              setBoard("");
              setAlight("");
              setQuote(null);
            }}
            sx={{ minWidth: 160 }}
            required
          >
            {(routes.data?.routes ?? []).map((r) => (
              <MenuItem key={r.route_id} value={r.route_no}>
                {r.route_no} — {r.destination}
              </MenuItem>
            ))}
          </TextField>
          <TextField
            select
            size="small"
            label="Direction"
            value={direction}
            onChange={(e) => {
              setDirection(e.target.value as Direction);
              setBoard("");
              setAlight("");
              setQuote(null);
            }}
            sx={{ minWidth: 220 }}
          >
            <MenuItem value="FROM_TTMC">{directionLabel("FROM_TTMC")}</MenuItem>
            <MenuItem value="TO_TTMC">{directionLabel("TO_TTMC")}</MenuItem>
          </TextField>
          <StopSelect label="Board at" value={board} onChange={setBoard} options={stops.map((s) => `${s.stop_sequence}|${s.stop_name}`)} />
          <StopSelect label="Get off at" value={alight} onChange={setAlight} options={stops.map((s) => `${s.stop_sequence}|${s.stop_name}`)} />
          <Button type="submit" variant="contained" disabled={!route || !board || !alight || busy}>
            {busy ? "Quoting…" : "Get fare"}
          </Button>
        </Stack>
      </Paper>
      <ErrorAlert error={routes.error ?? detail.error ?? err} />
      {quote && (
        <Alert severity="success" icon={false} data-testid="fare-result">
          <Stack direction="row" spacing={1} alignItems="center">
            <Typography variant="h4" component="p">
              {fmtInr(quote.fare.fare_inr)}
            </Typography>
            <SyntheticChip label="Synthetic fare" />
          </Stack>
          <Box>
            Route {quote.fare.route_no}, {directionLabel(quote.fare.direction)}: {quote.fare.board_at} → {quote.fare.alight_at},{" "}
            {quote.fare.stop_intervals} stop{quote.fare.stop_intervals === 1 ? "" : "s"} (fare slab {quote.fare.fare_slab_id}).
          </Box>
          <Typography variant="caption">{quote.note}</Typography>
        </Alert>
      )}
    </>
  );
}

/** Options are "sequence|name" so stops are listed in route order; the API takes the name. */
function StopSelect({ label, value, onChange, options }: { label: string; value: string; onChange: (v: string) => void; options: string[] }) {
  const names = options.map((o) => o.split("|").slice(1).join("|"));
  const shown = value && !names.includes(value) ? [`0|${value}`, ...options] : options;
  return (
    <TextField select size="small" label={label} value={value} onChange={(e) => onChange(e.target.value)} sx={{ minWidth: 220, flex: 1 }} required>
      {shown.map((o) => {
        const [seq, ...rest] = o.split("|");
        const name = rest.join("|");
        return (
          <MenuItem key={o} value={name}>
            {seq !== "0" ? `${seq}. ` : ""}
            {name}
          </MenuItem>
        );
      })}
    </TextField>
  );
}
