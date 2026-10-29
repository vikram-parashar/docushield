"""Multimodal parser contract supporting AI_PARSE_DOCUMENT and local adapters."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from docushield.hashing import compute_bytes_hash
from docushield.normalizer import normalize_document_payload


@dataclass(frozen=True)
class ExtractionResult:
    """Uniform extraction output returned by any parser adapter."""

    source_file_hash: str
    doc_type: str | None
    confidence_score: float
    extracted_payload: dict[str, Any]
    adapter_name: str
    raw_response: dict[str, Any] = field(default_factory=dict)


class DocumentParserAdapter(Protocol):
    """Protocol implemented by local/mock and AI_PARSE_DOCUMENT adapters."""

    def parse(
        self,
        raw_bytes: bytes,
        *,
        source_file_hash: str | None = None,
        hinted_doc_type: str | None = None,
    ) -> ExtractionResult:
        """Parse raw document bytes into a structured ExtractionResult."""
        ...


class LocalStructuredParserAdapter:
    """Offline parser adapter for structured JSON/text fixtures and deterministic testing."""

    def __init__(self, default_confidence: float = 0.95, low_confidence_floor: float = 0.40) -> None:
        self.default_confidence = default_confidence
        self.low_confidence_floor = low_confidence_floor

    def parse(
        self,
        raw_bytes: bytes,
        *,
        source_file_hash: str | None = None,
        hinted_doc_type: str | None = None,
    ) -> ExtractionResult:
        file_hash = source_file_hash or compute_bytes_hash(raw_bytes)
        decoded = raw_bytes.decode("utf-8", errors="replace").strip()

        import json

        parsed_raw = json.loads(decoded)
        normalized = normalize_document_payload(parsed_raw, source_file_hash=file_hash)

        doc_type = normalized.get("doc_type") or hinted_doc_type
        confidence = parsed_raw.get("extraction_confidence_hint")
        if confidence is None:
            confidence = self.default_confidence
        else:
            confidence = float(confidence)

        confidence = max(0.0, min(1.0, confidence))
        if doc_type is None or not normalized.get("entity_id"):
            confidence = min(confidence, self.low_confidence_floor)

        return ExtractionResult(
            source_file_hash=file_hash,
            doc_type=doc_type,
            confidence_score=confidence,
            extracted_payload=normalized,
            adapter_name="local_structured_parser",
            raw_response={"source": "local_bytes", "keys_seen": sorted(parsed_raw.keys())},
        )


class AiParseDocumentAdapter:
    """Adapter contract for Databricks SQL AI_PARSE_DOCUMENT multimodal extraction."""

    def __init__(self, sql_executor: Any | None = None, default_confidence: float = 0.90) -> None:
        self.sql_executor = sql_executor
        self.default_confidence = default_confidence

    @staticmethod
    def build_sql_query(file_path_or_col: str = "content") -> str:
        """Return a canonical Databricks AI_PARSE_DOCUMENT SQL expression."""
        return f"SELECT ai_parse_document({file_path_or_col}) AS parsed_document"

    def parse(
        self,
        raw_bytes: bytes,
        *,
        source_file_hash: str | None = None,
        hinted_doc_type: str | None = None,
    ) -> ExtractionResult:
        file_hash = source_file_hash or compute_bytes_hash(raw_bytes)
        sql_query = self.build_sql_query("raw_bytes")

        if self.sql_executor is None:
            # Offline contract mode: delegate structured decoding while stamping AI_PARSE_DOCUMENT contract metadata.
            fallback_adapter = LocalStructuredParserAdapter(default_confidence=self.default_confidence)
            base_result = fallback_adapter.parse(
                raw_bytes,
                source_file_hash=file_hash,
                hinted_doc_type=hinted_doc_type,
            )
            return ExtractionResult(
                source_file_hash=file_hash,
                doc_type=base_result.doc_type,
                confidence_score=base_result.confidence_score,
                extracted_payload=base_result.extracted_payload,
                adapter_name="ai_parse_document_contract",
                raw_response={"sql_contract": sql_query, "mode": "offline_contract"},
            )

        executor_output: dict[str, Any] = self.sql_executor(sql_query, raw_bytes)
        payload = normalize_document_payload(
            executor_output.get("parsed_payload", {}),
            source_file_hash=file_hash,
        )
        confidence = float(executor_output.get("confidence_score", self.default_confidence))
        doc_type = payload.get("doc_type") or hinted_doc_type

        return ExtractionResult(
            source_file_hash=file_hash,
            doc_type=doc_type,
            confidence_score=max(0.0, min(1.0, confidence)),
            extracted_payload=payload,
            adapter_name="ai_parse_document_sql",
            raw_response={"sql_contract": sql_query, "executor_meta": executor_output.get("meta", {})},
        )
