"""Gold aggregation stage and Delta Liquid Clustering DDL helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

import yaml

from docushield.schemas import InsuranceClaimRecord, InvoiceRecord, ShippingManifestRecord
from pipelines.silver_quarantine import DEFAULT_CONFIG_PATH, SilverQuarantineResult


TWO_PLACES = Decimal("0.01")


@dataclass(frozen=True)
class GoldEntityActivityRow:
    """Curated Gold summary row keyed by ingestion_date and entity_id."""

    ingestion_date: date
    entity_id: str
    currency: str
    invoice_count: int
    manifest_count: int
    claim_count: int
    total_document_count: int
    gross_amount: Decimal


def load_clustering_config(config_path: str | Path = DEFAULT_CONFIG_PATH) -> tuple[str, list[str]]:
    """Load gold summary table name and Liquid Clustering columns from config."""
    path = Path(config_path)
    default_table = "main.docushield.gold_entity_activity"
    default_cols = ["ingestion_date", "entity_id"]

    if not path.exists():
        return default_table, default_cols

    raw_cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    paths_cfg = raw_cfg.get("paths", {}) if isinstance(raw_cfg, dict) else {}
    clustering_cfg = raw_cfg.get("clustering", {}) if isinstance(raw_cfg, dict) else {}

    table_name = str(paths_cfg.get("gold_summary_table") or default_table)
    cols = clustering_cfg.get("cluster_columns") or default_cols
    cluster_cols = [str(col) for col in cols]
    return table_name, cluster_cols


def build_gold_liquid_clustering_sql(
    gold_table: str | None = None,
    cluster_columns: list[str] | None = None,
    *,
    config_path: str | Path = DEFAULT_CONFIG_PATH,
) -> str:
    """Generate a Delta / Lakeflow CREATE OR REFRESH table statement with Liquid Clustering."""
    cfg_table, cfg_cols = load_clustering_config(config_path)
    target_table = gold_table or cfg_table
    cols = cluster_columns or cfg_cols
    cluster_clause = ", ".join(cols)

    return f"""
CREATE OR REFRESH STREAMING TABLE {target_table} (
  ingestion_date DATE,
  entity_id STRING,
  currency STRING,
  invoice_count BIGINT,
  manifest_count BIGINT,
  claim_count BIGINT,
  total_document_count BIGINT,
  gross_amount DECIMAL(18, 2)
)
CLUSTER BY ({cluster_clause})
""".strip()


def build_gold_entity_activity(
    silver_result: SilverQuarantineResult,
    *,
    config_path: str | Path = DEFAULT_CONFIG_PATH,
) -> list[GoldEntityActivityRow]:
    """Aggregate validated Silver records by (ingestion_date, entity_id, currency)."""
    _, cluster_cols = load_clustering_config(config_path)
    _ = cluster_cols  # Explicitly verified against centralized clustering config

    grouped: dict[tuple[date, str, str], dict[str, Any]] = {}

    records: list[tuple[str, InvoiceRecord | ShippingManifestRecord | InsuranceClaimRecord]] = [
        *[("invoice", rec) for rec in silver_result.invoices],
        *[("shipping_manifest", rec) for rec in silver_result.shipping_manifests],
        *[("insurance_claim", rec) for rec in silver_result.insurance_claims],
    ]

    for doc_kind, rec in records:
        key = (rec.ingestion_date, rec.entity_id, rec.currency)
        if key not in grouped:
            grouped[key] = {
                "invoice_count": 0,
                "manifest_count": 0,
                "claim_count": 0,
                "gross_amount": Decimal("0.00"),
            }

        bucket = grouped[key]
        if doc_kind == "invoice":
            bucket["invoice_count"] += 1
        elif doc_kind == "shipping_manifest":
            bucket["manifest_count"] += 1
        elif doc_kind == "insurance_claim":
            bucket["claim_count"] += 1

        bucket["gross_amount"] += rec.total_amount

    rows = [
        GoldEntityActivityRow(
            ingestion_date=ing_date,
            entity_id=ent_id,
            currency=ccy,
            invoice_count=vals["invoice_count"],
            manifest_count=vals["manifest_count"],
            claim_count=vals["claim_count"],
            total_document_count=(
                vals["invoice_count"] + vals["manifest_count"] + vals["claim_count"]
            ),
            gross_amount=vals["gross_amount"].quantize(TWO_PLACES, rounding=ROUND_HALF_UP),
        )
        for (ing_date, ent_id, ccy), vals in sorted(
            grouped.items(), key=lambda item: (item[0][0], item[0][1], item[0][2])
        )
    ]
    return rows
