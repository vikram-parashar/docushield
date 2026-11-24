"""Bronze ingestion stage with content-hash deduplication and checkpoint state."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from docushield.hashing import compute_file_hash, has_content_changed


@dataclass(frozen=True)
class BronzeRecord:
    """Ingested raw document metadata and content hash."""

    source_file_path: str
    relative_path: str
    source_file_hash: str
    ingestion_date: str
    ingested_at_utc: str
    file_size_bytes: int
    raw_bytes: bytes
    is_new_or_changed: bool


@dataclass
class BronzeBatchResult:
    """Result of a Bronze ingestion pass."""

    ingestion_date: str
    total_files_seen: int
    records_to_extract: list[BronzeRecord] = field(default_factory=list)
    skipped_unchanged: list[BronzeRecord] = field(default_factory=list)
    checkpoint_path: str | None = None

    @property
    def all_records(self) -> list[BronzeRecord]:
        return [*self.records_to_extract, *self.skipped_unchanged]


class HashCheckpointStore:
    """JSON-backed checkpoint registry mapping relative file paths to last-seen SHA-256 hashes."""

    def __init__(self, checkpoint_dir: str | Path) -> None:
        self.checkpoint_dir = Path(checkpoint_dir)
        self.state_file = self.checkpoint_dir / "bronze_hash_checkpoint.json"

    def load(self) -> dict[str, str]:
        if not self.state_file.exists():
            return {}
        data = json.loads(self.state_file.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        hashes = data.get("file_hashes", {})
        return {str(k): str(v) for k, v in hashes.items()} if isinstance(hashes, dict) else {}

    def save(self, file_hashes: dict[str, str]) -> Path:
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at_utc": datetime.now(timezone.utc).isoformat(),
            "file_hashes": dict(sorted(file_hashes.items())),
        }
        self.state_file.write_text(
            json.dumps(payload, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        return self.state_file


def ingest_bronze_files(
    raw_input_dir: str | Path,
    checkpoint_dir: str | Path,
    *,
    ingestion_date: str | date | None = None,
    extensions: tuple[str, ...] = (".json", ".txt", ".csv", ".pdf", ".png", ".jpg", ".jpeg"),
    update_checkpoint: bool = True,
) -> BronzeBatchResult:
    """Scan raw input files, compute SHA-256 hashes, and gate extraction on new/changed content."""
    input_root = Path(raw_input_dir)
    if not input_root.exists():
        raise FileNotFoundError(f"Raw input directory does not exist: {input_root}")

    run_date = (
        ingestion_date.isoformat()
        if isinstance(ingestion_date, date)
        else (ingestion_date or date.today().isoformat())
    )
    ingested_ts = datetime.now(timezone.utc).isoformat()

    store = HashCheckpointStore(checkpoint_dir)
    previous_hashes = store.load()
    next_hashes: dict[str, str] = dict(previous_hashes)

    allowed_exts = {ext.lower() for ext in extensions}
    files = sorted(
        path
        for path in input_root.rglob("*")
        if path.is_file() and path.suffix.lower() in allowed_exts
    )

    records_to_extract: list[BronzeRecord] = []
    skipped_unchanged: list[BronzeRecord] = []

    for file_path in files:
        rel_path = file_path.relative_to(input_root).as_posix()
        file_hash = compute_file_hash(file_path)
        prior_hash = previous_hashes.get(rel_path)
        changed = has_content_changed(prior_hash, file_hash)
        raw_bytes = file_path.read_bytes()

        record = BronzeRecord(
            source_file_path=str(file_path),
            relative_path=rel_path,
            source_file_hash=file_hash,
            ingestion_date=run_date,
            ingested_at_utc=ingested_ts,
            file_size_bytes=len(raw_bytes),
            raw_bytes=raw_bytes,
            is_new_or_changed=changed,
        )

        if changed:
            records_to_extract.append(record)
            next_hashes[rel_path] = file_hash
        else:
            skipped_unchanged.append(record)

    saved_path: str | None = None
    if update_checkpoint:
        saved_path = str(store.save(next_hashes))

    return BronzeBatchResult(
        ingestion_date=run_date,
        total_files_seen=len(files),
        records_to_extract=records_to_extract,
        skipped_unchanged=skipped_unchanged,
        checkpoint_path=saved_path,
    )


def build_bronze_delta_sql(bronze_table: str, source_path: str) -> str:
    """Return a Lakeflow / Delta SQL statement for Bronze ingestion with file metadata & hash."""
    return f"""
CREATE OR REFRESH STREAMING TABLE {bronze_table} AS
SELECT
  _metadata.file_path AS source_file_path,
  _metadata.file_size AS file_size_bytes,
  sha2(content, 256) AS source_file_hash,
  CAST(current_date() AS DATE) AS ingestion_date,
  current_timestamp() AS ingested_at_utc,
  content AS raw_bytes
FROM STREAM read_files('{source_path}', format => 'binaryFile')
""".strip()
