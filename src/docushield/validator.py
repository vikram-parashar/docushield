"""Quarantine / dead-letter router and canonical schema validation rules."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydantic import TypeAdapter, ValidationError

from docushield.fallback import FallbackResult
from docushield.schemas import CanonicalDocumentRecord


_CANONICAL_ADAPTER = TypeAdapter(CanonicalDocumentRecord)

# Flags produced by fallback that must route a document to quarantine rather than Silver.
BLOCKING_DISCREPANCY_FLAGS = frozenset(
    {
        "LOW_EXTRACTION_CONFIDENCE",
        "TOTAL_LINE_ITEM_SUM_MISMATCH",
        "LINE_ITEM_QTY_PRICE_MISMATCH",
        "MISSING_LINE_TOTAL",
        "MISSING_LINE_ITEMS",
        "MISSING_TOTAL_AMOUNT",
    }
)


@dataclass
class QuarantineRecord:
    """Dead-letter record for documents failing confidence, math, or schema checks."""

    source_file_hash: str
    doc_id: str | None
    doc_type: str | None
    confidence_score: float
    quarantine_reasons: list[str]
    payload: dict[str, Any]
    diagnostics: dict[str, Any] = field(default_factory=dict)

    @property
    def quarantine_reason(self) -> str:
        """Single semicolon-delimited reason string for tabular/SQL storage."""
        return "; ".join(self.quarantine_reasons)


@dataclass
class ValidationDecision:
    """Routing outcome for a single document."""

    is_valid: bool
    valid_record: CanonicalDocumentRecord | None = None
    quarantine_record: QuarantineRecord | None = None


def validate_and_route(
    payload: dict[str, Any],
    *,
    source_file_hash: str,
    confidence_score: float,
    min_confidence_score: float = 0.75,
    fallback_result: FallbackResult | None = None,
) -> ValidationDecision:
    """Validate canonical schema and fallback checks; route to valid or quarantine."""
    if not isinstance(payload, dict):
        raise TypeError(f"Expected dict payload, got {type(payload).__name__}")
    if not source_file_hash:
        raise ValueError("source_file_hash must be non-empty")

    reasons: list[str] = []
    discrepancy_flags = fallback_result.discrepancy_flags if fallback_result else []

    if confidence_score < min_confidence_score and "LOW_EXTRACTION_CONFIDENCE" not in reasons:
        reasons.append("LOW_EXTRACTION_CONFIDENCE")

    for flag in discrepancy_flags:
        if flag in BLOCKING_DISCREPANCY_FLAGS and flag not in reasons:
            reasons.append(flag)

    enriched_payload = dict(payload)
    enriched_payload.setdefault("source_file_hash", source_file_hash)

    parsed_model: CanonicalDocumentRecord | None = None
    try:
        parsed_model = _CANONICAL_ADAPTER.validate_python(enriched_payload)
    except ValidationError as exc:
        reasons.append("SCHEMA_VALIDATION_FAILED")
        validation_errors = [
            f"{'.'.join(str(loc) for loc in err['loc'])}: {err['msg']}"
            for err in exc.errors()
        ]
    else:
        validation_errors = []

    if reasons:
        doc_id_val = parsed_model.doc_id if parsed_model else enriched_payload.get("doc_id")
        doc_type_val = parsed_model.doc_type if parsed_model else enriched_payload.get("doc_type")
        diagnostics: dict[str, Any] = {
            "discrepancy_flags": list(discrepancy_flags),
            "validation_errors": validation_errors,
            "fallback_applied": fallback_result.fallback_applied if fallback_result else False,
        }
        if fallback_result is not None:
            diagnostics["computed_line_items_sum"] = (
                str(fallback_result.computed_line_items_sum)
                if fallback_result.computed_line_items_sum is not None
                else None
            )
            diagnostics["reported_total_amount"] = (
                str(fallback_result.reported_total_amount)
                if fallback_result.reported_total_amount is not None
                else None
            )
            diagnostics["abs_difference"] = (
                str(fallback_result.abs_difference)
                if fallback_result.abs_difference is not None
                else None
            )

        q_record = QuarantineRecord(
            source_file_hash=source_file_hash,
            doc_id=str(doc_id_val) if doc_id_val is not None else None,
            doc_type=str(doc_type_val) if doc_type_val is not None else None,
            confidence_score=confidence_score,
            quarantine_reasons=reasons,
            payload=enriched_payload,
            diagnostics=diagnostics,
        )
        return ValidationDecision(is_valid=False, valid_record=None, quarantine_record=q_record)

    assert parsed_model is not None
    return ValidationDecision(is_valid=True, valid_record=parsed_model, quarantine_record=None)
