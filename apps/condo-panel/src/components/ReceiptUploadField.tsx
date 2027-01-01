import { useId, useState } from "react";
import { Box, Button, Chip, Stack, Typography } from "@mui/material";
import AttachFileIcon from "@mui/icons-material/AttachFile";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";

export const MAX_ATTACHMENT_SIZE_BYTES = 10 * 1024 * 1024;
export const ALLOWED_ATTACHMENT_MIME_TYPES = new Set([
  "application/pdf",
  "image/jpeg",
  "image/png",
  "image/webp"
]);
export const ALLOWED_ATTACHMENT_EXTENSIONS = new Set([".pdf", ".jpg", ".jpeg", ".png", ".webp"]);

export function validateAttachmentFile(file: File): string | null {
  if (file.size <= 0) {
    return "El archivo seleccionado está vacío.";
  }
  if (file.size > MAX_ATTACHMENT_SIZE_BYTES) {
    return "El archivo supera el tamaño máximo permitido de 10 MB.";
  }
  const lower = file.name.toLowerCase();
  const dotIdx = lower.lastIndexOf(".");
  const ext = dotIdx >= 0 ? lower.slice(dotIdx) : "";
  if (!ALLOWED_ATTACHMENT_MIME_TYPES.has(file.type) && !ALLOWED_ATTACHMENT_EXTENSIONS.has(ext)) {
    return "Formato no permitido. Usa PDF, JPG, PNG o WEBP (máx. 10 MB).";
  }
  return null;
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

interface ReceiptUploadFieldProps {
  label?: string;
  file: File | null;
  onChange: (file: File | null) => void;
  disabled?: boolean;
}

export function ReceiptUploadField({
  label = "Factura / Comprobante (opcional)",
  file,
  onChange,
  disabled = false
}: ReceiptUploadFieldProps) {
  const inputId = useId();
  const [error, setError] = useState<string | null>(null);

  const handleSelect = (event: React.ChangeEvent<HTMLInputElement>) => {
    const selected = event.target.files?.[0] ?? null;
    event.target.value = "";
    if (!selected) return;
    const validationErr = validateAttachmentFile(selected);
    if (validationErr) {
      setError(validationErr);
      return;
    }
    setError(null);
    onChange(selected);
  };

  return (
    <Box
      sx={{
        p: 1.5,
        border: "1px dashed",
        borderColor: error ? "error.main" : "#C5D4DC",
        borderRadius: 1.5,
        bgcolor: "#F9FBFC"
      }}
    >
      <Stack spacing={1}>
        <Stack
          direction={{ xs: "column", sm: "row" }}
          spacing={1}
          justifyContent="space-between"
          alignItems={{ xs: "flex-start", sm: "center" }}
        >
          <Box>
            <Typography variant="body2" fontWeight={600}>
              {label}
            </Typography>
            <Typography variant="caption" color="text.secondary">
              PDF, JPG, PNG o WEBP · máximo 10 MB
            </Typography>
          </Box>
          <Box>
            <input
              id={inputId}
              type="file"
              accept=".pdf,.jpg,.jpeg,.png,.webp,application/pdf,image/jpeg,image/png,image/webp"
              style={{ display: "none" }}
              disabled={disabled}
              onChange={handleSelect}
            />
            <label htmlFor={inputId}>
              <Button
                component="span"
                size="small"
                variant="outlined"
                startIcon={<AttachFileIcon />}
                disabled={disabled}
              >
                {file ? "Cambiar archivo" : "Seleccionar archivo"}
              </Button>
            </label>
          </Box>
        </Stack>

        {file && (
          <Stack direction="row" spacing={1} alignItems="center">
            <Chip
              size="small"
              color="primary"
              variant="outlined"
              label={`${file.name} (${formatFileSize(file.size)})`}
              onDelete={disabled ? undefined : () => onChange(null)}
              deleteIcon={<DeleteOutlineIcon />}
            />
          </Stack>
        )}

        {error && (
          <Typography variant="caption" color="error">
            {error}
          </Typography>
        )}
      </Stack>
    </Box>
  );
}
