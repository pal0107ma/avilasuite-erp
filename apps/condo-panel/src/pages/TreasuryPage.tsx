import { useCallback, useEffect, useMemo, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { joiResolver } from "@hookform/resolvers/joi";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Checkbox,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  FormControlLabel,
  Grid,
  IconButton,
  MenuItem,
  Paper,
  Stack,
  Switch,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tabs,
  TextField,
  Tooltip,
  Typography
} from "@mui/material";
import AccountBalanceIcon from "@mui/icons-material/AccountBalance";
import AccountBalanceWalletIcon from "@mui/icons-material/AccountBalanceWallet";
import AddIcon from "@mui/icons-material/Add";
import AttachFileIcon from "@mui/icons-material/AttachFile";
import EditIcon from "@mui/icons-material/Edit";
import PersonIcon from "@mui/icons-material/Person";
import ReceiptLongIcon from "@mui/icons-material/ReceiptLong";
import SwapHorizIcon from "@mui/icons-material/SwapHoriz";
import TransferWithinAStationIcon from "@mui/icons-material/TransferWithinAStation";
import UndoIcon from "@mui/icons-material/Undo";
import VisibilityIcon from "@mui/icons-material/Visibility";
import { condoApi } from "../api/condoApi";
import { AccountStatementDialog } from "../components/AccountStatementDialog";
import { CustodyHandoverDialog } from "../components/CustodyHandoverDialog";
import { CustodyTransferDialog } from "../components/CustodyTransferDialog";
import { useNotify } from "../components/NotificationContext";
import { ReceiptUploadField } from "../components/ReceiptUploadField";
import {
  ReceiptViewerDialog,
  type ReceiptViewerTarget
} from "../components/ReceiptViewerDialog";
import { useCondo } from "../context/CondoContext";
import {
  createTreasuryAccountSchema,
  createTreasuryMovementSchema,
  fundFormSchema,
  type CreateTreasuryAccountFormValues,
  type CreateTreasuryMovementFormValues,
  type FundFormValues
} from "../schemas/condoSchemas";
import type {
  FundItem,
  OwnerItem,
  TreasuryAccountItem,
  TreasuryMovementItem
} from "../types/condo";
import { formatMoney, todayIso } from "../utils/formatters";

const EMPTY_FUND: FundFormValues = {
  fund_name: "",
  fund_type: "Reserva",
  is_default_reserve: false,
  status: "Activo",
  accounting_balance_usd: "",
  description: ""
};

const EMPTY_ACCOUNT: CreateTreasuryAccountFormValues = {
  account_name: "",
  account_type: "Banco",
  custodian_owner: "",
  currency: "USD",
  status: "Activa",
  bank_name: "",
  bank_code: "",
  account_number: "",
  holder_name: "",
  holder_document: "",
  pago_movil_phone: "",
  payment_instructions: "",
  accepts_owner_payments: true,
  fund: "",
  opening_balance: "",
  opening_date: todayIso(),
  opening_exchange_rate: "",
  opening_reference: ""
};

const EMPTY_MOVEMENT: CreateTreasuryMovementFormValues = {
  movement_type: "Transferencia",
  movement_date: todayIso(),
  movement_category: "",
  fund: "",
  source_account: "",
  source_amount: "",
  bank_fee_amount: "",
  destination_account: "",
  destination_amount: "",
  exchange_rate: "",
  reference_number: "",
  notes: ""
};

const INCOME_CATEGORIES = [
  "Otros Ingresos",
  "Alquiler Áreas Comunes",
  "Intereses Bancarios",
  "Aporte Directo a Fondo",
  "Ajuste / Sobrante de Arqueo"
];

const EXPENSE_CATEGORIES = [
  "Comisión Bancaria / IGTF",
  "Otros Gastos Operativos",
  "Ajuste / Faltante de Arqueo"
];

