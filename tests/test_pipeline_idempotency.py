"""End-to-end pipeline idempotency, drift, quarantine, and Liquid Clustering tests."""

from __future__ import annotations

import json
import shutil
from decimal import Decimal
from pathlib import Path

from pipelines.lakeflow_pipeline import run_lakeflow_pipeline


def _copy_sample_tree(src_root: Path, dst_root: Path) -> None:
    shutil.copytree(src_root, dst_root, dirs_exist_ok=True)


def test_end_to_end_initial_run_and_retry_idempotency(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    ckpt_dir = tmp_path / "checkpoints"
    _copy_sample_tree(Path("sample_data"), raw_dir)

    first_run = run_lakeflow_pipeline(
        raw_input_dir=raw_dir,
        checkpoint_dir=ckpt_dir,
        ingestion_date="2026-12-15",
    )

    assert first_run.bronze.total_files_seen == 7
    assert len(first_run.bronze.records_to_extract) == 7
    assert first_run.silver_quarantine.parser_invocations == 7

    # Clean invoices (standard + drifted) and clean manifest + clean claim should validate;
    # math mismatch invoice and low-confidence claim should route to quarantine.
    assert len(first_run.silver_quarantine.invoices) == 2
    assert len(first_run.silver_quarantine.shipping_manifests) == 2
    assert len(first_run.silver_quarantine.insurance_claims) == 1
    assert len(first_run.silver_quarantine.quarantine) == 2

    quarantined_reasons = " | ".join(
        q.quarantine_reason for q in first_run.silver_quarantine.quarantine
    )
    assert "TOTAL_LINE_ITEM_SUM_MISMATCH" in quarantined_reasons
    assert "LOW_EXTRACTION_CONFIDENCE" in quarantined_reasons

    assert "CLUSTER BY (ingestion_date, entity_id)" in first_run.gold_clustering_sql
    assert len(first_run.gold_rows) > 0

    # Immediate retry with identical files must skip all extractions and re-aggregations.
    second_run = run_lakeflow_pipeline(
        raw_input_dir=raw_dir,
        checkpoint_dir=ckpt_dir,
        ingestion_date="2026-12-15",
    )

    assert second_run.bronze.total_files_seen == 7
    assert len(second_run.bronze.records_to_extract) == 0
    assert len(second_run.bronze.skipped_unchanged) == 7
    assert second_run.silver_quarantine.parser_invocations == 0
    assert second_run.silver_quarantine.all_valid_records == []
    assert second_run.silver_quarantine.quarantine == []
    assert second_run.gold_rows == []


def test_mutating_single_file_reprocesses_only_changed_hash(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    ckpt_dir = tmp_path / "checkpoints"
    _copy_sample_tree(Path("sample_data"), raw_dir)

    run_lakeflow_pipeline(
        raw_input_dir=raw_dir,
        checkpoint_dir=ckpt_dir,
        ingestion_date="2026-12-15",
    )

    target_invoice = raw_dir / "invoices" / "inv_standard.json"
    payload = json.loads(target_invoice.read_text(encoding="utf-8"))
    payload["total_amount"] = 1335.00
    payload["line_items"][1]["unit_price"] = 242.50
    payload["line_items"][1]["line_total"] = 485.00
    target_invoice.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    third_run = run_lakeflow_pipeline(
        raw_input_dir=raw_dir,
        checkpoint_dir=ckpt_dir,
        ingestion_date="2026-12-15",
    )

    assert len(third_run.bronze.records_to_extract) == 1
    assert third_run.bronze.records_to_extract[0].relative_path == "invoices/inv_standard.json"
    assert len(third_run.bronze.skipped_unchanged) == 6
    assert third_run.silver_quarantine.parser_invocations == 1
    assert len(third_run.silver_quarantine.invoices) == 1
    assert third_run.silver_quarantine.invoices[0].total_amount == Decimal("1335.00")
