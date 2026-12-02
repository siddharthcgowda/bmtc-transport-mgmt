import AssessmentIcon from "@mui/icons-material/Assessment";
import BuildIcon from "@mui/icons-material/Build";
import DashboardIcon from "@mui/icons-material/Dashboard";
import DirectionsBusIcon from "@mui/icons-material/DirectionsBus";
import FeedbackIcon from "@mui/icons-material/Feedback";
import HistoryIcon from "@mui/icons-material/History";
import InsightsIcon from "@mui/icons-material/Insights";
import LogoutIcon from "@mui/icons-material/Logout";
import PsychologyIcon from "@mui/icons-material/Psychology";
import SettingsIcon from "@mui/icons-material/Settings";
import SwapHorizIcon from "@mui/icons-material/SwapHoriz";
import TaskAltIcon from "@mui/icons-material/TaskAlt";
import {
  AppBar,
  Box,
  Button,
  Chip,
  Drawer,
  List,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  Toolbar,
  Typography,
} from "@mui/material";
import { NavLink, Outlet, useNavigate } from "react-router";
import { useAuth } from "../auth/AuthContext";

const WIDTH = 232;
const NAV = [
  { to: "/admin", label: "Dashboard", icon: <DashboardIcon />, end: true },
  { to: "/admin/fleet", label: "Fleet status", icon: <DirectionsBusIcon /> },
  { to: "/admin/allocations", label: "Allocations", icon: <SwapHorizIcon /> },
  { to: "/admin/history", label: "Allocation history", icon: <HistoryIcon /> },
  { to: "/admin/maintenance", label: "Maintenance", icon: <BuildIcon /> },
  { to: "/admin/demand", label: "Demand & crowding", icon: <AssessmentIcon /> },
  { to: "/admin/models", label: "ML models", icon: <PsychologyIcon /> },
  { to: "/admin/recommendations", label: "Recommendations", icon: <TaskAltIcon /> },
  { to: "/admin/complaints", label: "Complaints", icon: <FeedbackIcon /> },
  { to: "/admin/settings", label: "Policy & fares", icon: <SettingsIcon /> },
];

export default function AdminLayout() {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  return (
    <Box sx={{ display: "flex", minHeight: "100vh" }}>
      <AppBar position="fixed" color="secondary" sx={{ zIndex: (t) => t.zIndex.drawer + 1 }}>
        <Toolbar sx={{ gap: 1 }}>
          <DirectionsBusIcon />
          <Typography variant="h6" sx={{ flexGrow: 1 }} noWrap>
            TTMC fleet administration
          </Typography>
          <Chip label="Synthetic data" color="warning" size="small" sx={{ display: { xs: "none", sm: "flex" } }} />
          <Button color="inherit" size="small" component={NavLink} to="/">
            Passenger site
          </Button>
          <Typography variant="body2" sx={{ display: { xs: "none", md: "block" } }} data-testid="admin-user">
            {user?.full_name} ({user?.username})
          </Typography>
          <Button
            color="inherit"
            startIcon={<LogoutIcon />}
            onClick={async () => {
              await logout();
              nav("/admin/login");
            }}
          >
            Log out
          </Button>
        </Toolbar>
      </AppBar>
      <Drawer variant="permanent" sx={{ width: WIDTH, flexShrink: 0, "& .MuiDrawer-paper": { width: WIDTH, boxSizing: "border-box" } }}>
        <Toolbar />
        <List dense component="nav" aria-label="Administration">
          {NAV.map((n) => (
            <ListItemButton key={n.to} component={NavLink} to={n.to} end={n.end} sx={{ "&.active": { bgcolor: "action.selected" } }}>
              <ListItemIcon sx={{ minWidth: 36 }}>{n.icon}</ListItemIcon>
              <ListItemText primary={n.label} />
            </ListItemButton>
          ))}
        </List>
        <Box sx={{ mt: "auto", p: 2 }}>
          <Typography variant="caption" color="text.secondary">
            <InsightsIcon fontSize="inherit" /> Recommendations are advisory; only an admin approval changes the official allocation.
          </Typography>
        </Box>
      </Drawer>
      <Box component="main" sx={{ flexGrow: 1, p: 3, minWidth: 0 }}>
        <Toolbar />
        <Outlet />
      </Box>
    </Box>
  );
}
