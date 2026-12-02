import { Button, Typography } from "@mui/material";
import { Link } from "react-router";

export default function NotFoundPage() {
  return (
    <>
      <Typography variant="h5" component="h1" gutterBottom>
        Page not found
      </Typography>
      <Button component={Link} to="/" variant="contained">
        Home
      </Button>
    </>
  );
}
