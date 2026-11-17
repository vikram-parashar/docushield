"""Unit tests for quarantine / dead-letter routing and validation rules."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from docushield.fallback import apply_deterministic_fallback
from docushield.normalizer import normalize_document_payload
from docushield.schemas import InvoiceRecord
from docushield.validator import validate_and_route

SAMPLE_HASH = "e" * 64


def test_clean_invoice_routes_to_valid() -> None:
    raw = json.loads(Path("sample_data/invoices/inv_standard.json").read_text(encoding="utf-8"))
    normalized = normalize_document_payload(raw, source_file_hash=SAMPLE_HASH)
    fb = apply_deterministic_fallback(normalized, confidence_score=0.96)

    decision = validate_and_route(
        fb.payload,
        source_file_hash=SAMPLE_HASH,
        confidence_score=0.96,
        fallback_result=fb,
    )

    assert decision.is_valid is True
    assert isinstance(decision.valid_record, InvoiceRecord)
    assert decision.quarantine_record is None


def test_math_mismatch_invoice_routes_to_quarantine_with_reason() -> None:
    raw = json.loads(Path("sample_data/invoices/inv_math_mismatch.json").read_text(encoding="utf-8"))
    normalized = normalize_document_payload(raw, source_file_hash=SAMPLE_HASH)
    fb = apply_deterministic_fallback(
        normalized,
        confidence_score=0.90,
        line_item_tolerance=Decimal("0.01"),
    )

    decision = validate_and_route(
        fb.payload,
        source_file_hash=SAMPLE_HASH,
        confidence_score=0.90,
        fallback_result=fb,
    )

    assert decision.is_valid is False
    assert decision.valid_record is None
    assert decision.quarantine_record is not None
    assert decision.quarantine_record.source_file_hash == SAMPLE_HASH
    assert "TOTAL_LINE_ITEM_SUM_MISMATCH" in decision.quarantine_record.quarantine_reasons
    assert decision.quarantine_record.quarantine_reason != ""


def test_low_confidence_incomplete_claim_routes_to_quarantine() -> None:
    raw = json.loads(Path("sample_data/claims/claim_low_confidence.json").read_text(encoding="utf-8"))
    normalized = normalize_document_payload(raw, source_file_hash=SAMPLE_HASH)
    fb = apply_deterministic_fallback(
        normalized,
        confidence_score=0.42,
        min_confidence_score=0.75,
    )

    decision = validate_and_route(
        fb.payload,
        source_file_hash=SAMPLE_HASH,
        confidence_score=0.42,
        min_confidence_score=0.75,
        fallback_result=fb,
    )

    assert decision.is_valid is False
    assert decision.quarantine_record is not None
    assert "LOW_EXTRACTION_CONFIDENCE" in decision.quarantine_record.quarantine_reasons
    assert "SCHEMA_VALIDATION_FAILED" in decision.quarantine_record.quarantine_reasons
