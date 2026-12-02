import { Button, Paper, Stack, Step, StepLabel, Stepper, TextField, Typography } from "@mui/material";
import { useEffect, useState, type FormEvent } from "react";
import { useNavigate, useParams } from "react-router";
import { publicApi } from "../../api/endpoints";
import ErrorAlert from "../../components/ErrorAlert";
import Loading from "../../components/Loading";
import PageHeader from "../../components/PageHeader";
import StatusChip from "../../components/StatusChip";
import { fmtDateTime, humanize } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";

export default function TrackComplaintPage() {
  const { code = "" } = useParams();
  const nav = useNavigate();
  const [input, setInput] = useState(code);
  useEffect(() => setInput(code), [code]);
  const { data, error, loading } = useAsync(() => publicApi.trackComplaint(code), [code], Boolean(code));

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const c = input.trim().toUpperCase();
    if (c) nav(`/complaints/track/${encodeURIComponent(c)}`);
  };

  const c = data?.complaint;
  return (
    <>
      <PageHeader title="Track a complaint" subtitle="Enter the tracking code you received, e.g. CMP-20261201-AB12CD." />
      <Paper variant="outlined" component="form" onSubmit={submit} sx={{ p: 2, mb: 2 }}>
        <Stack direction="row" spacing={2}>
          <TextField size="small" label="Tracking code" value={input} onChange={(e) => setInput(e.target.value)} sx={{ minWidth: 280 }} />
          <Button type="submit" variant="contained" disabled={!input.trim()}>
            Track
          </Button>
        </Stack>
      </Paper>
      {code && loading && <Loading />}
      <ErrorAlert error={error} />
      {code && c && !loading && (
        <Paper variant="outlined" sx={{ p: 2 }} data-testid="complaint-status">
          <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1 }}>
            <Typography variant="h6">{c.tracking_code}</Typography>
            <StatusChip status={c.status} />
          </Stack>
          <Typography variant="body2">
            {humanize(c.kind)} · {humanize(c.category)}
            {c.refs?.route_no ? ` · route ${c.refs.route_no}` : ""}
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            Submitted {fmtDateTime(c.created_at)} · last updated {fmtDateTime(c.updated_at)}
          </Typography>
          <Stepper orientation="vertical" activeStep={c.status_history.length}>
            {c.status_history.map((h, i) => (
              <Step key={i} completed>
                <StepLabel optional={<Typography variant="caption">{fmtDateTime(h.at)}</Typography>}>{humanize(h.status)}</StepLabel>
              </Step>
            ))}
          </Stepper>
        </Paper>
      )}
    </>
  );
}
