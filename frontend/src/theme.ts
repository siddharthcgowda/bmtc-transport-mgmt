import { createTheme } from "@mui/material/styles";

export const theme = createTheme({
  palette: {
    primary: { main: "#2e7d32" },
    secondary: { main: "#1565c0" },
    background: { default: "#f6f7f9" },
  },
  shape: { borderRadius: 8 },
  components: {
    MuiTableCell: { styleOverrides: { head: { fontWeight: 600 } } },
    MuiButton: { defaultProps: { disableElevation: true } },
  },
});
