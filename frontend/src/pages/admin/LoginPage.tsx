import LockIcon from "@mui/icons-material/Lock";
import { Alert, Box, Button, Paper, Stack, TextField, Typography } from "@mui/material";
import { useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router";
import { ApiError } from "../../api/client";
import { useAuth } from "../../auth/AuthContext";
import ErrorAlert from "../../components/ErrorAlert";
import Loading from "../../components/Loading";
import { toApiError } from "../../lib/useAsync";

export default function LoginPage() {
  const { user, checking, login } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const from = (loc.state as { from?: string } | null)?.from ?? "/admin";
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);

  if (checking) return <Loading label="Checking session…" />;
  if (user) return <Navigate to={from} replace />;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      await login(username.trim(), password);
      nav(from, { replace: true });
    } catch (e2) {
      setErr(toApiError(e2));
      setPassword("");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center", p: 2 }}>
      <Paper variant="outlined" sx={{ p: 4, width: "100%", maxWidth: 400 }} component="form" onSubmit={submit}>
        <Stack spacing={2}>
          <Stack direction="row" spacing={1} alignItems="center">
            <LockIcon color="secondary" />
            <Typography variant="h5" component="h1">
              Administrator login
            </Typography>
          </Stack>
          <TextField label="Username" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoFocus required />
          <TextField
            label="Password"
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            required
          />
          <ErrorAlert error={err} />
          <Button type="submit" variant="contained" disabled={busy || !username.trim() || !password}>
            {busy ? "Signing in…" : "Sign in"}
          </Button>
          <Alert severity="info" variant="outlined">
            Admin accounts are created with <code>python -m backend.manage create-admin</code>; there are no default credentials.
          </Alert>
          <Button component={Link} to="/" size="small">
            Back to passenger site
          </Button>
        </Stack>
      </Paper>
    </Box>
  );
}
