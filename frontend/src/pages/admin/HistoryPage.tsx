import { Paper, Table, TableBody, TableCell, TableContainer, TableHead, TableRow } from "@mui/material";
import { adminApi } from "../../api/endpoints";
import DateInput from "../../components/DateInput";
import ErrorAlert from "../../components/ErrorAlert";
import Loading from "../../components/Loading";
import PageHeader from "../../components/PageHeader";
import { useAdminDate } from "../../components/useAdminDate";
import { fmtDate, fmtDateTime, humanize } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";

export default function HistoryPage() {
  const [date, setDate] = useAdminDate();
  const { data, error, loading } = useAsync(() => adminApi.history(date || undefined), [date]);
  return (
    <>
      <PageHeader
        title="Allocation history"
        subtitle={data ? `Audit trail for ${fmtDate(data.date)}, written by database triggers with the acting admin (latest first, up to 500).` : undefined}
        actions={<DateInput value={date || data?.date || ""} onChange={setDate} />}
      />
      <ErrorAlert error={error} />
      {loading && !data ? (
        <Loading />
      ) : (
        <TableContainer component={Paper} variant="outlined" sx={{ maxHeight: "75vh" }}>
          <Table size="small" stickyHeader aria-label="Allocation history">
            <TableHead>
              <TableRow>
                <TableCell>#</TableCell>
                <TableCell>When</TableCell>
                <TableCell>Bus</TableCell>
                <TableCell>Action</TableCell>
                <TableCell>Old route</TableCell>
                <TableCell>New route</TableCell>
                <TableCell>Source</TableCell>
                <TableCell>Changed by</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {(data?.history ?? []).map((h) => (
                <TableRow key={h.history_id}>
                  <TableCell>{h.history_id}</TableCell>
                  <TableCell>{fmtDateTime(h.changed_at)}</TableCell>
                  <TableCell>{h.bus_id}</TableCell>
                  <TableCell>{humanize(h.action)}</TableCell>
                  <TableCell>{h.old_route ?? "—"}</TableCell>
                  <TableCell>{h.new_route ?? "—"}</TableCell>
                  <TableCell>{h.source ? humanize(h.source) : "—"}</TableCell>
                  <TableCell>{h.changed_by ?? "system / data load"}</TableCell>
                </TableRow>
              ))}
              {data && data.history.length === 0 && (
                <TableRow>
                  <TableCell colSpan={8}>No changes recorded for this day.</TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </>
  );
}
