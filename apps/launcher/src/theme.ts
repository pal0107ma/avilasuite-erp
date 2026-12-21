import { createTheme } from "@mui/material/styles";

export const avilaTheme = createTheme({
  palette: {
    primary: {
      main: "#1F4E5F",
      light: "#2E6A80",
      dark: "#163946",
      contrastText: "#FFFFFF"
    },
    secondary: {
      main: "#4A90B8",
      contrastText: "#FFFFFF"
    },
    warning: {
      main: "#E8A33D"
    },
    error: {
      main: "#B42318"
    },
    success: {
      main: "#1F6B3B"
    },
    background: {
      default: "#F5F7F8",
      paper: "#FFFFFF"
    },
    text: {
      primary: "#182A33",
      secondary: "#526670"
    }
  },
  shape: {
    borderRadius: 10
  },
  typography: {
    fontFamily: '"Segoe UI", system-ui, -apple-system, Arial, sans-serif',
    button: {
      textTransform: "none",
      fontWeight: 600
    }
  },
  components: {
    MuiButton: {
      defaultProps: {
        disableElevation: true
      }
    },
    MuiPaper: {
      styleOverrides: {
        root: {
          backgroundImage: "none"
        }
      }
    }
  }
});
