import { Fragment, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Divider,
  Drawer,
  IconButton,
  MenuItem,
  Paper,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Tooltip,
  Typography
} from "@mui/material";
import AttachFileIcon from "@mui/icons-material/AttachFile";
import AutoAwesomeIcon from "@mui/icons-material/AutoAwesome";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import CloseIcon from "@mui/icons-material/Close";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import EditOutlinedIcon from "@mui/icons-material/EditOutlined";
import OpenInNewIcon from "@mui/icons-material/OpenInNew";
import ReplayIcon from "@mui/icons-material/Replay";
import RestartAltIcon from "@mui/icons-material/RestartAlt";
import SendIcon from "@mui/icons-material/Send";
import StopCircleOutlinedIcon from "@mui/icons-material/StopCircleOutlined";
import WhatsAppIcon from "@mui/icons-material/WhatsApp";
import { condoApi } from "../api/condoApi";
import { useAuth } from "../auth/AuthContext";
import { useCondo } from "../context/CondoContext";
import type {
  AiCopilotActionCard,
  AiCopilotNavigationLink,
  AiSuggestedJournalLine
} from "../types/condo";
import { currentPeriodKey, formatMoney } from "../utils/formatters";
import { useNotify } from "./NotificationContext";

export const COPILOT_DRAWER_WIDTH = 420;
const MAX_STORED_MESSAGES = 40;
const MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024;
const ALLOWED_MIME = new Set(["application/pdf", "image/jpeg", "image/png", "image/webp"]);

interface ChatMessageItem {
  id: string;
  role: "user" | "assistant";
  content: string;
  attachmentName?: string;
  actionCard?: AiCopilotActionCard | null;
  actionStatus?: "pending" | "executed" | "discarded";
  actionResultText?: string;
  navigationLink?: AiCopilotNavigationLink | null;
  warnings?: string[];
  toolsUsed?: string[];
  failedError?: string;
  createdAt: string;
}

const EXPENSE_CATEGORY_OPTIONS = [
  "Mantenimiento",
  "Servicios Públicos",
  "Nómina",
  "Administración",
  "Seguros",
  "Reparaciones",
  "Otros"
];

const PAYMENT_METHOD_OPTIONS = [
  "Pago Móvil",
  "Transferencia",
  "Efectivo",
  "Zelle",
  "Binance",
  "USDT"
];

function renderInlineMarkdown(line: string): ReactNode[] {
  const tokenRe = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)/g;
  const parts = line.split(tokenRe);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <Box
          key={idx}
          component="code"
          sx={{
            px: 0.5,
            py: 0.1,
            borderRadius: 0.5,
            bgcolor: "rgba(31,78,95,0.08)",
            fontFamily: "monospace",
            fontSize: "0.85em"
          }}
        >
          {part.slice(1, -1)}
        </Box>
      );
    }
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) {
      return <em key={idx}>{part.slice(1, -1)}</em>;
    }
    return <Fragment key={idx}>{part}</Fragment>;
  });
}

function renderSafeMarkdown(text: string): ReactNode {
  const lines = text.split("\n");
  return lines.map((line, idx) => {
    const bulletMatch = line.match(/^\s*[-*•]\s+(.*)$/);
    if (bulletMatch) {
      return (
        <Box key={idx} sx={{ display: "flex", gap: 0.75, pl: 0.5, mt: idx > 0 ? 0.25 : 0 }}>
          <span>•</span>
          <span>{renderInlineMarkdown(bulletMatch[1])}</span>
        </Box>
      );
    }
    return (
      <Fragment key={idx}>
        {idx > 0 && <br />}
        {renderInlineMarkdown(line)}
      </Fragment>
    );
  });
}

function getQuickChipsForRoute(pathname: string): string[] {
  if (pathname.startsWith("/accounting")) {
    return [
      "Propón un asiento manual por $25 de comisión bancaria desde la cuenta USD",
      "Resume el balance general y resultado del ejercicio",
      "¿Cuáles fueron los últimos asientos contables?"
    ];
  }
  if (pathname.startsWith("/collections")) {
    return [
      "¿Quiénes son los mayores morosos hoy?",
      "Muéstrame los reportes de pago pendientes por validar",
      "Redacta un comunicado cordial de recordatorio de pago para WhatsApp"
    ];
  }
  if (pathname.startsWith("/settlements")) {
    return [
      "Resume los gastos del período actual y cuánto daría el cierre",
      "¿Qué gastos del mes aún no tienen factura o están por pagar?",
      "Quiero emitir el cierre de este mes"
    ];
  }
  if (pathname.startsWith("/treasury")) {
    return [
      "¿Cuánto saldo disponible tenemos por cuenta y en fondos?",
      "Resume el flujo de caja y cuentas activas"
    ];
  }
  if (pathname.startsWith("/reports")) {
    return [
      "Dame un resumen ejecutivo financiero para la asamblea",
      "¿Cómo está la morosidad vs. los fondos disponibles?"
    ];
  }
  return [
    "¿Cómo está la salud financiera y morosidad del condominio hoy?",
    "¿Hay pagos de propietarios pendientes por validar?",
    "Redacta un comunicado para los propietarios por WhatsApp"
  ];
}

interface AiCopilotDrawerProps {
  open: boolean;
  onClose: () => void;
  isDesktop: boolean;
}

