"""Deterministic ConsignmentAgreement terms interpreter (FR-031, PRD §16.4 & §22.5.7).

Design guarantees:
- NEVER hardcodes a universal supplier sharing percentage or default store commission.
- Supports recorded percentage-based sharing schemes and fixed unit-price remittance schemes.
- Explicitly isolates missing, invalid, or contradictory terms as ``unresolved`` so financial
  reports never silently fabricate supplier obligations.
- Respects recorded damage/return/discount policies; when unspecified on an agreement while
  damaged/returned items exist in the period, isolates them as unresolved adjustments.
"""

import uuid
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Literal

MONEY_QUANT = Decimal("0.01")
PCT_QUANT = Decimal("0.001")
HUNDRED = Decimal("100")


def quantize_money(value: Decimal) -> Decimal:
    return value.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def _to_decimal_strict(raw: Any) -> Decimal | None:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        dec = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        return None
    if not dec.is_finite():
        return None
    return dec


@dataclass(frozen=True)
class ParsedConsignmentTerms:
    """Structured interpretation of a ConsignmentAgreement's recorded ``terms_data``."""

    is_valid: bool
    scheme: Literal["percentage", "fixed_unit_price", "unresolved"]
    supplier_rate_pct: Decimal | None = None
    store_rate_pct: Decimal | None = None
    default_supplier_unit_price: Decimal | None = None
    product_unit_prices: dict[str, Decimal] = field(default_factory=dict)
    damage_policy: Literal["supplier_bears_loss", "store_bears_loss", "split", "unspecified"] = (
        "unspecified"
    )
    return_policy: Literal["deduct_from_sales", "store_absorbs", "unspecified"] = "unspecified"
    discount_policy: Literal[
        "shared_proportionally", "store_bears_discount", "supplier_bears_discount", "unspecified"
    ] = "unspecified"
    validation_error: str | None = None


@dataclass(frozen=True)
class LineShareComputation:
    """Exact fixed-point result for a single sold consignment batch slice."""

    resolved: bool
    sharing_scheme: str | None
    supplier_rate_pct: Decimal | None
    store_rate_pct: Decimal | None
    supplier_share_amount: Decimal
    store_commission_amount: Decimal
    note: str | None = None


