"""Unit tests for canonical Pydantic v2 document schemas."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from pydantic import TypeAdapter, ValidationError

from docushield.schemas import (
    CanonicalDocumentRecord,
    InsuranceClaimRecord,
    InvoiceRecord,
    ShippingManifestRecord,
)

SAMPLE_HASH = "a" * 64


def test_valid_invoice_record_passes() -> None:
    record = InvoiceRecord(
        doc_id="INV-1001",
        source_file_hash=SAMPLE_HASH,
        ingestion_date="2026-12-15",
        entity_id="VEND-042",
        currency="usd",
        total_amount=Decimal("1250.00"),
        vendor_name="Apex Industrial Supply",
        line_items=[
            {
                "description": "Steel brackets",
                "quantity": "10",
                "unit_price": "85.00",
                "line_total": "850.00",
            },
            {
                "description": "Torque wrench",
                "quantity": "2",
                "unit_price": "200.00",
                "line_total": "400.00",
            },
        ],
    )

    assert record.doc_type == "invoice"
    assert record.currency == "USD"
    assert record.ingestion_date == date(2026, 12, 15)
    assert record.total_amount == Decimal("1250.00")


def test_valid_manifest_and_claim_records_pass() -> None:
    manifest = ShippingManifestRecord(
        doc_id="SHP-501",
        source_file_hash=SAMPLE_HASH,
        ingestion_date=date(2026, 12, 15),
        entity_id="CARRIER-19",
        total_amount=Decimal("1800.00"),
        origin="Chicago, IL",
        destination="Columbus, OH",
        line_items=[
            {
                "description": "Industrial motors",
                "quantity": 6,
                "unit_price": 300.00,
                "line_total": 1800.00,
            }
        ],
    )
    claim = InsuranceClaimRecord(
        doc_id="CLM-8801",
        source_file_hash=SAMPLE_HASH,
        ingestion_date="2026-12-15",
        entity_id="POL-7741",
        total_amount=Decimal("3200.00"),
        policy_id="POL-7741",
        line_items=[
            {
                "description": "Water drying",
                "quantity": 1,
                "unit_price": 3200.00,
                "line_total": 3200.00,
            }
        ],
    )

    adapter = TypeAdapter(CanonicalDocumentRecord)
    assert isinstance(adapter.validate_python(manifest.model_dump()), ShippingManifestRecord)
    assert isinstance(adapter.validate_python(claim.model_dump()), InsuranceClaimRecord)


def test_invalid_currency_missing_entity_or_bad_total_raises() -> None:
    base = {
        "doc_id": "INV-BAD",
        "doc_type": "invoice",
        "source_file_hash": SAMPLE_HASH,
        "ingestion_date": "2026-12-15",
        "entity_id": "VEND-001",
        "currency": "USD",
        "total_amount": "100.00",
        "line_items": [
            {
                "description": "Widget",
                "quantity": 1,
                "unit_price": 100.00,
                "line_total": 100.00,
            }
        ],
    }

    with pytest.raises(ValidationError):
        InvoiceRecord(**{**base, "currency": "JPY"})

    with pytest.raises(ValidationError):
        InvoiceRecord(**{**base, "entity_id": ""})

    with pytest.raises(ValidationError):
        InvoiceRecord(**{**base, "total_amount": "-5.00"})

import json
from copy import deepcopy
from pathlib import Path

from docushield.normalizer import normalize_document_payload


def test_normalizer_maps_drifted_invoice_without_mutating_input() -> None:
    fixture_path = Path("sample_data/invoices/inv_drifted.json")
    raw = json.loads(fixture_path.read_text(encoding="utf-8"))
    snapshot = deepcopy(raw)

    normalized = normalize_document_payload(raw, source_file_hash=SAMPLE_HASH)
    record = InvoiceRecord.model_validate(normalized)

    assert raw == snapshot
    assert record.doc_id == "INV-2026-1002"
    assert record.entity_id == "VEND-042"
    assert record.currency == "USD"
    assert record.total_amount == Decimal("640.00")
    assert len(record.line_items) == 2
    assert record.line_items[0].description == "Nitrile chemical gloves (box of 100)"
    assert record.line_items[0].line_total == Decimal("200.00")


def test_normalizer_maps_drifted_manifest_fixture() -> None:
    fixture_path = Path("sample_data/manifests/manifest_drifted.json")
    raw = json.loads(fixture_path.read_text(encoding="utf-8"))

    normalized = normalize_document_payload(raw, source_file_hash=SAMPLE_HASH)
    record = ShippingManifestRecord.model_validate(normalized)

    assert record.doc_id == "SHP-2026-502"
    assert record.doc_type == "shipping_manifest"
    assert record.entity_id == "CARRIER-19"
    assert record.total_amount == Decimal("950.00")
    assert record.line_items[0].line_total == Decimal("950.00")
