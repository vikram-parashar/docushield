# DocuShield

Schema-drift-resilient multimodal ingestion pipeline for **supplier invoices**, **shipping manifests**, and **insurance claims** built with idempotent content hashing, deterministic fallback checks, dead-letter quarantine routing, and Delta Lake Liquid Clustering.

## Architecture & Resume Signals
* **Idempotency:** SHA-256 content hashing (`src/docushield/hashing.py`) and checkpoint state (`src/pipelines/bronze.py`) skip unchanged files across retries so duplicate drops never re-trigger extraction.
* **Schema-Drift Resilience:** Alias and line-item normalization (`src/docushield/normalizer.py`) maps shifting field names into canonical Pydantic v2 schemas (`src/docushield/schemas.py`) without mutating raw source payloads.
* **Cost-Controlled Multimodal Extraction & Deterministic Fallback:** Parser contract (`src/docushield/parser.py`) supports `AI_PARSE_DOCUMENT` and local adapters only for new/changed hashes, paired with deterministic line-item arithmetic checks (`src/docushield/fallback.py`).
* **Dead-Letter Quarantine:** Validation routing (`src/docushield/validator.py`) sends low-confidence, math-mismatched, or schema-invalid documents to quarantine with explicit `quarantine_reason` codes instead of silently dropping totals or corrupting analytics.
* **Liquid Clustering:** Gold tables (`src/pipelines/gold.py`) configure `CLUSTER BY (ingestion_date, entity_id)` from `config/pipeline_config.yaml` to avoid static partition skew while keeping time + entity lookups fast.

## Quick Start (with `uv`)
```bash
uv sync
uv run pytest
