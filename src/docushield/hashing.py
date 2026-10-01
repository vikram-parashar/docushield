"""Deterministic SHA-256 content hashing helpers for idempotent ingestion."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def compute_bytes_hash(data: bytes) -> str:
    """Return a lowercase hex SHA-256 digest for raw bytes."""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError(f"Expected bytes-like object, got {type(data).__name__}")
    return hashlib.sha256(bytes(data)).hexdigest()


def compute_file_hash(file_path: str | Path, chunk_size: int = 65536) -> str:
    """Stream a file in chunks and return its lowercase hex SHA-256 digest."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    path = Path(file_path)
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def compute_payload_hash(payload: dict[str, Any]) -> str:
    """Return a deterministic SHA-256 digest for a JSON-serializable dict."""
    canonical_json = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return compute_bytes_hash(canonical_json.encode("utf-8"))


def has_content_changed(previous_hash: str | None, current_hash: str) -> bool:
    """Return True if there is no prior hash or the content hash has changed."""
    if not current_hash:
        raise ValueError("current_hash must be a non-empty string")
    return previous_hash != current_hash
