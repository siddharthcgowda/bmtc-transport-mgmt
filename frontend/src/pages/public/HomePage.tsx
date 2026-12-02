import AltRouteIcon from "@mui/icons-material/AltRoute";
import CurrencyRupeeIcon from "@mui/icons-material/CurrencyRupee";
import FeedbackIcon from "@mui/icons-material/Feedback";
import ListAltIcon from "@mui/icons-material/ListAlt";
import SearchIcon from "@mui/icons-material/Search";
import { Alert, Box, Card, CardActionArea, CardContent, Typography } from "@mui/material";
import Grid from "@mui/material/Grid2";
import type { ReactNode } from "react";
import { Link } from "react-router";

const CARDS: { to: string; title: string; text: string; icon: ReactNode }[] = [
  { to: "/routes", title: "Routes & timetables", text: "The 20 routes from Banashankari TTMC with ordered stops, timetables and typical crowding.", icon: <ListAltIcon fontSize="large" color="primary" /> },
  { to: "/search", title: "Plan a journey", text: "Find routes that go from one stop to another, with travel time and fare.", icon: <AltRouteIcon fontSize="large" color="primary" /> },
  { to: "/fare", title: "Fare quote", text: "Stop-count fare between two stops on a route (illustrative synthetic fares).", icon: <CurrencyRupeeIcon fontSize="large" color="primary" /> },
  { to: "/complaints/new", title: "Complaint or feedback", text: "Report a problem or share feedback; you get a tracking code.", icon: <FeedbackIcon fontSize="large" color="primary" /> },
  { to: "/complaints/track", title: "Track a complaint", text: "Check the status of a complaint with its tracking code.", icon: <SearchIcon fontSize="large" color="primary" /> },
];

export default function HomePage() {
  return (
    <Box>
      <Typography variant="h4" component="h1" gutterBottom>
        Buses from Banashankari TTMC
      </Typography>
      <Typography color="text.secondary" sx={{ mb: 2 }}>
        Passenger information for BMTC routes that start or end at the Banashankari Traffic and Transit Management Centre. No login needed.
      </Typography>
      <Alert severity="info" variant="outlined" sx={{ mb: 3 }}>
        This is an academic DBMS project, not an official BMTC service. Route and timetable information comes from public reference data;
        crowding, fares and all operational figures are <strong>synthetic</strong>.
      </Alert>
      <Grid container spacing={2}>
        {CARDS.map((c) => (
          <Grid key={c.to} size={{ xs: 12, sm: 6, md: 4 }}>
            <Card variant="outlined" sx={{ height: "100%" }}>
              <CardActionArea component={Link} to={c.to} sx={{ height: "100%" }}>
                <CardContent>
                  {c.icon}
                  <Typography variant="h6" sx={{ mt: 1 }}>
                    {c.title}
                  </Typography>
                  <Typography variant="body2" color="text.secondary">
                    {c.text}
                  </Typography>
                </CardContent>
              </CardActionArea>
            </Card>
          </Grid>
        ))}
      </Grid>
    </Box>
  );
}
