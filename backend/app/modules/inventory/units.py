"""Exact-Decimal Culinary Unit Management & Conversion Helpers (Phase 5 Section E).

Guarantees:
- Never uses Python ``float`` arithmetic (rejects ``bool`` and ``float`` inputs cleanly).
- Only converts within compatible dimensions (mass <-> mass, volume <-> volume,
  count <-> count, or identical canonical packaging synonym).
- Refuses mass <-> volume conversion without explicit density information.
- Refuses packaging <-> base-unit conversion without explicit ``pack_size`` configuration.
- Refuses fractional base-unit outcomes rather than truncating quantities silently.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from app.modules.inventory.exceptions import InvalidInventoryDataError

_WS_RE = re.compile(r"\s+")
_TWO_DEC = Decimal("0.01")

# Canonical dimension multipliers relative to base reference (g, ml, pcs)
_MASS_UNITS: dict[str, Decimal] = {
    "mg": Decimal("0.001"),
    "miligram": Decimal("0.001"),
    "g": Decimal("1"),
    "gram": Decimal("1"),
    "gr": Decimal("1"),
    "gm": Decimal("1"),
    "ons": Decimal("100"),
    "kg": Decimal("1000"),
    "kilogram": Decimal("1000"),
    "kilo": Decimal("1000"),
}

_VOLUME_UNITS: dict[str, Decimal] = {
    "ml": Decimal("1"),
    "mililiter": Decimal("1"),
    "cc": Decimal("1"),
    "cl": Decimal("10"),
    "dl": Decimal("100"),
    "l": Decimal("1000"),
    "liter": Decimal("1000"),
    "ltr": Decimal("1000"),
}

_COUNT_UNITS: dict[str, Decimal] = {
    "pcs": Decimal("1"),
    "pc": Decimal("1"),
    "buah": Decimal("1"),
    "bh": Decimal("1"),
    "unit": Decimal("1"),
    "biji": Decimal("1"),
    "butir": Decimal("1"),
    "siung": Decimal("1"),
    "lembar": Decimal("1"),
    "potong": Decimal("1"),
    "porsi": Decimal("1"),
    "pasang": Decimal("2"),
    "lusin": Decimal("12"),
    "lsn": Decimal("12"),
    "dz": Decimal("12"),
    "dozen": Decimal("12"),
    "kodi": Decimal("20"),
    "gross": Decimal("144"),
    "gros": Decimal("144"),
}

# Packaging synonyms map directly onto a discrete canonical container name (1 container = 1)
_PACKAGING_ALIASES: dict[str, str] = {
    "kotak": "kotak",
    "box": "kotak",
    "dus": "dus",
    "karton": "dus",
    "ctn": "dus",
    "carton": "dus",
    "pack": "pack",
    "pak": "pack",
    "bungkus": "bungkus",
    "bks": "bungkus",
    "botol": "botol",
    "btl": "botol",
    "kaleng": "kaleng",
    "klg": "kaleng",
    "karung": "karung",
    "krg": "karung",
    "sak": "karung",
    "sachet": "sachet",
    "sct": "sachet",
    "renteng": "renteng",
    "rtg": "renteng",
    "ikat": "ikat",
    "ikt": "ikat",
    "tray": "tray",
    "krat": "krat",
    "toples": "toples",
    "tpl": "toples",
    "tabung": "tabung",
    "galon": "galon",
    "ember": "ember",
    "jerigen": "jerigen",
    "jrgn": "jerigen",
}


@dataclass(frozen=True)
class UnitConversionResult:
    """Exact conversion outcome from transaction unit into catalog base unit."""

    source_quantity: Decimal
    source_unit: str
    base_quantity: int
    base_unit: str
    conversion_factor: Decimal
    converted: bool
    base_unit_cost: Decimal | None


def normalize_unit(raw: str | None) -> str:
    """Trim, collapse whitespace, and lowercase a unit string deterministically."""
    return _WS_RE.sub(" ", (raw or "").strip()).lower()


def canonical_unit_name(raw: str | None) -> str:
    """Return canonical unit label (preserving non-packaging names normalized)."""
    norm = normalize_unit(raw)
    if norm in _PACKAGING_ALIASES:
        return _PACKAGING_ALIASES[norm]
    return norm


def get_unit_dimension(raw: str | None) -> tuple[str, Decimal] | None:
    """Return ``(dimension_key, canonical_multiplier)`` or ``None`` for unknown custom units."""
    norm = normalize_unit(raw)
    if not norm:
        return None
    if norm in _MASS_UNITS:
        return ("mass", _MASS_UNITS[norm])
    if norm in _VOLUME_UNITS:
        return ("volume", _VOLUME_UNITS[norm])
    if norm in _COUNT_UNITS:
        return ("count", _COUNT_UNITS[norm])
    if norm in _PACKAGING_ALIASES:
        return (f"pack:{_PACKAGING_ALIASES[norm]}", Decimal("1"))
    return None


def _parse_exact_decimal(value: int | Decimal | str, *, field_name: str) -> Decimal:
    if isinstance(value, bool):
        raise InvalidInventoryDataError(f"{field_name} tidak boleh berupa boolean.")
    if isinstance(value, float):
        raise InvalidInventoryDataError(
            f"{field_name} harus menggunakan bilangan bulat atau Decimal eksak, bukan float."
        )
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise InvalidInventoryDataError(f"{field_name} bukan angka yang valid.") from exc
    if not dec.is_finite():
        raise InvalidInventoryDataError(f"{field_name} harus berupa angka hingga (finite).")
    return dec


def _resolve_conversion_factor(
    src_norm: str,
    base_norm: str,
    *,
    pack_size: Decimal | None,
) -> Decimal:
    return _resolve_conversion_components(src_norm, base_norm, pack_size=pack_size)[0]


def _resolve_conversion_components(
    src_norm: str,
    base_norm: str,
    *,
    pack_size: Decimal | None,
) -> tuple[Decimal, Decimal, Decimal]:
    """Return ``(factor, multiplier_num, divisor_den)`` for exact unrounded arithmetic."""
    if src_norm == base_norm:
        return (Decimal("1"), Decimal("1"), Decimal("1"))

    src_dim = get_unit_dimension(src_norm)
    base_dim = get_unit_dimension(base_norm)

    if src_dim is not None and base_dim is not None and src_dim[0] == base_dim[0]:
        factor = (src_dim[1] / base_dim[1]).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
        return (factor, src_dim[1], base_dim[1])

    if src_dim is not None and base_dim is not None:
        d1, d2 = src_dim[0], base_dim[0]
        if {d1, d2} == {"mass", "volume"}:
            raise InvalidInventoryDataError(
                f"Konversi dari satuan massa '{src_norm}' dan volume '{base_norm}' tidak "
                "diizinkan tanpa informasi massa jenis (densitas)."
            )

    if src_norm in _PACKAGING_ALIASES or (src_dim is not None and src_dim[0].startswith("pack:")):
        if pack_size is None:
            raise InvalidInventoryDataError(
                f"Konversi satuan kemasan '{src_norm}' ke satuan dasar '{base_norm}' "
                "memerlukan konfigurasi isi per kemasan (pack_size)."
            )
        if base_dim is not None and base_dim[0].startswith("pack:"):
            raise InvalidInventoryDataError(
                f"Satuan kemasan '{src_norm}' tidak dapat dikonversi otomatis menjadi kemasan "
                f"berbeda '{base_norm}'."
            )
        return (pack_size, pack_size, Decimal("1"))

    if src_dim is not None and src_dim[0] == "count" and pack_size is not None:
        if base_dim is not None and base_dim[0].startswith("pack:"):
            raise InvalidInventoryDataError(
                f"Satuan '{src_norm}' tidak kompatibel dengan satuan kemasan '{base_norm}'."
            )
        return (pack_size, pack_size, Decimal("1"))

    if base_norm in _PACKAGING_ALIASES or (
        base_dim is not None and base_dim[0].startswith("pack:")
    ):
        raise InvalidInventoryDataError(
            f"Satuan '{src_norm}' tidak kompatibel dengan satuan kemasan '{base_norm}'."
        )

    if (
        src_dim is not None
        and base_dim is not None
        and {src_dim[0], base_dim[0]} != {"mass", "volume"}
    ):
        raise InvalidInventoryDataError(
            f"Konversi dari '{src_norm}' ke satuan dasar '{base_norm}' tidak boleh "
            "mengasumsikan berat/isi per buah tanpa konfigurasi isi kemasan (pack_size)."
        )

    raise InvalidInventoryDataError(
        f"Satuan transaksi '{src_norm}' tidak kompatibel dengan satuan dasar '{base_norm}'."
    )


def resolve_exact_conversion_factor(
    source_unit: str,
    base_unit: str,
    *,
    pack_size: Decimal | int | str | None = None,
) -> Decimal:
    """Validate unit compatibility and return the Decimal conversion factor to ``base_unit``."""
    src_norm = normalize_unit(source_unit)
    base_norm = normalize_unit(base_unit)
    if not src_norm:
        raise InvalidInventoryDataError("Satuan sumber tidak boleh kosong.")
    if not base_norm:
        raise InvalidInventoryDataError("Satuan dasar produk tidak boleh kosong.")

    parsed_pack: Decimal | None = None
    if pack_size is not None:
        parsed_pack = _parse_exact_decimal(pack_size, field_name="Isi kemasan (pack_size)")
        if parsed_pack <= 0:
            raise InvalidInventoryDataError("Isi kemasan (pack_size) harus lebih besar dari 0.")

    factor = _resolve_conversion_components(src_norm, base_norm, pack_size=parsed_pack)[0]
    return factor.normalize() if factor != Decimal("1") else Decimal("1")


def convert_quantity_exact_decimal(
    quantity: int | Decimal | str,
    source_unit: str,
    base_unit: str,
    *,
    pack_size: Decimal | int | str | None = None,
) -> tuple[Decimal, Decimal]:
    """Convert ``quantity`` from ``source_unit`` to exact ``Decimal`` quantity in ``base_unit``."""
    qty_dec = _parse_exact_decimal(quantity, field_name="Kuantitas")
    if qty_dec <= 0:
        raise InvalidInventoryDataError("Kuantitas harus lebih besar dari 0.")

    src_norm = normalize_unit(source_unit)
    base_norm = normalize_unit(base_unit)
    if not src_norm:
        raise InvalidInventoryDataError("Satuan sumber tidak boleh kosong.")
    if not base_norm:
        raise InvalidInventoryDataError("Satuan dasar produk tidak boleh kosong.")

    parsed_pack: Decimal | None = None
    if pack_size is not None:
        parsed_pack = _parse_exact_decimal(pack_size, field_name="Isi kemasan (pack_size)")
        if parsed_pack <= 0:
            raise InvalidInventoryDataError("Isi kemasan (pack_size) harus lebih besar dari 0.")

    factor, num, den = _resolve_conversion_components(src_norm, base_norm, pack_size=parsed_pack)
    exact_base = (qty_dec * num) / den
    clean_factor = factor.normalize() if factor != Decimal("1") else Decimal("1")
    return exact_base, clean_factor


def convert_to_base_unit(
    quantity: int | Decimal | str,
    source_unit: str | None,
    base_unit: str,
    *,
    unit_cost: Decimal | int | str | None = None,
    pack_size: Decimal | int | str | None = None,
) -> UnitConversionResult:
    """Convert ``quantity`` from ``source_unit`` to integer catalog ``base_unit`` safely."""
    qty_dec = _parse_exact_decimal(quantity, field_name="Kuantitas")
    if qty_dec <= 0:
        raise InvalidInventoryDataError("Kuantitas harus lebih besar dari 0.")

    base_norm = normalize_unit(base_unit)
    if not base_norm:
        raise InvalidInventoryDataError("Satuan dasar produk tidak boleh kosong.")

    parsed_cost: Decimal | None = None
    if unit_cost is not None:
        parsed_cost = _parse_exact_decimal(unit_cost, field_name="Harga beli per satuan")
        if parsed_cost < 0:
            raise InvalidInventoryDataError("Harga beli per satuan tidak boleh negatif.")

    parsed_pack: Decimal | None = None
    if pack_size is not None:
        parsed_pack = _parse_exact_decimal(pack_size, field_name="Isi kemasan (pack_size)")
        if parsed_pack <= 0:
            raise InvalidInventoryDataError("Isi kemasan (pack_size) harus lebih besar dari 0.")

    src_norm = normalize_unit(source_unit)
    if not src_norm:
        if qty_dec != qty_dec.to_integral_value():
            raise InvalidInventoryDataError(
                f"Kuantitas pada satuan dasar '{base_unit}' harus berupa bilangan bulat."
            )
        quantized_cost = (
            parsed_cost.quantize(_TWO_DEC, rounding=ROUND_HALF_UP)
            if parsed_cost is not None
            else None
        )
        return UnitConversionResult(
            source_quantity=qty_dec,
            source_unit=base_unit.strip(),
            base_quantity=int(qty_dec),
            base_unit=base_unit.strip(),
            conversion_factor=Decimal("1"),
            converted=False,
            base_unit_cost=quantized_cost,
        )

    factor = _resolve_conversion_factor(src_norm, base_norm, pack_size=parsed_pack)
    raw_base_qty = qty_dec * factor
    integral_base_qty = raw_base_qty.to_integral_value()
    src_display = source_unit.strip() if source_unit is not None else base_unit.strip()
    if raw_base_qty != integral_base_qty or integral_base_qty <= 0:
        raise InvalidInventoryDataError(
            f"Konversi {qty_dec} {src_display} ke '{base_unit.strip()}' menghasilkan "
            f"nilai pecahan ({raw_base_qty.normalize()}). Gunakan satuan dasar katalog yang "
            "lebih kecil (misalnya g atau ml) atau jumlah kelipatan bulat."
        )

    base_cost: Decimal | None = None
    if parsed_cost is not None:
        base_cost = (parsed_cost / factor).quantize(_TWO_DEC, rounding=ROUND_HALF_UP)

    converted = src_norm != base_norm and (
        factor != Decimal("1") or canonical_unit_name(src_norm) != canonical_unit_name(base_norm)
    )
    return UnitConversionResult(
        source_quantity=qty_dec,
        source_unit=src_norm,
        base_quantity=int(integral_base_qty),
        base_unit=base_unit.strip(),
        conversion_factor=factor.normalize() if factor != Decimal("1") else Decimal("1"),
        converted=converted,
        base_unit_cost=base_cost,
    )