def parse_consignment_terms(terms_data: dict[str, Any] | None) -> ParsedConsignmentTerms:
    """Parse explicit profit-sharing terms from ``ConsignmentAgreement.terms_data``.

    Recognized percentage keys (recorded by the store owner on the agreement):
    - Supplier share: ``supplier_percentage`` | ``supplier_pct`` | ``supplier_share_pct``
    - Store commission: ``store_commission_percentage`` | ``store_percentage`` | ``commission_pct``
      | ``store_pct``

    Recognized fixed-unit-price keys:
    - ``scheme == "fixed_unit_price"`` (or ``fixed_unit_cost``) with ``supplier_unit_price``
      and/or ``product_unit_prices`` (mapping ``product_id`` string -> unit remittance Decimal).
    """
    if not isinstance(terms_data, dict) or not terms_data:
        return ParsedConsignmentTerms(
            is_valid=False,
            scheme="unresolved",
            validation_error="Perjanjian konsinyasi tidak memiliki data ketentuan (terms_data).",
        )

    raw_damage = str(terms_data.get("damage_policy", "")).strip().lower()
    damage_policy: Literal["supplier_bears_loss", "store_bears_loss", "split", "unspecified"] = (
        raw_damage  # type: ignore[assignment]
        if raw_damage in {"supplier_bears_loss", "store_bears_loss", "split"}
        else "unspecified"
    )
    raw_return = str(terms_data.get("return_policy", "")).strip().lower()
    return_policy: Literal["deduct_from_sales", "store_absorbs", "unspecified"] = (
        raw_return  # type: ignore[assignment]
        if raw_return in {"deduct_from_sales", "store_absorbs"}
        else "unspecified"
    )
    raw_discount = str(terms_data.get("discount_policy", "")).strip().lower()
    discount_policy: Literal[
        "shared_proportionally", "store_bears_discount", "supplier_bears_discount", "unspecified"
    ] = (
        raw_discount  # type: ignore[assignment]
        if raw_discount
        in {"shared_proportionally", "store_bears_discount", "supplier_bears_discount"}
        else "unspecified"
    )

    raw_scheme = str(terms_data.get("scheme", "")).strip().lower()

    # 1. Fixed unit-price remittance scheme
    has_fixed_keys = (
        raw_scheme in {"fixed_unit_price", "fixed_unit_cost", "net_remittance"}
        or "supplier_unit_price" in terms_data
        or "product_unit_prices" in terms_data
    )
    if has_fixed_keys:
        default_unit = _to_decimal_strict(terms_data.get("supplier_unit_price"))
        if default_unit is not None and default_unit < Decimal("0.00"):
            return ParsedConsignmentTerms(
                is_valid=False,
                scheme="unresolved",
                damage_policy=damage_policy,
                return_policy=return_policy,
                discount_policy=discount_policy,
                validation_error="supplier_unit_price tidak boleh bernilai negatif.",
            )
        product_prices: dict[str, Decimal] = {}
        raw_map = terms_data.get("product_unit_prices")
        if isinstance(raw_map, dict):
            for k, v in raw_map.items():
                parsed_v = _to_decimal_strict(v)
                if parsed_v is None or parsed_v < Decimal("0.00"):
                    return ParsedConsignmentTerms(
                        is_valid=False,
                        scheme="unresolved",
                        damage_policy=damage_policy,
                        return_policy=return_policy,
                        discount_policy=discount_policy,
                        validation_error=f"Nilai product_unit_prices untuk '{k}' tidak valid.",
                    )
                product_prices[str(k).strip().lower()] = quantize_money(parsed_v)

        if default_unit is None and not product_prices:
            return ParsedConsignmentTerms(
                is_valid=False,
                scheme="unresolved",
                damage_policy=damage_policy,
                return_policy=return_policy,
                discount_policy=discount_policy,
                validation_error=(
                    "Skema fixed_unit_price memerlukan supplier_unit_price atau "
                    "product_unit_prices yang valid."
                ),
            )
        return ParsedConsignmentTerms(
            is_valid=True,
            scheme="fixed_unit_price",
            default_supplier_unit_price=(
                quantize_money(default_unit) if default_unit is not None else None
            ),
            product_unit_prices=product_prices,
            damage_policy=damage_policy,
            return_policy=return_policy,
            discount_policy=discount_policy,
        )

    # 2. Percentage profit-sharing scheme (must be explicitly recorded — NEVER defaulted!)
    raw_supplier_pct = None
    for key in ("supplier_percentage", "supplier_pct", "supplier_share_pct"):
        if key in terms_data and terms_data[key] is not None:
            raw_supplier_pct = terms_data[key]
            break

    raw_store_pct = None
    for key in (
        "store_commission_percentage",
        "store_percentage",
        "commission_pct",
        "store_pct",
    ):
        if key in terms_data and terms_data[key] is not None:
            raw_store_pct = terms_data[key]
            break

    if raw_supplier_pct is None and raw_store_pct is None:
        return ParsedConsignmentTerms(
            is_valid=False,
            scheme="unresolved",
            damage_policy=damage_policy,
            return_policy=return_policy,
            discount_policy=discount_policy,
            validation_error=(
                "Perjanjian konsinyasi belum mencantumkan skema bagi hasil yang eksplisit "
                "(persentase pemasok/komisi toko atau harga setor per unit). "
                "Sistem tidak mengarang persentase bawaan."
            ),
        )

    sup_pct = _to_decimal_strict(raw_supplier_pct) if raw_supplier_pct is not None else None
    store_pct = _to_decimal_strict(raw_store_pct) if raw_store_pct is not None else None

    if (raw_supplier_pct is not None and sup_pct is None) or (
        raw_store_pct is not None and store_pct is None
    ):
        return ParsedConsignmentTerms(
            is_valid=False,
            scheme="unresolved",
            damage_policy=damage_policy,
            return_policy=return_policy,
            discount_policy=discount_policy,
            validation_error="Persentase bagi hasil pada perjanjian harus berupa angka valid.",
        )

    if sup_pct is not None and store_pct is None:
        store_pct = HUNDRED - sup_pct
    elif store_pct is not None and sup_pct is None:
        sup_pct = HUNDRED - store_pct

    assert sup_pct is not None and store_pct is not None
    if (
        sup_pct < Decimal("0")
        or sup_pct > HUNDRED
        or store_pct < Decimal("0")
        or store_pct > HUNDRED
    ):
        return ParsedConsignmentTerms(
            is_valid=False,
            scheme="unresolved",
            damage_policy=damage_policy,
            return_policy=return_policy,
            discount_policy=discount_policy,
            validation_error="Persentase bagi hasil harus berada pada rentang 0 hingga 100.",
        )

    if (sup_pct + store_pct).quantize(PCT_QUANT) != HUNDRED.quantize(PCT_QUANT):
        return ParsedConsignmentTerms(
            is_valid=False,
            scheme="unresolved",
            damage_policy=damage_policy,
            return_policy=return_policy,
            discount_policy=discount_policy,
            validation_error=(
                f"Total persentase pemasok ({sup_pct}%) + komisi toko ({store_pct}%) "
                "harus tepat 100%."
            ),
        )

    return ParsedConsignmentTerms(
        is_valid=True,
        scheme="percentage",
        supplier_rate_pct=sup_pct.quantize(PCT_QUANT),
        store_rate_pct=store_pct.quantize(PCT_QUANT),
        damage_policy=damage_policy,
        return_policy=return_policy,
        discount_policy=discount_policy,
    )


