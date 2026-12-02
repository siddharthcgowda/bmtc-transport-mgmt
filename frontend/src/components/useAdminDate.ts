import { useSearchParams } from "react-router";

/**
 * Date selection shared by admin pages, kept in the URL (?date=YYYY-MM-DD) so it survives reloads
 * and links. Empty means "let the API choose" (the latest allocated day).
 */
export function useAdminDate(): [string, (d: string) => void] {
  const [params, setParams] = useSearchParams();
  const date = params.get("date") ?? "";
  const set = (d: string) => {
    const next = new URLSearchParams(params);
    if (d) next.set("date", d);
    else next.delete("date");
    setParams(next, { replace: true });
  };
  return [date, set];
}
