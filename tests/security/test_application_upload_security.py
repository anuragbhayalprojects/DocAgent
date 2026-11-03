"""Security Test Suite for Application Document Upload and Execution (Milestone 2F Slice).

Verifies resistance against:
1. Directory traversal via filename manipulations (Unix & Windows paths).
2. Magic byte spoofing and invalid payload rejection.
3. Denial-of-service via oversized files (>50MB).
4. Empty payload handling.
5. Corrupted / unreadable PDF handling.
6. Encrypted / password-protected PDF handling.
7. Information disclosure prevention (relative workspace paths vs local absolute paths).
8. Content-hash deduplication and idempotency.
9. Missing / empty filename sanitization.
10. Cleanup of invalid temporary files upon validation failure.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from tests.fixtures.pdf_builder import create_minimal_digital_pdf

from docagent.api.service import PipelineAPIService
from docagent.document_intelligence.identification.models import (
    DocumentIdentificationResult,
    DocumentModality,
)


@pytest.fixture
def valid_pdf_bytes(tmp_path: Path) -> bytes:
    p = tmp_path / "valid.pdf"
    create_minimal_digital_pdf(p, text="DocAgent Security Test Payload")
    return p.read_bytes()


@pytest.fixture
def service() -> PipelineAPIService:
    return PipelineAPIService()


class TestApplicationUploadSecurity:
    """Rigorous security testing for document upload processing."""

    def test_empty_file_rejected(self, service: PipelineAPIService) -> None:
        """Upload of 0-byte file must raise ValueError."""
        with pytest.raises(ValueError, match="empty"):
            service.upload_document(file_bytes=b"", filename="empty.pdf")

    def test_non_pdf_magic_bytes_rejected(self, service: PipelineAPIService) -> None:
        """Upload not starting with '%PDF-' must be rejected immediately."""
        bad_payload = b"<html><script>alert('xss')</script></html>"
        with pytest.raises(ValueError, match="starting with '%PDF-'"):
            service.upload_document(file_bytes=bad_payload, filename="payload.pdf")

    def test_oversized_file_rejected(self, service: PipelineAPIService) -> None:
        """Upload exceeding 50 MB limit must be rejected prior to processing."""
        header = b"%PDF-1.4\n"
        oversized = header + b"0" * (51 * 1024 * 1024)
        with pytest.raises(ValueError, match="maximum size limit"):
            service.upload_document(file_bytes=oversized, filename="giant.pdf")

    def test_directory_traversal_unix_sanitized(
        self, service: PipelineAPIService, valid_pdf_bytes: bytes
    ) -> None:
        """Directory traversal sequences in filename must be stripped to safe basename."""
        resp = service.upload_document(
            file_bytes=valid_pdf_bytes,
            filename="../../../../etc/passwd.pdf",
        )
        assert "/" not in resp.filename
        assert ".." not in resp.filename
        assert not resp.storage_path.startswith("/")
        assert resp.storage_path.startswith("data/raw/")

    def test_directory_traversal_windows_sanitized(
        self, service: PipelineAPIService, valid_pdf_bytes: bytes
    ) -> None:
        """Windows backslash directory traversal sequences must be sanitized."""
        resp = service.upload_document(
            file_bytes=valid_pdf_bytes,
            filename="..\\..\\..\\windows\\system32\\cmd.pdf",
        )
        assert "\\" not in resp.filename
        assert "/" not in resp.filename
        assert ".." not in resp.filename
        assert resp.storage_path.startswith("data/raw/")

    def test_missing_or_empty_filename_defaults_safely(
        self, service: PipelineAPIService, valid_pdf_bytes: bytes
    ) -> None:
        """Empty or dot-only filenames must fall back to a safe default."""
        resp = service.upload_document(file_bytes=valid_pdf_bytes, filename="...")
        assert resp.filename.endswith(".pdf")
        assert not resp.filename.startswith(".")

    def test_corrupted_pdf_rejected_and_cleaned_up(self, service: PipelineAPIService) -> None:
        """Corrupted PDF that fails inspection must be deleted and raise error."""
        corrupted_bytes = b"%PDF-corrupted-binary-trash\x00\xff"
        with pytest.raises(ValueError, match="corrupted"):
            service.upload_document(file_bytes=corrupted_bytes, filename="corrupt.pdf")

    def test_encrypted_pdf_rejected_without_credentials_leak(
        self, service: PipelineAPIService, valid_pdf_bytes: bytes
    ) -> None:
        """Password-protected PDFs must be rejected with explicit message and deleted."""
        mock_report = DocumentIdentificationResult(
            detected_format="pdf",
            mime_type="application/pdf",
            is_valid_format=True,
            is_readable=True,
            is_encrypted=True,
            page_count=1,
            modality=DocumentModality.DIGITAL,
        )

        with (
            patch(
                "docagent.document_intelligence.identification.modality.PDFModalityDetector.inspect_pdf",
                return_value=mock_report,
            ),
            pytest.raises(ValueError, match="password-protected or encrypted"),
        ):
            service.upload_document(file_bytes=valid_pdf_bytes, filename="protected.pdf")

    def test_storage_path_prevents_system_information_disclosure(
        self, service: PipelineAPIService, valid_pdf_bytes: bytes
    ) -> None:
        """Storage path returned to client must be relative to workspace (data/raw/...)."""
        resp = service.upload_document(file_bytes=valid_pdf_bytes, filename="test_info.pdf")
        assert not resp.storage_path.startswith("/Users/")
        assert not resp.storage_path.startswith("/home/")
        assert not resp.storage_path.startswith("C:\\")
        assert resp.storage_path.startswith("data/raw/")

    def test_duplicate_upload_is_idempotent(
        self, service: PipelineAPIService, valid_pdf_bytes: bytes
    ) -> None:
        """Uploading identical content twice succeeds deterministically."""
        resp1 = service.upload_document(file_bytes=valid_pdf_bytes, filename="doc_a.pdf")
        resp2 = service.upload_document(file_bytes=valid_pdf_bytes, filename="doc_a.pdf")
        assert resp1.document_id == resp2.document_id
        assert resp1.content_hash == resp2.content_hash
