import { useEffect, useState, type ReactNode } from "react";
import { Link as RouterLink, useLocation } from "react-router-dom";
import {
  AppBar,
  Box,
  Button,
  Chip,
  Divider,
  Drawer,
  IconButton,
  List,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  Stack,
  Toolbar,
  Tooltip,
  Typography,
  useMediaQuery,
  useTheme
} from "@mui/material";
import AccountBalanceIcon from "@mui/icons-material/AccountBalance";
import ApartmentIcon from "@mui/icons-material/Apartment";
import ArrowBackIcon from "@mui/icons-material/ArrowBack";
import AssessmentIcon from "@mui/icons-material/Assessment";
import AutoAwesomeIcon from "@mui/icons-material/AutoAwesome";
import BadgeIcon from "@mui/icons-material/Badge";
import DashboardIcon from "@mui/icons-material/Dashboard";
import LogoutIcon from "@mui/icons-material/Logout";
import MenuBookIcon from "@mui/icons-material/MenuBook";
import MenuIcon from "@mui/icons-material/Menu";
import PaymentsIcon from "@mui/icons-material/Payments";
import PeopleIcon from "@mui/icons-material/People";
import ReceiptLongIcon from "@mui/icons-material/ReceiptLong";
import SettingsIcon from "@mui/icons-material/Settings";
import { useAuth } from "../auth/AuthContext";
import { useCondo } from "../context/CondoContext";
import { useCondoDiscovery } from "../context/CondoDiscoveryContext";
import { AiCopilotDrawer, COPILOT_DRAWER_WIDTH } from "./AiCopilotDrawer";

const DRAWER_WIDTH = 256;

const NAV_ITEMS = [
  { label: "Resumen", path: "/dashboard", icon: <DashboardIcon /> },
  { label: "Unidades", path: "/units", icon: <ApartmentIcon /> },
  { label: "Propietarios", path: "/owners", icon: <PeopleIcon /> },
  { label: "Gastos y Cierre", path: "/settlements", icon: <ReceiptLongIcon /> },
  { label: "Cobranza y Morosidad", path: "/collections", icon: <PaymentsIcon /> },
  { label: "Tesorería y Fondos", path: "/treasury", icon: <AccountBalanceIcon /> },
  { label: "Contabilidad", path: "/accounting", icon: <MenuBookIcon /> },
  { label: "Nómina y LOTTT", path: "/payroll", icon: <BadgeIcon /> },
  { label: "Reportes Asamblea", path: "/reports", icon: <AssessmentIcon /> },
  { label: "Configuración", path: "/settings", icon: <SettingsIcon /> }
];

