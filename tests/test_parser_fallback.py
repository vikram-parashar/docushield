"""Unit tests for deterministic fallback and line-item arithmetic verification."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from docushield.fallback import apply_deterministic_fallback
from docushield.normalizer import normalize_document_payload


def test_clean_invoice_has_no_discrepancies() -> None:
    raw = json.loads(Path("sample_data/invoices/inv_standard.json").read_text(encoding="utf-8"))
    normalized = normalize_document_payload(raw, source_file_hash="b" * 64)

    result = apply_deterministic_fallback(normalized, confidence_score=0.95)

    assert result.fallback_applied is False
    assert result.discrepancy_flags == []
    assert result.computed_line_items_sum == Decimal("1250.00")
    assert result.reported_total_amount == Decimal("1250.00")
    assert result.abs_difference == Decimal("0.00")


def test_math_mismatch_invoice_flags_discrepancy_and_preserves_total() -> None:
    raw = json.loads(Path("sample_data/invoices/inv_math_mismatch.json").read_text(encoding="utf-8"))
    normalized = normalize_document_payload(raw, source_file_hash="c" * 64)

    result = apply_deterministic_fallback(
        normalized,
        confidence_score=0.92,
        line_item_tolerance=Decimal("0.01"),
    )

    assert "TOTAL_LINE_ITEM_SUM_MISMATCH" in result.discrepancy_flags
    assert result.computed_line_items_sum == Decimal("500.00")
    assert result.reported_total_amount == Decimal("999.00")
    assert result.abs_difference == Decimal("499.00")
    assert result.payload["total_amount"] == 999.0


def test_low_confidence_and_missing_totals_are_flagged() -> None:
    raw = json.loads(Path("sample_data/claims/claim_low_confidence.json").read_text(encoding="utf-8"))
    normalized = normalize_document_payload(raw, source_file_hash="d" * 64)

    result = apply_deterministic_fallback(
        normalized,
        confidence_score=0.42,
        min_confidence_score=0.75,
    )

    assert "LOW_EXTRACTION_CONFIDENCE" in result.discrepancy_flags
    assert "MISSING_TOTAL_AMOUNT" in result.discrepancy_flags
    assert "MISSING_LINE_TOTAL" in result.discrepancy_flags
