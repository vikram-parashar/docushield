# DocuShield

Schema-drift-resilient multimodal ingestion pipeline for **supplier invoices**, **shipping manifests**, and **insurance claims** built with idempotent content hashing, deterministic fallback checks, dead-letter quarantine routing, and Delta Lake Liquid Clustering.

## Core Design Goals
* **Idempotency:** SHA-256 content hashing and checkpoint tracking skip unchanged files across retries.
* **Schema Drift Resilience:** Alias normalization and canonical Pydantic contracts absorb shifting field names and layouts.
* **Cost-Controlled Extraction:** Multimodal extraction runs only on new or changed content hashes, paired with deterministic total/math verification.
* **Dead-Letter Quarantine:** Low-confidence, mathematically inconsistent, or malformed records route to quarantine with explicit reasons instead of silently dropping data or polluting analytics.
* **Liquid Clustering:** Gold tables cluster on `ingestion_date` and `entity_id` to keep queries fast without static partition skew.

## Quick Start (with `uv`)
```bash
uv sync
uv run pytest
