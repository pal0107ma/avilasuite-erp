from __future__ import annotations

import os
import unittest
from unittest.mock import MagicMock, patch

from condominium_management.services.storage import MinioConfig, MinioStorageService


class TestMinioStorageService(unittest.TestCase):
    def test_config_reads_env_and_overrides(self) -> None:
        with patch.dict(
            os.environ,
            {
                "MINIO_ENDPOINT": "http://minio:9000",
                "MINIO_ACCESS_KEY": "avilasuite",
                "MINIO_SECRET_KEY": "secret-test",
                "MINIO_FILES_BUCKET": "custom-files",
                "MINIO_BACKUPS_BUCKET": "custom-backups",
            },
            clear=False,
        ):
            cfg = MinioConfig.from_env({"files_bucket": "override-files"})
            self.assertEqual(cfg.endpoint_url, "http://minio:9000")
            self.assertEqual(cfg.access_key, "avilasuite")
            self.assertEqual(cfg.files_bucket, "override-files")
            self.assertEqual(cfg.backups_bucket, "custom-backups")

    def test_upload_presign_delete_and_health(self) -> None:
        mock_s3 = MagicMock()
        mock_s3.generate_presigned_url.return_value = "http://minio:9000/avilasuite-files/receipts/f1.pdf?sig=1"

        service = MinioStorageService(
            config=MinioConfig(
                endpoint_url="http://minio:9000",
                access_key="avilasuite",
                secret_key="secret",
            ),
            s3_client=mock_s3,
        )

        uploaded = service.upload_bytes("/receipts/f1.pdf", b"%PDF-1.4", "application/pdf", "files")
        self.assertEqual(uploaded["bucket"], "avilasuite-files")
        self.assertEqual(uploaded["key"], "receipts/f1.pdf")
        self.assertEqual(uploaded["size"], 8)
        mock_s3.put_object.assert_called_once_with(
            Bucket="avilasuite-files",
            Key="receipts/f1.pdf",
            Body=b"%PDF-1.4",
            ContentType="application/pdf",
        )

        url = service.get_presigned_url("receipts/f1.pdf", expires_in=300, bucket_kind="files")
        self.assertIn("avilasuite-files/receipts/f1.pdf", url)

        mock_body = MagicMock()
        mock_body.read.return_value = b"%PDF-1.4"
        mock_s3.get_object.return_value = {"Body": mock_body, "ContentType": "application/pdf"}
        raw, ctype = service.get_object_bytes("receipts/f1.pdf", bucket_kind="files")
        self.assertEqual(raw, b"%PDF-1.4")
        self.assertEqual(ctype, "application/pdf")

        service.delete_object("backups/2026-12.sql.gz", bucket_kind="backups")
        mock_s3.delete_object.assert_called_once_with(
            Bucket="avilasuite-backups",
            Key="backups/2026-12.sql.gz",
        )

        health_ok = service.check_health()
        self.assertTrue(health_ok["ok"])
        self.assertEqual(mock_s3.head_bucket.call_count, 2)

        mock_s3.head_bucket.side_effect = RuntimeError("connection refused")
        health_fail = service.check_health()
        self.assertFalse(health_fail["ok"])
        self.assertIn("connection refused", health_fail["error"])

    def test_invalid_bucket_and_empty_key_rejected(self) -> None:
        service = MinioStorageService(
            config=MinioConfig("http://minio:9000", "u", "p"),
            s3_client=MagicMock(),
        )
        with self.assertRaises(ValueError):
            service.bucket_for("unknown")
        with self.assertRaises(ValueError):
            service.upload_bytes("///", b"x")


if __name__ == "__main__":
    unittest.main()
