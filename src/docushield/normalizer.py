"""Deterministic schema-drift alias and layout normalizer."""

from __future__ import annotations

from copy import deepcopy
from typing import Any


DOC_ID_ALIASES = ("doc_id", "invoice_number", "inv_no", "manifest_id", "claim_id", "document_id")
DOC_TYPE_ALIASES = ("doc_type", "document_type", "type")
ENTITY_ID_ALIASES = ("entity_id", "supplier_id", "vendor_id", "carrier_code", "carrier_id", "policy_id")
INGESTION_DATE_ALIASES = ("ingestion_date", "received_date", "document_date", "date")
CURRENCY_ALIASES = ("currency", "ccy", "curr")
TOTAL_AMOUNT_ALIASES = ("total_amount", "grand_total", "total_charge", "total", "amount_due")
LINE_ITEMS_ALIASES = ("line_items", "items", "cargo_lines", "claim_items")

ITEM_DESC_ALIASES = ("description", "item_desc", "desc", "name")
ITEM_QTY_ALIASES = ("quantity", "qty", "count")
ITEM_UNIT_PRICE_ALIASES = ("unit_price", "price_per_unit", "rate")
ITEM_LINE_TOTAL_ALIASES = ("line_total", "amount", "total", "line_amount")


def _first_present(source: dict[str, Any], aliases: tuple[str, ...]) -> Any:
    for key in aliases:
        if key in source and source[key] is not None:
            return source[key]
    return None


def _normalize_line_item(raw_item: Any) -> Any:
    if not isinstance(raw_item, dict):
        return raw_item

    item = deepcopy(raw_item)
    desc = _first_present(item, ITEM_DESC_ALIASES)
    qty = _first_present(item, ITEM_QTY_ALIASES)
    unit_price = _first_present(item, ITEM_UNIT_PRICE_ALIASES)
    line_total = _first_present(item, ITEM_LINE_TOTAL_ALIASES)

    if desc is not None and "description" not in item:
        item["description"] = desc
    if qty is not None and "quantity" not in item:
        item["quantity"] = qty
    if unit_price is not None and "unit_price" not in item:
        item["unit_price"] = unit_price
    if line_total is not None and "line_total" not in item:
        item["line_total"] = line_total

    return item


def normalize_document_payload(
    raw_payload: dict[str, Any],
    *,
    source_file_hash: str | None = None,
    default_ingestion_date: str = "2026-12-15",
) -> dict[str, Any]:
    """Return a normalized copy of a drifted document payload without mutating the input."""
    if not isinstance(raw_payload, dict):
        raise TypeError(f"Expected dict payload, got {type(raw_payload).__name__}")

    normalized = deepcopy(raw_payload)

    doc_id = _first_present(normalized, DOC_ID_ALIASES)
    if doc_id is not None:
        normalized["doc_id"] = doc_id

    doc_type = _first_present(normalized, DOC_TYPE_ALIASES)
    if doc_type is not None:
        normalized["doc_type"] = doc_type

    entity_id = _first_present(normalized, ENTITY_ID_ALIASES)
    if entity_id is not None:
        normalized["entity_id"] = entity_id

    ingestion_date = _first_present(normalized, INGESTION_DATE_ALIASES)
    if ingestion_date is not None:
        normalized["ingestion_date"] = ingestion_date
    elif "ingestion_date" not in normalized or normalized["ingestion_date"] is None:
        normalized["ingestion_date"] = default_ingestion_date

    currency = _first_present(normalized, CURRENCY_ALIASES)
    if currency is not None:
        normalized["currency"] = currency

    total_amount = _first_present(normalized, TOTAL_AMOUNT_ALIASES)
    if total_amount is not None:
        normalized["total_amount"] = total_amount

    raw_items = _first_present(normalized, LINE_ITEMS_ALIASES)
    if isinstance(raw_items, list):
        normalized["line_items"] = [_normalize_line_item(item) for item in raw_items]

    if source_file_hash is not None and "source_file_hash" not in normalized:
        normalized["source_file_hash"] = source_file_hash

    return normalized