export function AiCopilotDrawer({ open, onClose, isDesktop }: AiCopilotDrawerProps) {
  const { notify } = useNotify();
  const { user } = useAuth();
  const { context, aiStatus, refreshAiStatus, notifyDataChanged } = useCondo();
  const location = useLocation();
  const navigate = useNavigate();

  const siteKey = context?.site || "default";
  const userSub = user?.profile?.sub || user?.profile?.email || "anon";
  const storageKey = `avila:copilot_history:${siteKey}:${userSub}`;

  const [messages, setMessages] = useState<ChatMessageItem[]>([]);
  const [inputText, setInputText] = useState("");
  const [pendingFile, setPendingFile] = useState<File | null>(null);
  const [sending, setSending] = useState(false);
  const [executingCardId, setExecutingCardId] = useState<string | null>(null);
  const [editingCardId, setEditingCardId] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState<Record<string, unknown>>({});
  const [, setFileMemoryVersion] = useState(0);

  // Mantener archivos adjuntos en memoria por messageId hasta que el usuario confirme la tarjeta
  const inMemoryFilesRef = useRef<Record<string, File>>({});
  const abortControllerRef = useRef<AbortController | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const reattachInputRef = useRef<HTMLInputElement | null>(null);
  const reattachTargetMsgIdRef = useRef<string | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(storageKey);
      if (raw) {
        const parsed = JSON.parse(raw) as ChatMessageItem[];
        if (Array.isArray(parsed)) {
          setMessages(parsed);
          return;
        }
      }
    } catch {
      // Ignorar storage corrupto
    }
    setMessages([]);
  }, [storageKey]);

  useEffect(() => {
    try {
      window.localStorage.setItem(storageKey, JSON.stringify(messages.slice(-MAX_STORED_MESSAGES)));
    } catch {
      // Ignorar quota exceeded
    }
  }, [messages, storageKey]);

  useEffect(() => {
    if (open) {
      bottomRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [messages, open]);

  const quickChips = useMemo(() => getQuickChipsForRoute(location.pathname), [location.pathname]);
  const aiUnavailable = aiStatus !== null && !aiStatus.available;

  const validateAndAttachFile = useCallback(
    (file: File | null, targetCardMsgId?: string) => {
      if (!file) return;
      if (file.size === 0) {
        notify("El archivo seleccionado está vacío.", "warning");
        return;
      }
      if (file.size > MAX_FILE_SIZE_BYTES) {
        notify("El archivo supera el máximo permitido de 10 MB.", "warning");
        return;
      }
      if (file.type && !ALLOWED_MIME.has(file.type)) {
        notify("Solo se admiten archivos PDF, JPG, PNG o WEBP.", "warning");
        return;
      }
      if (targetCardMsgId) {
        inMemoryFilesRef.current[targetCardMsgId] = file;
        setFileMemoryVersion((v) => v + 1);
        notify(`Archivo "${file.name}" re-adjuntado a la tarjeta.`, "success");
        return;
      }
      setPendingFile(file);
    },
    [notify]
  );

  // Soporte Ctrl+V para pegar capturas de facturas/comprobantes con el Copiloto abierto
  useEffect(() => {
    if (!open || aiUnavailable) return;
    const handlePaste = (event: ClipboardEvent) => {
      if (sending) return;
      const items = event.clipboardData?.items;
      if (!items) return;
      for (const item of Array.from(items)) {
        if (item.kind === "file" && item.type.startsWith("image/")) {
          const blob = item.getAsFile();
          if (blob) {
            const ext =
              item.type === "image/jpeg" ? "jpg" : item.type === "image/webp" ? "webp" : "png";
            const pastedFile = new File([blob], `captura-ia.${ext}`, { type: item.type });
            validateAndAttachFile(pastedFile);
            notify("Captura pegada desde el portapapeles.", "info");
            break;
          }
        }
      }
    };
    window.addEventListener("paste", handlePaste);
    return () => window.removeEventListener("paste", handlePaste);
  }, [open, aiUnavailable, sending, validateAndAttachFile, notify]);

  const handleStopSending = () => {
    abortControllerRef.current?.abort();
  };

  const handleSend = async (textOverride?: string, retryMsgId?: string) => {
    const content = (textOverride ?? inputText).trim();
    const attachedFile = retryMsgId
      ? inMemoryFilesRef.current[retryMsgId] ?? null
      : textOverride
        ? null
        : pendingFile;
    if (!content && !attachedFile) return;

    const userMsgId = retryMsgId || `u-${Date.now()}`;
    const userMsg: ChatMessageItem = {
      id: userMsgId,
      role: "user",
      content: content || `Analiza el archivo adjunto: ${attachedFile?.name}`,
      attachmentName: attachedFile?.name,
      createdAt: new Date().toISOString()
    };

    if (attachedFile) {
      inMemoryFilesRef.current[userMsgId] = attachedFile;
    }

    const baseMessages = retryMsgId
      ? messages.filter((m) => m.id !== retryMsgId)
      : messages;
    const nextHistory = [...baseMessages, userMsg];
    setMessages(nextHistory);
    if (!textOverride && !retryMsgId) {
      setInputText("");
      setPendingFile(null);
    }
    setSending(true);

    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      const res = await condoApi.aiCopilotChat({
        messages: nextHistory
          .filter((m) => !m.failedError)
          .slice(-12)
          .map((m) => ({ role: m.role, content: m.content })),
        current_route: location.pathname,
        period_key: currentPeriodKey(),
        file: attachedFile,
        signal: controller.signal
      });

      const assistantId = `a-${Date.now()}`;
      if (attachedFile && res.action_card?.attach_chat_file) {
        inMemoryFilesRef.current[assistantId] = attachedFile;
      }
      delete inMemoryFilesRef.current[userMsgId];

      const assistantMsg: ChatMessageItem = {
        id: assistantId,
        role: "assistant",
        content: res.reply,
        actionCard: res.action_card,
        actionStatus: res.action_card ? "pending" : undefined,
        navigationLink: res.navigation_link,
        warnings: res.warnings,
        toolsUsed: res.tools_used,
        createdAt: new Date().toISOString()
      };
      setMessages((prev) => [...prev, assistantMsg]);
      void refreshAiStatus();
    } catch (err: unknown) {
      const isCanceled =
        (err instanceof Error && (err.name === "CanceledError" || err.name === "AbortError")) ||
        controller.signal.aborted;
      const errMsg = isCanceled
        ? "Consulta cancelada por el usuario."
        : err instanceof Error
          ? err.message
          : "No se pudo completar la consulta con IA.";
      setMessages((prev) =>
        prev.map((m) => (m.id === userMsgId ? { ...m, failedError: errMsg } : m))
      );
      if (attachedFile && !retryMsgId) {
        setPendingFile(attachedFile);
      }
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null;
      }
      setSending(false);
    }
  };

  const handleStartEditCard = (msg: ChatMessageItem) => {
    if (!msg.actionCard) return;
    setEditingCardId(msg.id);
    setEditDraft({ ...msg.actionCard.payload });
  };

  const handleCancelEditCard = () => {
    setEditingCardId(null);
    setEditDraft({});
  };

  const handleSaveEditCard = (msgId: string) => {
    setMessages((prev) =>
      prev.map((m) => {
        if (m.id !== msgId || !m.actionCard) return m;
        return {
          ...m,
          actionCard: {
            ...m.actionCard,
            payload: { ...m.actionCard.payload, ...editDraft }
          }
        };
      })
    );
    setEditingCardId(null);
    setEditDraft({});
    notify("Cambios aplicados a la tarjeta. Revisa y pulsa Confirmar y Ejecutar.", "info");
  };

  const handleDiscardCard = (msgId: string) => {
    delete inMemoryFilesRef.current[msgId];
    setMessages((prev) =>
      prev.map((m) => (m.id === msgId ? { ...m, actionStatus: "discarded" } : m))
    );
  };

  const handleExecuteCard = async (msg: ChatMessageItem) => {
    const card = msg.actionCard;
    if (!card) return;
    setExecutingCardId(msg.id);
    try {
      const p = card.payload;
      let resultText = "Acción ejecutada correctamente.";

      if (card.type === "create_expense") {
        let receiptS3Key: string | undefined;
        const file = inMemoryFilesRef.current[msg.id];
        if (card.attach_chat_file && file) {
          const uploaded = await condoApi.uploadAttachment(file, "expenses");
          receiptS3Key = uploaded.s3_key;
        }
        const created = await condoApi.createExpense({
          period_key: String(p.period_key),
          expense_date: String(p.expense_date),
          expense_type: String(p.expense_type || "Común"),
          ...(p.allocation_basis ? { allocation_basis: String(p.allocation_basis) } : {}),
          ...(p.target_tower ? { target_tower: String(p.target_tower) } : {}),
          ...(p.target_unit ? { target_unit: String(p.target_unit) } : {}),
          ...(p.apply_reserve_fund !== undefined
            ? { apply_reserve_fund: Number(p.apply_reserve_fund) }
            : {}),
          category: String(p.category || "Mantenimiento"),
          description: String(p.description || ""),
          supplier_name: String(p.supplier_name || ""),
          invoice_number: String(p.invoice_number || ""),
          original_currency: String(p.original_currency || "USD"),
          original_amount: Number(p.original_amount),
          ...(p.fund ? { fund: String(p.fund) } : {}),
          ...(p.charge_to_fund ? { charge_to_fund: 1 } : {}),
          ...(p.exclude_from_settlement !== undefined
            ? { exclude_from_settlement: Number(p.exclude_from_settlement) }
            : {}),
          ...(p.is_deferred
            ? { is_deferred: 1, installment_count: Number(p.installment_count || 2) }
            : {}),
          ...(p.is_reimbursement
            ? {
                is_reimbursement: 1,
                reimbursement_unit: String(p.reimbursement_unit || ""),
                reimbursement_person_name: String(p.reimbursement_person_name || ""),
                reimbursement_mode: String(p.reimbursement_mode || "Tesorería")
              }
            : {}),
          ...(p.initial_payment_mode && p.initial_payment_mode !== "Por Pagar"
            ? {
                initial_payment_mode: String(p.initial_payment_mode),
                initial_payment_account: String(p.initial_payment_account || ""),
                ...(p.initial_payment_amount !== null && p.initial_payment_amount !== undefined
                  ? { initial_payment_amount: Number(p.initial_payment_amount) }
                  : {}),
                ...(p.initial_payment_reference
                  ? { initial_payment_reference: String(p.initial_payment_reference) }
                  : {})
              }
            : {}),
          ...(receiptS3Key ? { receipt_s3_key: receiptS3Key } : {}),
          submit: 1
        });
        resultText = `Gasto registrado y aprobado (${created.name})${receiptS3Key ? " con factura en MinIO" : ""}.`;
      } else if (card.type === "create_manual_journal_entry") {
        const rawLines = (p.lines as AiSuggestedJournalLine[]) || [];
        const created = await condoApi.createManualJournalEntry({
          posting_date: String(p.posting_date),
          user_remark: String(p.user_remark),
          lines: rawLines.map((l) => ({
            account: l.account,
            debit: Number(l.debit) || 0,
            credit: Number(l.credit) || 0,
            user_remark: l.user_remark || ""
          }))
        });
        resultText = `Asiento contable ${created.name} contabilizado en ERPNext ($${created.total_debit_usd.toFixed(2)}).`;
      } else if (card.type === "register_payment") {
        let receiptS3Key: string | undefined;
        const file = inMemoryFilesRef.current[msg.id];
        if (card.attach_chat_file && file) {
          const uploaded = await condoApi.uploadAttachment(file, "payments");
          receiptS3Key = uploaded.s3_key;
        }
        const created = await condoApi.registerPayment({
          unit_code: String(p.unit_code),
          payment_date: String(p.payment_date),
          payment_method: String(p.payment_method),
          currency: String(p.currency),
          treasury_account: String(p.treasury_account),
          amount_original: Number(p.amount_original),
          reference_number: String(p.reference_number || ""),
          notes: String(p.notes || ""),
          ...(receiptS3Key ? { receipt_s3_key: receiptS3Key } : {}),
          allocation_mode: "FIFO",
          submit: 1
        });
        resultText = `Pago ${created.name} registrado e imputado FIFO${receiptS3Key ? " con comprobante en MinIO" : ""}.`;
      } else if (card.type === "review_payment_report") {
        const decision = String(p.decision || "approve");
        if (decision === "reject") {
          await condoApi.rejectOwnerPaymentReport(
            String(p.report_name),
            String(p.rejection_reason || "Rechazado desde asistente IA.")
          );
          resultText = `Reporte ${String(p.report_name)} rechazado correctamente.`;
        } else {
          const approved = await condoApi.approveOwnerPaymentReport({
            report_name: String(p.report_name),
            treasury_account: p.treasury_account ? String(p.treasury_account) : undefined,
            payment_date: p.payment_date ? String(p.payment_date) : undefined,
            payment_method: p.payment_method ? String(p.payment_method) : undefined,
            currency:
              p.currency === "VES" || p.currency === "USD" ? p.currency : undefined,
            amount_original:
              p.amount_original !== undefined && p.amount_original !== null
                ? Number(p.amount_original)
                : undefined,
            reference_number: p.reference_number ? String(p.reference_number) : undefined,
            allocation_mode: "FIFO",
            review_notes: String(p.review_notes || "")
          });
          resultText = `Reporte aprobado y contabilizado como pago ${approved.payment.name}.`;
        }
      }

      delete inMemoryFilesRef.current[msg.id];
      setMessages((prev) =>
        prev.map((m) =>
          m.id === msg.id
            ? { ...m, actionStatus: "executed", actionResultText: resultText }
            : m
        )
      );
      notify(resultText, "success");
      notifyDataChanged();
    } finally {
      setExecutingCardId(null);
    }
  };

  const handleCopyMessageDraft = async (card: AiCopilotActionCard) => {
    const channel = String(card.payload.channel || "whatsapp");
    const subject = String(card.payload.subject || "").trim();
    const body = String(card.payload.body || "");
    const full = channel === "email" && subject ? `Asunto: ${subject}\n\n${body}` : body;
    try {
      await navigator.clipboard.writeText(full);
      notify("Mensaje copiado al portapapeles.", "success");
    } catch {
      notify("No se pudo copiar automáticamente.", "warning");
    }
  };

  const handleOpenWhatsAppDraft = (card: AiCopilotActionCard) => {
    const body = String(card.payload.body || "");
    const phone = String(card.payload.whatsapp_phone || "");
    const encoded = encodeURIComponent(body);
    const url = phone ? `https://wa.me/${phone}?text=${encoded}` : `https://wa.me/?text=${encoded}`;
    window.open(url, "_blank", "noopener,noreferrer");
  };

  const handleResetChat = () => {
    inMemoryFilesRef.current = {};
    setMessages([]);
    setPendingFile(null);
    try {
      window.localStorage.removeItem(storageKey);
    } catch {
      // ignore
    }
  };

  const renderActionCard = (msg: ChatMessageItem) => {
    const card = msg.actionCard;
    if (!card) return null;
    const status = msg.actionStatus || "pending";
    const isBusy = executingCardId === msg.id;
    const hasMemoryFile = Boolean(card.attach_chat_file && inMemoryFilesRef.current[msg.id]);

    if (card.type === "message_draft") {
      const channel = String(card.payload.channel || "whatsapp");
      const subject = String(card.payload.subject || "");
      const body = String(card.payload.body || "");
      return (
        <Paper
          variant="outlined"
          sx={{ mt: 1.25, p: 1.5, bgcolor: "#FFFFFF", borderColor: "#D2E2E8", borderRadius: 2 }}
        >
          <Stack spacing={1}>
            <Stack direction="row" justifyContent="space-between" alignItems="center">
              <Typography variant="subtitle2" fontWeight={700}>
                {card.title}
              </Typography>
              <Chip size="small" label={channel === "email" ? "Correo" : "WhatsApp"} variant="outlined" />
            </Stack>
            {subject && (
              <Typography variant="caption" color="text.secondary">
                <strong>Asunto:</strong> {subject}
              </Typography>
            )}
            <Typography
              variant="body2"
              sx={{
                whiteSpace: "pre-wrap",
                bgcolor: "#F7FAFC",
                p: 1.25,
                borderRadius: 1,
                fontSize: 13
              }}
            >
              {body}
            </Typography>
            <Stack direction="row" spacing={1}>
              <Button
                size="small"
                variant="outlined"
                startIcon={<ContentCopyIcon />}
                onClick={() => void handleCopyMessageDraft(card)}
              >
                Copiar
              </Button>
              {channel === "whatsapp" && (
                <Button
                  size="small"
                  variant="contained"
                  color="success"
                  startIcon={<WhatsAppIcon />}
                  onClick={() => handleOpenWhatsAppDraft(card)}
                >
                  WhatsApp
                </Button>
              )}
            </Stack>
          </Stack>
        </Paper>
      );
    }

    const p = card.payload;
    const isEditing = editingCardId === msg.id;
    const missingExpectedAttachment = Boolean(
      card.attach_chat_file && status === "pending" && !inMemoryFilesRef.current[msg.id]
    );
    return (
      <Paper
        variant="outlined"
        sx={{
          mt: 1.25,
          p: 1.5,
          bgcolor: status === "executed" ? "#F2FBF5" : "#FFFFFF",
          borderColor: status === "executed" ? "success.main" : "#CBDDE3",
          borderRadius: 2
        }}
      >
        <Stack spacing={1}>
          <Stack direction="row" justifyContent="space-between" alignItems="center" spacing={1}>
            <Typography variant="subtitle2" fontWeight={700}>
              {card.title}
            </Typography>
            {status === "executed" && (
              <Chip size="small" color="success" icon={<CheckCircleIcon />} label="Ejecutada" />
            )}
            {status === "discarded" && <Chip size="small" label="Descartada" variant="outlined" />}
          </Stack>
          <Typography variant="caption" color="text.secondary">
            {card.summary}
          </Typography>

          {isEditing && card.type === "create_expense" && (
            <Stack spacing={1} sx={{ bgcolor: "#F7FAFC", p: 1.25, borderRadius: 1 }}>
              <TextField
                size="small"
                label="Proveedor"
                value={String(editDraft.supplier_name ?? "")}
                onChange={(e) => setEditDraft((d) => ({ ...d, supplier_name: e.target.value }))}
                fullWidth
              />
              <TextField
                size="small"
                label="Descripción"
                value={String(editDraft.description ?? "")}
                onChange={(e) => setEditDraft((d) => ({ ...d, description: e.target.value }))}
                fullWidth
              />
              <Stack direction="row" spacing={1}>
                <TextField
                  size="small"
                  label="Fecha"
                  type="date"
                  InputLabelProps={{ shrink: true }}
                  value={String(editDraft.expense_date ?? "")}
                  onChange={(e) => setEditDraft((d) => ({ ...d, expense_date: e.target.value }))}
                  fullWidth
                />
                <TextField
                  size="small"
                  label="Período"
                  placeholder="YYYY-MM"
                  value={String(editDraft.period_key ?? "")}
                  onChange={(e) => setEditDraft((d) => ({ ...d, period_key: e.target.value }))}
                  fullWidth
                />
              </Stack>
              <Stack direction="row" spacing={1}>
                <TextField
                  size="small"
                  select
                  label="Categoría"
                  value={String(editDraft.category ?? "Mantenimiento")}
                  onChange={(e) => setEditDraft((d) => ({ ...d, category: e.target.value }))}
                  fullWidth
                >
                  {EXPENSE_CATEGORY_OPTIONS.map((c) => (
                    <MenuItem key={c} value={c}>
                      {c}
                    </MenuItem>
                  ))}
                </TextField>
                <TextField
                  size="small"
                  select
                  label="Moneda"
                  value={String(editDraft.original_currency ?? "USD")}
                  onChange={(e) => setEditDraft((d) => ({ ...d, original_currency: e.target.value }))}
                  sx={{ minWidth: 92 }}
                >
                  <MenuItem value="USD">USD</MenuItem>
                  <MenuItem value="VES">VES</MenuItem>
                </TextField>
              </Stack>
              <Stack direction="row" spacing={1}>
                <TextField
                  size="small"
                  label="Monto"
                  type="number"
                  value={String(editDraft.original_amount ?? "")}
                  onChange={(e) => setEditDraft((d) => ({ ...d, original_amount: Number(e.target.value) }))}
                  fullWidth
                />
                <TextField
                  size="small"
                  label="N° Factura"
                  value={String(editDraft.invoice_number ?? "")}
                  onChange={(e) => setEditDraft((d) => ({ ...d, invoice_number: e.target.value }))}
                  fullWidth
                />
              </Stack>
            </Stack>
          )}

          {isEditing && card.type === "register_payment" && (
            <Stack spacing={1} sx={{ bgcolor: "#F7FAFC", p: 1.25, borderRadius: 1 }}>
              <Stack direction="row" spacing={1}>
                <TextField
                  size="small"
                  label="Unidad"
                  value={String(editDraft.unit_code ?? "")}
                  onChange={(e) => setEditDraft((d) => ({ ...d, unit_code: e.target.value }))}
                  fullWidth
                />
                <TextField
                  size="small"
                  label="Fecha"
                  type="date"
                  InputLabelProps={{ shrink: true }}
                  value={String(editDraft.payment_date ?? "")}
                  onChange={(e) => setEditDraft((d) => ({ ...d, payment_date: e.target.value }))}
                  fullWidth
                />
              </Stack>
              <Stack direction="row" spacing={1}>
                <TextField
                  size="small"
                  label="Monto"
                  type="number"
                  value={String(editDraft.amount_original ?? "")}
                  onChange={(e) => setEditDraft((d) => ({ ...d, amount_original: Number(e.target.value) }))}
                  fullWidth
                />
                <TextField
                  size="small"
                  select
                  label="Método"
                  value={String(editDraft.payment_method ?? "Pago Móvil")}
                  onChange={(e) => setEditDraft((d) => ({ ...d, payment_method: e.target.value }))}
                  fullWidth
                >
                  {PAYMENT_METHOD_OPTIONS.map((m) => (
                    <MenuItem key={m} value={m}>
                      {m}
                    </MenuItem>
                  ))}
                </TextField>
              </Stack>
              <TextField
                size="small"
                label="Referencia"
                value={String(editDraft.reference_number ?? "")}
                onChange={(e) => setEditDraft((d) => ({ ...d, reference_number: e.target.value }))}
                fullWidth
              />
            </Stack>
          )}

          {isEditing && card.type === "review_payment_report" && (
            <Stack spacing={1} sx={{ bgcolor: "#F7FAFC", p: 1.25, borderRadius: 1 }}>
              {editDraft.decision === "reject" ? (
                <TextField
                  size="small"
                  label="Motivo de rechazo"
                  multiline
                  minRows={2}
                  value={String(editDraft.rejection_reason ?? "")}
                  onChange={(e) => setEditDraft((d) => ({ ...d, rejection_reason: e.target.value }))}
                  fullWidth
                />
              ) : (
                <>
                  <Stack direction="row" spacing={1}>
                    <TextField
                      size="small"
                      label="Fecha de pago"
                      type="date"
                      InputLabelProps={{ shrink: true }}
                      value={String(editDraft.payment_date ?? "")}
                      onChange={(e) => setEditDraft((d) => ({ ...d, payment_date: e.target.value }))}
                      fullWidth
                    />
                    <TextField
                      size="small"
                      label="Monto"
                      type="number"
                      value={String(editDraft.amount_original ?? "")}
                      onChange={(e) =>
                        setEditDraft((d) => ({ ...d, amount_original: Number(e.target.value) }))
                      }
                      fullWidth
                    />
                  </Stack>
                  <Stack direction="row" spacing={1}>
                    <TextField
                      size="small"
                      select
                      label="Método"
                      value={String(editDraft.payment_method ?? "Pago Móvil")}
                      onChange={(e) => setEditDraft((d) => ({ ...d, payment_method: e.target.value }))}
                      fullWidth
                    >
                      {PAYMENT_METHOD_OPTIONS.map((m) => (
                        <MenuItem key={m} value={m}>
                          {m}
                        </MenuItem>
                      ))}
                    </TextField>
                    <TextField
                      size="small"
                      label="Referencia"
                      value={String(editDraft.reference_number ?? "")}
                      onChange={(e) => setEditDraft((d) => ({ ...d, reference_number: e.target.value }))}
                      fullWidth
                    />
                  </Stack>
                  <TextField
                    size="small"
                    label="Notas de validación"
                    value={String(editDraft.review_notes ?? "")}
                    onChange={(e) => setEditDraft((d) => ({ ...d, review_notes: e.target.value }))}
                    fullWidth
                  />
                </>
              )}
            </Stack>
          )}

          {isEditing && card.type === "create_manual_journal_entry" && (
            <Stack spacing={1} sx={{ bgcolor: "#F7FAFC", p: 1.25, borderRadius: 1 }}>
              <TextField
                size="small"
                label="Fecha de contabilización"
                type="date"
                InputLabelProps={{ shrink: true }}
                value={String(editDraft.posting_date ?? "")}
                onChange={(e) => setEditDraft((d) => ({ ...d, posting_date: e.target.value }))}
                fullWidth
              />
              <TextField
                size="small"
                label="Concepto del asiento"
                value={String(editDraft.user_remark ?? "")}
                onChange={(e) => setEditDraft((d) => ({ ...d, user_remark: e.target.value }))}
                fullWidth
              />
            </Stack>
          )}

          {!isEditing && card.type === "create_expense" && (
            <Box sx={{ fontSize: 12.5, bgcolor: "#F7FAFC", p: 1, borderRadius: 1 }}>
              <div>
                <strong>Proveedor:</strong> {String(p.supplier_name)}
                {p.invoice_number ? ` · Fact. ${String(p.invoice_number)}` : ""}
              </div>
              <div>
                <strong>Período / Fecha:</strong> {String(p.period_key)} ({String(p.expense_date)})
              </div>
              <div>
                <strong>Categoría / Tipo:</strong> {String(p.category)} · {String(p.expense_type)}
                {p.target_unit ? ` (${String(p.target_unit)})` : ""}
                {p.allocation_basis && String(p.allocation_basis) !== "Alícuota"
                  ? ` · ${String(p.allocation_basis)}${p.target_tower ? ` (${String(p.target_tower)})` : ""}`
                  : ""}
              </div>
              <div>
                <strong>Monto:</strong>{" "}
                {formatMoney(Number(p.original_amount), p.original_currency === "VES" ? "VES" : "USD")}
              </div>
              {Boolean(p.initial_payment_mode) && String(p.initial_payment_mode) !== "Por Pagar" && (
                <div>
                  <strong>Pago inmediato:</strong> {String(p.initial_payment_mode)}
                  {p.initial_payment_amount ? ` (${String(p.initial_payment_amount)})` : ""} ·{" "}
                  {String(p.initial_payment_account_name || p.initial_payment_account || "")}
                </div>
              )}
              {Boolean(p.charge_to_fund) && (
                <div>
                  <strong>Cargo a Fondo:</strong> {String(p.fund_name || p.fund || "Fondo")}
                  {p.exclude_from_settlement ? " (no prorrateado en recibo)" : " (incluido en recibo)"}
                </div>
              )}
              {Boolean(p.is_deferred) && (
                <div>
                  <strong>Diferido:</strong> {String(p.installment_count)} cuotas mensuales desde{" "}
                  {String(p.period_key)}
                </div>
              )}
              {Boolean(p.is_reimbursement) && (
                <div>
                  <strong>Reembolso:</strong> Unidad {String(p.reimbursement_unit)} ·{" "}
                  {String(p.reimbursement_mode || "Tesorería")}
                </div>
              )}
            </Box>
          )}

          {!isEditing && card.type === "register_payment" && (
            <Box sx={{ fontSize: 12.5, bgcolor: "#F7FAFC", p: 1, borderRadius: 1 }}>
              <div>
                <strong>Unidad:</strong> {String(p.unit_code)} · <strong>Fecha:</strong> {String(p.payment_date)}
              </div>
              <div>
                <strong>Monto:</strong>{" "}
                {formatMoney(Number(p.amount_original), p.currency === "VES" ? "VES" : "USD")} (
                {String(p.payment_method)})
              </div>
              <div>
                <strong>Cuenta destino:</strong> {String(p.treasury_account_name || p.treasury_account)}
              </div>
              {Boolean(p.reference_number) && (
                <div>
                  <strong>Referencia:</strong> {String(p.reference_number)}
                </div>
              )}
            </Box>
          )}

          {!isEditing && card.type === "review_payment_report" && (
            <Box sx={{ fontSize: 12.5, bgcolor: "#F7FAFC", p: 1, borderRadius: 1 }}>
              <div>
                <strong>Acción:</strong>{" "}
                {p.decision === "reject" ? "Rechazar reporte" : "Aprobar y contabilizar (FIFO)"}
              </div>
              <div>
                <strong>Unidad:</strong> {String(p.unit_code)} · <strong>ID:</strong> {String(p.report_name)}
              </div>
              {p.decision === "reject" ? (
                <div>
                  <strong>Motivo:</strong> {String(p.rejection_reason)}
                </div>
              ) : (
                <>
                  <div>
                    <strong>Cuenta:</strong> {String(p.treasury_account_name || p.treasury_account)}
                  </div>
                  {Boolean(p.amount_original) && (
                    <div>
                      <strong>Monto / Método:</strong>{" "}
                      {formatMoney(Number(p.amount_original), p.currency === "VES" ? "VES" : "USD")}
                      {p.payment_method ? ` (${String(p.payment_method)})` : ""}
                      {p.reference_number ? ` · Ref. ${String(p.reference_number)}` : ""}
                    </div>
                  )}
                </>
              )}
            </Box>
          )}

          {card.type === "create_manual_journal_entry" && (
            <Stack spacing={0.75}>
              {Boolean(p.operational_module_hint) && (
                <Alert severity="info" sx={{ py: 0.25, fontSize: 12 }}>
                  {String(p.operational_module_hint)}
                </Alert>
              )}
              <Table size="small" sx={{ bgcolor: "#F7FAFC", borderRadius: 1 }}>
                <TableHead>
                  <TableRow>
                    <TableCell sx={{ fontSize: 11, py: 0.5 }}>Cuenta</TableCell>
                    <TableCell align="right" sx={{ fontSize: 11, py: 0.5 }}>
                      Debe
                    </TableCell>
                    <TableCell align="right" sx={{ fontSize: 11, py: 0.5 }}>
                      Haber
                    </TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {((p.lines as AiSuggestedJournalLine[]) || []).map((l, idx) => (
                    <TableRow key={`${l.account}-${idx}`}>
                      <TableCell sx={{ fontSize: 11.5, py: 0.5 }}>
                        {l.account_number} {l.account_name}
                      </TableCell>
                      <TableCell align="right" sx={{ fontSize: 11.5, py: 0.5 }}>
                        {l.debit > 0 ? formatMoney(l.debit) : "—"}
                      </TableCell>
                      <TableCell align="right" sx={{ fontSize: 11.5, py: 0.5 }}>
                        {l.credit > 0 ? formatMoney(l.credit) : "—"}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </Stack>
          )}

          {hasMemoryFile && status === "pending" && (
            <Typography variant="caption" color="primary.main">
              Al confirmar se subirá también el adjunto ({inMemoryFilesRef.current[msg.id]?.name}) a MinIO.
            </Typography>
          )}

          {missingExpectedAttachment && (
            <Alert
              severity="warning"
              sx={{ py: 0.25, fontSize: 12 }}
              action={
                <Button
                  size="small"
                  color="inherit"
                  onClick={() => {
                    reattachTargetMsgIdRef.current = msg.id;
                    reattachInputRef.current?.click();
                  }}
                >
                  Re-adjuntar
                </Button>
              }
            >
              El archivo adjunto se perdió al recargar la página. Re-adjúntalo o confirma sin soporte.
            </Alert>
          )}

          {status === "executed" && msg.actionResultText && (
            <Typography variant="caption" color="success.main" fontWeight={600}>
              {msg.actionResultText}
            </Typography>
          )}

          {status === "pending" && isEditing && (
            <Stack direction="row" spacing={1} sx={{ pt: 0.5 }}>
              <Button
                size="small"
                variant="contained"
                onClick={() => handleSaveEditCard(msg.id)}
              >
                Guardar cambios
              </Button>
              <Button size="small" variant="text" color="inherit" onClick={handleCancelEditCard}>
                Cancelar
              </Button>
            </Stack>
          )}

          {status === "pending" && !isEditing && (
            <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap sx={{ pt: 0.5 }}>
              <Button
                size="small"
                variant="contained"
                color={card.type === "review_payment_report" && p.decision === "reject" ? "error" : "primary"}
                disabled={isBusy}
                startIcon={isBusy ? <CircularProgress size={14} color="inherit" /> : <CheckCircleIcon />}
                onClick={() => void handleExecuteCard(msg)}
              >
                {isBusy ? "Ejecutando..." : "Confirmar y Ejecutar"}
              </Button>
              <Button
                size="small"
                variant="outlined"
                disabled={isBusy}
                startIcon={<EditOutlinedIcon fontSize="small" />}
                onClick={() => handleStartEditCard(msg)}
              >
                Editar
              </Button>
              <Button
                size="small"
                variant="text"
                color="inherit"
                disabled={isBusy}
                onClick={() => handleDiscardCard(msg.id)}
              >
                Descartar
              </Button>
            </Stack>
          )}
        </Stack>
      </Paper>
    );
  };

  const drawerBody = (
    <Box
      sx={{
        display: "flex",
        flexDirection: "column",
        height: "100%",
        bgcolor: "#FAFBFD"
      }}
      onDragOver={(e) => {
        e.preventDefault();
      }}
      onDrop={(e) => {
        e.preventDefault();
        const file = e.dataTransfer.files?.[0] ?? null;
        validateAndAttachFile(file);
      }}
    >
      {/* Header */}
      <Stack
        direction="row"
        alignItems="center"
        justifyContent="space-between"
        sx={{ px: 2, py: 1.5, borderBottom: "1px solid #E1E8EC", bgcolor: "background.paper" }}
      >
        <Stack direction="row" spacing={1} alignItems="center">
          <AutoAwesomeIcon color="primary" fontSize="small" />
          <Box>
            <Typography variant="subtitle1" fontWeight={700} sx={{ lineHeight: 1.2 }}>
              Copiloto IA ÁvilaSuite
            </Typography>
            <Typography variant="caption" color="text.secondary">
              {aiStatus?.configured
                ? `${(aiStatus.base_tokens_used / 1_000_000).toFixed(2)}M / ${(aiStatus.base_tokens_limit / 1_000_000).toFixed(2)}M tokens${
                    aiStatus.extra_budget_cap_usd > 0
                      ? ` · $${aiStatus.extra_spend_usd.toFixed(2)}/$${aiStatus.extra_budget_cap_usd.toFixed(2)} USD`
                      : ""
                  }`
                : "Asistente no configurado en servidor"}
            </Typography>
          </Box>
        </Stack>
        <Stack direction="row" spacing={0.5}>
          <Tooltip title="Nueva conversación">
            <IconButton size="small" onClick={handleResetChat}>
              <RestartAltIcon fontSize="small" />
            </IconButton>
          </Tooltip>
          <Tooltip title="Cerrar (Ctrl+K)">
            <IconButton size="small" onClick={onClose}>
              <CloseIcon fontSize="small" />
            </IconButton>
          </Tooltip>
        </Stack>
      </Stack>

      {aiUnavailable && (
        <Alert
          severity="warning"
          sx={{ mx: 1.5, mt: 1.5, py: 0.5, fontSize: 12.5 }}
          action={
            aiStatus?.configured && aiStatus?.enabled ? (
              <Button color="inherit" size="small" onClick={() => navigate("/settings")}>
                Ajustar tope
              </Button>
            ) : undefined
          }
        >
          {!aiStatus?.configured
            ? "Configura AI_API_KEY en .env.frappe para activar el Copiloto IA."
            : !aiStatus.enabled
              ? "La IA está deshabilitada en Configuración."
              : aiStatus.base_tokens_remaining <= 0 && !aiStatus.can_use_extra_budget
                ? "Cupo base mensual agotado y tope adicional en $0.00 o alcanzado."
                : "Límite de seguridad diario alcanzado; intenta nuevamente mañana."}
        </Alert>
      )}

      {!aiUnavailable &&
        aiStatus?.configured &&
        (aiStatus.base_alert_level === "warning_80" ||
          aiStatus.extra_alert_level === "warning_80" ||
          aiStatus.extra_alert_level === "exhausted_100") && (
          <Alert
            severity="info"
            sx={{ mx: 1.5, mt: 1.25, py: 0.25, fontSize: 12 }}
            action={
              <Button color="inherit" size="small" onClick={() => navigate("/settings")}>
                Presupuesto
              </Button>
            }
          >
            {aiStatus.extra_alert_level === "exhausted_100"
              ? "Tope de crédito adicional USD alcanzado (solo sigue activo el cupo base incluido)."
              : aiStatus.extra_alert_level === "warning_80"
                ? `Consumo adicional de IA al ${aiStatus.extra_usage_percent.toFixed(0)}% de tu tope mensual.`
                : `Cupo base mensual al ${aiStatus.base_usage_percent.toFixed(0)}% utilizado.`}
          </Alert>
        )}

      {/* Messages */}
      <Box sx={{ flexGrow: 1, overflowY: "auto", px: 2, py: 2 }}>
        {messages.length === 0 ? (
          <Stack spacing={2}>
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 2, bgcolor: "#FFFFFF", borderColor: "#E1E8EC" }}>
              <Typography variant="subtitle2" fontWeight={700} gutterBottom>
                ¿En qué te ayudo hoy?
              </Typography>
              <Typography variant="body2" color="text.secondary" sx={{ fontSize: 13 }}>
                Puedo consultar datos reales del condominio, leer facturas o comprobantes que
                arrastres aquí, proponer asientos manuales cuadrados (Debe = Haber) y redactar
                mensajes para propietarios. Toda operación requiere tu confirmación explícita.
              </Typography>
            </Paper>
            <Stack spacing={1}>
              <Typography variant="caption" fontWeight={700} color="text.secondary">
                Sugerencias para esta pantalla:
              </Typography>
              {quickChips.map((chipText) => (
                <Button
                  key={chipText}
                  size="small"
                  variant="outlined"
                  disabled={sending || aiUnavailable}
                  onClick={() => void handleSend(chipText)}
                  sx={{
                    justifyContent: "flex-start",
                    textAlign: "left",
                    textTransform: "none",
                    borderRadius: 2,
                    bgcolor: "#FFFFFF"
                  }}
                >
                  {chipText}
                </Button>
              ))}
            </Stack>
          </Stack>
        ) : (
          <Stack spacing={1.75}>
            {messages.map((m) => (
              <Box
                key={m.id}
                sx={{
                  alignSelf: m.role === "user" ? "flex-end" : "flex-start",
                  maxWidth: m.role === "user" ? "88%" : "100%",
                  width: m.role === "assistant" ? "100%" : undefined
                }}
              >
                <Paper
                  elevation={0}
                  sx={{
                    p: 1.5,
                    borderRadius: 2,
                    bgcolor: m.role === "user" ? "primary.main" : "#FFFFFF",
                    color: m.role === "user" ? "primary.contrastText" : "text.primary",
                    border: m.role === "assistant" ? "1px solid #E1E8EC" : "none"
                  }}
                >
                  {m.attachmentName && (
                    <Chip
                      size="small"
                      icon={<AttachFileIcon />}
                      label={m.attachmentName}
                      sx={{
                        mb: 0.75,
                        bgcolor: m.role === "user" ? "rgba(255,255,255,0.2)" : undefined,
                        color: m.role === "user" ? "#FFFFFF" : undefined
                      }}
                    />
                  )}
                  <Typography variant="body2" component="div" sx={{ fontSize: 13.5, lineHeight: 1.5 }}>
                    {m.role === "assistant" ? renderSafeMarkdown(m.content) : m.content}
                  </Typography>

                  {m.failedError && (
                    <Alert
                      severity="error"
                      sx={{ mt: 1, py: 0.25, fontSize: 12 }}
                      action={
                        <Button
                          size="small"
                          color="inherit"
                          startIcon={<ReplayIcon fontSize="small" />}
                          disabled={sending}
                          onClick={() => void handleSend(m.content, m.id)}
                        >
                          Reintentar
                        </Button>
                      }
                    >
                      {m.failedError}
                    </Alert>
                  )}

                  {m.warnings && m.warnings.length > 0 && (
                    <Alert severity="warning" sx={{ mt: 1, py: 0.25, fontSize: 12 }}>
                      {m.warnings.join(" · ")}
                    </Alert>
                  )}

                  {renderActionCard(m)}

                  {m.navigationLink && (
                    <Box sx={{ mt: 1 }}>
                      <Button
                        size="small"
                        variant="outlined"
                        endIcon={<OpenInNewIcon fontSize="small" />}
                        onClick={() => navigate(m.navigationLink!.path)}
                      >
                        {m.navigationLink.label}
                      </Button>
                    </Box>
                  )}

                  {m.toolsUsed && m.toolsUsed.length > 0 && (
                    <Typography
                      variant="caption"
                      color="text.secondary"
                      display="block"
                      sx={{ mt: 1, fontSize: 10.5 }}
                    >
                      Datos consultados: {m.toolsUsed.join(", ")}
                    </Typography>
                  )}
                </Paper>
              </Box>
            ))}
            {sending && (
              <Stack direction="row" spacing={1} alignItems="center" justifyContent="space-between" sx={{ py: 0.5 }}>
                <Stack direction="row" spacing={1} alignItems="center">
                  <CircularProgress size={16} />
                  <Typography variant="caption" color="text.secondary">
                    Consultando datos y analizando...
                  </Typography>
                </Stack>
                <Button
                  size="small"
                  color="inherit"
                  startIcon={<StopCircleOutlinedIcon fontSize="small" />}
                  onClick={handleStopSending}
                >
                  Detener
                </Button>
              </Stack>
            )}
            <div ref={bottomRef} />
          </Stack>
        )}
      </Box>

      {/* Composer */}
      <Divider />
      <Box sx={{ p: 1.5, bgcolor: "background.paper" }}>
        {pendingFile && (
          <Stack direction="row" alignItems="center" spacing={1} sx={{ mb: 1 }}>
            <Chip
              size="small"
              color="primary"
              variant="outlined"
              icon={<AttachFileIcon />}
              label={`${pendingFile.name} (${(pendingFile.size / 1024).toFixed(0)} KB)`}
              onDelete={() => setPendingFile(null)}
              deleteIcon={<DeleteOutlineIcon />}
            />
          </Stack>
        )}
        <Stack direction="row" spacing={1} alignItems="flex-end">
          <input
            ref={fileInputRef}
            type="file"
            accept="application/pdf,image/jpeg,image/png,image/webp"
            hidden
            onChange={(e) => {
              validateAndAttachFile(e.target.files?.[0] ?? null);
              e.target.value = "";
            }}
          />
          <input
            ref={reattachInputRef}
            type="file"
            accept="application/pdf,image/jpeg,image/png,image/webp"
            hidden
            onChange={(e) => {
              const targetId = reattachTargetMsgIdRef.current || undefined;
              reattachTargetMsgIdRef.current = null;
              validateAndAttachFile(e.target.files?.[0] ?? null, targetId);
              e.target.value = "";
            }}
          />
          <Tooltip title="Adjuntar factura, comprobante o soporte (PDF/Imagen)">
            <span>
              <IconButton
                size="small"
                disabled={sending || aiUnavailable}
                onClick={() => fileInputRef.current?.click()}
              >
                <AttachFileIcon fontSize="small" />
              </IconButton>
            </span>
          </Tooltip>
          <TextField
            size="small"
            multiline
            maxRows={4}
            fullWidth
            disabled={sending || aiUnavailable}
            placeholder="Pregunta algo, pide un asiento o arrastra una factura..."
            value={inputText}
            onChange={(e) => setInputText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void handleSend();
              }
            }}
          />
          <Tooltip title="Enviar">
            <span>
              <IconButton
                color="primary"
                disabled={sending || aiUnavailable || (!inputText.trim() && !pendingFile)}
                onClick={() => void handleSend()}
              >
                <SendIcon fontSize="small" />
              </IconButton>
            </span>
          </Tooltip>
        </Stack>
      </Box>
    </Box>
  );

  return (
    <Drawer
      anchor="right"
      variant={isDesktop ? "persistent" : "temporary"}
      open={open}
      onClose={onClose}
      sx={{
        width: isDesktop && open ? COPILOT_DRAWER_WIDTH : 0,
        flexShrink: 0,
        "& .MuiDrawer-paper": {
          width: isDesktop ? COPILOT_DRAWER_WIDTH : "min(100vw, 420px)",
          boxSizing: "border-box",
          borderLeft: "1px solid #E1E8EC"
        }
      }}
    >
      {drawerBody}
    </Drawer>
  );
}