export function TreasuryPage() {
  const { notify } = useNotify();
  const { context, dataRefreshTick } = useCondo();
  const [tab, setTab] = useState(0);
  const [accounts, setAccounts] = useState<TreasuryAccountItem[]>([]);
  const [showInactiveAccounts, setShowInactiveAccounts] = useState(false);
  const [funds, setFunds] = useState<FundItem[]>([]);
  const [movements, setMovements] = useState<TreasuryMovementItem[]>([]);
  const [owners, setOwners] = useState<OwnerItem[]>([]);

  // Filtros de movimientos
  const [movFilterAccount, setMovFilterAccount] = useState("");
  const [movFilterType, setMovFilterType] = useState("");
  const [movFilterReconciled, setMovFilterReconciled] = useState("");
  const [movFilterFrom, setMovFilterFrom] = useState("");
  const [movFilterTo, setMovFilterTo] = useState("");

  // Diálogos
  const [accOpen, setAccOpen] = useState(false);
  const [editingAccount, setEditingAccount] = useState<TreasuryAccountItem | null>(null);
  const [movOpen, setMovOpen] = useState(false);
  const [custodyDialogOpen, setCustodyDialogOpen] = useState(false);
  const [custodyDefaultAccountId, setCustodyDefaultAccountId] = useState<string | undefined>(undefined);
  const [handoverAccount, setHandoverAccount] = useState<TreasuryAccountItem | null>(null);
  const [statementAccount, setStatementAccount] = useState<TreasuryAccountItem | null>(null);
  const [fundDialogOpen, setFundDialogOpen] = useState(false);
  const [editingFund, setEditingFund] = useState<FundItem | null>(null);
  const [accountOpeningFile, setAccountOpeningFile] = useState<File | null>(null);
  const [movementFile, setMovementFile] = useState<File | null>(null);
  const [viewerTarget, setViewerTarget] = useState<ReceiptViewerTarget | null>(null);
  const [busyMovementId, setBusyMovementId] = useState<string | null>(null);

  const latestBcvRate = context?.latest_exchange_rate?.rate ?? 0;

  const fundForm = useForm<FundFormValues>({
    resolver: joiResolver(fundFormSchema),
    mode: "onTouched",
    defaultValues: EMPTY_FUND
  });
  const selectedFundType = fundForm.watch("fund_type");

  const accountForm = useForm<CreateTreasuryAccountFormValues>({
    resolver: joiResolver(createTreasuryAccountSchema),
    mode: "onTouched",
    defaultValues: EMPTY_ACCOUNT
  });
  const watchedAccountType = accountForm.watch("account_type");
  const watchedCustodianOwner = accountForm.watch("custodian_owner");
  const watchedAccountCurrency = accountForm.watch("currency");
  const watchedOpeningBalance = accountForm.watch("opening_balance");
  const canAssignCustodian =
    watchedAccountType === "Custodia Terceros" || watchedAccountType === "Caja";

  const movementForm = useForm<CreateTreasuryMovementFormValues>({
    resolver: joiResolver(createTreasuryMovementSchema),
    mode: "onTouched",
    defaultValues: EMPTY_MOVEMENT
  });
  const selectedMovType = movementForm.watch("movement_type");
  const selectedMovCategory = movementForm.watch("movement_category");
  const selectedMovSourceAccId = movementForm.watch("source_account");
  const selectedMovDestAccId = movementForm.watch("destination_account");
  const watchedMovSourceAmt = movementForm.watch("source_amount");

  const activeAccounts = useMemo(() => accounts.filter((a) => a.status === "Activa"), [accounts]);

  const loadData = useCallback(async () => {
    const [accRes, fundRes, movRes, ownerRes] = await Promise.all([
      condoApi.listTreasuryAccounts(showInactiveAccounts ? "Todas" : "Activa"),
      condoApi.listFunds(),
      condoApi.listTreasuryMovements({
        ...(movFilterAccount ? { account: movFilterAccount } : {}),
        ...(movFilterType ? { movement_type: movFilterType } : {}),
        ...(movFilterFrom ? { from_date: movFilterFrom } : {}),
        ...(movFilterTo ? { to_date: movFilterTo } : {}),
        ...(movFilterReconciled !== "" ? { reconciled: movFilterReconciled } : {}),
        limit: 200
      }),
      condoApi.listOwners({ status: "Activo" })
    ]);
    setAccounts(accRes.items);
    setFunds(fundRes.items);
    setMovements(movRes.items);
    setOwners(ownerRes.items);
  }, [
    showInactiveAccounts,
    movFilterAccount,
    movFilterType,
    movFilterFrom,
    movFilterTo,
    movFilterReconciled
  ]);

  useEffect(() => {
    void loadData();
  }, [loadData, dataRefreshTick]);

  // KPIs consolidados (solo cuentas activas)
  const kpis = useMemo(() => {
    let totalUsd = 0;
    let totalVes = 0;
    let custodyUsd = 0;
    let custodyVes = 0;
    let custodyCount = 0;

    for (const a of activeAccounts) {
      const bal = Number(a.current_balance || 0);
      if (a.currency === "USD") {
        totalUsd += bal;
        if (a.custodian_owner) {
          custodyUsd += bal;
          custodyCount += 1;
        }
      } else {
        totalVes += bal;
        if (a.custodian_owner) {
          custodyVes += bal;
          custodyCount += 1;
        }
      }
    }
    const vesAsUsd = latestBcvRate > 0 ? totalVes / latestBcvRate : 0;
    const consolidatedUsd = totalUsd + vesAsUsd;
    return { totalUsd, totalVes, vesAsUsd, consolidatedUsd, custodyUsd, custodyVes, custodyCount };
  }, [activeAccounts, latestBcvRate]);

  const handleOpenNewFund = () => {
    setEditingFund(null);
    fundForm.reset(EMPTY_FUND);
    setFundDialogOpen(true);
  };

  const handleOpenEditFund = (fund: FundItem) => {
    setEditingFund(fund);
    fundForm.reset({
      fund_name: fund.fund_name,
      fund_type: (fund.fund_type as FundFormValues["fund_type"]) || "Especial",
      is_default_reserve: Boolean(fund.is_default_reserve),
      status: (fund.status as FundFormValues["status"]) || "Activo",
      accounting_balance_usd: fund.accounting_balance_usd ?? 0,
      description: fund.description || ""
    });
    setFundDialogOpen(true);
  };

  const onSaveFund = async (values: FundFormValues) => {
    if (editingFund) {
      const canEditAccounting = editingFund.can_edit_accounting_balance !== false;
      await condoApi.updateFund({
        fund_id: editingFund.name,
        fund_name: values.fund_name.trim(),
        description: values.description.trim(),
        is_default_reserve: values.fund_type === "Reserva" && values.is_default_reserve ? 1 : 0,
        status: values.status,
        ...(canEditAccounting
          ? {
              accounting_balance_usd:
                values.accounting_balance_usd === "" ? 0 : Number(values.accounting_balance_usd)
            }
          : {})
      });
      notify(`Fondo '${values.fund_name.trim()}' actualizado.`, "success");
    } else {
      await condoApi.createFund({
        fund_name: values.fund_name.trim(),
        fund_type: values.fund_type,
        is_default_reserve: values.fund_type === "Reserva" && values.is_default_reserve ? 1 : 0,
        accounting_balance_usd:
          values.accounting_balance_usd === "" ? 0 : Number(values.accounting_balance_usd),
        description: values.description.trim()
      });
      notify(`Fondo '${values.fund_name.trim()}' creado.`, "success");
    }
    setFundDialogOpen(false);
    await loadData();
  };

  const handleOpenAccount = () => {
    setEditingAccount(null);
    accountForm.reset({
      ...EMPTY_ACCOUNT,
      opening_date: todayIso(),
      opening_exchange_rate: latestBcvRate > 0 ? String(latestBcvRate) : ""
    });
    setAccountOpeningFile(null);
    setAccOpen(true);
  };

  const handleOpenEditAccount = (acc: TreasuryAccountItem) => {
    setEditingAccount(acc);
    accountForm.reset({
      account_name: acc.account_name || "",
      account_type:
        (acc.account_type as CreateTreasuryAccountFormValues["account_type"]) || "Banco",
      custodian_owner: acc.custodian_owner || "",
      currency: acc.currency || "USD",
      status: (acc.status as "Activa" | "Inactiva") || "Activa",
      bank_name: acc.bank_name || "",
      bank_code: acc.bank_code || "",
      account_number: acc.account_number || "",
      holder_name: acc.holder_name || "",
      holder_document: acc.holder_document || "",
      pago_movil_phone: acc.pago_movil_phone || "",
      payment_instructions: acc.payment_instructions || "",
      accepts_owner_payments: acc.custodian_owner
        ? false
        : Boolean(Number(acc.accepts_owner_payments ?? 0)),
      fund: acc.fund || "",
      opening_balance: "",
      opening_date: todayIso(),
      opening_exchange_rate: "",
      opening_reference: ""
    });
    setAccountOpeningFile(null);
    setAccOpen(true);
  };

  const handleOpenMovement = (prefill?: Partial<CreateTreasuryMovementFormValues>) => {
    movementForm.reset({
      ...EMPTY_MOVEMENT,
      movement_date: todayIso(),
      exchange_rate: latestBcvRate > 0 ? String(latestBcvRate) : "",
      ...prefill
    });
    setMovementFile(null);
    setMovOpen(true);
  };

  const handleFundShortfallAction = (fund: FundItem, deficitUsd: number) => {
    const fundAccount = activeAccounts.find((a) => a.fund === fund.name && a.currency === "USD");
    const operationalUsd = activeAccounts.find(
      (a) => !a.fund && a.currency === "USD" && a.name !== fundAccount?.name
    );
    if (fundAccount && operationalUsd) {
      handleOpenMovement({
        movement_type: "Transferencia",
        source_account: operationalUsd.name,
        destination_account: fundAccount.name,
        source_amount: String(Number(deficitUsd.toFixed(2))),
        notes: `Respaldo en efectivo para ${fund.fund_name}`
      });
    } else if (fundAccount) {
      handleOpenMovement({
        movement_type: "Ingreso",
        movement_category: "Aporte Directo a Fondo",
        fund: fund.name,
        destination_account: fundAccount.name,
        destination_amount: String(Number(deficitUsd.toFixed(2))),
        notes: `Aporte directo a ${fund.fund_name}`
      });
    } else {
      notify(
        `Primero vincula una cuenta de tesorería al fondo '${fund.fund_name}' o regístrale un aporte directo.`,
        "info"
      );
      handleOpenMovement({
        movement_type: "Ingreso",
        movement_category: "Aporte Directo a Fondo",
        fund: fund.name,
        destination_amount: String(Number(deficitUsd.toFixed(2))),
        notes: `Aporte directo a ${fund.fund_name}`
      });
    }
  };

  const onCreateAccount = async (values: CreateTreasuryAccountFormValues) => {
    const resolvedCustodian =
      values.account_type === "Custodia Terceros" || values.account_type === "Caja"
        ? values.custodian_owner.trim()
        : "";
    const resolvedAccepts = resolvedCustodian ? 0 : values.accepts_owner_payments ? 1 : 0;

    if (editingAccount) {
      await condoApi.updateTreasuryAccount({
        account_id: editingAccount.name,
        account_name: values.account_name.trim(),
        account_type: values.account_type,
        custodian_owner: resolvedCustodian,
        status: values.status,
        bank_name: values.bank_name.trim(),
        bank_code: values.bank_code.trim(),
        account_number: values.account_number.trim(),
        holder_name: values.holder_name.trim(),
        holder_document: values.holder_document.trim().toUpperCase(),
        pago_movil_phone: values.pago_movil_phone.trim(),
        payment_instructions: values.payment_instructions.trim(),
        accepts_owner_payments: resolvedAccepts,
        fund: values.fund
      });
      notify(`Cuenta '${values.account_name.trim()}' actualizada.`, "success");
      setEditingAccount(null);
      setAccOpen(false);
      await loadData();
      return;
    }

    const openingBal = Number(values.opening_balance || 0);
    let openingReceiptKey: string | undefined;
    if (openingBal > 0 && accountOpeningFile) {
      const uploaded = await condoApi.uploadAttachment(accountOpeningFile, "treasury");
      openingReceiptKey = uploaded.s3_key;
    }
    await condoApi.createTreasuryAccount({
      account_name: values.account_name.trim(),
      account_type: values.account_type,
      custodian_owner: resolvedCustodian,
      currency: values.currency,
      bank_name: values.bank_name.trim(),
      bank_code: values.bank_code.trim(),
      account_number: values.account_number.trim(),
      holder_name: values.holder_name.trim(),
      holder_document: values.holder_document.trim().toUpperCase(),
      pago_movil_phone: values.pago_movil_phone.trim(),
      payment_instructions: values.payment_instructions.trim(),
      accepts_owner_payments: resolvedAccepts,
      fund: values.fund,
      ...(openingBal > 0
        ? {
            opening_balance: openingBal,
            opening_date: values.opening_date || todayIso(),
            ...(values.currency === "VES" && values.opening_exchange_rate
              ? { opening_exchange_rate: Number(values.opening_exchange_rate) }
              : {}),
            opening_reference: values.opening_reference.trim(),
            ...(openingReceiptKey ? { opening_receipt_s3_key: openingReceiptKey } : {})
          }
        : {})
    });
    notify(
      openingBal > 0
        ? `Cuenta '${values.account_name.trim()}' creada con saldo inicial.`
        : `Cuenta '${values.account_name.trim()}' creada.`,
      "success"
    );
    setAccountOpeningFile(null);
    setAccOpen(false);
    await loadData();
  };

  const onCreateMovement = async (values: CreateTreasuryMovementFormValues) => {
    let receiptS3Key: string | undefined;
    if (movementFile) {
      const uploaded = await condoApi.uploadAttachment(movementFile, "treasury");
      receiptS3Key = uploaded.s3_key;
    }
    await condoApi.createTreasuryMovement({
      movement_type: values.movement_type,
      movement_date: values.movement_date,
      movement_category:
        values.movement_type === "Ingreso" || values.movement_type === "Egreso"
          ? values.movement_category.trim()
          : "",
      fund:
        values.movement_type === "Ingreso" &&
        values.movement_category === "Aporte Directo a Fondo" &&
        values.fund
          ? values.fund
          : undefined,
      source_account: values.source_account || undefined,
      source_amount: values.source_amount ? Number(values.source_amount) : 0,
      bank_fee_amount:
        (values.movement_type === "Transferencia" || values.movement_type === "Conversión") &&
        values.bank_fee_amount
          ? Number(values.bank_fee_amount)
          : 0,
      destination_account: values.destination_account || undefined,
      destination_amount: values.destination_amount ? Number(values.destination_amount) : 0,
      exchange_rate: values.exchange_rate ? Number(values.exchange_rate) : 0,
      reference_number: values.reference_number.trim(),
      notes: values.notes.trim(),
      ...(receiptS3Key ? { receipt_s3_key: receiptS3Key } : {}),
      submit: 1
    });
    notify(`Movimiento (${values.movement_type}) registrado.`, "success");
    setMovementFile(null);
    setMovOpen(false);
    await loadData();
  };

  const handleToggleReconciled = async (m: TreasuryMovementItem) => {
    setBusyMovementId(m.name);
    try {
      await condoApi.toggleTreasuryMovementReconciled(m.name, !m.is_reconciled);
      await loadData();
    } finally {
      setBusyMovementId(null);
    }
  };

  const handleCancelMovement = async (m: TreasuryMovementItem) => {
    if (
      !window.confirm(
        `¿Revertir el movimiento ${m.name} (${m.movement_type})? Se ajustarán los saldos y se cancelará el asiento en ERPNext.`
      )
    ) {
      return;
    }
    setBusyMovementId(m.name);
    try {
      await condoApi.cancelTreasuryMovement(m.name);
      notify(`Movimiento ${m.name} revertido correctamente.`, "success");
      await loadData();
    } finally {
      setBusyMovementId(null);
    }
  };

  const needsSource = ["Egreso", "Transferencia", "Conversión"].includes(selectedMovType);
  const needsDest = ["Ingreso", "Saldo Inicial", "Transferencia", "Conversión"].includes(selectedMovType);
  const supportsFee = selectedMovType === "Transferencia" || selectedMovType === "Conversión";

  const selectedSourceAcc = activeAccounts.find((a) => a.name === selectedMovSourceAccId);
  const selectedDestAcc = activeAccounts.find((a) => a.name === selectedMovDestAccId);
  const movInvolvesVes =
    selectedMovType === "Conversión" ||
    selectedSourceAcc?.currency === "VES" ||
    selectedDestAcc?.currency === "VES";

  return (
    <Stack spacing={3}>
      <Stack
        direction={{ xs: "column", md: "row" }}
        justifyContent="space-between"
        alignItems={{ xs: "flex-start", md: "center" }}
        spacing={2}
      >
        <Box>
          <Typography variant="h5" fontWeight={700}>
            Tesorería y Fondos
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Cuentas bancarias, cajas, custodias de propietarios, comisiones/IGTF, conciliación y fondos.
          </Typography>
        </Box>
        <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
          <Button variant="outlined" startIcon={<AccountBalanceIcon />} onClick={handleOpenNewFund}>
            Nuevo Fondo
          </Button>
          <Button variant="outlined" startIcon={<AddIcon />} onClick={handleOpenAccount}>
            Nueva Cuenta
          </Button>
          <Button
            variant="outlined"
            color="secondary"
            startIcon={<AccountBalanceWalletIcon />}
            onClick={() => {
              setCustodyDefaultAccountId(undefined);
              setCustodyDialogOpen(true);
            }}
          >
            Entregar / Devolver Custodia
          </Button>
          <Button
            variant="contained"
            startIcon={<SwapHorizIcon />}
            onClick={() => handleOpenMovement()}
          >
            Registrar Movimiento
          </Button>
        </Stack>
      </Stack>

      {/* Tarjetas KPI Consolidadas */}
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <Card variant="outlined">
            <CardContent sx={{ py: 1.75, "&:last-child": { pb: 1.75 } }}>
              <Typography variant="caption" color="text.secondary">
                Disponible en Cuentas USD
              </Typography>
              <Typography variant="h5" fontWeight={700} color="primary.main">
                {formatMoney(kpis.totalUsd, "USD")}
              </Typography>
              <Typography variant="caption" color="text.secondary">
                {activeAccounts.filter((a) => a.currency === "USD").length} cuenta(s) activa(s)
              </Typography>
            </CardContent>
          </Card>
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <Card variant="outlined">
            <CardContent sx={{ py: 1.75, "&:last-child": { pb: 1.75 } }}>
              <Typography variant="caption" color="text.secondary">
                Disponible en Cuentas VES
              </Typography>
              <Typography variant="h5" fontWeight={700} color="secondary.main">
                {formatMoney(kpis.totalVes, "VES")}
              </Typography>
              <Typography variant="caption" color="text.secondary">
                {latestBcvRate > 0
                  ? `≈ ${formatMoney(kpis.vesAsUsd, "USD")} (BCV ${latestBcvRate})`
                  : "Sin tasa BCV registrada"}
              </Typography>
            </CardContent>
          </Card>
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <Card variant="outlined">
            <CardContent sx={{ py: 1.75, "&:last-child": { pb: 1.75 } }}>
              <Typography variant="caption" color="text.secondary">
                Total Consolidado (Equiv. USD)
              </Typography>
              <Typography variant="h5" fontWeight={700} color="success.main">
                {formatMoney(kpis.consolidatedUsd, "USD")}
              </Typography>
              <Typography variant="caption" color="text.secondary">
                Liquidez total en {activeAccounts.length} cuenta(s)
              </Typography>
            </CardContent>
          </Card>
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <Card variant="outlined">
            <CardContent sx={{ py: 1.75, "&:last-child": { pb: 1.75 } }}>
              <Typography variant="caption" color="text.secondary">
                En Custodia de Propietarios
              </Typography>
              <Typography variant="h5" fontWeight={700} color="text.primary">
                {formatMoney(kpis.custodyUsd, "USD")}
              </Typography>
              <Typography variant="caption" color="text.secondary">
                {kpis.custodyVes > 0 ? `+ ${formatMoney(kpis.custodyVes, "VES")} · ` : ""}
                {kpis.custodyCount} cuenta(s) asignada(s)
              </Typography>
            </CardContent>
          </Card>
        </Grid>
      </Grid>

      <Paper variant="outlined" sx={{ borderColor: "#E1E8EC" }}>
        <Tabs
          value={tab}
          onChange={(_, v: number) => setTab(v)}
          sx={{ borderBottom: "1px solid #E1E8EC", px: 2 }}
        >
          <Tab label={`Cuentas (${accounts.length})`} />
          <Tab label={`Fondos (${funds.length})`} />
          <Tab label={`Movimientos (${movements.length})`} />
        </Tabs>

        {tab === 0 && (
          <Box>
            <Stack
              direction="row"
              justifyContent="flex-end"
              sx={{ px: 2, py: 1, borderBottom: "1px solid #EEF3F6" }}
            >
              <FormControlLabel
                control={
                  <Switch
                    size="small"
                    checked={showInactiveAccounts}
                    onChange={(e) => setShowInactiveAccounts(e.target.checked)}
                  />
                }
                label={
                  <Typography variant="caption" color="text.secondary">
                    Mostrar cuentas cerradas / inactivas
                  </Typography>
                }
              />
            </Stack>
            <TableContainer>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Cuenta</TableCell>
                    <TableCell>Tipo / Custodio</TableCell>
                    <TableCell>Datos de Pago</TableCell>
                    <TableCell>Portal Propietarios</TableCell>
                    <TableCell>Fondo Vinculado</TableCell>
                    <TableCell>Moneda</TableCell>
                    <TableCell align="right">Saldo Actual</TableCell>
                    <TableCell align="right">Acciones</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {accounts.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={8}>Sin cuentas de tesorería registradas.</TableCell>
                    </TableRow>
                  ) : (
                    accounts.map((a) => {
                      const isInactive = a.status !== "Activa";
                      return (
                        <TableRow
                          key={a.name}
                          hover
                          sx={isInactive ? { opacity: 0.65, bgcolor: "#F8F9FA" } : undefined}
                        >
                          <TableCell>
                            <Stack direction="row" spacing={0.75} alignItems="center" flexWrap="wrap">
                              <Typography variant="body2" fontWeight={600}>
                                {a.account_name}
                              </Typography>
                              {isInactive && (
                                <Chip size="small" label="Cerrada" variant="outlined" />
                              )}
                            </Stack>
                            {a.bank_name && (
                              <Typography variant="caption" color="text.secondary">
                                {a.bank_code ? `${a.bank_code} · ` : ""}
                                {a.bank_name}
                              </Typography>
                            )}
                          </TableCell>
                          <TableCell>
                            <Stack spacing={0.5} alignItems="flex-start">
                              <span>{a.account_type}</span>
                              {a.custodian_owner && (
                                <Chip
                                  size="small"
                                  icon={<PersonIcon />}
                                  color="secondary"
                                  variant="outlined"
                                  label={`${a.custodian_owner_name || "Custodio"}${
                                    a.custodian_owner_cedula ? ` · ${a.custodian_owner_cedula}` : ""
                                  }`}
                                />
                              )}
                            </Stack>
                          </TableCell>
                          <TableCell>
                            <Stack spacing={0.25}>
                              {a.account_number && (
                                <Typography variant="caption" sx={{ fontFamily: "monospace" }}>
                                  {a.account_number}
                                </Typography>
                              )}
                              {a.pago_movil_phone && (
                                <Typography variant="caption" color="text.secondary">
                                  PM: {a.pago_movil_phone}
                                </Typography>
                              )}
                              {(a.holder_name || a.holder_document) && (
                                <Typography variant="caption" color="text.secondary">
                                  {[a.holder_name, a.holder_document].filter(Boolean).join(" · ")}
                                </Typography>
                              )}
                              {!a.account_number && !a.pago_movil_phone && !a.holder_name && (
                                <Typography variant="caption" color="text.secondary">
                                  —
                                </Typography>
                              )}
                            </Stack>
                          </TableCell>
                          <TableCell>
                            <Chip
                              size="small"
                              label={
                                a.custodian_owner
                                  ? "Privada (Custodia)"
                                  : Number(a.accepts_owner_payments)
                                    ? "Visible"
                                    : "Uso interno"
                              }
                              color={
                                a.custodian_owner
                                  ? "secondary"
                                  : Number(a.accepts_owner_payments)
                                    ? "success"
                                    : "default"
                              }
                              variant="outlined"
                            />
                          </TableCell>
                          <TableCell>{a.fund_name || "Operativo"}</TableCell>
                          <TableCell>
                            <Chip size="small" label={a.currency} variant="outlined" />
                          </TableCell>
                          <TableCell align="right" sx={{ fontWeight: 700, whiteSpace: "nowrap" }}>
                            {formatMoney(a.current_balance, a.currency)}
                          </TableCell>
                          <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>
                            <Stack direction="row" spacing={0.25} justifyContent="flex-end">
                              <Tooltip title="Extracto, saldo corrido y conciliación / arqueo">
                                <Button
                                  size="small"
                                  startIcon={<ReceiptLongIcon />}
                                  onClick={() => setStatementAccount(a)}
                                >
                                  Extracto
                                </Button>
                              </Tooltip>
                              {a.custodian_owner && !isInactive && (
                                <>
                                  <Tooltip title="Entregar o devolver efectivo en custodia">
                                    <IconButton
                                      size="small"
                                      color="secondary"
                                      onClick={() => {
                                        setCustodyDefaultAccountId(a.name);
                                        setCustodyDialogOpen(true);
                                      }}
                                    >
                                      <AccountBalanceWalletIcon fontSize="small" />
                                    </IconButton>
                                  </Tooltip>
                                  <Tooltip title="Relevo de custodio (cambio de Junta)">
                                    <IconButton
                                      size="small"
                                      color="primary"
                                      onClick={() => setHandoverAccount(a)}
                                    >
                                      <TransferWithinAStationIcon fontSize="small" />
                                    </IconButton>
                                  </Tooltip>
                                </>
                              )}
                              <Tooltip title="Editar cuenta">
                                <IconButton size="small" onClick={() => handleOpenEditAccount(a)}>
                                  <EditIcon fontSize="small" />
                                </IconButton>
                              </Tooltip>
                            </Stack>
                          </TableCell>
                        </TableRow>
                      );
                    })
                  )}
                </TableBody>
              </Table>
            </TableContainer>
          </Box>
        )}

        {tab === 1 && (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Fondo</TableCell>
                  <TableCell>Tipo</TableCell>
                  <TableCell>Estado</TableCell>
                  <TableCell align="right">Obligación Contable USD</TableCell>
                  <TableCell align="right">Efectivo USD</TableCell>
                  <TableCell align="right">Efectivo VES</TableCell>
                  <TableCell align="right">Brecha de Respaldo</TableCell>
                  <TableCell align="right">Acciones</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {funds.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={8}>
                      Sin fondos registrados. Usa «Nuevo Fondo» para crear el Fondo de Reserva,
                      Prestaciones o Fondos Especiales.
                    </TableCell>
                  </TableRow>
                ) : (
                  funds.map((f) => {
                    const vesInUsd =
                      latestBcvRate > 0 ? Number(f.available_cash_ves || 0) / latestBcvRate : 0;
                    const backedUsd = Number(f.available_cash_usd || 0) + vesInUsd;
                    const gapUsd = backedUsd - Number(f.accounting_balance_usd || 0);
                    const hasDeficit = gapUsd < -0.01;
                    return (
                      <TableRow key={f.name} hover>
                        <TableCell>
                          <Typography variant="body2" fontWeight={600}>
                            {f.fund_name}
                          </Typography>
                          {Boolean(f.is_default_reserve) && (
                            <Chip
                              size="small"
                              label="Reserva por defecto"
                              color="primary"
                              variant="outlined"
                              sx={{ mt: 0.5 }}
                            />
                          )}
                        </TableCell>
                        <TableCell>{f.fund_type}</TableCell>
                        <TableCell>
                          <Chip
                            size="small"
                            label={f.status}
                            color={f.status === "Activo" ? "success" : "default"}
                            variant="outlined"
                          />
                        </TableCell>
                        <TableCell align="right">{formatMoney(f.accounting_balance_usd)}</TableCell>
                        <TableCell align="right">{formatMoney(f.available_cash_usd)}</TableCell>
                        <TableCell align="right">{formatMoney(f.available_cash_ves, "VES")}</TableCell>
                        <TableCell align="right">
                          {hasDeficit ? (
                            <Chip
                              size="small"
                              color="warning"
                              variant="outlined"
                              label={`Déficit ${formatMoney(Math.abs(gapUsd))}`}
                            />
                          ) : (
                            <Chip size="small" color="success" variant="outlined" label="Cubierto" />
                          )}
                        </TableCell>
                        <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>
                          <Stack direction="row" spacing={0.5} justifyContent="flex-end">
                            {hasDeficit && f.status === "Activo" && (
                              <Button
                                size="small"
                                variant="outlined"
                                color="warning"
                                onClick={() => handleFundShortfallAction(f, Math.abs(gapUsd))}
                              >
                                Fondear
                              </Button>
                            )}
                            <Button
                              size="small"
                              startIcon={<EditIcon />}
                              onClick={() => handleOpenEditFund(f)}
                            >
                              Editar
                            </Button>
                          </Stack>
                        </TableCell>
                      </TableRow>
                    );
                  })
                )}
              </TableBody>
            </Table>
          </TableContainer>
        )}

        {tab === 2 && (
          <Box>
            {/* Barra de Filtros de Movimientos */}
            <Stack
              direction={{ xs: "column", sm: "row" }}
              spacing={1.5}
              flexWrap="wrap"
              useFlexGap
              sx={{ p: 2, borderBottom: "1px solid #EEF3F6" }}
            >
              <TextField
                select
                size="small"
                label="Cuenta"
                value={movFilterAccount}
                onChange={(e) => setMovFilterAccount(e.target.value)}
                sx={{ minWidth: 190 }}
              >
                <MenuItem value="">Todas las cuentas</MenuItem>
                {accounts.map((a) => (
                  <MenuItem key={a.name} value={a.name}>
                    {a.account_name} ({a.currency})
                  </MenuItem>
                ))}
              </TextField>
              <TextField
                select
                size="small"
                label="Tipo"
                value={movFilterType}
                onChange={(e) => setMovFilterType(e.target.value)}
                sx={{ minWidth: 150 }}
              >
                <MenuItem value="">Todos los tipos</MenuItem>
                <MenuItem value="Ingreso">Ingreso</MenuItem>
                <MenuItem value="Egreso">Egreso</MenuItem>
                <MenuItem value="Transferencia">Transferencia</MenuItem>
                <MenuItem value="Conversión">Conversión</MenuItem>
                <MenuItem value="Saldo Inicial">Saldo Inicial</MenuItem>
              </TextField>
              <TextField
                select
                size="small"
                label="Conciliación"
                value={movFilterReconciled}
                onChange={(e) => setMovFilterReconciled(e.target.value)}
                sx={{ minWidth: 150 }}
              >
                <MenuItem value="">Todos</MenuItem>
                <MenuItem value="1">Conciliados</MenuItem>
                <MenuItem value="0">Pendientes</MenuItem>
              </TextField>
              <TextField
                size="small"
                label="Desde"
                type="date"
                InputLabelProps={{ shrink: true }}
                value={movFilterFrom}
                onChange={(e) => setMovFilterFrom(e.target.value)}
              />
              <TextField
                size="small"
                label="Hasta"
                type="date"
                InputLabelProps={{ shrink: true }}
                value={movFilterTo}
                onChange={(e) => setMovFilterTo(e.target.value)}
              />
              {(movFilterAccount || movFilterType || movFilterReconciled || movFilterFrom || movFilterTo) && (
                <Button
                  size="small"
                  onClick={() => {
                    setMovFilterAccount("");
                    setMovFilterType("");
                    setMovFilterReconciled("");
                    setMovFilterFrom("");
                    setMovFilterTo("");
                  }}
                >
                  Limpiar
                </Button>
              )}
            </Stack>

            <TableContainer>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell padding="checkbox">Conc.</TableCell>
                    <TableCell>Fecha</TableCell>
                    <TableCell>Tipo / Categoría</TableCell>
                    <TableCell>Origen → Destino</TableCell>
                    <TableCell align="right">Salida (+Comisión)</TableCell>
                    <TableCell align="right">Entrada</TableCell>
                    <TableCell>Concepto / Ref.</TableCell>
                    <TableCell>Soporte</TableCell>
                    <TableCell align="right">Acción</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {movements.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={9} align="center" sx={{ py: 3 }}>
                        Sin movimientos para los filtros seleccionados.
                      </TableCell>
                    </TableRow>
                  ) : (
                    movements.map((m) => {
                      const isBusy = busyMovementId === m.name;
                      const fee = Number(m.bank_fee_amount || 0);
                      const revertTooltip = m.can_cancel
                        ? "Revertir movimiento y cancelar asiento"
                        : m.is_reconciled
                          ? "Desmarca la conciliación antes de revertir"
                          : `Revertir desde ${m.reference_doctype || "módulo origen"}`;
                      return (
                        <TableRow key={m.name} hover>
                          <TableCell padding="checkbox">
                            <Tooltip
                              title={
                                m.is_reconciled
                                  ? `Conciliado por ${m.reconciled_by || "admin"}`
                                  : "Marcar conciliado"
                              }
                            >
                              <Checkbox
                                size="small"
                                checked={Boolean(m.is_reconciled)}
                                disabled={isBusy}
                                onChange={() => void handleToggleReconciled(m)}
                              />
                            </Tooltip>
                          </TableCell>
                          <TableCell sx={{ whiteSpace: "nowrap" }}>{m.movement_date}</TableCell>
                          <TableCell>
                            <Stack spacing={0.25} alignItems="flex-start">
                              <Chip size="small" label={m.movement_type} variant="outlined" />
                              {m.movement_category && (
                                <Typography variant="caption" color="text.secondary">
                                  {m.movement_category}
                                </Typography>
                              )}
                            </Stack>
                          </TableCell>
                          <TableCell>
                            <Typography variant="body2">
                              {m.source_account_name || m.source_account || "—"} →{" "}
                              {m.destination_account_name || m.destination_account || "—"}
                            </Typography>
                          </TableCell>
                          <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>
                            {m.source_amount > 0 ? (
                              <Box>
                                <div>
                                  {formatMoney(
                                    m.source_amount,
                                    m.source_currency === "VES" ? "VES" : "USD"
                                  )}
                                </div>
                                {fee > 0 && (
                                  <Typography variant="caption" color="warning.main">
                                    +{formatMoney(fee, m.source_currency === "VES" ? "VES" : "USD")} IGTF/Com.
                                  </Typography>
                                )}
                              </Box>
                            ) : (
                              "—"
                            )}
                          </TableCell>
                          <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>
                            {m.destination_amount > 0
                              ? formatMoney(
                                  m.destination_amount,
                                  m.destination_currency === "VES" ? "VES" : "USD"
                                )
                              : "—"}
                          </TableCell>
                          <TableCell>
                            <Typography variant="caption" display="block">
                              {m.notes || "—"}
                            </Typography>
                            {m.reference_number && (
                              <Typography variant="caption" color="text.secondary">
                                Ref. {m.reference_number}
                              </Typography>
                            )}
                          </TableCell>
                          <TableCell>
                            <Button
                              size="small"
                              variant={m.receipt_s3_key ? "outlined" : "text"}
                              color={m.receipt_s3_key ? "primary" : "inherit"}
                              startIcon={m.receipt_s3_key ? <VisibilityIcon /> : <AttachFileIcon />}
                              onClick={() =>
                                setViewerTarget({
                                  doctype: "Treasury Movement",
                                  docname: m.name,
                                  category: "treasury",
                                  title: `Soporte de Tesorería — ${m.name}`,
                                  subtitle: `${m.movement_type}${m.reference_number ? ` · Ref. ${m.reference_number}` : ""} · ${m.movement_date}`,
                                  s3Key: m.receipt_s3_key
                                })
                              }
                            >
                              {m.receipt_s3_key ? "Ver" : "Adjuntar"}
                            </Button>
                          </TableCell>
                          <TableCell align="right">
                            <Tooltip title={revertTooltip}>
                              <span>
                                <IconButton
                                  size="small"
                                  color="error"
                                  disabled={!m.can_cancel || isBusy}
                                  onClick={() => void handleCancelMovement(m)}
                                >
                                  <UndoIcon fontSize="small" />
                                </IconButton>
                              </span>
                            </Tooltip>
                          </TableCell>
                        </TableRow>
                      );
                    })
                  )}
                </TableBody>
              </Table>
            </TableContainer>
          </Box>
        )}
      </Paper>

      {/* Diálogo Crear / Editar Cuenta */}
      <Dialog open={accOpen} onClose={() => setAccOpen(false)} maxWidth="sm" fullWidth>
        <form onSubmit={(e) => void accountForm.handleSubmit(onCreateAccount)(e)} noValidate>
          <DialogTitle>
            {editingAccount
              ? `Editar Cuenta — ${editingAccount.account_name}`
              : "Nueva Cuenta de Tesorería"}
          </DialogTitle>
          <DialogContent>
            <Stack spacing={2} sx={{ mt: 1 }}>
              <Controller
                name="account_name"
                control={accountForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Nombre de la Cuenta"
                    required
                    autoFocus
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="account_type"
                  control={accountForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select
                      label="Tipo"
                      fullWidth
                      onChange={(e) => {
                        const nextType = e.target.value as CreateTreasuryAccountFormValues["account_type"];
                        field.onChange(nextType);
                        if (nextType !== "Custodia Terceros" && nextType !== "Caja") {
                          accountForm.setValue("custodian_owner", "");
                        }
                        if (!editingAccount) {
                          accountForm.setValue(
                            "accepts_owner_payments",
                            nextType === "Banco" || nextType === "Billetera Digital"
                          );
                        }
                      }}
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    >
                      <MenuItem value="Banco">Banco</MenuItem>
                      <MenuItem value="Caja">Caja</MenuItem>
                      <MenuItem value="Billetera Digital">Billetera Digital</MenuItem>
                      <MenuItem value="Custodia Terceros">Custodia Terceros</MenuItem>
                    </TextField>
                  )}
                />
                <Controller
                  name="currency"
                  control={accountForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select
                      label="Moneda"
                      fullWidth
                      disabled={Boolean(editingAccount)}
                      error={Boolean(fieldState.error)}
                      helperText={
                        fieldState.error?.message ||
                        (editingAccount ? "La moneda no puede cambiarse" : undefined)
                      }
                    >
                      <MenuItem value="USD">USD</MenuItem>
                      <MenuItem value="VES">VES</MenuItem>
                    </TextField>
                  )}
                />
                {editingAccount && (
                  <Controller
                    name="status"
                    control={accountForm.control}
                    render={({ field }) => (
                      <TextField
                        {...field}
                        select
                        label="Estado"
                        fullWidth
                        helperText={
                          editingAccount.can_close === false
                            ? editingAccount.close_block_reason || undefined
                            : undefined
                        }
                      >
                        <MenuItem value="Activa">Activa</MenuItem>
                        <MenuItem value="Inactiva" disabled={editingAccount.can_close === false}>
                          Inactiva (Cerrada)
                        </MenuItem>
                      </TextField>
                    )}
                  />
                )}
              </Stack>

              {canAssignCustodian && (
                <Controller
                  name="custodian_owner"
                  control={accountForm.control}
                  render={({ field, fieldState }) => {
                    const lockedCustodian =
                      Boolean(editingAccount) && editingAccount?.can_change_custodian === false;
                    return (
                      <TextField
                        {...field}
                        select
                        label="Propietario Custodio (Opcional)"
                        fullWidth
                        disabled={lockedCustodian}
                        onChange={(e) => {
                          const nextOwnerId = e.target.value;
                          field.onChange(nextOwnerId);
                          if (nextOwnerId) {
                            accountForm.setValue("accepts_owner_payments", false);
                            const ownerObj = owners.find((o) => o.name === nextOwnerId);
                            if (ownerObj) {
                              accountForm.setValue("holder_name", ownerObj.full_name);
                              accountForm.setValue("holder_document", ownerObj.cedula || "");
                            }
                          }
                        }}
                        error={Boolean(fieldState.error)}
                        helperText={
                          fieldState.error?.message ||
                          (lockedCustodian
                            ? "Esta cuenta ya tiene historial o saldo. Usa 'Relevo de Custodio' para transferirla a otro propietario."
                            : "Si asignas un propietario, podrá ver su saldo y movimientos en solo lectura desde 'Mi Custodia'.")
                        }
                      >
                        <MenuItem value="">Sin propietario asignado (uso interno general)</MenuItem>
                        {owners.map((o) => (
                          <MenuItem key={o.name} value={o.name}>
                            {o.full_name} {o.cedula ? `(${o.cedula})` : ""}
                          </MenuItem>
                        ))}
                      </TextField>
                    );
                  }}
                />
              )}

              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="bank_name"
                  control={accountForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Banco / Plataforma"
                      placeholder="Ej. Banesco, Mercantil, Zelle, Binance"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="bank_code"
                  control={accountForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Código Banco (4 dígitos)"
                      placeholder="0134"
                      sx={{ minWidth: 185 }}
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Stack>
              <Controller
                name="account_number"
                control={accountForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="N° de Cuenta (20 dígitos) / Correo Zelle / Wallet"
                    placeholder="Ej. 0134-0000-00-0000000000 o pagos@condominio.com"
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="holder_name"
                  control={accountForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Titular de la Cuenta"
                      placeholder="Ej. Condominio Edificio Doña Luisa"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="holder_document"
                  control={accountForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="RIF / Cédula del Titular"
                      placeholder="Ej. J-00345678-8"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Stack>
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="pago_movil_phone"
                  control={accountForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Teléfono Pago Móvil (opcional)"
                      placeholder="Ej. 0412-1234567"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="fund"
                  control={accountForm.control}
                  render={({ field, fieldState }) => {
                    const lockedFund =
                      Boolean(editingAccount) && editingAccount?.can_change_fund === false;
                    return (
                      <TextField
                        {...field}
                        select
                        label="Fondo Vinculado (Opcional)"
                        fullWidth
                        disabled={lockedFund}
                        error={Boolean(fieldState.error)}
                        helperText={
                          fieldState.error?.message ||
                          (lockedFund
                            ? "No editable porque la cuenta ya tiene saldo o movimientos"
                            : undefined)
                        }
                      >
                        <MenuItem value="">Operativo (sin fondo)</MenuItem>
                        {funds.map((f) => (
                          <MenuItem key={f.name} value={f.name}>
                            {f.fund_name}
                          </MenuItem>
                        ))}
                      </TextField>
                    );
                  }}
                />
              </Stack>
              <Controller
                name="payment_instructions"
                control={accountForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Instrucciones para Propietarios (opcional)"
                    placeholder="Ej. Indicar código de apartamento en el concepto de la transferencia."
                    multiline
                    minRows={2}
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
              <Controller
                name="accepts_owner_payments"
                control={accountForm.control}
                render={({ field }) => (
                  <FormControlLabel
                    control={
                      <Switch
                        disabled={Boolean(watchedCustodianOwner)}
                        checked={Boolean(watchedCustodianOwner) ? false : Boolean(field.value)}
                        onChange={(e) => field.onChange(e.target.checked)}
                      />
                    }
                    label={
                      watchedCustodianOwner
                        ? "Cuenta en custodia privada (nunca visible para pagos de otros propietarios ni en PDFs)"
                        : "Visible en el Portal de Propietarios y en avisos PDF (desactivar para caja chica o custodia interna)"
                    }
                  />
                )}
              />
              {!editingAccount && (
                <>
                  <Divider />
                  <Typography variant="subtitle2" fontWeight={700}>
                    Saldo Inicial de la Cuenta (opcional)
                  </Typography>
                  <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                    <Controller
                      name="opening_balance"
                      control={accountForm.control}
                      render={({ field, fieldState }) => (
                        <TextField
                          {...field}
                          label={`Saldo Inicial (${watchedAccountCurrency})`}
                          type="number"
                          fullWidth
                          placeholder="0.00"
                          error={Boolean(fieldState.error)}
                          helperText={
                            fieldState.error?.message ||
                            "Si es mayor a 0 genera automáticamente un movimiento Saldo Inicial"
                          }
                        />
                      )}
                    />
                    <Controller
                      name="opening_date"
                      control={accountForm.control}
                      render={({ field, fieldState }) => (
                        <TextField
                          {...field}
                          label="Fecha de Corte"
                          type="date"
                          sx={{ minWidth: 170 }}
                          InputLabelProps={{ shrink: true }}
                          error={Boolean(fieldState.error)}
                          helperText={fieldState.error?.message}
                        />
                      )}
                    />
                  </Stack>
                  {Number(watchedOpeningBalance || 0) > 0 && (
                    <>
                      {watchedAccountCurrency === "VES" && (
                        <Controller
                          name="opening_exchange_rate"
                          control={accountForm.control}
                          render={({ field, fieldState }) => (
                            <TextField
                              {...field}
                              label="Tasa USD/VES de Apertura (opcional si ya existe BCV)"
                              type="number"
                              error={Boolean(fieldState.error)}
                              helperText={
                                fieldState.error?.message ||
                                (latestBcvRate > 0
                                  ? `Tasa BCV vigente: ${latestBcvRate}`
                                  : "Ingrésala si aún no hay tasa BCV registrada para esa fecha")
                              }
                            />
                          )}
                        />
                      )}
                      <Controller
                        name="opening_reference"
                        control={accountForm.control}
                        render={({ field, fieldState }) => (
                          <TextField
                            {...field}
                            label="Referencia / Acta de Arranque (opcional)"
                            placeholder="SALDO-INICIAL"
                            error={Boolean(fieldState.error)}
                            helperText={fieldState.error?.message}
                          />
                        )}
                      />
                      <ReceiptUploadField
                        label="Estado de cuenta / soporte del saldo inicial (opcional)"
                        file={accountOpeningFile}
                        onChange={setAccountOpeningFile}
                        disabled={accountForm.formState.isSubmitting}
                      />
                    </>
                  )}
                </>
              )}
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setAccOpen(false)}>Cancelar</Button>
            <Button
              type="submit"
              variant="contained"
              disabled={accountForm.formState.isSubmitting}
            >
              {editingAccount ? "Guardar Cambios" : "Crear Cuenta"}
            </Button>
          </DialogActions>
        </form>
      </Dialog>

      {/* Diálogo Registrar Movimiento */}
      <Dialog open={movOpen} onClose={() => setMovOpen(false)} maxWidth="sm" fullWidth>
        <form onSubmit={(e) => void movementForm.handleSubmit(onCreateMovement)(e)} noValidate>
          <DialogTitle>Registrar Movimiento de Tesorería</DialogTitle>
          <DialogContent>
            <Stack spacing={2} sx={{ mt: 1 }}>
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="movement_type"
                  control={movementForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select
                      label="Tipo de Movimiento"
                      fullWidth
                      onChange={(e) => {
                        field.onChange(e.target.value);
                        movementForm.setValue("movement_category", "");
                      }}
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    >
                      <MenuItem value="Ingreso">Ingreso</MenuItem>
                      <MenuItem value="Egreso">Egreso</MenuItem>
                      <MenuItem value="Transferencia">Transferencia</MenuItem>
                      <MenuItem value="Conversión">Conversión USD ↔ VES</MenuItem>
                      <MenuItem value="Saldo Inicial">Saldo Inicial</MenuItem>
                    </TextField>
                  )}
                />
                <Controller
                  name="movement_date"
                  control={movementForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Fecha"
                      type="date"
                      fullWidth
                      InputLabelProps={{ shrink: true }}
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Stack>

              {(selectedMovType === "Ingreso" || selectedMovType === "Egreso") && (
                <Controller
                  name="movement_category"
                  control={movementForm.control}
                  render={({ field }) => (
                    <TextField {...field} select label="Categoría Contable" fullWidth>
                      <MenuItem value="">
                        {selectedMovType === "Ingreso"
                          ? "Otros Ingresos (4.1.03 — por defecto)"
                          : "Otros Gastos Operativos (5.1.06 — por defecto)"}
                      </MenuItem>
                      {(selectedMovType === "Ingreso" ? INCOME_CATEGORIES : EXPENSE_CATEGORIES).map(
                        (cat) => (
                          <MenuItem key={cat} value={cat}>
                            {cat}
                          </MenuItem>
                        )
                      )}
                    </TextField>
                  )}
                />
              )}

              {selectedMovType === "Ingreso" && selectedMovCategory === "Aporte Directo a Fondo" && (
                <Controller
                  name="fund"
                  control={movementForm.control}
                  render={({ field }) => (
                    <TextField
                      {...field}
                      select
                      label="Fondo Destino del Aporte"
                      fullWidth
                      helperText="Incrementará tanto el efectivo como la obligación contable del Fondo (cuenta 3.1.xx)."
                    >
                      <MenuItem value="">Usar fondo vinculado a la cuenta destino</MenuItem>
                      {funds
                        .filter((f) => f.status === "Activo")
                        .map((f) => (
                          <MenuItem key={f.name} value={f.name}>
                            {f.fund_name} ({f.fund_type})
                          </MenuItem>
                        ))}
                    </TextField>
                  )}
                />
              )}

              {needsSource && (
                <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                  <Controller
                    name="source_account"
                    control={movementForm.control}
                    render={({ field, fieldState }) => (
                      <TextField
                        {...field}
                        select
                        label="Cuenta Origen"
                        fullWidth
                        required
                        error={Boolean(fieldState.error)}
                        helperText={fieldState.error?.message}
                      >
                        {activeAccounts.map((a) => (
                          <MenuItem key={a.name} value={a.name}>
                            {a.account_name} ({a.currency}: {formatMoney(a.current_balance, a.currency)})
                          </MenuItem>
                        ))}
                      </TextField>
                    )}
                  />
                  <Controller
                    name="source_amount"
                    control={movementForm.control}
                    render={({ field, fieldState }) => (
                      <TextField
                        {...field}
                        label={`Monto Neto Salida (${selectedSourceAcc?.currency || ""})`}
                        type="number"
                        fullWidth
                        required
                        error={Boolean(fieldState.error)}
                        helperText={fieldState.error?.message}
                      />
                    )}
                  />
                </Stack>
              )}

              {supportsFee && (
                <Stack direction="row" spacing={1.5} alignItems="flex-start">
                  <Controller
                    name="bank_fee_amount"
                    control={movementForm.control}
                    render={({ field, fieldState }) => (
                      <TextField
                        {...field}
                        label={`Comisión Bancaria / IGTF (${selectedSourceAcc?.currency || "origen"}) — opcional`}
                        type="number"
                        fullWidth
                        placeholder="0.00"
                        error={Boolean(fieldState.error)}
                        helperText={
                          fieldState.error?.message ||
                          "Se debita adicionalmente de la cuenta origen y se contabiliza en 5.1.07."
                        }
                      />
                    )}
                  />
                  <Button
                    variant="outlined"
                    size="small"
                    sx={{ mt: 0.75, whiteSpace: "nowrap" }}
                    disabled={!Number(watchedMovSourceAmt) || Number(watchedMovSourceAmt) <= 0}
                    onClick={() => {
                      const net = Number(watchedMovSourceAmt);
                      if (net > 0) {
                        movementForm.setValue("bank_fee_amount", (net * 0.03).toFixed(2), {
                          shouldValidate: true
                        });
                      }
                    }}
                  >
                    +3% IGTF
                  </Button>
                </Stack>
              )}

              {needsDest && (
                <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                  <Controller
                    name="destination_account"
                    control={movementForm.control}
                    render={({ field, fieldState }) => (
                      <TextField
                        {...field}
                        select
                        label="Cuenta Destino"
                        fullWidth
                        required
                        error={Boolean(fieldState.error)}
                        helperText={fieldState.error?.message}
                      >
                        {activeAccounts.map((a) => (
                          <MenuItem key={a.name} value={a.name}>
                            {a.account_name} ({a.currency}: {formatMoney(a.current_balance, a.currency)})
                          </MenuItem>
                        ))}
                      </TextField>
                    )}
                  />
                  {(!needsSource || selectedMovType === "Conversión") && (
                    <Controller
                      name="destination_amount"
                      control={movementForm.control}
                      render={({ field, fieldState }) => (
                        <TextField
                          {...field}
                          label={
                            selectedMovType === "Conversión"
                              ? `Monto Neto Recibido (${selectedDestAcc?.currency || ""}) — opc.`
                              : `Monto Entrada (${selectedDestAcc?.currency || ""})`
                          }
                          type="number"
                          fullWidth
                          required={selectedMovType !== "Conversión"}
                          error={Boolean(fieldState.error)}
                          helperText={
                            fieldState.error?.message ||
                            (selectedMovType === "Conversión"
                              ? "Si lo llenas sin tasa, se calcula la tasa real automáticamente"
                              : undefined)
                          }
                        />
                      )}
                    />
                  )}
                </Stack>
              )}

              {movInvolvesVes && (
                <Controller
                  name="exchange_rate"
                  control={movementForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Tasa USD/VES (opcional si usa tasa BCV o monto neto recibido)"
                      type="number"
                      error={Boolean(fieldState.error)}
                      helperText={
                        fieldState.error?.message ||
                        (latestBcvRate > 0 ? `Tasa BCV vigente: ${latestBcvRate}` : undefined)
                      }
                    />
                  )}
                />
              )}

              <Controller
                name="reference_number"
                control={movementForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Referencia"
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
              <Controller
                name="notes"
                control={movementForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Concepto / Observaciones"
                    placeholder="Ej. Alquiler salón de fiestas, comisión mensual Banesco, reposición caja chica..."
                    multiline
                    minRows={2}
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
              <ReceiptUploadField
                label="Soporte / Comprobante bancario (opcional)"
                file={movementFile}
                onChange={setMovementFile}
                disabled={movementForm.formState.isSubmitting}
              />
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setMovOpen(false)}>Cancelar</Button>
            <Button
              type="submit"
              variant="contained"
              disabled={movementForm.formState.isSubmitting}
            >
              Registrar
            </Button>
          </DialogActions>
        </form>
      </Dialog>

      {/* Diálogo Fondo */}
      <Dialog open={fundDialogOpen} onClose={() => setFundDialogOpen(false)} maxWidth="sm" fullWidth>
        <form onSubmit={(e) => void fundForm.handleSubmit(onSaveFund)(e)} noValidate>
          <DialogTitle>
            {editingFund ? `Editar Fondo — ${editingFund.fund_name}` : "Nuevo Fondo"}
          </DialogTitle>
          <DialogContent>
            <Stack spacing={2} sx={{ mt: 1 }}>
              <Controller
                name="fund_name"
                control={fundForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Nombre del Fondo"
                    placeholder="Ej. Fondo de Reserva"
                    required
                    autoFocus
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="fund_type"
                  control={fundForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select
                      label="Tipo de Fondo"
                      fullWidth
                      disabled={Boolean(editingFund)}
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    >
                      <MenuItem value="Reserva">Reserva</MenuItem>
                      <MenuItem value="Prestaciones">Prestaciones</MenuItem>
                      <MenuItem value="Especial">Especial</MenuItem>
                    </TextField>
                  )}
                />
                {editingFund && (
                  <Controller
                    name="status"
                    control={fundForm.control}
                    render={({ field, fieldState }) => (
                      <TextField
                        {...field}
                        select
                        label="Estado"
                        fullWidth
                        error={Boolean(fieldState.error)}
                        helperText={fieldState.error?.message}
                      >
                        <MenuItem value="Activo">Activo</MenuItem>
                        <MenuItem value="Inactivo">Inactivo</MenuItem>
                      </TextField>
                    )}
                  />
                )}
              </Stack>

              {selectedFundType === "Reserva" && (
                <Controller
                  name="is_default_reserve"
                  control={fundForm.control}
                  render={({ field }) => (
                    <FormControlLabel
                      control={
                        <Switch
                          checked={Boolean(field.value)}
                          onChange={(e) => field.onChange(e.target.checked)}
                        />
                      }
                      label="Usar como Fondo de Reserva por defecto en los cierres mensuales"
                    />
                  )}
                />
              )}

              <Controller
                name="accounting_balance_usd"
                control={fundForm.control}
                render={({ field, fieldState }) => {
                  const locked =
                    Boolean(editingFund) && editingFund?.can_edit_accounting_balance === false;
                  return (
                    <TextField
                      {...field}
                      label="Obligación Contable Inicial (USD)"
                      type="number"
                      placeholder="0.00"
                      disabled={locked}
                      error={Boolean(fieldState.error)}
                      helperText={
                        fieldState.error?.message ||
                        (locked
                          ? editingFund?.accounting_lock_reason ||
                            "Bloqueado porque el fondo ya posee movimientos o cierres."
                          : "Saldo contable acumulado del fondo antes de iniciar en ÁvilaSuite (opcional).")
                      }
                    />
                  );
                }}
              />
              {editingFund && editingFund.can_edit_accounting_balance === false && (
                <Alert severity="info" variant="outlined">
                  {editingFund.accounting_lock_reason} Solo puedes editar nombre, descripción, estado
                  y marca de reserva por defecto.
                </Alert>
              )}

              <Controller
                name="description"
                control={fundForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Descripción (opcional)"
                    multiline
                    minRows={2}
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setFundDialogOpen(false)}>Cancelar</Button>
            <Button type="submit" variant="contained" disabled={fundForm.formState.isSubmitting}>
              {editingFund ? "Guardar Cambios" : "Crear Fondo"}
            </Button>
          </DialogActions>
        </form>
      </Dialog>

      <CustodyTransferDialog
        open={custodyDialogOpen}
        accounts={accounts}
        defaultCustodyAccountId={custodyDefaultAccountId}
        onClose={() => setCustodyDialogOpen(false)}
        onCompleted={loadData}
      />

      <CustodyHandoverDialog
        account={handoverAccount}
        owners={owners}
        onClose={() => setHandoverAccount(null)}
        onCompleted={loadData}
      />

      <AccountStatementDialog
        account={statementAccount}
        onClose={() => setStatementAccount(null)}
        onChanged={loadData}
        onViewReceipt={(target) => setViewerTarget(target)}
      />

      <ReceiptViewerDialog
        target={viewerTarget}
        onClose={() => setViewerTarget(null)}
        onUpdated={loadData}
      />
    </Stack>
  );
}
