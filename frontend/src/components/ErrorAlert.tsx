import { Alert, AlertTitle } from "@mui/material";
import type { ApiError } from "../api/client";

const TITLES: Record<number, string> = {
  0: "Connection problem",
  401: "Not signed in",
  403: "Not allowed",
  404: "Not found",
  409: "Rejected by a database rule",
  422: "Please check the input",
  429: "Too many attempts",
};

/** Shows the API's own error message; 409 messages come from database triggers / procedures. */
export default function ErrorAlert({ error, onClose }: { error?: ApiError | null; onClose?: () => void }) {
  if (!error) return null;
  const fields = error.fieldErrors;
  return (
    <Alert severity="error" onClose={onClose} sx={{ my: 1 }} data-testid="api-error">
      <AlertTitle>{TITLES[error.status] ?? `Error ${error.status}`}</AlertTitle>
      {error.message}
      {fields.length > 0 && (
        <ul style={{ margin: "4px 0 0", paddingLeft: 20 }}>
          {fields.map((f, i) => (
            <li key={i}>
              <code>{f.field}</code>: {f.message}
            </li>
          ))}
        </ul>
      )}
    </Alert>
  );
}
