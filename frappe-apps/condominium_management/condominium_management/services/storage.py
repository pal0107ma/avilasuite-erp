"""Cliente S3 compatible para MinIO (archivos, comprobantes, PDFs y respaldos)."""

from __future__ import annotations

from dataclasses import dataclass
import os
from typing import Any


@dataclass(frozen=True)
class MinioConfig:
    endpoint_url: str
    access_key: str
    secret_key: str
    files_bucket: str = "avilasuite-files"
    backups_bucket: str = "avilasuite-backups"
    region_name: str = "us-east-1"

    @classmethod
    def from_env(cls, overrides: dict[str, str | None] | None = None) -> "MinioConfig":
        ov = overrides or {}
        return cls(
            endpoint_url=(
                ov.get("endpoint_url") or os.environ.get("MINIO_ENDPOINT") or "http://minio:9000"
            ).strip(),
            access_key=(
                ov.get("access_key") or os.environ.get("MINIO_ACCESS_KEY") or ""
            ).strip(),
            secret_key=(
                ov.get("secret_key") or os.environ.get("MINIO_SECRET_KEY") or ""
            ).strip(),
            files_bucket=(
                ov.get("files_bucket")
                or os.environ.get("MINIO_FILES_BUCKET")
                or "avilasuite-files"
            ).strip(),
            backups_bucket=(
                ov.get("backups_bucket")
                or os.environ.get("MINIO_BACKUPS_BUCKET")
                or "avilasuite-backups"
            ).strip(),
            region_name=(
                ov.get("region_name") or os.environ.get("MINIO_REGION") or "us-east-1"
            ).strip(),
        )


class MinioStorageService:
    """Wrapper liviano sobre boto3 S3 con soporte de inyección de cliente para tests."""

    def __init__(self, config: MinioConfig | None = None, s3_client: Any = None) -> None:
        self.config = config or MinioConfig.from_env()
        self._s3_client = s3_client

    def _client(self) -> Any:
        if self._s3_client is not None:
            return self._s3_client

        try:
            import boto3
            from botocore.config import Config as BotoConfig
        except ImportError as exc:
            raise RuntimeError(
                "boto3 no está instalado en el entorno Python de Frappe."
            ) from exc

        self._s3_client = boto3.client(
            "s3",
            endpoint_url=self.config.endpoint_url,
            aws_access_key_id=self.config.access_key,
            aws_secret_access_key=self.config.secret_key,
            region_name=self.config.region_name,
            config=BotoConfig(signature_version="s3v4", s3={"addressing_style": "path"}),
        )
        return self._s3_client

    def bucket_for(self, bucket_kind: str = "files") -> str:
        if bucket_kind == "files":
            return self.config.files_bucket
        if bucket_kind == "backups":
            return self.config.backups_bucket
        raise ValueError(f"Tipo de bucket no soportado: {bucket_kind!r}. Usa 'files' o 'backups'.")

    def upload_bytes(
        self,
        object_key: str,
        payload: bytes,
        content_type: str = "application/octet-stream",
        bucket_kind: str = "files",
    ) -> dict[str, str | int]:
        cleaned_key = object_key.lstrip("/")
        if not cleaned_key:
            raise ValueError("object_key no puede estar vacío.")
        bucket = self.bucket_for(bucket_kind)
        self._client().put_object(
            Bucket=bucket,
            Key=cleaned_key,
            Body=payload,
            ContentType=content_type,
        )
        return {
            "bucket": bucket,
            "key": cleaned_key,
            "size": len(payload),
            "content_type": content_type,
        }

    def get_presigned_url(
        self,
        object_key: str,
        expires_in: int = 900,
        bucket_kind: str = "files",
    ) -> str:
        cleaned_key = object_key.lstrip("/")
        if not cleaned_key:
            raise ValueError("object_key no puede estar vacío.")
        if expires_in <= 0:
            raise ValueError("expires_in debe ser mayor a cero.")
        bucket = self.bucket_for(bucket_kind)
        return str(
            self._client().generate_presigned_url(
                "get_object",
                Params={"Bucket": bucket, "Key": cleaned_key},
                ExpiresIn=expires_in,
            )
        )

    def get_object_bytes(
        self,
        object_key: str,
        bucket_kind: str = "files",
    ) -> tuple[bytes, str]:
        """Descarga los bytes y el Content-Type de un objeto desde MinIO/S3."""
        cleaned_key = object_key.lstrip("/")
        if not cleaned_key:
            raise ValueError("object_key no puede estar vacío.")
        bucket = self.bucket_for(bucket_kind)
        try:
            resp = self._client().get_object(Bucket=bucket, Key=cleaned_key)
        except Exception as exc:
            err_code = getattr(exc, "response", {}).get("Error", {}).get("Code", "")
            if err_code in {"NoSuchKey", "404", "NotFound"}:
                raise FileNotFoundError(f"El archivo '{cleaned_key}' no existe en MinIO.") from exc
            raise
        body = resp["Body"].read()
        content_type = str(resp.get("ContentType") or "application/octet-stream")
        return body, content_type

    def delete_object(self, object_key: str, bucket_kind: str = "files") -> None:
        cleaned_key = object_key.lstrip("/")
        if not cleaned_key:
            raise ValueError("object_key no puede estar vacío.")
        bucket = self.bucket_for(bucket_kind)
        self._client().delete_object(Bucket=bucket, Key=cleaned_key)

    def check_health(self) -> dict[str, Any]:
        """Verifica accesibilidad de los buckets configurados sin lanzar excepción no controlada."""
        try:
            client = self._client()
            client.head_bucket(Bucket=self.config.files_bucket)
            client.head_bucket(Bucket=self.config.backups_bucket)
            return {
                "ok": True,
                "endpoint": self.config.endpoint_url,
                "files_bucket": self.config.files_bucket,
                "backups_bucket": self.config.backups_bucket,
            }
        except Exception as exc:
            return {
                "ok": False,
                "endpoint": self.config.endpoint_url,
                "error": str(exc),
            }
