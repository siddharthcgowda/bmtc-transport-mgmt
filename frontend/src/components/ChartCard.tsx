import { Box, Paper, Stack, Typography } from "@mui/material";
import type { ReactElement, ReactNode } from "react";
import { ResponsiveContainer } from "recharts";

export default function ChartCard({ title, children, height = 280, extra }: { title: string; children: ReactElement; height?: number; extra?: ReactNode }) {
  return (
    <Paper variant="outlined" sx={{ p: 2 }}>
      <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1 }}>
        <Typography variant="subtitle1">{title}</Typography>
        {extra}
      </Stack>
      <Box sx={{ height }}>
        <ResponsiveContainer>{children}</ResponsiveContainer>
      </Box>
    </Paper>
  );
}
