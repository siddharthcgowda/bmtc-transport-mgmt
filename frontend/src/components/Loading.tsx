import { Box, CircularProgress } from "@mui/material";

export default function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <Box sx={{ display: "flex", alignItems: "center", gap: 2, py: 4, justifyContent: "center" }} role="status">
      <CircularProgress size={24} />
      <span>{label}</span>
    </Box>
  );
}