export function Layout({ children }: { children: ReactNode }) {
  const { user, launcherUrl, logout } = useAuth();
  const { context, aiStatus } = useCondo();
  const { condominium: discovered, isLocalFallback } = useCondoDiscovery();
  const location = useLocation();
  const theme = useTheme();
  const isDesktop = useMediaQuery(theme.breakpoints.up("lg"));
  const [mobileOpen, setMobileOpen] = useState(false);
  const [copilotOpen, setCopilotOpen] = useState(false);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCopilotOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const condoTitle =
    discovered?.name || context?.condominium.condominium_name || "Panel del Condominio";
  const condoRif = discovered?.rif || context?.condominium.rif;
  const resolvedLauncherUrl = discovered?.launcher_url || launcherUrl;
  const rate = context?.latest_exchange_rate;

  const drawerContent = (
    <Box sx={{ height: "100%", display: "flex", flexDirection: "column" }}>
      <Box sx={{ px: 2.5, py: 2.5, borderBottom: "1px solid #E1E8EC" }}>
        <Typography variant="h6" fontWeight={700} color="primary.main" sx={{ lineHeight: 1.25 }}>
          ÁvilaSuite
        </Typography>
        <Typography
          variant="body2"
          fontWeight={600}
          color="text.primary"
          sx={{ mt: 0.5 }}
          noWrap
          title={condoTitle}
        >
          {condoTitle}
        </Typography>
        {condoRif && (
          <Typography variant="caption" color="text.secondary" sx={{ fontFamily: "monospace" }}>
            RIF: {condoRif}
          </Typography>
        )}
      </Box>

      <List sx={{ px: 1.5, py: 1.5, flexGrow: 1 }}>
        {NAV_ITEMS.map((item) => {
          const selected = location.pathname.startsWith(item.path);
          return (
            <ListItemButton
              key={item.path}
              component={RouterLink}
              to={item.path}
              selected={selected}
              onClick={() => setMobileOpen(false)}
              sx={{
                borderRadius: 2,
                mb: 0.5,
                "&.Mui-selected": {
                  bgcolor: "rgba(31, 78, 95, 0.10)",
                  color: "primary.main"
                }
              }}
            >
              <ListItemIcon sx={{ minWidth: 38, color: selected ? "primary.main" : "inherit" }}>
                {item.icon}
              </ListItemIcon>
              <ListItemText
                primary={item.label}
                primaryTypographyProps={{ fontWeight: selected ? 600 : 500, fontSize: 14 }}
              />
            </ListItemButton>
          );
        })}
      </List>

      <Divider />
      <Box sx={{ p: 1.5 }}>
        <Button
          fullWidth
          size="small"
          variant="text"
          startIcon={<ArrowBackIcon />}
          onClick={() => window.location.assign(resolvedLauncherUrl)}
          sx={{ justifyContent: "flex-start" }}
        >
          Volver al Launcher
        </Button>
      </Box>
    </Box>
  );

  const rightOffset = isDesktop && copilotOpen ? COPILOT_DRAWER_WIDTH : 0;

  return (
    <Box sx={{ display: "flex", minHeight: "100vh", bgcolor: "background.default" }}>
      <AppBar
        position="fixed"
        color="inherit"
        elevation={0}
        sx={{
          width: {
            md: `calc(100% - ${DRAWER_WIDTH}px - ${rightOffset}px)`
          },
          ml: { md: `${DRAWER_WIDTH}px` },
          mr: { lg: `${rightOffset}px` },
          borderBottom: "1px solid #E1E8EC",
          bgcolor: "background.paper",
          transition: theme.transitions.create(["width", "margin"], {
            easing: theme.transitions.easing.sharp,
            duration: theme.transitions.duration.shorter
          })
        }}
      >
        <Toolbar>
          <IconButton
            color="inherit"
            edge="start"
            onClick={() => setMobileOpen((prev) => !prev)}
            sx={{ mr: 2, display: { md: "none" } }}
          >
            <MenuIcon />
          </IconButton>

          <Stack direction="row" spacing={1} alignItems="center">
            {rate && (
              <Chip
                size="small"
                color="primary"
                variant="outlined"
                label={`Tasa ${rate.source}: ${Number(rate.rate).toFixed(2)} VES/USD (${rate.rate_date})`}
              />
            )}
            {isLocalFallback && (
              <Chip size="small" color="warning" variant="outlined" label="Modo local (sin Central)" />
            )}
          </Stack>

          <Box sx={{ flexGrow: 1 }} />
          <Stack direction="row" spacing={1.5} alignItems="center">
            <Tooltip title="Abrir Copiloto IA (Ctrl+K)">
              <Button
                size="small"
                variant={copilotOpen ? "contained" : "outlined"}
                color="primary"
                startIcon={<AutoAwesomeIcon />}
                onClick={() => setCopilotOpen((prev) => !prev)}
              >
                {aiStatus?.configured ? "Asistente IA" : "Asistente IA"}
              </Button>
            </Tooltip>
            <Typography variant="body2" color="text.secondary" sx={{ display: { xs: "none", sm: "block" } }}>
              {user?.profile.email || user?.profile.preferred_username}
            </Typography>
            <Button
              size="small"
              variant="outlined"
              startIcon={<LogoutIcon />}
              onClick={() => void logout()}
            >
              Salir
            </Button>
          </Stack>
        </Toolbar>
      </AppBar>

      <Box component="nav" sx={{ width: { md: DRAWER_WIDTH }, flexShrink: { md: 0 } }}>
        <Drawer
          variant="temporary"
          open={mobileOpen}
          onClose={() => setMobileOpen(false)}
          ModalProps={{ keepMounted: true }}
          sx={{
            display: { xs: "block", md: "none" },
            "& .MuiDrawer-paper": { boxSizing: "border-box", width: DRAWER_WIDTH }
          }}
        >
          {drawerContent}
        </Drawer>
        <Drawer
          variant="permanent"
          open
          sx={{
            display: { xs: "none", md: "block" },
            "& .MuiDrawer-paper": {
              boxSizing: "border-box",
              width: DRAWER_WIDTH,
              borderRight: "1px solid #E1E8EC"
            }
          }}
        >
          {drawerContent}
        </Drawer>
      </Box>

      <Box
        component="main"
        sx={{
          flexGrow: 1,
          p: { xs: 2, md: 3.5 },
          mt: 8,
          minWidth: 0
        }}
      >
        {children}
      </Box>

      <AiCopilotDrawer
        open={copilotOpen}
        onClose={() => setCopilotOpen(false)}
        isDesktop={isDesktop}
      />
    </Box>
  );
}
