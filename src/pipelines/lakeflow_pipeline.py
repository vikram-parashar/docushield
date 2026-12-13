"""End-to-end Lakeflow pipeline entrypoint orchestrating Bronze -> Silver/Quarantine -> Gold."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from docushield.parser import DocumentParserAdapter
from pipelines.bronze import BronzeBatchResult, ingest_bronze_files
from pipelines.gold import (
    GoldEntityActivityRow,
    build_gold_entity_activity,
    build_gold_liquid_clustering_sql,
)
from pipelines.silver_quarantine import (
    DEFAULT_CONFIG_PATH,
    SilverQuarantineResult,
    run_silver_and_quarantine,
)


@dataclass
class PipelineRunResult:
    """Full execution result across Bronze, Silver/Quarantine, and Gold."""

    bronze: BronzeBatchResult
    silver_quarantine: SilverQuarantineResult
    gold_rows: list[GoldEntityActivityRow]
    gold_clustering_sql: str


def _load_pipeline_paths(config_path: str | Path) -> tuple[Path, Path]:
    path = Path(config_path)
    default_raw = Path("sample_data")
    default_ckpt = Path(".checkpoints/docushield")

    if not path.exists():
        return default_raw, default_ckpt

    raw_cfg: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    paths_cfg = raw_cfg.get("paths", {}) if isinstance(raw_cfg, dict) else {}
    raw_dir = Path(paths_cfg.get("raw_input_dir", default_raw))
    ckpt_dir = Path(paths_cfg.get("checkpoint_dir", default_ckpt))
    return raw_dir, ckpt_dir


def run_lakeflow_pipeline(
    *,
    raw_input_dir: str | Path | None = None,
    checkpoint_dir: str | Path | None = None,
    ingestion_date: str | date | None = None,
    parser: DocumentParserAdapter | None = None,
    config_path: str | Path = DEFAULT_CONFIG_PATH,
) -> PipelineRunResult:
    """Run Bronze -> Silver/Quarantine -> Gold idempotently."""
    cfg_raw_dir, cfg_ckpt_dir = _load_pipeline_paths(config_path)
    input_root = Path(raw_input_dir) if raw_input_dir is not None else cfg_raw_dir
    ckpt_root = Path(checkpoint_dir) if checkpoint_dir is not None else cfg_ckpt_dir

    bronze_batch = ingest_bronze_files(
        raw_input_dir=input_root,
        checkpoint_dir=ckpt_root,
        ingestion_date=ingestion_date,
    )

    silver_quarantine = run_silver_and_quarantine(
        bronze_batch,
        parser=parser,
        config_path=config_path,
    )

    gold_rows = build_gold_entity_activity(
        silver_quarantine,
        config_path=config_path,
    )
    gold_sql = build_gold_liquid_clustering_sql(config_path=config_path)

    return PipelineRunResult(
        bronze=bronze_batch,
        silver_quarantine=silver_quarantine,
        gold_rows=gold_rows,
        gold_clustering_sql=gold_sql,
    )
