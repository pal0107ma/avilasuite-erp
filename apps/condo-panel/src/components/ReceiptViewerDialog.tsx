import { useEffect, useId, useState } from "react";
import {
  Alert,
  Box,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Stack,
  Typography
} from "@mui/material";
import CloudUploadIcon from "@mui/icons-material/CloudUpload";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import DownloadIcon from "@mui/icons-material/Download";
import OpenInNewIcon from "@mui/icons-material/OpenInNew";
import { condoApi } from "../api/condoApi";
import type { AttachmentCategory, AttachmentDoctype } from "../types/condo";
import { useNotify } from "./NotificationContext";
import { validateAttachmentFile } from "./ReceiptUploadField";

export interface ReceiptViewerTarget {
  doctype: AttachmentDoctype;
  docname: string;
  category: AttachmentCategory;
  title: string;
  subtitle?: string;
  s3Key?: string;
}

interface ReceiptViewerDialogProps {
  target: ReceiptViewerTarget | null;
  onClose: () => void;
  onUpdated: () => Promise<void> | void;
}

export function ReceiptViewerDialog({ target, onClose, onUpdated }: ReceiptViewerDialogProps) {
  const { notify } = useNotify();
  const inputId = useId();
  const [currentKey, setCurrentKey] = useState<string>("");
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [contentType, setContentType] = useState<string>("");
  const [filename, setFilename] = useState<string>("comprobante");
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    setCurrentKey(target?.s3Key || "");
    setLoadError(null);
  }, [target]);

  useEffect(() => {
    if (!target || !currentKey) {
      setBlobUrl(null);
      setContentType("");
      return;
    }

    let cancelled = false;
    let createdUrl: string | null = null;
    setLoading(true);
    setLoadError(null);

    void condoApi
      .downloadAttachmentBlob(currentKey, false)
      .then(({ blob, contentType: ctype, filename: fname }) => {
        if (cancelled) return;
        createdUrl = URL.createObjectURL(blob);
        setBlobUrl(createdUrl);
        setContentType(ctype);
        setFilename(fname);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        const msg = err instanceof Error ? err.message : "No se pudo cargar el comprobante.";
        setLoadError(msg);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
      if (createdUrl) {
        URL.revokeObjectURL(createdUrl);
      }
    };
  }, [target, currentKey]);

  const handleFileChange = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0] ?? null;
    event.target.value = "";
    if (!file || !target) return;

    const validationErr = validateAttachmentFile(file);
    if (validationErr) {
      notify(validationErr, "warning");
      return;
    }

    setUploading(true);
    try {
      const res = await condoApi.uploadAttachment(file, target.category, {
        doctype: target.doctype,
        docname: target.docname
      });
      setCurrentKey(res.s3_key);
      notify("Comprobante cargado y vinculado correctamente.", "success");
      await onUpdated();
    } finally {
      setUploading(false);
    }
  };

  const handleDownload = () => {
    if (!blobUrl) return;
    const anchor = document.createElement("a");
    anchor.href = blobUrl;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
  };

  const handleOpenNewTab = () => {
    if (!blobUrl) return;
    window.open(blobUrl, "_blank", "noopener,noreferrer");
  };

  const handleDelete = async () => {
    if (!target || !currentKey) return;
    if (!window.confirm("¿Deseas quitar este comprobante del documento?")) return;

    setRemoving(true);
    try {
      await condoApi.deleteDocumentAttachment(target.doctype, target.docname);
      setCurrentKey("");
      setBlobUrl(null);
      notify("Comprobante retirado del documento.", "info");
      await onUpdated();
    } finally {
      setRemoving(false);
    }
  };

  const isPdf = contentType.includes("pdf") || filename.toLowerCase().endsWith(".pdf");
  const isImage = contentType.startsWith("image/");

  return (
    <Dialog open={Boolean(target)} onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>
        <Stack spacing={0.25}>
          <Typography variant="h6" fontWeight={700}>
            {target?.title || "Comprobante"}
          </Typography>
          {target?.subtitle && (
            <Typography variant="caption" color="text.secondary">
              {target.subtitle}
            </Typography>
          )}
        </Stack>
      </DialogTitle>
      <DialogContent dividers>
        <Stack spacing={2}>
          <Stack
            direction={{ xs: "column", sm: "row" }}
            spacing={1}
            justifyContent="space-between"
            alignItems={{ xs: "stretch", sm: "center" }}
          >
            <Box>
              <input
                id={inputId}
                type="file"
                accept=".pdf,.jpg,.jpeg,.png,.webp,application/pdf,image/jpeg,image/png,image/webp"
                style={{ display: "none" }}
                disabled={uploading || removing}
                onChange={(e) => void handleFileChange(e)}
              />
              <label htmlFor={inputId}>
                <Button
                  component="span"
                  size="small"
                  variant="contained"
                  startIcon={
                    uploading ? <CircularProgress size={16} color="inherit" /> : <CloudUploadIcon />
                  }
                  disabled={uploading || removing}
                >
                  {uploading
                    ? "Subiendo..."
                    : currentKey
                      ? "Reemplazar archivo"
                      : "Adjuntar factura / comprobante"}
                </Button>
              </label>
            </Box>

            {currentKey && (
              <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
                <Button
                  size="small"
                  variant="outlined"
                  startIcon={<DownloadIcon />}
                  disabled={!blobUrl || loading}
                  onClick={handleDownload}
                >
                  Descargar
                </Button>
                <Button
                  size="small"
                  variant="outlined"
                  startIcon={<OpenInNewIcon />}
                  disabled={!blobUrl || loading}
                  onClick={handleOpenNewTab}
                >
                  Abrir
                </Button>
                <Button
                  size="small"
                  color="error"
                  variant="outlined"
                  startIcon={<DeleteOutlineIcon />}
                  disabled={uploading || removing}
                  onClick={() => void handleDelete()}
                >
                  Quitar
                </Button>
              </Stack>
            )}
          </Stack>

          {!currentKey && (
            <Box
              sx={{
                py: 6,
                px: 3,
                textAlign: "center",
                border: "1px dashed #C5D4DC",
                borderRadius: 2,
                bgcolor: "#F9FBFC"
              }}
            >
              <Typography variant="body1" fontWeight={600}>
                Este registro aún no tiene soporte adjunto
              </Typography>
              <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
                Sube una factura o comprobante en formato PDF, JPG, PNG o WEBP (hasta 10 MB).
              </Typography>
            </Box>
          )}

          {currentKey && loading && (
            <Stack alignItems="center" justifyContent="center" sx={{ py: 8 }} spacing={1.5}>
              <CircularProgress />
              <Typography variant="body2" color="text.secondary">
                Cargando vista previa desde MinIO...
              </Typography>
            </Stack>
          )}

          {currentKey && loadError && <Alert severity="error">{loadError}</Alert>}

          {currentKey && !loading && !loadError && blobUrl && (
            <Box
              sx={{
                border: "1px solid #E1E8EC",
                borderRadius: 1.5,
                overflow: "hidden",
                bgcolor: "#F4F7F9",
                display: "flex",
                justifyContent: "center",
                alignItems: "center",
                minHeight: 360
              }}
            >
              {isPdf ? (
                <iframe
                  title={`Vista previa ${filename}`}
                  src={blobUrl}
                  style={{ width: "100%", height: "68vh", border: 0 }}
                />
              ) : isImage ? (
                <Box
                  component="img"
                  src={blobUrl}
                  alt={filename}
                  sx={{
                    maxWidth: "100%",
                    maxHeight: "68vh",
                    objectFit: "contain",
                    display: "block"
                  }}
                />
              ) : (
                <Typography variant="body2" color="text.secondary" sx={{ p: 4 }}>
                  Vista previa no disponible para este tipo de archivo. Usa el botón Descargar.
                </Typography>
              )}
            </Box>
          )}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cerrar</Button>
      </DialogActions>
    </Dialog>
  );
}
