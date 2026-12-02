import DirectionsBusIcon from "@mui/icons-material/DirectionsBus";
import { AppBar, Box, Button, Container, Link, Stack, Toolbar, Typography } from "@mui/material";
import { NavLink, Outlet } from "react-router";

const NAV = [
  { to: "/routes", label: "Routes" },
  { to: "/search", label: "Plan a journey" },
  { to: "/fare", label: "Fare quote" },
  { to: "/complaints/new", label: "Complaint / feedback" },
  { to: "/complaints/track", label: "Track complaint" },
];

export default function PublicLayout() {
  return (
    <Box sx={{ minHeight: "100vh", display: "flex", flexDirection: "column" }}>
      <AppBar position="static" color="primary">
        <Toolbar sx={{ flexWrap: "wrap", gap: 1 }}>
          <DirectionsBusIcon sx={{ mr: 1 }} />
          <Typography variant="h6" component={NavLink} to="/" sx={{ color: "inherit", textDecoration: "none", mr: 2 }}>
            Banashankari TTMC buses
          </Typography>
          <Stack direction="row" spacing={0.5} sx={{ flexGrow: 1, flexWrap: "wrap" }} component="nav" aria-label="Passenger">
            {NAV.map((n) => (
              <Button
                key={n.to}
                component={NavLink}
                to={n.to}
                color="inherit"
                size="small"
                sx={{ "&.active": { bgcolor: "rgba(255,255,255,0.18)" } }}
              >
                {n.label}
              </Button>
            ))}
          </Stack>
          <Button component={NavLink} to="/admin" color="inherit" size="small" variant="outlined">
            Admin
          </Button>
        </Toolbar>
      </AppBar>
      <Container maxWidth="lg" sx={{ py: 3, flexGrow: 1 }}>
        <Outlet />
      </Container>
      <Footer />
    </Box>
  );
}

export function Footer() {
  return (
    <Box component="footer" sx={{ py: 2, px: 2, borderTop: 1, borderColor: "divider", bgcolor: "background.paper" }}>
      <Typography variant="caption" color="text.secondary" component="p">
        DBMS course project, RV College of Engineering — <strong>not an official BMTC service</strong>. Routes, stops and timetables are
        reference data derived from the community{" "}
        <Link href="https://github.com/Vonter/bmtc-gtfs" target="_blank" rel="noreferrer">
          bmtc-gtfs
        </Link>{" "}
        dataset (ODbL). Fleet, trips, crowding, demand, complaints and fares are <strong>synthetic</strong>.
      </Typography>
    </Box>
  );
}
