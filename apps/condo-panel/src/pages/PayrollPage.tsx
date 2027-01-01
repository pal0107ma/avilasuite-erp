import { useCallback, useEffect, useMemo, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { joiResolver } from "@hookform/resolvers/joi";
import {
  Alert,
  Box,
  Button,
  Checkbox,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  FormControlLabel,
  MenuItem,
  Paper,
  Stack,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tabs,
  TextField,
  Typography
} from "@mui/material";
import AccountBalanceIcon from "@mui/icons-material/AccountBalance";
import AddIcon from "@mui/icons-material/Add";
import AutoFixHighIcon from "@mui/icons-material/AutoFixHigh";
import CancelIcon from "@mui/icons-material/Cancel";
import EditIcon from "@mui/icons-material/Edit";
import GavelIcon from "@mui/icons-material/Gavel";
import PaymentsIcon from "@mui/icons-material/Payments";
import PictureAsPdfIcon from "@mui/icons-material/PictureAsPdf";
import PlaylistAddCheckIcon from "@mui/icons-material/PlaylistAddCheck";
import PreviewIcon from "@mui/icons-material/Preview";
import ReceiptLongIcon from "@mui/icons-material/ReceiptLong";
import TuneIcon from "@mui/icons-material/Tune";
import { condoApi } from "../api/condoApi";
import { BatchLaborProvisionDialog } from "../components/BatchLaborProvisionDialog";
import { useNotify } from "../components/NotificationContext";
import { PayrollRunDetailDialog } from "../components/PayrollRunDetailDialog";
import { SettlementSimulatorDialog } from "../components/SettlementSimulatorDialog";
import { StatCard } from "../components/StatCard";
import { WorkerDetailDialog } from "../components/WorkerDetailDialog";
import { useCondo } from "../context/CondoContext";
import {
  createLaborLiabilitySchema,
  createPayrollRunSchema,
  createWorkerSchema,
  payPayrollRunSchema,
  type CreateLaborLiabilityFormValues,
  type CreatePayrollRunFormValues,
  type CreateWorkerFormValues,
  type PayPayrollRunFormValues
} from "../schemas/condoSchemas";
import type {
  FundItem,
  LaborLiabilityMovementItem,
  PayrollConceptItem,
  PayrollRunItem,
  PayrollRunPreviewResponse,
  StatutoryObligationsResponse,
  TreasuryAccountItem,
  WorkerAdjustmentInput,
  WorkerItem
} from "../types/condo";
import { currentPeriodKey, formatMoney, todayIso } from "../utils/formatters";

export function PayrollPage() {
  const { notify } = useNotify();
  const { context, dataRefreshTick } = useCondo();
  const bcvRate = context?.latest_exchange_rate?.rate ?? 0;

  const [tab, setTab] = useState(0);
  const [workerStatusFilter, setWorkerStatusFilter] = useState("Activo");
  const [workers, setWorkers] = useState<WorkerItem[]>([]);
  const [allWorkers, setAllWorkers] = useState<WorkerItem[]>([]);
  const [concepts, setConcepts] = useState<PayrollConceptItem[]>([]);
  const [runs, setRuns] = useState<PayrollRunItem[]>([]);
  const [movements, setMovements] = useState<LaborLiabilityMovementItem[]>([]);
  const [accounts, setAccounts] = useState<TreasuryAccountItem[]>([]);
  const [funds, setFunds] = useState<FundItem[]>([]);
  const [statutory, setStatutory] = useState<StatutoryObligationsResponse | null>(null);

  // Modales y diálogos
  const [workerOpen, setWorkerOpen] = useState(false);
  const [selectedWorkerCode, setSelectedWorkerCode] = useState<string | null>(null);
  const [selectedRunName, setSelectedRunName] = useState<string | null>(null);
  const [settlementSimOpen, setSettlementSimOpen] = useState(false);
  const [settlementSimWorker, setSettlementSimWorker] = useState<string | null>(null);
  const [batchProvOpen, setBatchProvOpen] = useState(false);
  const [conceptsOpen, setConceptsOpen] = useState(false);

  // Modal Nueva Nómina (2 pasos con vista previa y novedades)
  const [runOpen, setRunOpen] = useState(false);
  const [runIncludeEmployer, setRunIncludeEmployer] = useState(true);
  const [runIncludeProvisions, setRunIncludeProvisions] = useState(false);
  const [runExchangeRate, setRunExchangeRate] = useState("");
  const [runAdjustments, setRunAdjustments] = useState<Record<string, WorkerAdjustmentInput>>({});
  const [runPreview, setRunPreview] = useState<PayrollRunPreviewResponse | null>(null);
  const [runPreviewLoading, setRunPreviewLoading] = useState(false);

  // Modal Desembolsar Nómina
  const [payRun, setPayRun] = useState<PayrollRunItem | null>(null);

  // Modal Desembolsar Parafiscal
  const [payStatEntity, setPayStatEntity] = useState<"IVSS" | "RPE" | "FAOV" | "Parafiscales" | null>(null);
  const [payStatAccount, setPayStatAccount] = useState("");
  const [payStatAmount, setPayStatAmount] = useState("");
  const [payStatDate, setPayStatDate] = useState(todayIso());
  const [payStatRate, setPayStatRate] = useState("");
  const [payStatRef, setPayStatRef] = useState("");
  const [payStatRun, setPayStatRun] = useState("");
  const [payStatSaving, setPayStatSaving] = useState(false);

  // Modal Movimiento Pasivo Laboral + Desembolso diferido de LLM
  const [llmOpen, setLlmOpen] = useState(false);
  const [payLlmTarget, setPayLlmTarget] = useState<LaborLiabilityMovementItem | null>(null);
  const [payLlmAccount, setPayLlmAccount] = useState("");
  const [payLlmDate, setPayLlmDate] = useState(todayIso());
  const [payLlmRef, setPayLlmRef] = useState("");
  const [payLlmSaving, setPayLlmSaving] = useState(false);

  // Nuevo concepto
  const [newConceptCode, setNewConceptCode] = useState("");
  const [newConceptName, setNewConceptName] = useState("");
  const [newConceptType, setNewConceptType] = useState<"Asignación" | "Deducción" | "Aporte Patronal">("Asignación");
  const [newConceptMode, setNewConceptMode] = useState<"Monto Fijo" | "Porcentaje del Salario Base" | "Días de Salario">("Monto Fijo");
  const [newConceptCurrency, setNewConceptCurrency] = useState<"USD" | "VES">("USD");
  const [newConceptVal, setNewConceptVal] = useState("0");
  const [newConceptIntegral, setNewConceptIntegral] = useState(false);

  const workerForm = useForm<CreateWorkerFormValues>({
    resolver: joiResolver(createWorkerSchema),
    mode: "onTouched",
    defaultValues: {
      worker_code: "",
      full_name: "",
      cedula: "",
      position: "Conserje",
      hire_date: todayIso(),
      salary_currency: "USD",
      base_salary_monthly: "300",
      cestaticket_monthly_usd: "40",
      pay_frequency: "Quincenal"
    }
  });

  const runForm = useForm<CreatePayrollRunFormValues>({
    resolver: joiResolver(createPayrollRunSchema),
    mode: "onTouched",
    defaultValues: {
      period_key: currentPeriodKey(),
      pay_frequency: "Quincenal",
      period_sequence: "1ra Quincena",
      start_date: `${currentPeriodKey()}-01`,
      end_date: `${currentPeriodKey()}-15`,
      payment_date: todayIso()
    }
  });

  const payRunForm = useForm<PayPayrollRunFormValues>({
    resolver: joiResolver(payPayrollRunSchema),
    mode: "onTouched",
    defaultValues: {
      treasury_account: "",
      amount_original: "",
      movement_date: todayIso(),
      exchange_rate: "",
      reference_number: ""
    }
  });

  const llmForm = useForm<CreateLaborLiabilityFormValues>({
    resolver: joiResolver(createLaborLiabilitySchema),
    mode: "onTouched",
    defaultValues: {
      worker_code: "",
      movement_type: "Provisión Trimestral",
      movement_date: todayIso(),
      reference_period: "",
      termination_reason: "Renuncia",
      amount_usd: "",
      treasury_account: "",
      reference_number: "",
      guarantee_delta_usd: "",
      interest_delta_usd: "",
      advances_delta_usd: "",
      vacation_delta_usd: "",
      profit_sharing_delta_usd: "",
      notes: ""
    }
  });

  const watchedLlmType = llmForm.watch("movement_type");

  const loadData = useCallback(async () => {
    const [wFiltered, wAll, cRes, rRes, lRes, aRes, fRes, statRes] = await Promise.all([
      condoApi.listWorkers(workerStatusFilter),
      condoApi.listWorkers("Todos"),
      condoApi.listPayrollConcepts(0),
      condoApi.listPayrollRuns(),
      condoApi.listLaborLiabilityMovements(),
      condoApi.listTreasuryAccounts(),
      condoApi.listFunds(),
      condoApi.getStatutoryObligationsSummary()
    ]);
    setWorkers(wFiltered.items);
    setAllWorkers(wAll.items);
    setConcepts(cRes.items);
    setRuns(rRes.items);
    setMovements(lRes.items);
    setAccounts(aRes.items);
    setFunds(fRes.items);
    setStatutory(statRes);
  }, [workerStatusFilter]);

  useEffect(() => {
    void loadData();
  }, [loadData, dataRefreshTick]);

  const activeWorkers = useMemo(
    () => allWorkers.filter((w) => w.status === "Activo"),
    [allWorkers]
  );

  const activeAccounts = useMemo(
    () => accounts.filter((a) => a.status === "Activa"),
    [accounts]
  );

  const kpis = useMemo(() => {
    const netLiability = activeWorkers.reduce(
      (sum, w) =>
        sum +
        Number(w.accumulated_guarantee_usd || 0) +
        Number(w.accumulated_interest_usd || 0) +
        Number(w.accumulated_vacation_provision_usd || 0) +
        Number(w.accumulated_profit_sharing_provision_usd || 0) -
        Number(w.accumulated_advances_usd || 0),
      0
    );
    const payrollFund = funds.find((f) => f.fund_type === "Prestaciones" && f.status === "Activo");
    const fundCashUsd = payrollFund
      ? Number(payrollFund.available_cash_usd || 0) +
        (bcvRate > 0 ? Number(payrollFund.available_cash_ves || 0) / bcvRate : 0)
      : 0;
    const fundingGap = Math.max(0, netLiability - fundCashUsd);
    const latestRunCost = runs[0]?.total_condominium_cost_usd ?? 0;
    const pendingStatutory = statutory?.totals.pending_usd ?? 0;
    return { netLiability, fundCashUsd, fundingGap, latestRunCost, pendingStatutory };
  }, [activeWorkers, funds, bcvRate, runs, statutory]);

  const handleSeedConcepts = async () => {
    const res = await condoApi.seedPayrollConcepts();
    notify(
      `Conceptos LOTTT inicializados (${res.created.length} creados, ${res.existing.length} ya existían).`,
      "success"
    );
    await loadData();
  };

  const handleOpenWorker = () => {
    workerForm.reset({
      worker_code: "",
      full_name: "",
      cedula: "",
      position: "Conserje",
      hire_date: todayIso(),
      salary_currency: "USD",
      base_salary_monthly: "300",
      cestaticket_monthly_usd: "40",
      pay_frequency: "Quincenal"
    });
    setWorkerOpen(true);
  };

  const onCreateWorker = async (values: CreateWorkerFormValues) => {
    const code = values.worker_code.trim().toUpperCase();
    await condoApi.createWorker({
      worker_code: code,
      full_name: values.full_name.trim(),
      cedula: values.cedula.trim().toUpperCase().replace(/[\s-]+/g, ""),
      position: values.position.trim(),
      hire_date: values.hire_date,
      salary_currency: values.salary_currency,
      base_salary_monthly: Number(values.base_salary_monthly),
      cestaticket_monthly_usd: Number(values.cestaticket_monthly_usd || 0),
      pay_frequency: values.pay_frequency,
      assign_default_statutory: 1
    });
    notify(`Trabajador ${code} registrado.`, "success");
    setWorkerOpen(false);
    await loadData();
  };

  const handleOpenRun = () => {
    const pk = currentPeriodKey();
    runForm.reset({
      period_key: pk,
      pay_frequency: "Quincenal",
      period_sequence: "1ra Quincena",
      start_date: `${pk}-01`,
      end_date: `${pk}-15`,
      payment_date: todayIso()
    });
    setRunIncludeEmployer(true);
    setRunIncludeProvisions(false);
    setRunExchangeRate(bcvRate > 0 ? String(bcvRate) : "");
    setRunAdjustments({});
    setRunPreview(null);
    setRunOpen(true);
  };

  const buildCleanedAdjustments = () => {
    const out: Record<string, Record<string, unknown>> = {};
    for (const [code, adj] of Object.entries(runAdjustments)) {
      const hasAny =
        (adj.days_worked !== undefined && String(adj.days_worked).trim() !== "") ||
        Number(adj.overtime_hours || 0) > 0 ||
        Number(adj.holiday_days || 0) > 0 ||
        Number(adj.bonus_usd || 0) > 0 ||
        Number(adj.deduction_usd || 0) > 0;
      if (hasAny) {
        out[code] = {
          ...(adj.days_worked !== undefined && String(adj.days_worked).trim() !== ""
            ? { days_worked: Number(adj.days_worked) }
            : {}),
          overtime_hours: Number(adj.overtime_hours || 0),
          holiday_days: Number(adj.holiday_days || 0),
          bonus_usd: Number(adj.bonus_usd || 0),
          deduction_usd: Number(adj.deduction_usd || 0)
        };
      }
    }
    return out;
  };

  const handlePreviewRun = async () => {
    const valid = await runForm.trigger();
    if (!valid) return;
    const values = runForm.getValues();
    setRunPreviewLoading(true);
    try {
      const cleanedAdj = buildCleanedAdjustments();
      const res = await condoApi.previewPayrollRun({
        period_key: values.period_key.trim(),
        pay_frequency: values.pay_frequency,
        as_of_date: values.end_date,
        ...(runExchangeRate ? { exchange_rate_usd_ves: Number(runExchangeRate) } : {}),
        include_employer_contributions_in_expense: runIncludeEmployer ? 1 : 0,
        include_provisions_in_expense: runIncludeProvisions ? 1 : 0,
        ...(Object.keys(cleanedAdj).length > 0 ? { adjustments: cleanedAdj } : {})
      });
      setRunPreview(res);
    } finally {
      setRunPreviewLoading(false);
    }
  };

  const onCreateRun = async (values: CreatePayrollRunFormValues) => {
    const cleanedAdj = buildCleanedAdjustments();
    await condoApi.createPayrollRun({
      ...values,
      period_key: values.period_key.trim(),
      ...(runExchangeRate ? { exchange_rate_usd_ves: Number(runExchangeRate) } : {}),
      include_employer_contributions_in_expense: runIncludeEmployer ? 1 : 0,
      include_provisions_in_expense: runIncludeProvisions ? 1 : 0,
      ...(Object.keys(cleanedAdj).length > 0 ? { adjustments: cleanedAdj } : {}),
      submit: 1
    });
    notify(
      `Nómina ${values.period_key.trim()} (${values.period_sequence}) aprobada y contabilizada.`,
      "success"
    );
    setRunOpen(false);
    await loadData();
  };

  const handleOpenPayRun = (run: PayrollRunItem) => {
    setPayRun(run);
    payRunForm.reset({
      treasury_account: "",
      amount_original: "",
      movement_date: todayIso(),
      exchange_rate: "",
      reference_number: ""
    });
  };

  const onPayRun = async (values: PayPayrollRunFormValues) => {
    if (!payRun) return;
    await condoApi.payPayrollRun({
      payroll_run_name: payRun.name,
      treasury_account: values.treasury_account,
      ...(values.amount_original ? { amount_original: Number(values.amount_original) } : {}),
      movement_date: values.movement_date || todayIso(),
      ...(values.exchange_rate ? { exchange_rate: Number(values.exchange_rate) } : {}),
      reference_number: values.reference_number.trim()
    });
    notify(`Desembolso de nómina ${payRun.name} registrado.`, "success");
    setPayRun(null);
    await loadData();
  };

  const handleOpenPayStatutory = (entity: "IVSS" | "RPE" | "FAOV" | "Parafiscales", pendingUsd: number) => {
    setPayStatEntity(entity);
    setPayStatAccount("");
    setPayStatAmount(pendingUsd > 0 ? pendingUsd.toFixed(2) : "");
    setPayStatDate(todayIso());
    setPayStatRate(bcvRate > 0 ? String(bcvRate) : "");
    setPayStatRef("");
    setPayStatRun("");
  };

  const handleSubmitPayStatutory = async () => {
    if (!payStatEntity || !payStatAccount || !Number(payStatAmount)) {
      notify("Completa la cuenta de tesorería y el monto a desembolsar.", "warning");
      return;
    }
    setPayStatSaving(true);
    try {
      await condoApi.payStatutoryObligation({
        entity: payStatEntity,
        treasury_account: payStatAccount,
        amount_original: Number(payStatAmount),
        ...(payStatRun ? { payroll_run_name: payStatRun } : {}),
        movement_date: payStatDate,
        ...(payStatRate ? { exchange_rate: Number(payStatRate) } : {}),
        reference_number: payStatRef.trim()
      });
      notify(`Pago parafiscal ${payStatEntity} registrado y contabilizado en 2.1.03.`, "success");
      setPayStatEntity(null);
      await loadData();
    } finally {
      setPayStatSaving(false);
    }
  };

  const handleOpenLlm = () => {
    llmForm.reset({
      worker_code: "",
      movement_type: "Provisión Trimestral",
      movement_date: todayIso(),
      reference_period: "",
      termination_reason: "Renuncia",
      amount_usd: "",
      treasury_account: "",
      reference_number: "",
      guarantee_delta_usd: "",
      interest_delta_usd: "",
      advances_delta_usd: "",
      vacation_delta_usd: "",
      profit_sharing_delta_usd: "",
      notes: ""
    });
    setLlmOpen(true);
  };

  const onCreateLlm = async (values: CreateLaborLiabilityFormValues) => {
    await condoApi.createLaborLiabilityMovement({
      worker_code: values.worker_code,
      movement_type: values.movement_type,
      movement_date: values.movement_date,
      reference_period: values.reference_period.trim(),
      termination_reason: values.termination_reason,
      amount_usd: values.amount_usd ? Number(values.amount_usd) : 0,
      treasury_account: values.treasury_account || undefined,
      reference_number: values.reference_number.trim(),
      guarantee_delta_usd: values.guarantee_delta_usd ? Number(values.guarantee_delta_usd) : 0,
      interest_delta_usd: values.interest_delta_usd ? Number(values.interest_delta_usd) : 0,
      advances_delta_usd: values.advances_delta_usd ? Number(values.advances_delta_usd) : 0,
      vacation_delta_usd: values.vacation_delta_usd ? Number(values.vacation_delta_usd) : 0,
      profit_sharing_delta_usd: values.profit_sharing_delta_usd ? Number(values.profit_sharing_delta_usd) : 0,
      notes: values.notes.trim(),
      submit: 1
    });
    notify(`Movimiento laboral (${values.movement_type}) aplicado.`, "success");
    setLlmOpen(false);
    await loadData();
  };

  const handleSubmitPayLlm = async () => {
    if (!payLlmTarget || !payLlmAccount) {
      notify("Selecciona la cuenta de tesorería.", "warning");
      return;
    }
    setPayLlmSaving(true);
    try {
      await condoApi.payLaborLiabilityMovement({
        movement_name: payLlmTarget.name,
        treasury_account: payLlmAccount,
        movement_date: payLlmDate,
        reference_number: payLlmRef.trim()
      });
      notify(`Desembolso para ${payLlmTarget.name} registrado.`, "success");
      setPayLlmTarget(null);
      await loadData();
    } finally {
      setPayLlmSaving(false);
    }
  };

  const handleCancelLlm = async (m: LaborLiabilityMovementItem) => {
    if (!window.confirm(`¿Revertir el movimiento laboral ${m.name} (${m.movement_type})? Se restaurarán saldos y asiento contable.`)) {
      return;
    }
    await condoApi.cancelLaborLiabilityMovement(m.name);
    notify(`Movimiento ${m.name} revertido.`, "info");
    await loadData();
  };

  const handleCreateConcept = async () => {
    if (!newConceptCode.trim() || !newConceptName.trim()) {
      notify("Ingresa código y nombre para el concepto.", "warning");
      return;
    }
    await condoApi.createPayrollConcept({
      concept_code: newConceptCode.trim().toUpperCase(),
      concept_name: newConceptName.trim(),
      concept_type: newConceptType,
      calc_mode: newConceptMode,
      default_currency: newConceptCurrency,
      default_rate_or_amount: Number(newConceptVal || 0),
      affects_integral_salary: newConceptIntegral ? 1 : 0
    });
    notify(`Concepto ${newConceptCode.trim().toUpperCase()} creado.`, "success");
    setNewConceptCode("");
    setNewConceptName("");
    setNewConceptVal("0");
    await loadData();
  };

  const isDisbursableLlm = (m: LaborLiabilityMovementItem) =>
    !m.treasury_movement &&
    ["Anticipo", "Pago Intereses", "Pago Vacaciones", "Pago Utilidades", "Liquidación Final"].includes(
      m.movement_type
    );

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
            Nómina y Pasivo Laboral (LOTTT)
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Gestión integral de personal, recibos PDF Art. 106, novedades, parafiscales (IVSS / RPE / FAOV), prestaciones Art. 142 y finiquitos.
          </Typography>
        </Box>
        <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
          {concepts.length === 0 ? (
            <Button
              variant="outlined"
              startIcon={<AutoFixHighIcon />}
              onClick={() => void handleSeedConcepts()}
            >
              Cargar Conceptos LOTTT
            </Button>
          ) : (
            <Button variant="outlined" startIcon={<TuneIcon />} onClick={() => setConceptsOpen(true)}>
              Conceptos ({concepts.length})
            </Button>
          )}
          <Button variant="outlined" startIcon={<AddIcon />} onClick={handleOpenWorker}>
            Nuevo Trabajador
          </Button>
          <Button
            variant="outlined"
            startIcon={<PlaylistAddCheckIcon />}
            onClick={() => setBatchProvOpen(true)}
          >
            Provisionar Lote
          </Button>
          <Button
            variant="outlined"
            startIcon={<GavelIcon />}
            onClick={() => {
              setSettlementSimWorker(null);
              setSettlementSimOpen(true);
            }}
          >
            Simular Liquidación
          </Button>
          <Button variant="contained" startIcon={<AddIcon />} onClick={handleOpenRun}>
            Nueva Nómina
          </Button>
        </Stack>
      </Stack>

      {/* 4 KPIs Superiores */}
      <Box
        sx={{
          display: "grid",
          gridTemplateColumns: { xs: "1fr", sm: "repeat(2, 1fr)", lg: "repeat(4, 1fr)" },
          gap: 2
        }}
      >
        <StatCard
          label="Personal Activo"
          value={String(activeWorkers.length)}
          helper={`${allWorkers.length} registrados en total`}
        />
        <StatCard
          label="Última Corrida / Parafiscales"
          value={formatMoney(kpis.latestRunCost)}
          helper={`Parafiscales pendientes: ${formatMoney(kpis.pendingStatutory)}`}
        />
        <StatCard
          label="Pasivo Laboral Neto LOTTT"
          value={formatMoney(kpis.netLiability)}
          helper="Garantía + Intereses + Vac./Util. - Anticipos"
        />
        <StatCard
          label="Fondo de Prestaciones"
          value={formatMoney(kpis.fundCashUsd)}
          helper={
            kpis.fundingGap > 0
              ? `Brecha de fondeo: ${formatMoney(kpis.fundingGap)}`
              : "Cobertura del 100%"
          }
          accent={kpis.fundingGap > 0 ? "warning" : "success"}
        />
      </Box>

      <Paper variant="outlined" sx={{ borderColor: "#E1E8EC" }}>
        <Tabs
          value={tab}
          onChange={(_, v: number) => setTab(v)}
          variant="scrollable"
          scrollButtons="auto"
          sx={{ borderBottom: "1px solid #E1E8EC", px: 2 }}
        >
          <Tab label={`Trabajadores (${workers.length})`} />
          <Tab label={`Corridas de Nómina (${runs.length})`} />
          <Tab label={`Parafiscales IVSS/FAOV (${formatMoney(kpis.pendingStatutory)})`} />
          <Tab label={`Pasivo Laboral (${movements.length})`} />
        </Tabs>

        {/* Tab 0: Trabajadores */}
        {tab === 0 && (
          <Box sx={{ p: 2 }}>
            <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1.5 }}>
              <TextField
                select
                size="small"
                label="Filtrar Estado"
                value={workerStatusFilter}
                onChange={(e) => setWorkerStatusFilter(e.target.value)}
                sx={{ width: 170 }}
              >
                <MenuItem value="Activo">Activos</MenuItem>
                <MenuItem value="Inactivo">Inactivos</MenuItem>
                <MenuItem value="Liquidado">Liquidados</MenuItem>
                <MenuItem value="Todos">Todos</MenuItem>
              </TextField>
            </Stack>

            <TableContainer sx={{ border: "1px solid #E1E8EC", borderRadius: 1.5 }}>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Trabajador</TableCell>
                    <TableCell>Cargo / Frec.</TableCell>
                    <TableCell align="right">Salario Base</TableCell>
                    <TableCell align="right">Garantía</TableCell>
                    <TableCell align="right">Intereses</TableCell>
                    <TableCell align="right">Vac. + Util.</TableCell>
                    <TableCell align="right">Anticipos</TableCell>
                    <TableCell align="right">Pasivo Neto</TableCell>
                    <TableCell align="right">Acciones</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {workers.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={9}>Sin trabajadores en este filtro.</TableCell>
                    </TableRow>
                  ) : (
                    workers.map((w) => {
                      const vacUtil =
                        Number(w.accumulated_vacation_provision_usd || 0) +
                        Number(w.accumulated_profit_sharing_provision_usd || 0);
                      const netLiab =
                        Number(w.accumulated_guarantee_usd || 0) +
                        Number(w.accumulated_interest_usd || 0) +
                        vacUtil -
                        Number(w.accumulated_advances_usd || 0);
                      return (
                        <TableRow key={w.name} hover>
                          <TableCell>
                            <Typography variant="body2" fontWeight={600}>
                              {w.worker_code} — {w.full_name}
                            </Typography>
                            <Typography variant="caption" color="text.secondary">
                              {w.cedula} · Ingreso {w.hire_date}
                              {w.status !== "Activo" ? ` · ${w.status}` : ""}
                            </Typography>
                          </TableCell>
                          <TableCell>
                            {w.position}
                            <Typography variant="caption" display="block" color="text.secondary">
                              {w.pay_frequency}
                            </Typography>
                          </TableCell>
                          <TableCell align="right">
                            {formatMoney(w.base_salary_monthly, w.salary_currency)}
                          </TableCell>
                          <TableCell align="right">{formatMoney(w.accumulated_guarantee_usd)}</TableCell>
                          <TableCell align="right">{formatMoney(w.accumulated_interest_usd)}</TableCell>
                          <TableCell align="right">{formatMoney(vacUtil)}</TableCell>
                          <TableCell align="right">{formatMoney(w.accumulated_advances_usd)}</TableCell>
                          <TableCell align="right" sx={{ fontWeight: 700 }}>
                            {formatMoney(netLiab)}
                          </TableCell>
                          <TableCell align="right">
                            <Stack direction="row" spacing={0.5} justifyContent="flex-end">
                              <Button
                                size="small"
                                startIcon={<EditIcon />}
                                onClick={() => setSelectedWorkerCode(w.name)}
                              >
                                Ficha
                              </Button>
                              {w.status !== "Liquidado" && (
                                <Button
                                  size="small"
                                  color="warning"
                                  startIcon={<GavelIcon />}
                                  onClick={() => {
                                    setSettlementSimWorker(w.name);
                                    setSettlementSimOpen(true);
                                  }}
                                >
                                  Liquidar
                                </Button>
                              )}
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

        {/* Tab 1: Corridas de Nómina */}
        {tab === 1 && (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Corrida</TableCell>
                  <TableCell>Período</TableCell>
                  <TableCell align="right">Neto Trabajadores</TableCell>
                  <TableCell align="right">Costo Condominio</TableCell>
                  <TableCell align="right">Pendiente Neto</TableCell>
                  <TableCell>Gasto Generado</TableCell>
                  <TableCell>Estado Pago</TableCell>
                  <TableCell align="right">Acciones</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {runs.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={8}>Sin corridas de nómina registradas.</TableCell>
                  </TableRow>
                ) : (
                  runs.map((r) => (
                    <TableRow key={r.name} hover>
                      <TableCell sx={{ fontWeight: 600 }}>{r.name}</TableCell>
                      <TableCell>
                        {r.period_key} ({r.period_sequence})
                      </TableCell>
                      <TableCell align="right">{formatMoney(r.total_net_pay_usd)}</TableCell>
                      <TableCell align="right" sx={{ fontWeight: 600 }}>
                        {formatMoney(r.total_condominium_cost_usd)}
                      </TableCell>
                      <TableCell align="right">{formatMoney(r.outstanding_pay_usd)}</TableCell>
                      <TableCell>{r.generated_expense || "—"}</TableCell>
                      <TableCell>
                        <Chip
                          size="small"
                          label={r.payment_status}
                          color={r.payment_status === "Pagado" ? "success" : "warning"}
                          variant="outlined"
                        />
                      </TableCell>
                      <TableCell align="right">
                        <Stack direction="row" spacing={0.5} justifyContent="flex-end">
                          <Button
                            size="small"
                            startIcon={<ReceiptLongIcon />}
                            onClick={() => setSelectedRunName(r.name)}
                          >
                            Recibos / PDF
                          </Button>
                          {r.payment_status !== "Pagado" && (
                            <Button
                              size="small"
                              variant="outlined"
                              startIcon={<PaymentsIcon />}
                              onClick={() => handleOpenPayRun(r)}
                            >
                              Desembolsar
                            </Button>
                          )}
                        </Stack>
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </TableContainer>
        )}

        {/* Tab 2: Parafiscales IVSS / RPE / FAOV */}
        {tab === 2 && statutory && (
          <Box sx={{ p: 2 }}>
            <Stack spacing={2.5}>
              <Alert severity="info" variant="outlined">
                Las retenciones al trabajador y aportes patronales devengados en cada nómina se
                acumulan en la cuenta contable <code>2.1.03</code>. Registra aquí los pagos al IVSS,
                RPE y BANAVIH (FAOV) para rebajar <code>2.1.03</code> contra el banco.
              </Alert>

              <TableContainer sx={{ border: "1px solid #E1E8EC", borderRadius: 1.5 }}>
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      <TableCell>Ente Parafiscal</TableCell>
                      <TableCell align="right">Retención Trabajador</TableCell>
                      <TableCell align="right">Aporte Patronal</TableCell>
                      <TableCell align="right">Total Devengado</TableCell>
                      <TableCell align="right">Pagado</TableCell>
                      <TableCell align="right">Pendiente</TableCell>
                      <TableCell align="right">Acción</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {statutory.entities.map((e) => (
                      <TableRow key={e.entity} hover>
                        <TableCell>
                          <Typography variant="body2" fontWeight={700}>
                            {e.entity}
                          </Typography>
                          <Typography variant="caption" color="text.secondary">
                            {e.label}
                          </Typography>
                        </TableCell>
                        <TableCell align="right">{formatMoney(e.employee_usd)}</TableCell>
                        <TableCell align="right">{formatMoney(e.employer_usd)}</TableCell>
                        <TableCell align="right" sx={{ fontWeight: 600 }}>
                          {formatMoney(e.accrued_usd)}
                        </TableCell>
                        <TableCell align="right">{formatMoney(e.paid_usd)}</TableCell>
                        <TableCell align="right" sx={{ fontWeight: 700, color: e.pending_usd > 0 ? "warning.dark" : "success.main" }}>
                          {formatMoney(e.pending_usd)}
                        </TableCell>
                        <TableCell align="right">
                          <Button
                            size="small"
                            variant="outlined"
                            startIcon={<AccountBalanceIcon />}
                            onClick={() => handleOpenPayStatutory(e.entity, e.pending_usd)}
                          >
                            Pagar {e.entity}
                          </Button>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>

              <Box>
                <Typography variant="subtitle2" fontWeight={700} sx={{ mb: 1 }}>
                  Historial de Pagos Parafiscales ({statutory.payments.length})
                </Typography>
                <TableContainer sx={{ border: "1px solid #E1E8EC", borderRadius: 1.5 }}>
                  <Table size="small">
                    <TableHead>
                      <TableRow>
                        <TableCell>Fecha</TableCell>
                        <TableCell>Ente</TableCell>
                        <TableCell>Cuenta</TableCell>
                        <TableCell align="right">Monto Pagado</TableCell>
                        <TableCell align="right">Equiv. USD</TableCell>
                        <TableCell align="right">Acción</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {statutory.payments.length === 0 ? (
                        <TableRow>
                          <TableCell colSpan={6}>Sin pagos parafiscales registrados.</TableCell>
                        </TableRow>
                      ) : (
                        statutory.payments.map((p) => (
                          <TableRow key={p.name}>
                            <TableCell>
                              {p.movement_date}
                              <Typography variant="caption" display="block" color="text.secondary">
                                {p.name} {p.reference_number ? `· ${p.reference_number}` : ""}
                              </Typography>
                            </TableCell>
                            <TableCell>
                              <Chip size="small" label={p.statutory_entity} color="info" variant="outlined" />
                            </TableCell>
                            <TableCell>{p.source_account_name || p.source_account}</TableCell>
                            <TableCell align="right">{formatMoney(p.source_amount, p.source_currency)}</TableCell>
                            <TableCell align="right" sx={{ fontWeight: 600 }}>
                              {formatMoney(p.amount_usd)}
                            </TableCell>
                            <TableCell align="right">
                              <Button
                                size="small"
                                color="error"
                                startIcon={<CancelIcon />}
                                onClick={async () => {
                                  if (!window.confirm(`¿Revertir el pago parafiscal ${p.name}?`)) return;
                                  await condoApi.cancelPayrollDisbursement(p.name);
                                  notify(`Pago parafiscal ${p.name} revertido.`, "info");
                                  await loadData();
                                }}
                              >
                                Revertir
                              </Button>
                            </TableCell>
                          </TableRow>
                        ))
                      )}
                    </TableBody>
                  </Table>
                </TableContainer>
              </Box>
            </Stack>
          </Box>
        )}

        {/* Tab 3: Pasivo Laboral LOTTT */}
        {tab === 3 && (
          <Box sx={{ p: 2 }}>
            <Stack direction="row" spacing={1} justifyContent="flex-end" sx={{ mb: 1.5 }}>
              <Button size="small" variant="outlined" startIcon={<AddIcon />} onClick={handleOpenLlm}>
                Movimiento Individual (9 tipos)
              </Button>
            </Stack>
            <TableContainer sx={{ border: "1px solid #E1E8EC", borderRadius: 1.5 }}>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Fecha / Período</TableCell>
                    <TableCell>Trabajador</TableCell>
                    <TableCell>Tipo</TableCell>
                    <TableCell align="right">Sal. Integral</TableCell>
                    <TableCell align="right">Monto USD</TableCell>
                    <TableCell>Estado / Ref.</TableCell>
                    <TableCell align="right">Acciones</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {movements.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={7}>Sin movimientos de pasivo laboral registrados.</TableCell>
                    </TableRow>
                  ) : (
                    movements.map((m) => (
                      <TableRow key={m.name} hover>
                        <TableCell>
                          {m.movement_date}
                          {m.reference_period && (
                            <Typography variant="caption" display="block" color="text.secondary">
                              Período: {m.reference_period}
                            </Typography>
                          )}
                        </TableCell>
                        <TableCell sx={{ fontWeight: 600 }}>
                          {m.worker_code || m.worker}
                          {m.worker_name ? ` — ${m.worker_name}` : ""}
                        </TableCell>
                        <TableCell>
                          {m.movement_type}
                          {m.termination_reason && m.movement_type === "Liquidación Final" && (
                            <Typography variant="caption" display="block" color="text.secondary">
                              {m.termination_reason}
                              {m.indemnification_usd ? ` (+Art. 92: ${formatMoney(m.indemnification_usd)})` : ""}
                            </Typography>
                          )}
                        </TableCell>
                        <TableCell align="right">{formatMoney(m.daily_integral_salary_usd)}</TableCell>
                        <TableCell align="right" sx={{ fontWeight: 700 }}>
                          {formatMoney(m.amount_usd)}
                        </TableCell>
                        <TableCell>
                          {m.treasury_movement ? (
                            <Chip size="small" label={`Pagado (${m.treasury_movement})`} color="success" variant="outlined" />
                          ) : isDisbursableLlm(m) ? (
                            <Chip size="small" label="Pendiente pago (2.1.03)" color="warning" variant="outlined" />
                          ) : (
                            <Typography variant="caption" color="text.secondary">
                              {m.selected_regime || "Contabilizado"}
                            </Typography>
                          )}
                        </TableCell>
                        <TableCell align="right">
                          <Stack direction="row" spacing={0.5} justifyContent="flex-end">
                            {m.movement_type === "Liquidación Final" && (
                              <Button
                                size="small"
                                variant="outlined"
                                startIcon={<PictureAsPdfIcon />}
                                onClick={() => void condoApi.downloadLaborSettlementPdf(m.name)}
                              >
                                Finiquito PDF
                              </Button>
                            )}
                            {isDisbursableLlm(m) && (
                              <Button
                                size="small"
                                variant="outlined"
                                startIcon={<PaymentsIcon />}
                                onClick={() => {
                                  setPayLlmTarget(m);
                                  setPayLlmAccount("");
                                  setPayLlmDate(todayIso());
                                  setPayLlmRef("");
                                }}
                              >
                                Desembolsar
                              </Button>
                            )}
                            <Button
                              size="small"
                              color="error"
                              startIcon={<CancelIcon />}
                              onClick={() => void handleCancelLlm(m)}
                            >
                              Revertir
                            </Button>
                          </Stack>
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </TableContainer>
          </Box>
        )}
      </Paper>

      {/* Diálogos modulares */}
      <WorkerDetailDialog
        workerCode={selectedWorkerCode}
        conceptsCatalog={concepts}
        onClose={() => setSelectedWorkerCode(null)}
        onUpdated={loadData}
      />

      <PayrollRunDetailDialog
        payrollRunName={selectedRunName}
        accounts={accounts}
        onClose={() => setSelectedRunName(null)}
        onUpdated={loadData}
      />

      <SettlementSimulatorDialog
        open={settlementSimOpen}
        initialWorkerCode={settlementSimWorker}
        workers={allWorkers}
        accounts={accounts}
        onClose={() => setSettlementSimOpen(false)}
        onSettled={loadData}
      />

      <BatchLaborProvisionDialog
        open={batchProvOpen}
        onClose={() => setBatchProvOpen(false)}
        onCompleted={loadData}
      />

      {/* Modal: Nuevo Trabajador */}
      <Dialog open={workerOpen} onClose={() => setWorkerOpen(false)} maxWidth="sm" fullWidth>
        <form onSubmit={(e) => void workerForm.handleSubmit(onCreateWorker)(e)} noValidate>
          <DialogTitle>Nuevo Trabajador</DialogTitle>
          <DialogContent>
            <Stack spacing={2} sx={{ mt: 1 }}>
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="worker_code"
                  control={workerForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Código (ej. TRAB-001)"
                      fullWidth
                      required
                      autoFocus
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="cedula"
                  control={workerForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Cédula (sin guión)"
                      placeholder="V32145380 o E81234567"
                      fullWidth
                      required
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message || "V o E sin ceros delante ni guión"}
                    />
                  )}
                />
              </Stack>
              <Controller
                name="full_name"
                control={workerForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    label="Nombre Completo"
                    required
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  />
                )}
              />
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="position"
                  control={workerForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Cargo"
                      fullWidth
                      required
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="hire_date"
                  control={workerForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Fecha Ingreso"
                      type="date"
                      fullWidth
                      InputLabelProps={{ shrink: true }}
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="pay_frequency"
                  control={workerForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select
                      label="Frecuencia"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    >
                      <MenuItem value="Quincenal">Quincenal</MenuItem>
                      <MenuItem value="Mensual">Mensual</MenuItem>
                    </TextField>
                  )}
                />
              </Stack>
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <Controller
                  name="salary_currency"
                  control={workerForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select
                      label="Moneda Salario"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    >
                      <MenuItem value="USD">USD</MenuItem>
                      <MenuItem value="VES">VES</MenuItem>
                    </TextField>
                  )}
                />
                <Controller
                  name="base_salary_monthly"
                  control={workerForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Salario Base Mensual"
                      type="number"
                      fullWidth
                      required
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="cestaticket_monthly_usd"
                  control={workerForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Cestaticket USD"
                      type="number"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Stack>
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setWorkerOpen(false)}>Cancelar</Button>
            <Button type="submit" variant="contained" disabled={workerForm.formState.isSubmitting}>
              Guardar
            </Button>
          </DialogActions>
        </form>
      </Dialog>

      {/* Modal: Nueva Nómina con Vista Previa y Novedades */}
      <Dialog open={runOpen} onClose={() => setRunOpen(false)} maxWidth="lg" fullWidth>
        <form onSubmit={(e) => void runForm.handleSubmit(onCreateRun)(e)} noValidate>
          <DialogTitle>Nueva Corrida de Nómina (Vista Previa y Novedades)</DialogTitle>
          <DialogContent dividers>
            <Stack spacing={2} sx={{ mt: 0.5 }}>
              <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                <Controller
                  name="period_key"
                  control={runForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      size="small"
                      label="Período (YYYY-MM)"
                      fullWidth
                      required
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="period_sequence"
                  control={runForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      select
                      size="small"
                      label="Secuencia"
                      fullWidth
                      onChange={(e) => {
                        field.onChange(e);
                        runForm.setValue(
                          "pay_frequency",
                          e.target.value === "Mensual" ? "Mensual" : "Quincenal"
                        );
                        setRunPreview(null);
                      }}
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    >
                      <MenuItem value="1ra Quincena">1ra Quincena</MenuItem>
                      <MenuItem value="2da Quincena">2da Quincena</MenuItem>
                      <MenuItem value="Mensual">Mensual</MenuItem>
                    </TextField>
                  )}
                />
                <Controller
                  name="start_date"
                  control={runForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      size="small"
                      label="Inicio"
                      type="date"
                      fullWidth
                      InputLabelProps={{ shrink: true }}
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="end_date"
                  control={runForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      size="small"
                      label="Fin"
                      type="date"
                      fullWidth
                      InputLabelProps={{ shrink: true }}
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <TextField
                  size="small"
                  label="Tasa VES/USD"
                  type="number"
                  value={runExchangeRate}
                  onChange={(e) => setRunExchangeRate(e.target.value)}
                  placeholder={bcvRate > 0 ? String(bcvRate) : ""}
                  sx={{ minWidth: 140 }}
                />
              </Stack>

              <Stack direction={{ xs: "column", sm: "row" }} spacing={2} alignItems="center">
                <FormControlLabel
                  control={
                    <Checkbox
                      size="small"
                      checked={runIncludeEmployer}
                      onChange={(e) => setRunIncludeEmployer(e.target.checked)}
                    />
                  }
                  label="Incluir aportes patronales (IVSS/RPE/FAOV) en gasto común"
                />
                <FormControlLabel
                  control={
                    <Checkbox
                      size="small"
                      checked={runIncludeProvisions}
                      onChange={(e) => setRunIncludeProvisions(e.target.checked)}
                    />
                  }
                  label="Incluir provisiones vacaciones/utilidades en gasto común"
                />
                <Button
                  size="small"
                  variant="outlined"
                  startIcon={runPreviewLoading ? <CircularProgress size={14} /> : <PreviewIcon />}
                  disabled={runPreviewLoading}
                  onClick={() => void handlePreviewRun()}
                >
                  {runPreview ? "Recalcular Vista Previa" : "Calcular Vista Previa"}
                </Button>
              </Stack>

              {runPreview && (
                <>
                  <Alert severity="info" variant="outlined">
                    Tasa: <strong>{runPreview.exchange_rate_usd_ves} VES/USD</strong> · Neto
                    Trabajadores: <strong>{formatMoney(runPreview.total_net_pay_usd)}</strong> (
                    {formatMoney(runPreview.total_net_pay_ves, "VES")}) · Aportes Patronales:{" "}
                    <strong>{formatMoney(runPreview.total_employer_contributions_usd)}</strong> ·
                    Costo Total Condominio:{" "}
                    <strong>{formatMoney(runPreview.total_condominium_cost_usd)}</strong>
                  </Alert>

                  <Typography variant="caption" color="text.secondary">
                    Edita novedades puntuales por trabajador (días trabajados, horas extras +50%,
                    feriados +50%, bonos o descuentos) y pulsa <strong>Recalcular Vista Previa</strong>{" "}
                    antes de aprobar.
                  </Typography>

                  <TableContainer sx={{ border: "1px solid #E1E8EC", borderRadius: 1.5, maxHeight: 340 }}>
                    <Table size="small" stickyHeader>
                      <TableHead>
                        <TableRow>
                          <TableCell>Trabajador</TableCell>
                          <TableCell sx={{ width: 90 }}>Días Trab.</TableCell>
                          <TableCell sx={{ width: 90 }}>Hrs Extra</TableCell>
                          <TableCell sx={{ width: 90 }}>Feriados</TableCell>
                          <TableCell sx={{ width: 100 }}>Bono USD</TableCell>
                          <TableCell sx={{ width: 100 }}>Desc. USD</TableCell>
                          <TableCell align="right">Neto USD</TableCell>
                        </TableRow>
                      </TableHead>
                      <TableBody>
                        {runPreview.slips.map((s) => {
                          const adj = runAdjustments[s.worker_code] || {};
                          const updateAdj = (patch: Partial<WorkerAdjustmentInput>) =>
                            setRunAdjustments((prev) => ({
                              ...prev,
                              [s.worker_code]: { ...(prev[s.worker_code] || {}), ...patch }
                            }));
                          return (
                            <TableRow key={s.worker_code}>
                              <TableCell>
                                <Typography variant="body2" fontWeight={600}>
                                  {s.worker_code} — {s.full_name}
                                </Typography>
                                <Typography variant="caption" color="text.secondary">
                                  Asig. {formatMoney(s.gross_earnings_usd)} · Ded.{" "}
                                  {formatMoney(s.total_deductions_usd)}
                                </Typography>
                              </TableCell>
                              <TableCell>
                                <TextField
                                  size="small"
                                  type="number"
                                  placeholder={runForm.getValues("pay_frequency") === "Mensual" ? "30" : "15"}
                                  value={adj.days_worked ?? ""}
                                  onChange={(e) => updateAdj({ days_worked: e.target.value })}
                                />
                              </TableCell>
                              <TableCell>
                                <TextField
                                  size="small"
                                  type="number"
                                  placeholder="0"
                                  value={adj.overtime_hours ?? ""}
                                  onChange={(e) => updateAdj({ overtime_hours: e.target.value })}
                                />
                              </TableCell>
                              <TableCell>
                                <TextField
                                  size="small"
                                  type="number"
                                  placeholder="0"
                                  value={adj.holiday_days ?? ""}
                                  onChange={(e) => updateAdj({ holiday_days: e.target.value })}
                                />
                              </TableCell>
                              <TableCell>
                                <TextField
                                  size="small"
                                  type="number"
                                  placeholder="0"
                                  value={adj.bonus_usd ?? ""}
                                  onChange={(e) => updateAdj({ bonus_usd: e.target.value })}
                                />
                              </TableCell>
                              <TableCell>
                                <TextField
                                  size="small"
                                  type="number"
                                  placeholder="0"
                                  value={adj.deduction_usd ?? ""}
                                  onChange={(e) => updateAdj({ deduction_usd: e.target.value })}
                                />
                              </TableCell>
                              <TableCell align="right" sx={{ fontWeight: 700 }}>
                                {formatMoney(s.net_pay_usd)}
                              </TableCell>
                            </TableRow>
                          );
                        })}
                      </TableBody>
                    </Table>
                  </TableContainer>
                </>
              )}
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setRunOpen(false)}>Cancelar</Button>
            <Button
              type="submit"
              variant="contained"
              disabled={runForm.formState.isSubmitting || !runPreview}
            >
              Confirmar y Aprobar Nómina
            </Button>
          </DialogActions>
        </form>
      </Dialog>

      {/* Modal: Desembolsar Nómina (Global o Parcial) */}
      <Dialog open={Boolean(payRun)} onClose={() => setPayRun(null)} maxWidth="sm" fullWidth>
        <form onSubmit={(e) => void payRunForm.handleSubmit(onPayRun)(e)} noValidate>
          <DialogTitle>Desembolsar Nómina {payRun?.name}</DialogTitle>
          <DialogContent>
            <Stack spacing={2} sx={{ mt: 1 }}>
              <Typography variant="body2">
                Saldo neto pendiente: <strong>{formatMoney(payRun?.outstanding_pay_usd)}</strong>
              </Typography>
              <Controller
                name="treasury_account"
                control={payRunForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    select
                    label="Cuenta de Tesorería"
                    required
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  >
                    {activeAccounts.map((a) => (
                      <MenuItem key={a.name} value={a.name}>
                        {a.account_name} ({a.currency} {formatMoney(a.current_balance, a.currency)})
                      </MenuItem>
                    ))}
                  </TextField>
                )}
              />
              <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                <Controller
                  name="amount_original"
                  control={payRunForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Monto (vacío = saldar todo)"
                      type="number"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="movement_date"
                  control={payRunForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Fecha de Pago"
                      type="date"
                      fullWidth
                      InputLabelProps={{ shrink: true }}
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Stack>
              <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                <Controller
                  name="exchange_rate"
                  control={payRunForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Tasa VES/USD (opcional)"
                      type="number"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
                <Controller
                  name="reference_number"
                  control={payRunForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Referencia Bancaria"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              </Stack>
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setPayRun(null)}>Cancelar</Button>
            <Button type="submit" variant="contained" disabled={payRunForm.formState.isSubmitting}>
              Desembolsar
            </Button>
          </DialogActions>
        </form>
      </Dialog>

      {/* Modal: Pagar Ente Parafiscal */}
      <Dialog open={Boolean(payStatEntity)} onClose={() => setPayStatEntity(null)} maxWidth="sm" fullWidth>
        <DialogTitle>Pagar Obligación Parafiscal — {payStatEntity}</DialogTitle>
        <DialogContent dividers>
          <Stack spacing={2} sx={{ mt: 0.5 }}>
            <TextField
              select
              label="Cuenta de Tesorería (USD o VES)"
              value={payStatAccount}
              onChange={(e) => setPayStatAccount(e.target.value)}
              required
              fullWidth
            >
              {activeAccounts.map((a) => (
                <MenuItem key={a.name} value={a.name}>
                  {a.account_name} ({a.currency} {formatMoney(a.current_balance, a.currency)})
                </MenuItem>
              ))}
            </TextField>
            <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
              <TextField
                label="Monto en Moneda de Cuenta"
                type="number"
                value={payStatAmount}
                onChange={(e) => setPayStatAmount(e.target.value)}
                required
                fullWidth
              />
              <TextField
                label="Fecha de Pago"
                type="date"
                value={payStatDate}
                onChange={(e) => setPayStatDate(e.target.value)}
                InputLabelProps={{ shrink: true }}
                fullWidth
              />
            </Stack>
            <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
              <TextField
                label="Tasa VES/USD (si aplica)"
                type="number"
                value={payStatRate}
                onChange={(e) => setPayStatRate(e.target.value)}
                fullWidth
              />
              <TextField
                label="N° Planilla / Referencia"
                value={payStatRef}
                onChange={(e) => setPayStatRef(e.target.value)}
                fullWidth
              />
            </Stack>
            <TextField
              select
              label="Vincular a Corrida de Nómina (Opcional)"
              value={payStatRun}
              onChange={(e) => setPayStatRun(e.target.value)}
              fullWidth
            >
              <MenuItem value="">Pago consolidado mensual (sin corrida específica)</MenuItem>
              {runs.map((r) => (
                <MenuItem key={r.name} value={r.name}>
                  {r.name} — {r.period_key} ({r.period_sequence})
                </MenuItem>
              ))}
            </TextField>
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setPayStatEntity(null)}>Cancelar</Button>
          <Button variant="contained" disabled={payStatSaving} onClick={() => void handleSubmitPayStatutory()}>
            {payStatSaving ? "Registrando..." : "Registrar Pago Parafiscal"}
          </Button>
        </DialogActions>
      </Dialog>

      {/* Modal: Desembolsar Movimiento Pasivo Laboral Pendiente */}
      <Dialog open={Boolean(payLlmTarget)} onClose={() => setPayLlmTarget(null)} maxWidth="xs" fullWidth>
        <DialogTitle>Desembolsar {payLlmTarget?.name}</DialogTitle>
        <DialogContent dividers>
          <Stack spacing={2} sx={{ mt: 0.5 }}>
            <Typography variant="body2">
              {payLlmTarget?.movement_type} · Monto: <strong>{formatMoney(payLlmTarget?.amount_usd)}</strong>
            </Typography>
            <TextField
              select
              label="Cuenta de Tesorería"
              value={payLlmAccount}
              onChange={(e) => setPayLlmAccount(e.target.value)}
              required
              fullWidth
            >
              {activeAccounts.map((a) => (
                <MenuItem key={a.name} value={a.name}>
                  {a.account_name} ({a.currency} {formatMoney(a.current_balance, a.currency)})
                </MenuItem>
              ))}
            </TextField>
            <TextField
              label="Fecha"
              type="date"
              value={payLlmDate}
              onChange={(e) => setPayLlmDate(e.target.value)}
              InputLabelProps={{ shrink: true }}
              fullWidth
            />
            <TextField
              label="Referencia Bancaria"
              value={payLlmRef}
              onChange={(e) => setPayLlmRef(e.target.value)}
              fullWidth
            />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setPayLlmTarget(null)}>Cancelar</Button>
          <Button variant="contained" disabled={payLlmSaving} onClick={() => void handleSubmitPayLlm()}>
            {payLlmSaving ? "Pagando..." : "Desembolsar"}
          </Button>
        </DialogActions>
      </Dialog>

      {/* Modal: Movimiento Individual de Pasivo Laboral (9 tipos completos) */}
      <Dialog open={llmOpen} onClose={() => setLlmOpen(false)} maxWidth="sm" fullWidth>
        <form onSubmit={(e) => void llmForm.handleSubmit(onCreateLlm)(e)} noValidate>
          <DialogTitle>Movimiento de Pasivo Laboral LOTTT</DialogTitle>
          <DialogContent dividers>
            <Stack spacing={2} sx={{ mt: 0.5 }}>
              <Controller
                name="worker_code"
                control={llmForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    select
                    label="Trabajador"
                    required
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  >
                    {activeWorkers.map((w) => (
                      <MenuItem key={w.name} value={w.name}>
                        {w.worker_code} — {w.full_name}
                      </MenuItem>
                    ))}
                  </TextField>
                )}
              />
              <Controller
                name="movement_type"
                control={llmForm.control}
                render={({ field, fieldState }) => (
                  <TextField
                    {...field}
                    select
                    label="Tipo de Movimiento"
                    error={Boolean(fieldState.error)}
                    helperText={fieldState.error?.message}
                  >
                    <MenuItem value="Provisión Trimestral">Provisión Trimestral (15 días Art. 142a)</MenuItem>
                    <MenuItem value="Días Adicionales">Días Adicionales Antigüedad (Art. 142b)</MenuItem>
                    <MenuItem value="Intereses Prestaciones">Intereses Prestaciones (BCV)</MenuItem>
                    <MenuItem value="Anticipo">Anticipo Prestaciones (Máx. 75% Art. 144)</MenuItem>
                    <MenuItem value="Pago Intereses">Pago de Intereses Acumulados</MenuItem>
                    <MenuItem value="Pago Vacaciones">Pago de Vacaciones / Bono Vacacional</MenuItem>
                    <MenuItem value="Pago Utilidades">Pago de Utilidades / Aguinaldos</MenuItem>
                    <MenuItem value="Ajuste Saldo Inicial">Ajuste Saldo Inicial (Migración)</MenuItem>
                    <MenuItem value="Liquidación Final">Liquidación Final (Garantía vs. Retroactividad)</MenuItem>
                  </TextField>
                )}
              />

              <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                <Controller
                  name="movement_date"
                  control={llmForm.control}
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
                {["Provisión Trimestral", "Días Adicionales", "Intereses Prestaciones"].includes(
                  watchedLlmType
                ) && (
                  <Controller
                    name="reference_period"
                    control={llmForm.control}
                    render={({ field }) => (
                      <TextField
                        {...field}
                        label="Período Ref. (auto)"
                        placeholder="Ej. 2026-Q4 / 2026-12"
                        fullWidth
                      />
                    )}
                  />
                )}
                {watchedLlmType === "Liquidación Final" && (
                  <Controller
                    name="termination_reason"
                    control={llmForm.control}
                    render={({ field }) => (
                      <TextField {...field} select label="Motivo Egreso" fullWidth>
                        <MenuItem value="Renuncia">Renuncia</MenuItem>
                        <MenuItem value="Despido Justificado">Despido Justificado</MenuItem>
                        <MenuItem value="Despido Injustificado">Despido Injustificado (Art. 92)</MenuItem>
                      </TextField>
                    )}
                  />
                )}
              </Stack>

              {watchedLlmType === "Ajuste Saldo Inicial" ? (
                <Stack spacing={1.5}>
                  <Typography variant="caption" color="text.secondary">
                    Saldos históricos del trabajador al migrar a ÁvilaSuite (se contabilizan contra 3.1.02):
                  </Typography>
                  <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                    <Controller
                      name="guarantee_delta_usd"
                      control={llmForm.control}
                      render={({ field }) => <TextField {...field} label="Garantía USD" type="number" fullWidth />}
                    />
                    <Controller
                      name="interest_delta_usd"
                      control={llmForm.control}
                      render={({ field }) => <TextField {...field} label="Intereses USD" type="number" fullWidth />}
                    />
                    <Controller
                      name="advances_delta_usd"
                      control={llmForm.control}
                      render={({ field }) => <TextField {...field} label="Anticipos USD" type="number" fullWidth />}
                    />
                  </Stack>
                  <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                    <Controller
                      name="vacation_delta_usd"
                      control={llmForm.control}
                      render={({ field }) => <TextField {...field} label="Vacaciones USD" type="number" fullWidth />}
                    />
                    <Controller
                      name="profit_sharing_delta_usd"
                      control={llmForm.control}
                      render={({ field }) => <TextField {...field} label="Utilidades USD" type="number" fullWidth />}
                    />
                  </Stack>
                </Stack>
              ) : (
                <Controller
                  name="amount_usd"
                  control={llmForm.control}
                  render={({ field, fieldState }) => (
                    <TextField
                      {...field}
                      label="Monto USD (vacío = cálculo automático)"
                      type="number"
                      fullWidth
                      error={Boolean(fieldState.error)}
                      helperText={fieldState.error?.message}
                    />
                  )}
                />
              )}

              {["Anticipo", "Pago Intereses", "Pago Vacaciones", "Pago Utilidades", "Liquidación Final"].includes(
                watchedLlmType
              ) && (
                <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                  <Controller
                    name="treasury_account"
                    control={llmForm.control}
                    render={({ field }) => (
                      <TextField {...field} select label="Cuenta Desembolso (Opcional)" fullWidth>
                        <MenuItem value="">Sin desembolso inmediato (queda en 2.1.03)</MenuItem>
                        {activeAccounts.map((a) => (
                          <MenuItem key={a.name} value={a.name}>
                            {a.account_name} ({a.currency})
                          </MenuItem>
                        ))}
                      </TextField>
                    )}
                  />
                  <Controller
                    name="reference_number"
                    control={llmForm.control}
                    render={({ field }) => <TextField {...field} label="Referencia" fullWidth />}
                  />
                </Stack>
              )}

              <Controller
                name="notes"
                control={llmForm.control}
                render={({ field }) => <TextField {...field} label="Observaciones" fullWidth />}
              />
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setLlmOpen(false)}>Cancelar</Button>
            <Button type="submit" variant="contained" disabled={llmForm.formState.isSubmitting}>
              Aplicar Movimiento
            </Button>
          </DialogActions>
        </form>
      </Dialog>

      {/* Modal: Catálogo de Conceptos de Nómina */}
      <Dialog open={conceptsOpen} onClose={() => setConceptsOpen(false)} maxWidth="md" fullWidth>
        <DialogTitle>Catálogo de Conceptos de Nómina (LOTTT y Personalizados)</DialogTitle>
        <DialogContent dividers>
          <Stack spacing={2.5}>
            <Paper variant="outlined" sx={{ p: 2, bgcolor: "#FAFBFD" }}>
              <Stack spacing={1.5}>
                <Typography variant="subtitle2" fontWeight={700}>
                  Crear Concepto Personalizado
                </Typography>
                <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                  <TextField
                    size="small"
                    label="Código (ej. BONO_NOCT)"
                    value={newConceptCode}
                    onChange={(e) => setNewConceptCode(e.target.value)}
                    sx={{ width: 170 }}
                  />
                  <TextField
                    size="small"
                    label="Nombre"
                    value={newConceptName}
                    onChange={(e) => setNewConceptName(e.target.value)}
                    sx={{ flex: 1 }}
                  />
                  <TextField
                    select
                    size="small"
                    label="Tipo"
                    value={newConceptType}
                    onChange={(e) =>
                      setNewConceptType(
                        e.target.value as "Asignación" | "Deducción" | "Aporte Patronal"
                      )
                    }
                    sx={{ width: 155 }}
                  >
                    <MenuItem value="Asignación">Asignación</MenuItem>
                    <MenuItem value="Deducción">Deducción</MenuItem>
                    <MenuItem value="Aporte Patronal">Aporte Patronal</MenuItem>
                  </TextField>
                </Stack>
                <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} alignItems="center">
                  <TextField
                    select
                    size="small"
                    label="Modo Cálculo"
                    value={newConceptMode}
                    onChange={(e) =>
                      setNewConceptMode(
                        e.target.value as
                          | "Monto Fijo"
                          | "Porcentaje del Salario Base"
                          | "Días de Salario"
                      )
                    }
                    sx={{ flex: 1 }}
                  >
                    <MenuItem value="Monto Fijo">Monto Fijo</MenuItem>
                    <MenuItem value="Porcentaje del Salario Base">Porcentaje del Salario Base</MenuItem>
                    <MenuItem value="Días de Salario">Días de Salario</MenuItem>
                  </TextField>
                  <TextField
                    select
                    size="small"
                    label="Mon."
                    value={newConceptCurrency}
                    onChange={(e) => setNewConceptCurrency(e.target.value as "USD" | "VES")}
                    sx={{ width: 95 }}
                  >
                    <MenuItem value="USD">USD</MenuItem>
                    <MenuItem value="VES">VES</MenuItem>
                  </TextField>
                  <TextField
                    size="small"
                    label="Valor Default"
                    type="number"
                    value={newConceptVal}
                    onChange={(e) => setNewConceptVal(e.target.value)}
                    sx={{ width: 130 }}
                  />
                  <FormControlLabel
                    control={
                      <Checkbox
                        size="small"
                        checked={newConceptIntegral}
                        onChange={(e) => setNewConceptIntegral(e.target.checked)}
                      />
                    }
                    label="Incide Sal. Integral"
                  />
                  <Button size="small" variant="contained" onClick={() => void handleCreateConcept()}>
                    Crear
                  </Button>
                </Stack>
              </Stack>
            </Paper>

            <Divider />

            <TableContainer sx={{ border: "1px solid #E1E8EC", borderRadius: 1.5 }}>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Código</TableCell>
                    <TableCell>Concepto</TableCell>
                    <TableCell>Tipo</TableCell>
                    <TableCell>Modo / Default</TableCell>
                    <TableCell>Estado</TableCell>
                    <TableCell align="right">Acción</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {concepts.map((c) => (
                    <TableRow key={c.concept_code} sx={{ opacity: c.is_active ? 1 : 0.55 }}>
                      <TableCell sx={{ fontFamily: "monospace", fontWeight: 600 }}>
                        {c.concept_code}
                      </TableCell>
                      <TableCell>
                        {c.concept_name}
                        {Boolean(c.affects_integral_salary) && (
                          <Chip size="small" label="Sal. Integral" sx={{ ml: 0.75 }} variant="outlined" />
                        )}
                      </TableCell>
                      <TableCell>{c.concept_type}</TableCell>
                      <TableCell>
                        {c.calc_mode} ({c.default_rate_or_amount} {c.default_currency})
                      </TableCell>
                      <TableCell>
                        <Chip
                          size="small"
                          label={c.is_active ? "Activo" : "Inactivo"}
                          color={c.is_active ? "success" : "default"}
                          variant="outlined"
                        />
                      </TableCell>
                      <TableCell align="right">
                        {c.concept_code !== "SAL_BASE" && (
                          <Button
                            size="small"
                            onClick={async () => {
                              await condoApi.togglePayrollConceptActive(c.concept_code, !c.is_active);
                              await loadData();
                            }}
                          >
                            {c.is_active ? "Desactivar" : "Activar"}
                          </Button>
                        )}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setConceptsOpen(false)}>Cerrar</Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
