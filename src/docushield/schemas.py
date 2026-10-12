"""Canonical Pydantic v2 schemas for invoices, shipping manifests, and insurance claims."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator


DocType = Literal["invoice", "shipping_manifest", "insurance_claim"]
CurrencyCode = Literal["USD", "EUR", "GBP", "INR"]
NonEmptyStr = Annotated[str, Field(min_length=1)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=Decimal("0.00"))]


class LineItem(BaseModel):
    """Canonical line-item / cargo item / claim charge model."""

    model_config = ConfigDict(str_strip_whitespace=True)

    description: NonEmptyStr
    quantity: Annotated[Decimal, Field(gt=Decimal("0"))]
    unit_price: NonNegativeDecimal
    line_total: NonNegativeDecimal


class BaseDocumentRecord(BaseModel):
    """Common envelope shared across all supported document types."""

    model_config = ConfigDict(str_strip_whitespace=True)

    doc_id: NonEmptyStr
    doc_type: DocType
    source_file_hash: Annotated[str, Field(min_length=64, max_length=64)]
    ingestion_date: date
    entity_id: NonEmptyStr
    currency: CurrencyCode = "USD"
    total_amount: NonNegativeDecimal
    line_items: list[LineItem] = Field(min_length=1)

    @field_validator("currency", mode="before")
    @classmethod
    def _normalize_currency(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("ingestion_date", mode="before")
    @classmethod
    def _parse_ingestion_date(cls, value: object) -> object:
        if isinstance(value, date):
            return value
        if isinstance(value, str):
            return date.fromisoformat(value.strip())
        return value


class InvoiceRecord(BaseDocumentRecord):
    """Canonical schema for supplier invoices."""

    doc_type: Literal["invoice"] = "invoice"
    vendor_name: str | None = None
    po_number: str | None = None


class ShippingManifestRecord(BaseDocumentRecord):
    """Canonical schema for shipping manifests."""

    doc_type: Literal["shipping_manifest"] = "shipping_manifest"
    carrier_name: str | None = None
    origin: str | None = None
    destination: str | None = None


class InsuranceClaimRecord(BaseDocumentRecord):
    """Canonical schema for insurance claims."""

    doc_type: Literal["insurance_claim"] = "insurance_claim"
    policy_id: str | None = None
    claimant_name: str | None = None


CanonicalDocumentRecord = Annotated[
    Union[InvoiceRecord, ShippingManifestRecord, InsuranceClaimRecord],
    Field(discriminator="doc_type"),
]
