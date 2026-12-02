import { Alert, Chip, Tooltip } from "@mui/material";
import type { ReactNode } from "react";

/**
 * Provenance labels (decision D3 / D33). Operational data, crowding, demand, complaints and fares
 * are synthetic; route numbers, stops and timetables are real reference data from bmtc-gtfs (ODbL).
 */
export function SyntheticChip({ label = "Synthetic data" }: { label?: string }) {
  return (
    <Tooltip title="Generated for this academic project — not real BMTC operations data">
      <Chip size="small" color="warning" variant="outlined" label={label} data-testid="synthetic-chip" />
    </Tooltip>
  );
}

export function ReferenceChip({ label = "Reference data (bmtc-gtfs, ODbL)" }: { label?: string }) {
  return (
    <Tooltip title="Route, stop and timetable data derived from the community bmtc-gtfs dataset; see reference/SOURCES.md">
      <Chip size="small" color="info" variant="outlined" label={label} />
    </Tooltip>
  );
}

export function SyntheticNotice({ children }: { children?: ReactNode }) {
  return (
    <Alert severity="warning" variant="outlined" sx={{ my: 1 }} data-testid="synthetic-notice">
      {children ?? "Figures on this page come from synthetic (generated) operational data for an academic project. They are not real BMTC data."}
    </Alert>
  );
}

export function FareNotice() {
  return (
    <Alert severity="warning" variant="outlined" sx={{ my: 1 }} data-testid="fare-notice">
      Fares are <strong>illustrative synthetic values</strong> based on the number of stops travelled. They are not BMTC fares — check
      official BMTC sources before travelling.
    </Alert>
  );
}
