import { Chip } from "@mui/material";
import { humanize } from "../lib/format";

const COLORS: Record<string, "default" | "primary" | "success" | "warning" | "error" | "info"> = {
  OPEN: "warning",
  IN_PROGRESS: "info",
  RESOLVED: "success",
  REJECTED: "default",
  PENDING: "warning",
  APPROVED: "success",
  SUPERSEDED: "default",
  AVAILABLE: "success",
  MAINTENANCE: "warning",
  BREAKDOWN: "error",
  UNAVAILABLE: "error",
  RETIRED: "default",
  ACTIVE: "success",
};

export default function StatusChip({ status }: { status: string | null | undefined }) {
  const s = status ?? "";
  return <Chip size="small" label={humanize(s)} color={COLORS[s.toUpperCase()] ?? "default"} />;
}