def compute_consignment_line_share(
    *,
    terms: ParsedConsignmentTerms,
    product_id: uuid.UUID,
    quantity: int,
    gross_amount: Decimal,
    net_amount: Decimal,
) -> LineShareComputation:
    """Deterministically compute supplier entitlement & store commission for a sold slice."""
    if not terms.is_valid or terms.scheme == "unresolved":
        return LineShareComputation(
            resolved=False,
            sharing_scheme=None,
            supplier_rate_pct=None,
            store_rate_pct=None,
            supplier_share_amount=Decimal("0.00"),
            store_commission_amount=Decimal("0.00"),
            note=terms.validation_error or "Ketentuan bagi hasil tidak lengkap.",
        )

    if terms.scheme == "percentage":
        assert terms.supplier_rate_pct is not None and terms.store_rate_pct is not None
        # Respect explicit discount policy if discount exists on this line
        discount = quantize_money(gross_amount - net_amount)
        if discount > Decimal("0.00") and terms.discount_policy == "store_bears_discount":
            supplier_share = quantize_money((gross_amount * terms.supplier_rate_pct) / HUNDRED)
            store_commission = quantize_money(net_amount - supplier_share)
        elif discount > Decimal("0.00") and terms.discount_policy == "supplier_bears_discount":
            store_commission = quantize_money((gross_amount * terms.store_rate_pct) / HUNDRED)
            supplier_share = quantize_money(net_amount - store_commission)
        else:
            # Default per PRD §16.4: Net Consignment Sales * supplier_pct & remainder = store_comm
            supplier_share = quantize_money((net_amount * terms.supplier_rate_pct) / HUNDRED)
            store_commission = quantize_money(net_amount - supplier_share)

        return LineShareComputation(
            resolved=True,
            sharing_scheme="percentage",
            supplier_rate_pct=terms.supplier_rate_pct,
            store_rate_pct=terms.store_rate_pct,
            supplier_share_amount=supplier_share,
            store_commission_amount=store_commission,
        )

    if terms.scheme == "fixed_unit_price":
        unit_remit = terms.product_unit_prices.get(
            str(product_id).lower(),
            terms.default_supplier_unit_price,
        )
        if unit_remit is None:
            return LineShareComputation(
                resolved=False,
                sharing_scheme="fixed_unit_price",
                supplier_rate_pct=None,
                store_rate_pct=None,
                supplier_share_amount=Decimal("0.00"),
                store_commission_amount=Decimal("0.00"),
                note=(
                    f"Harga setor per unit (supplier_unit_price) untuk produk '{product_id}' "
                    "tidak tercantum pada perjanjian konsinyasi."
                ),
            )
        supplier_share = quantize_money(unit_remit * Decimal(quantity))
        store_commission = quantize_money(net_amount - supplier_share)
        return LineShareComputation(
            resolved=True,
            sharing_scheme="fixed_unit_price",
            supplier_rate_pct=None,
            store_rate_pct=None,
            supplier_share_amount=supplier_share,
            store_commission_amount=store_commission,
            note=f"Harga setor disepakati Rp{unit_remit:,.2f}/unit.",
        )

    return LineShareComputation(
        resolved=False,
        sharing_scheme=None,
        supplier_rate_pct=None,
        store_rate_pct=None,
        supplier_share_amount=Decimal("0.00"),
        store_commission_amount=Decimal("0.00"),
        note="Skema bagi hasil tidak dikenali.",
    )
