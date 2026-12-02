import { Autocomplete, TextField } from "@mui/material";
import { useEffect, useState } from "react";
import { publicApi } from "../api/endpoints";
import type { StopMatch } from "../api/types";

/** Stop-name search box backed by GET /api/public/stops?q= (≥ 2 characters, debounced). */
export default function StopAutocomplete({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  const [input, setInput] = useState(value);
  const [options, setOptions] = useState<StopMatch[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => setInput(value), [value]);

  useEffect(() => {
    const q = input.trim();
    if (q.length < 2) {
      setOptions([]);
      return;
    }
    let alive = true;
    const t = setTimeout(() => {
      setLoading(true);
      publicApi
        .stops(q)
        .then((r) => alive && setOptions(r.stops))
        .catch(() => alive && setOptions([]))
        .finally(() => alive && setLoading(false));
    }, 250);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [input]);

  return (
    <Autocomplete
      freeSolo
      options={options.map((o) => o.stop_name)}
      filterOptions={(x) => x}
      loading={loading}
      inputValue={input}
      onInputChange={(_, v) => {
        setInput(v);
        onChange(v);
      }}
      renderOption={(props, opt) => {
        const m = options.find((o) => o.stop_name === opt);
        const { key, ...rest } = props as typeof props & { key: string };
        return (
          <li key={key} {...rest}>
            {opt}
            {m ? <span style={{ marginLeft: 8, opacity: 0.6, fontSize: 12 }}>{m.routes} route{m.routes === 1 ? "" : "s"}</span> : null}
          </li>
        );
      }}
      renderInput={(params) => <TextField {...params} label={label} size="small" required />}
      sx={{ minWidth: 280, flex: 1 }}
    />
  );
}
