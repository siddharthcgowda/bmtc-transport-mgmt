import { Alert, AlertTitle, Button, MenuItem, Paper, Rating, Stack, TextField, ToggleButton, ToggleButtonGroup, Typography } from "@mui/material";
import { EMPTY_SELECT } from "../../lib/selectProps";
import Grid from "@mui/material/Grid2";
import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import { ApiError } from "../../api/client";
import { publicApi } from "../../api/endpoints";
import { COMPLAINT_CATEGORIES, type ComplaintCategory, type ComplaintIn, type ComplaintKind } from "../../api/types";
import ErrorAlert from "../../components/ErrorAlert";
import PageHeader from "../../components/PageHeader";
import { humanize } from "../../lib/format";
import { toApiError, useAsync } from "../../lib/useAsync";

/** Builds the POST body, leaving out empty optional fields (the API rejects unknown or malformed ones). */
export function buildComplaint(f: {
  kind: ComplaintKind;
  category: ComplaintCategory | "";
  description: string;
  routeNo: string;
  bus: string;
  incidentDate: string;
  rating: number | null;
  name: string;
  phone: string;
  email: string;
}): ComplaintIn {
  const body: ComplaintIn = { kind: f.kind, category: f.category as ComplaintCategory, description: f.description.trim() };
  if (f.routeNo) body.route_no = f.routeNo;
  if (f.bus.trim()) body.bus_registration = f.bus.trim().toUpperCase();
  if (f.incidentDate) body.incident_date = f.incidentDate;
  if (f.rating) body.rating = f.rating;
  const contact: NonNullable<ComplaintIn["contact"]> = {};
  if (f.name.trim()) contact.name = f.name.trim();
  if (f.phone.trim()) contact.phone = f.phone.trim();
  if (f.email.trim()) contact.email = f.email.trim();
  if (Object.keys(contact).length) body.contact = contact;
  return body;
}

export default function ComplaintFormPage() {
  const routes = useAsync(() => publicApi.routes(), []);
  const [kind, setKind] = useState<ComplaintKind>("COMPLAINT");
  const [category, setCategory] = useState<ComplaintCategory | "">("");
  const [description, setDescription] = useState("");
  const [routeNo, setRouteNo] = useState("");
  const [bus, setBus] = useState("");
  const [incidentDate, setIncidentDate] = useState("");
  const [rating, setRating] = useState<number | null>(null);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const [code, setCode] = useState<string | null>(null);

  const descLen = description.trim().length;
  const valid = category !== "" && descLen >= 10 && descLen <= 2000;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!valid) return;
    setBusy(true);
    setErr(null);
    try {
      const r = await publicApi.submitComplaint(buildComplaint({ kind, category, description, routeNo, bus, incidentDate, rating, name, phone, email }));
      setCode(r.tracking_code);
    } catch (e2) {
      setErr(toApiError(e2));
    } finally {
      setBusy(false);
    }
  };

  if (code) {
    return (
      <>
        <PageHeader title="Thank you" />
        <Alert severity="success" data-testid="complaint-submitted">
          <AlertTitle>Your {kind === "FEEDBACK" ? "feedback" : "complaint"} has been recorded</AlertTitle>
          Tracking code: <strong style={{ fontSize: 18 }}>{code}</strong>
          <br />
          Keep this code to check the status later. Contact details are only visible to administrators.
        </Alert>
        <Stack direction="row" spacing={2} sx={{ mt: 2 }}>
          <Button variant="contained" component={Link} to={`/complaints/track/${code}`}>
            Track it now
          </Button>
          <Button onClick={() => window.location.reload()}>Submit another</Button>
        </Stack>
      </>
    );
  }

  return (
    <>
      <PageHeader title="Complaint or feedback" subtitle="No login needed. You will receive a tracking code." />
      <Paper variant="outlined" component="form" onSubmit={submit} sx={{ p: 2 }} noValidate>
        <Grid container spacing={2}>
          <Grid size={12}>
            <ToggleButtonGroup exclusive size="small" value={kind} onChange={(_, v) => v && setKind(v)} aria-label="Kind">
              <ToggleButton value="COMPLAINT">Complaint</ToggleButton>
              <ToggleButton value="FEEDBACK">Feedback</ToggleButton>
            </ToggleButtonGroup>
          </Grid>
          <Grid size={{ xs: 12, md: 6 }}>
            <TextField select fullWidth size="small" label="Category" value={category} onChange={(e) => setCategory(e.target.value as ComplaintCategory)} required>
              {COMPLAINT_CATEGORIES.map((c) => (
                <MenuItem key={c} value={c}>
                  {humanize(c)}
                </MenuItem>
              ))}
            </TextField>
          </Grid>
          <Grid size={{ xs: 12, md: 6 }}>
            <TextField select fullWidth size="small" label="Route (optional)" value={routeNo} onChange={(e) => setRouteNo(e.target.value)} slotProps={EMPTY_SELECT}>
              <MenuItem value="">
                <em>Not route-specific</em>
              </MenuItem>
              {(routes.data?.routes ?? []).map((r) => (
                <MenuItem key={r.route_id} value={r.route_no}>
                  {r.route_no} — {r.destination}
                </MenuItem>
              ))}
            </TextField>
          </Grid>
          <Grid size={12}>
            <TextField
              fullWidth
              multiline
              minRows={4}
              label="Description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              required
              error={descLen > 0 && (descLen < 10 || descLen > 2000)}
              helperText={`${descLen}/2000 characters (at least 10)`}
            />
          </Grid>
          <Grid size={{ xs: 12, md: 4 }}>
            <TextField fullWidth size="small" label="Bus registration (optional)" placeholder="e.g. SYN-BUS-0001" value={bus} onChange={(e) => setBus(e.target.value)} />
          </Grid>
          <Grid size={{ xs: 12, md: 4 }}>
            <TextField
              fullWidth
              size="small"
              type="date"
              label="Date of incident (optional)"
              value={incidentDate}
              onChange={(e) => setIncidentDate(e.target.value)}
              slotProps={{ inputLabel: { shrink: true } }}
            />
          </Grid>
          <Grid size={{ xs: 12, md: 4 }}>
            <Stack direction="row" alignItems="center" spacing={1}>
              <Typography variant="body2">Rating (optional)</Typography>
              <Rating value={rating} onChange={(_, v) => setRating(v)} />
            </Stack>
          </Grid>
          <Grid size={12}>
            <Typography variant="subtitle2">Contact details (optional, visible only to administrators)</Typography>
          </Grid>
          <Grid size={{ xs: 12, md: 4 }}>
            <TextField fullWidth size="small" label="Name" value={name} onChange={(e) => setName(e.target.value)} />
          </Grid>
          <Grid size={{ xs: 12, md: 4 }}>
            <TextField fullWidth size="small" label="Phone" value={phone} onChange={(e) => setPhone(e.target.value)} />
          </Grid>
          <Grid size={{ xs: 12, md: 4 }}>
            <TextField fullWidth size="small" label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
          </Grid>
          <Grid size={12}>
            <ErrorAlert error={err} />
            <Button type="submit" variant="contained" disabled={!valid || busy}>
              {busy ? "Submitting…" : "Submit"}
            </Button>
          </Grid>
        </Grid>
      </Paper>
    </>
  );
}
