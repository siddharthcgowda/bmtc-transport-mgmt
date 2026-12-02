import { TextField } from "@mui/material";

export default function DateInput({ label = "Date", value, onChange, min, max }: { label?: string; value: string; onChange: (v: string) => void; min?: string; max?: string }) {
  return (
    <TextField
      label={label}
      type="date"
      size="small"
      value={value}
      onChange={(e) => onChange(e.target.value)}
      slotProps={{ inputLabel: { shrink: true }, htmlInput: { min, max } }}
    />
  );
}
