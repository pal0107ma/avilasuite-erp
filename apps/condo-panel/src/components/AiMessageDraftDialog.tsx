import { useEffect, useState } from "react";
import {
  Alert,
  Box,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  MenuItem,
  Stack,
  TextField,
  Typography
} from "@mui/material";
import AutoAwesomeIcon from "@mui/icons-material/AutoAwesome";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import WhatsAppIcon from "@mui/icons-material/WhatsApp";
import { condoApi } from "../api/condoApi";
import { useCondo } from "../context/CondoContext";
import type { AiMessageDraftResponse } from "../types/condo";
import { useNotify } from "./NotificationContext";

export type AiMessageDraftTarget =
  | {
      mode: "delinquency";
      unitCode: string;
      ownerName?: string;
      outstandingUsd?: string;
    }
  | {
      mode: "announcement";
    };

interface AiMessageDraftDialogProps {
  target: AiMessageDraftTarget | null;
  onClose: () => void;
}

export function AiMessageDraftDialog({ target, onClose }: AiMessageDraftDialogProps) {
  const { notify } = useNotify();
  const { refreshAiStatus } = useCondo();

  const [channel, setChannel] = useState<"whatsapp" | "email">("whatsapp");
  const [tone, setTone] = useState<"cordial" | "formal" | "firme" | "informativo" | "urgente">("cordial");
  const [customNotes, setCustomNotes] = useState("");
  const [topic, setTopic] = useState("");
  const [details, setDetails] = useState("");
  const [eventDate, setEventDate] = useState("");

  const [loading, setLoading] = useState(false);
  const [draft, setDraft] = useState<AiMessageDraftResponse | null>(null);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");

  useEffect(() => {
    if (!target) return;
    setChannel("whatsapp");
    setTone(target.mode === "delinquency" ? "cordial" : "informativo");
    setCustomNotes("");
    setTopic("");
    setDetails("");
    setEventDate("");
    setDraft(null);
    setSubject("");
    setBody("");
  }, [target]);

  if (!target) return null;

  const handleGenerate = async () => {
    if (target.mode === "announcement" && topic.trim().length < 3) {
      notify("Indica el tema del comunicado (mínimo 3 caracteres).", "warning");
      return;
    }
    setLoading(true);
    try {
      const res =
        target.mode === "delinquency"
          ? await condoApi.aiDraftDelinquencyMessage({
              unit_code: target.unitCode,
              channel,
              tone: tone === "formal" || tone === "firme" ? tone : "cordial",
              custom_notes: customNotes.trim()
            })
          : await condoApi.aiDraftAnnouncement({
              topic: topic.trim(),
              details: details.trim(),
              channel,
              tone:
                tone === "urgente" || tone === "formal" || tone === "cordial"
                  ? tone
                  : "informativo",
              event_date: eventDate || undefined
            });
      setDraft(res);
      setSubject(res.subject || "");
      setBody(res.body || "");
      void refreshAiStatus();
    } finally {
      setLoading(false);
    }
  };

  const handleCopy = async () => {
    const text = channel === "email" && subject.trim() ? `Asunto: ${subject.trim()}\n\n${body}` : body;
    if (!text.trim()) return;
    try {
      await navigator.clipboard.writeText(text);
      notify("Mensaje copiado al portapapeles.", "success");
    } catch {
      notify("No se pudo copiar automáticamente; selecciona y copia el texto manualmente.", "warning");
    }
  };

  const handleOpenWhatsApp = () => {
    if (!body.trim()) return;
    const phone = draft?.whatsapp_phone || "";
    const encoded = encodeURIComponent(body);
    const url = phone ? `https://wa.me/${phone}?text=${encoded}` : `https://wa.me/?text=${encoded}`;
    window.open(url, "_blank", "noopener,noreferrer");
  };

  return (
    <Dialog open={Boolean(target)} onClose={loading ? undefined : onClose} maxWidth="sm" fullWidth>
      <DialogTitle>
        <Stack direction="row" spacing={1} alignItems="center">
          <AutoAwesomeIcon color="primary" fontSize="small" />
          <Typography variant="h6" fontWeight={700}>
            {target.mode === "delinquency"
              ? `Recordatorio IA — Unidad ${target.unitCode}`
              : "Redactar Comunicado IA"}
          </Typography>
        </Stack>
      </DialogTitle>
      <DialogContent dividers>
        <Stack spacing={2}>
          {target.mode === "delinquency" && (
            <Alert severity="info" variant="outlined">
              Unidad <strong>{target.unitCode}</strong>
              {target.ownerName ? ` · ${target.ownerName}` : ""}
              {target.outstandingUsd ? ` · Saldo pendiente: $${target.outstandingUsd}` : ""}. La IA
              inyectará los avisos abiertos y cuentas de pago activas del condominio sin enviar
              ningún mensaje automáticamente.
            </Alert>
          )}

          <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
            <TextField
              select
              size="small"
              label="Canal"
              value={channel}
              onChange={(e) => setChannel(e.target.value as "whatsapp" | "email")}
              fullWidth
            >
              <MenuItem value="whatsapp">WhatsApp</MenuItem>
              <MenuItem value="email">Correo electrónico</MenuItem>
            </TextField>

            <TextField
              select
              size="small"
              label="Tono"
              value={tone}
              onChange={(e) =>
                setTone(e.target.value as "cordial" | "formal" | "firme" | "informativo" | "urgente")
              }
              fullWidth
            >
              {target.mode === "delinquency" ? (
                [
                  <MenuItem key="cordial" value="cordial">
                    Cordial / Amigable
                  </MenuItem>,
                  <MenuItem key="formal" value="formal">
                    Formal / Administrativo
                  </MenuItem>,
                  <MenuItem key="firme" value="firme">
                    Firme / Último aviso
                  </MenuItem>
                ]
              ) : (
                [
                  <MenuItem key="informativo" value="informativo">
                    Informativo
                  </MenuItem>,
                  <MenuItem key="urgente" value="urgente">
                    Urgente
                  </MenuItem>,
                  <MenuItem key="formal" value="formal">
                    Formal (Asamblea / LPH)
                  </MenuItem>,
                  <MenuItem key="cordial" value="cordial">
                    Cordial / Cercano
                  </MenuItem>
                ]
              )}
            </TextField>
          </Stack>

          {target.mode === "delinquency" ? (
            <TextField
              size="small"
              label="Instrucción adicional (opcional)"
              placeholder="Ej. Mencionar que pueden acordar un plan de pago esta semana."
              value={customNotes}
              onChange={(e) => setCustomNotes(e.target.value)}
              fullWidth
            />
          ) : (
            <>
              <TextField
                size="small"
                label="Tema del comunicado"
                placeholder="Ej. Mantenimiento preventivo de ascensores / Corte programado de agua"
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                required
                fullWidth
              />
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                <TextField
                  size="small"
                  label="Fecha del evento (opcional)"
                  type="date"
                  InputLabelProps={{ shrink: true }}
                  value={eventDate}
                  onChange={(e) => setEventDate(e.target.value)}
                  sx={{ minWidth: 190 }}
                />
                <TextField
                  size="small"
                  label="Detalles clave (horarios, recomendaciones, etc.)"
                  value={details}
                  onChange={(e) => setDetails(e.target.value)}
                  fullWidth
                />
              </Stack>
            </>
          )}

          <Box>
            <Button
              variant="contained"
              startIcon={loading ? <CircularProgress size={16} color="inherit" /> : <AutoAwesomeIcon />}
              disabled={loading}
              onClick={() => void handleGenerate()}
            >
              {loading ? "Redactando..." : draft ? "Regenerar borrador" : "Generar borrador con IA"}
            </Button>
          </Box>

          {draft && (
            <>
              <Divider />
              {draft.recipient_name && (
                <Typography variant="caption" color="text.secondary">
                  Destinatario: <strong>{draft.recipient_name}</strong>
                  {draft.recipient_phone ? ` · Tel: ${draft.recipient_phone}` : ""}
                  {draft.recipient_email ? ` · Email: ${draft.recipient_email}` : ""}
                </Typography>
              )}
              {channel === "email" && (
                <TextField
                  size="small"
                  label="Asunto (editable)"
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                  fullWidth
                />
              )}
              <TextField
                label="Borrador del mensaje (editable antes de copiar)"
                multiline
                minRows={7}
                value={body}
                onChange={(e) => setBody(e.target.value)}
                fullWidth
              />
              <Stack direction="row" spacing={1.5} flexWrap="wrap" useFlexGap>
                <Button variant="outlined" startIcon={<ContentCopyIcon />} onClick={() => void handleCopy()}>
                  Copiar mensaje
                </Button>
                {channel === "whatsapp" && (
                  <Button
                    variant="contained"
                    color="success"
                    startIcon={<WhatsAppIcon />}
                    onClick={handleOpenWhatsApp}
                  >
                    Abrir en WhatsApp
                  </Button>
                )}
              </Stack>
            </>
          )}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={loading}>
          Cerrar
        </Button>
      </DialogActions>
    </Dialog>
  );
}
