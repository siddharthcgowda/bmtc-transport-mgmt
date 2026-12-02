import { MenuItem, Paper, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField } from "@mui/material";
import { useMemo, useState } from "react";
import { adminApi } from "../../api/endpoints";
import { SyntheticChip } from "../../components/DataNotice";
import DateInput from "../../components/DateInput";
import ErrorAlert from "../../components/ErrorAlert";
import Loading from "../../components/Loading";
import PageHeader from "../../components/PageHeader";
import StatusChip from "../../components/StatusChip";
import { useAdminDate } from "../../components/useAdminDate";
import { fmtDate, humanize } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";

export default function FleetPage() {
  const [date, setDate] = useAdminDate();
  const { data, error, loading } = useAsync(() => adminApi.fleet(date || undefined), [date]);
  const [filter, setFilter] = useState("ALL");
  const [q, setQ] = useState("");

  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const b of data?.buses ?? []) c[b.availability] = (c[b.availability] ?? 0) + 1;
    return c;
  }, [data]);
  const rows = (data?.buses ?? []).filter(
    (b) =>
      (filter === "ALL" || (filter === "UNALLOCATED" ? b.availability === "AVAILABLE" && !b.allocated_route_no : b.availability === filter)) &&
      (!q || b.registration_no.toLowerCase().includes(q.toLowerCase()) || (b.allocated_route_no ?? "").toLowerCase().includes(q.toLowerCase())),
  );

  return (
    <>
      <PageHeader
        title="Fleet status"
        subtitle={data ? `${data.buses.length} buses on ${fmtDate(data.date)} — ${Object.entries(counts).map(([k, v]) => `${v} ${humanize(k).toLowerCase()}`).join(", ")}` : undefined}
        chips={<SyntheticChip label="Synthetic fleet" />}
        actions={<DateInput value={date || data?.date || ""} onChange={setDate} />}
      />
      <Stack direction="row" spacing={2} sx={{ mb: 2 }}>
        <TextField select size="small" label="Show" value={filter} onChange={(e) => setFilter(e.target.value)} sx={{ minWidth: 200 }}>
          <MenuItem value="ALL">All buses</MenuItem>
          <MenuItem value="AVAILABLE">Available</MenuItem>
          <MenuItem value="UNALLOCATED">Available, not allocated</MenuItem>
          <MenuItem value="MAINTENANCE">Maintenance</MenuItem>
          <MenuItem value="BREAKDOWN">Breakdown</MenuItem>
        </TextField>
        <TextField size="small" label="Search registration or route" value={q} onChange={(e) => setQ(e.target.value)} />
      </Stack>
      <ErrorAlert error={error} />
      {loading && !data ? (
        <Loading />
      ) : (
        <TableContainer component={Paper} variant="outlined" sx={{ maxHeight: "70vh" }}>
          <Table size="small" stickyHeader aria-label="Fleet">
            <TableHead>
              <TableRow>
                <TableCell>Bus</TableCell>
                <TableCell>Registration</TableCell>
                <TableCell>Availability</TableCell>
                <TableCell>Reason</TableCell>
                <TableCell>Allocated route</TableCell>
                <TableCell>Source</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {rows.map((b) => (
                <TableRow key={b.bus_id}>
                  <TableCell>{b.bus_id}</TableCell>
                  <TableCell>{b.registration_no}</TableCell>
                  <TableCell>
                    <StatusChip status={b.availability} />
                  </TableCell>
                  <TableCell>{b.reason ?? ""}</TableCell>
                  <TableCell>{b.allocated_route_no ?? "—"}</TableCell>
                  <TableCell>{b.allocation_source ? humanize(b.allocation_source) : ""}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </>
  );
}
