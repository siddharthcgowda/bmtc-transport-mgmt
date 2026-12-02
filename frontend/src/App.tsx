import { Navigate, Route, Routes } from "react-router";
import { AuthProvider } from "./auth/AuthContext";
import RequireAdmin from "./auth/RequireAdmin";
import AdminLayout from "./components/AdminLayout";
import PublicLayout from "./components/PublicLayout";
import AllocationsPage from "./pages/admin/AllocationsPage";
import ComplaintsAdminPage from "./pages/admin/ComplaintsAdminPage";
import DashboardPage from "./pages/admin/DashboardPage";
import DemandPage from "./pages/admin/DemandPage";
import FleetPage from "./pages/admin/FleetPage";
import HistoryPage from "./pages/admin/HistoryPage";
import LoginPage from "./pages/admin/LoginPage";
import MaintenancePage from "./pages/admin/MaintenancePage";
import ModelsPage from "./pages/admin/ModelsPage";
import RecommendationDetailPage from "./pages/admin/RecommendationDetailPage";
import RecommendationsPage from "./pages/admin/RecommendationsPage";
import SettingsPage from "./pages/admin/SettingsPage";
import ComplaintFormPage from "./pages/public/ComplaintFormPage";
import FarePage from "./pages/public/FarePage";
import HomePage from "./pages/public/HomePage";
import NotFoundPage from "./pages/public/NotFoundPage";
import RouteDetailPage from "./pages/public/RouteDetailPage";
import RoutesPage from "./pages/public/RoutesPage";
import SearchPage from "./pages/public/SearchPage";
import TrackComplaintPage from "./pages/public/TrackComplaintPage";

export default function App() {
  return (
    <Routes>
      <Route element={<PublicLayout />}>
        <Route index element={<HomePage />} />
        <Route path="routes" element={<RoutesPage />} />
        <Route path="routes/:routeNo" element={<RouteDetailPage />} />
        <Route path="search" element={<SearchPage />} />
        <Route path="fare" element={<FarePage />} />
        <Route path="complaints/new" element={<ComplaintFormPage />} />
        <Route path="complaints/track" element={<TrackComplaintPage />} />
        <Route path="complaints/track/:code" element={<TrackComplaintPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
      <Route
        path="admin/*"
        element={
          <AuthProvider>
            <AdminRoutes />
          </AuthProvider>
        }
      />
    </Routes>
  );
}

function AdminRoutes() {
  return (
    <Routes>
      <Route path="login" element={<LoginPage />} />
      <Route element={<RequireAdmin />}>
        <Route element={<AdminLayout />}>
          <Route index element={<DashboardPage />} />
          <Route path="fleet" element={<FleetPage />} />
          <Route path="allocations" element={<AllocationsPage />} />
          <Route path="history" element={<HistoryPage />} />
          <Route path="maintenance" element={<MaintenancePage />} />
          <Route path="demand" element={<DemandPage />} />
          <Route path="models" element={<ModelsPage />} />
          <Route path="recommendations" element={<RecommendationsPage />} />
          <Route path="recommendations/:id" element={<RecommendationDetailPage />} />
          <Route path="complaints" element={<ComplaintsAdminPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="*" element={<Navigate to="/admin" replace />} />
        </Route>
      </Route>
    </Routes>
  );
}
