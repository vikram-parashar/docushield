"""Silver and Quarantine dead-letter transformation stage."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from docushield.fallback import apply_deterministic_fallback
from docushield.normalizer import normalize_document_payload
from docushield.parser import DocumentParserAdapter, LocalStructuredParserAdapter
from docushield.schemas import InsuranceClaimRecord, InvoiceRecord, ShippingManifestRecord
from docushield.validator import QuarantineRecord, validate_and_route
from pipelines.bronze import BronzeBatchResult, BronzeRecord


DEFAULT_CONFIG_PATH = Path("config/pipeline_config.yaml")


@dataclass
class SilverQuarantineResult:
    """Outputs of the Silver and Quarantine transformation pass."""

    invoices: list[InvoiceRecord] = field(default_factory=list)
    shipping_manifests: list[ShippingManifestRecord] = field(default_factory=list)
    insurance_claims: list[InsuranceClaimRecord] = field(default_factory=list)
    quarantine: list[QuarantineRecord] = field(default_factory=list)
    parser_invocations: int = 0
    skipped_unchanged_count: int = 0

    @property
    def all_valid_records(self) -> list[InvoiceRecord | ShippingManifestRecord | InsuranceClaimRecord]:
        return [*self.invoices, *self.shipping_manifests, *self.insurance_claims]


def load_extraction_config(config_path: str | Path = DEFAULT_CONFIG_PATH) -> tuple[float, Decimal]:
    """Load min_confidence_score and line_item_tolerance from pipeline_config.yaml."""
    path = Path(config_path)
    if not path.exists():
        return 0.75, Decimal("0.01")

    raw_cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    extraction_cfg = raw_cfg.get("extraction", {}) if isinstance(raw_cfg, dict) else {}
    min_conf = float(extraction_cfg.get("min_confidence_score", 0.75))
    tolerance = Decimal(str(extraction_cfg.get("line_item_tolerance", "0.01")))
    return min_conf, tolerance


def _infer_doc_type_from_path(relative_path: str) -> str | None:
    lowered = relative_path.lower()
    if "invoice" in lowered:
        return "invoice"
    if "manifest" in lowered:
        return "shipping_manifest"
    if "claim" in lowered:
        return "insurance_claim"
    return None


def _process_single_record(
    bronze_rec: BronzeRecord,
    *,
    parser: DocumentParserAdapter,
    min_confidence_score: float,
    line_item_tolerance: Decimal,
) -> tuple[InvoiceRecord | ShippingManifestRecord | InsuranceClaimRecord | None, QuarantineRecord | None]:
    hinted_type = _infer_doc_type_from_path(bronze_rec.relative_path)

    try:
        extraction = parser.parse(
            bronze_rec.raw_bytes,
            source_file_hash=bronze_rec.source_file_hash,
            hinted_doc_type=hinted_type,
        )
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        q_rec = QuarantineRecord(
            source_file_hash=bronze_rec.source_file_hash,
            doc_id=None,
            doc_type=hinted_type,
            confidence_score=0.0,
            quarantine_reasons=["PARSE_ERROR"],
            payload={"raw_preview": bronze_rec.raw_bytes[:500].decode("utf-8", errors="replace")},
            diagnostics={"error": str(exc), "source_file_path": bronze_rec.source_file_path},
        )
        return None, q_rec

    normalized = normalize_document_payload(
        extraction.extracted_payload,
        source_file_hash=bronze_rec.source_file_hash,
        default_ingestion_date=bronze_rec.ingestion_date,
    )
    normalized.setdefault("ingestion_date", bronze_rec.ingestion_date)

    fallback = apply_deterministic_fallback(
        normalized,
        confidence_score=extraction.confidence_score,
        min_confidence_score=min_confidence_score,
        line_item_tolerance=line_item_tolerance,
    )

    decision = validate_and_route(
        fallback.payload,
        source_file_hash=bronze_rec.source_file_hash,
        confidence_score=extraction.confidence_score,
        min_confidence_score=min_confidence_score,
        fallback_result=fallback,
    )

    if decision.is_valid and decision.valid_record is not None:
        return decision.valid_record, None

    return None, decision.quarantine_record


def run_silver_and_quarantine(
    bronze_batch: BronzeBatchResult,
    *,
    parser: DocumentParserAdapter | None = None,
    config_path: str | Path = DEFAULT_CONFIG_PATH,
) -> SilverQuarantineResult:
    """Process only new/changed Bronze records into typed Silver tables and Quarantine."""
    active_parser: DocumentParserAdapter = parser or LocalStructuredParserAdapter()
    min_confidence, tolerance = load_extraction_config(config_path)

    result = SilverQuarantineResult(
        skipped_unchanged_count=len(bronze_batch.skipped_unchanged)
    )

    for bronze_rec in bronze_batch.records_to_extract:
        result.parser_invocations += 1
        valid_rec, q_rec = _process_single_record(
            bronze_rec,
            parser=active_parser,
            min_confidence_score=min_confidence,
            line_item_tolerance=tolerance,
        )

        if valid_rec is not None:
            if isinstance(valid_rec, InvoiceRecord):
                result.invoices.append(valid_rec)
            elif isinstance(valid_rec, ShippingManifestRecord):
                result.shipping_manifests.append(valid_rec)
            elif isinstance(valid_rec, InsuranceClaimRecord):
                result.insurance_claims.append(valid_rec)
        elif q_rec is not None:
            result.quarantine.append(q_rec)

    return result


def build_silver_and_quarantine_sql(
    *,
    bronze_table: str,
    silver_invoices_table: str,
    silver_manifests_table: str,
    silver_claims_table: str,
    quarantine_table: str,
) -> dict[str, str]:
    """Return declarative SQL templates for Silver tables and Quarantine dead-letter table."""
    base_cte = f"""
WITH parsed AS (
  SELECT
    source_file_hash,
    ingestion_date,
    source_file_path,
    ai_parse_document(raw_bytes) AS parsed_doc
  FROM STREAM({bronze_table})
)
""".strip()

    return {
        "silver_invoices": f"{base_cte}\nCREATE OR REFRESH STREAMING TABLE {silver_invoices_table} AS SELECT * FROM parsed WHERE false;",
        "silver_manifests": f"{base_cte}\nCREATE OR REFRESH STREAMING TABLE {silver_manifests_table} AS SELECT * FROM parsed WHERE false;",
        "silver_claims": f"{base_cte}\nCREATE OR REFRESH STREAMING TABLE {silver_claims_table} AS SELECT * FROM parsed WHERE false;",
        "quarantine_dead_letter": f"""
CREATE OR REFRESH STREAMING TABLE IF NOT EXISTS {quarantine_table} (
  source_file_hash STRING,
  doc_id STRING,
  doc_type STRING,
  confidence_score DOUBLE,
  quarantine_reason STRING,
  payload_json STRING,
  diagnostics_json STRING,
  quarantined_at TIMESTAMP
)
""".strip(),
    }
