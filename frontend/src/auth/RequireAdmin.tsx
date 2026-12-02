import { Navigate, Outlet, useLocation } from "react-router";
import Loading from "../components/Loading";
import { useAuth } from "./AuthContext";

/** Guards the admin area: unauthenticated visitors are sent to the login page. */
export default function RequireAdmin() {
  const { user, checking } = useAuth();
  const loc = useLocation();
  if (checking) return <Loading label="Checking session…" />;
  if (!user) return <Navigate to="/admin/login" replace state={{ from: loc.pathname + loc.search }} />;
  return <Outlet />;
}
