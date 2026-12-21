import { Paper, Stack, Typography } from "@mui/material";

interface StatCardProps {
  label: string;
  value: string;
  helper?: string;
  accent?: "primary" | "success" | "warning" | "error";
}

const accentColors: Record<NonNullable<StatCardProps["accent"]>, string> = {
  primary: "#1F4E5F",
  success: "#1F6B3B",
  warning: "#B87A14",
  error: "#B42318"
};

export function StatCard({ label, value, helper, accent = "primary" }: StatCardProps) {
  return (
    <Paper
      variant="outlined"
      sx={{
        p: 2.25,
        borderColor: "#E1E8EC",
        borderTop: `3px solid ${accentColors[accent]}`
      }}
    >
      <Stack spacing={0.5}>
        <Typography variant="caption" color="text.secondary" fontWeight={600} sx={{ textTransform: "uppercase", letterSpacing: 0.4 }}>
          {label}
        </Typography>
        <Typography variant="h5" fontWeight={700} sx={{ color: accentColors[accent] }}>
          {value}
        </Typography>
        {helper && (
          <Typography variant="caption" color="text.secondary">
            {helper}
          </Typography>
        )}
      </Stack>
    </Paper>
  );
}
