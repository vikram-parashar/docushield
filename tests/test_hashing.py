"""Unit tests for deterministic SHA-256 content hashing."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from docushield.hashing import (
    compute_bytes_hash,
    compute_file_hash,
    compute_payload_hash,
    has_content_changed,
)


def test_bytes_hash_is_deterministic_and_sensitive_to_mutation() -> None:
    raw_a = b'{"invoice_id": "INV-1", "total": 100.0}'
    raw_b = b'{"invoice_id": "INV-1", "total": 100.0}'
    mutated = b'{"invoice_id": "INV-1", "total": 101.0}'

    hash_a = compute_bytes_hash(raw_a)
    hash_b = compute_bytes_hash(raw_b)
    hash_mutated = compute_bytes_hash(mutated)

    assert hash_a == hash_b
    assert len(hash_a) == 64
    assert hash_a != hash_mutated


def test_file_hash_matches_bytes_hash_and_detects_changes(tmp_path: Path) -> None:
    sample_file = tmp_path / "doc.json"
    content = b'{"doc_id": "CLM-10", "amount": 500}'
    sample_file.write_bytes(content)

    assert compute_file_hash(sample_file) == compute_bytes_hash(content)

    sample_file.write_bytes(b'{"doc_id": "CLM-10", "amount": 501}')
    assert compute_file_hash(sample_file) != compute_bytes_hash(content)


def test_payload_hash_is_order_independent_for_dict_keys() -> None:
    p1 = {"b": 2, "a": 1, "nested": {"y": True, "x": [1, 2]}}
    p2 = {"nested": {"x": [1, 2], "y": True}, "a": 1, "b": 2}

    assert compute_payload_hash(p1) == compute_payload_hash(p2)


def test_has_content_changed_behavior() -> None:
    h1 = compute_bytes_hash(b"v1")
    h2 = compute_bytes_hash(b"v2")

    assert has_content_changed(None, h1) is True
    assert has_content_changed(h1, h1) is False
    assert has_content_changed(h1, h2) is True


def test_invalid_inputs_raise_errors(tmp_path: Path) -> None:
    with pytest.raises(TypeError):
        compute_bytes_hash("not-bytes")  # type: ignore[arg-type]

    with pytest.raises(ValueError):
        compute_file_hash(tmp_path / "missing.json", chunk_size=0)

    with pytest.raises(ValueError):
        has_content_changed("abc", "")


def test_real_fixture_hashing() -> None:
    fixture = Path("sample_data/invoices/inv_standard.json")
    assert fixture.exists()
    data = json.loads(fixture.read_text(encoding="utf-8"))
    assert compute_file_hash(fixture) == compute_bytes_hash(fixture.read_bytes())
    assert len(compute_payload_hash(data)) == 64
