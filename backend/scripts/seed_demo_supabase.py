"""Idempotent Rich Demo Dataset Seeder + Supabase PostgreSQL SQL Generator.

Creates 4 ready-to-demo Kulakan accounts with realistic multi-day operational history
across every Kulakan module (POS, Shifts, FEFO Batches, BOM Recipes, Purchases,
Price Alerts, Shopping Lists, Consignment & Batch QR Shipments, Kitchen Waste,
Stock Opname, Operational Expenses, Financial Reports, Supplier Settlements,
Notifications, and Audit Trail):

1. Mitra UMKM (Owner):     owner.demo@kulakan.id     / KulakanDemo2026!
2. Administrator (Admin):  admin.demo@kulakan.id     / KulakanDemo2026!
3. Kasir (POS):            kasir.demo@kulakan.id     / KulakanDemo2026!
4. Mitra Supplier:         supplier.demo@kulakan.id  / KulakanDemo2026!

Usage:
    # Generate idempotent SQL ready to paste into Supabase SQL Editor:
    python -m scripts.seed_demo_supabase --emit-sql scripts/seed_demo_supabase.sql

    # Or seed directly into the configured DATABASE_URL (non-production or explicit --force):
    python -m scripts.seed_demo_supabase --apply
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Integer, Numeric, Table, Uuid, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from app.core.config.settings import get_settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import (
    AuditLog,
    Base,
    CashierShift,
    ConsignmentAgreement,
    ConsignmentReceipt,
    ConsignmentReceiptItem,
    ConsignmentShipment,
    ConsignmentShipmentItem,
    ConsignmentShipmentRevision,
    Expense,
    FinancialReport,
    InventoryBatch,
    KitchenWasteRecord,
    Notification,
    Payment,
    PaymentAttempt,
    PaymentStatusHistory,
    PriceChangeAlert,
    Product,
    ProductAlias,
    Purchase,
    PurchaseItem,
    Recipe,
    RecipeIngredient,
    Sale,
    SaleItem,
    ShoppingList,
    ShoppingListItem,
    StockCountItem,
    StockCountSession,
    StockMovement,
    Store,
    Supplier,
    SupplierProduct,
    SupplierQRIdentity,
    SupplierSettlementLine,
    SupplierSettlementStatement,
    User,
)
from app.db.session import DatabaseManager
from app.modules.products.validators import normalize_catalog_text

DEMO_PASSWORD = "KulakanDemo2026!"
DEMO_PARTNER_TOKEN = "KLK88A"


def _did(key: str) -> uuid.UUID:
    """Deterministic UUIDv5 so every demo entity is 100% idempotent across runs."""
    return uuid.uuid5(uuid.NAMESPACE_DNS, f"kulakan-demo-2026:{key}")


def build_demo_records(now: datetime | None = None) -> list[Any]:
    """Construct an ordered, FK-safe list of rich ORM records for the 4 demo accounts."""
    anchor = now or datetime.now(UTC).replace(microsecond=0)
    today = anchor.date()

    pw_hash = hash_password(DEMO_PASSWORD)

    store_id = _did("store:malioboro")
    owner_id = _did("user:owner")
    admin_id = _did("user:admin")
    cashier_id = _did("user:kasir")
    supplier_user_id = _did("user:supplier")

    # 4 Suppliers (1 linked portal account + 3 operational suppliers)
    sup_bakpia_id = _did("supplier:bu-sari")
    sup_pangan_id = _did("supplier:pangan-segar")
    sup_kopi_id = _did("supplier:roastery-merapi")
    sup_kotagede_id = _did("supplier:sentra-kotagede")

    qr_identity_id = _did("supplier-qr:bu-sari")

    # 16 Products (6 ingredients, 5 culinary/beverage menus, 5 consignment retail items)
    prod_ids = {
        "ayam": _did("product:ayam-fillet"),
        "susu": _did("product:susu-uht"),
        "minyak": _did("product:minyak-goreng"),
        "kopi_biji": _did("product:biji-kopi-merapi"),
        "gula_aren": _did("product:gula-aren-cair"),
        "beras": _did("product:beras-pulen"),
        "sate": _did("product:paket-sate-taichan"),
        "geprek": _did("product:nasi-ayam-geprek"),
        "kopi_susu": _did("product:kopi-susu-merapi"),
        "matcha": _did("product:es-matcha-aren"),
        "americano": _did("product:americano-merapi"),
        "bakpia_hijau": _did("product:bakpia-kacang-hijau"),
        "bakpia_cokelat": _did("product:bakpia-cokelat-keju"),
        "geplak": _did("product:geplak-bantul"),
        "yangko": _did("product:yangko-kotagede"),
        "kripik_tempe": _did("product:kripik-tempe-sagu"),
    }

    records: list[Any] = []

    # =========================================================================
    # 1. STORE
    # =========================================================================
    records.append(
        Store(
            id=store_id,
            name="Kedai Kulakan Malioboro (Demo)",
            status="active",
            timezone="Asia/Jakarta",
            expiry_warning_days=3,
            default_min_stock_threshold=5,
            business_type="hybrid",
            consignment_enabled=True,
            expiry_usable_until_policy="inclusive_expiry_date",
            max_store_admins=2,
            max_cashiers=3,
            partner_token=DEMO_PARTNER_TOKEN,
            partner_token_updated_at=anchor - timedelta(days=2),
            notification_preferences_json={
                "in_app_enabled": True,
                "expiry_alerts_enabled": True,
                "low_stock_alerts_enabled": True,
                "reconciliation_alerts_enabled": True,
                "transaction_alerts_enabled": True,
                "whatsapp_supplier_templates": {
                    "price_alert": (
                        "Halo {supplier_name}, kami dari {store_name} ingin konfirmasi "
                        "perubahan harga {product_name} ({current_price}/{unit})."
                    ),
                    "restock": (
                        "Halo {supplier_name}, {store_name} ingin pesan ulang "
                        "{product_name} sekitar {qty} {unit} untuk pengiriman besok pagi."
                    ),
                },
            },
            created_at=anchor - timedelta(days=21),
            updated_at=anchor,
        )
    )

    # =========================================================================
    # 2. 4 DEMO USERS (Owner, Admin, Kasir, Supplier)
    # =========================================================================
    records.extend(
        [
            User(
                id=owner_id,
                store_id=store_id,
                email="owner.demo@kulakan.id",
                email_verified=True,
                full_name="Budi Santoso (Mitra UMKM)",
                password_hash=pw_hash,
                role=UserRole.STORE_OWNER.value,
                account_status="active",
                is_active=True,
                password_changed_at=anchor - timedelta(days=21),
                created_at=anchor - timedelta(days=21),
                updated_at=anchor,
            ),
            User(
                id=admin_id,
                store_id=store_id,
                email="admin.demo@kulakan.id",
                email_verified=True,
                full_name="Rina Wijaya (Administrator)",
                password_hash=pw_hash,
                role=UserRole.STORE_ADMIN.value,
                account_status="active",
                is_active=True,
                password_changed_at=anchor - timedelta(days=18),
                created_at=anchor - timedelta(days=18),
                updated_at=anchor,
            ),
            User(
                id=cashier_id,
                store_id=store_id,
                email="kasir.demo@kulakan.id",
                email_verified=True,
                full_name="Andi Pratama (Kasir POS)",
                password_hash=pw_hash,
                role=UserRole.CASHIER.value,
                account_status="active",
                is_active=True,
                password_changed_at=anchor - timedelta(days=18),
                created_at=anchor - timedelta(days=18),
                updated_at=anchor,
            ),
            User(
                id=supplier_user_id,
                store_id=store_id,
                email="supplier.demo@kulakan.id",
                email_verified=True,
                full_name="Sari Dewi (UMKM Bakpia Bu Sari)",
                password_hash=pw_hash,
                role=UserRole.SUPPLIER.value,
                account_status="active",
                is_active=True,
                password_changed_at=anchor - timedelta(days=17),
                created_at=anchor - timedelta(days=17),
                updated_at=anchor,
            ),
        ]
    )

    # =========================================================================
    # 3. SUPPLIERS & QR IDENTITY
    # =========================================================================
    records.extend(
        [
            Supplier(
                id=sup_bakpia_id,
                store_id=store_id,
                user_id=supplier_user_id,
                supplier_code="SUP-DEMO-01",
                name="UMKM Bakpia Bu Sari",
                normalized_name=normalize_catalog_text("UMKM Bakpia Bu Sari"),
                contact_person="Ibu Sari Dewi",
                phone="081229001101",
                email="supplier.demo@kulakan.id",
                address="Jl. Pathuk No. 48, Ngampilan, Yogyakarta",
                business_location="Yogyakarta",
                cooperation_status="active",
                qr_code_id="KLK_QR_DEMO_BAKPIA_BUSARI_01",
                qr_is_active=True,
                whatsapp_phone_e164="+6281229001101",
                whatsapp_phone_verified=True,
                whatsapp_verified_at=anchor - timedelta(days=16),
                whatsapp_verified_by=owner_id,
                created_by=owner_id,
                created_at=anchor - timedelta(days=17),
                updated_at=anchor,
            ),
            Supplier(
                id=sup_pangan_id,
                store_id=store_id,
                user_id=None,
                supplier_code="SUP-DEMO-02",
                name="CV Pangan Segar Jogja",
                normalized_name=normalize_catalog_text("CV Pangan Segar Jogja"),
                contact_person="Pak Hendra",
                phone="081229002202",
                email="order@pangansegar.example.id",
                address="Pasar Kranggan Blok B-12, Yogyakarta",
                business_location="Sleman, Yogyakarta",
                cooperation_status="active",
                qr_is_active=False,
                whatsapp_phone_e164="+6281229002202",
                whatsapp_phone_verified=True,
                whatsapp_verified_at=anchor - timedelta(days=15),
                whatsapp_verified_by=owner_id,
                created_by=owner_id,
                created_at=anchor - timedelta(days=17),
                updated_at=anchor,
            ),
            Supplier(
                id=sup_kopi_id,
                store_id=store_id,
                user_id=None,
                supplier_code="SUP-DEMO-03",
                name="Roastery Merapi Coffee",
                normalized_name=normalize_catalog_text("Roastery Merapi Coffee"),
                contact_person="Mas Dimas",
                phone="081229003303",
                email="roast@merapicoffee.example.id",
                address="Jl. Kaliurang KM 9, Sleman, Yogyakarta",
                business_location="Sleman, Yogyakarta",
                cooperation_status="active",
                qr_is_active=False,
                whatsapp_phone_e164="+6281229003303",
                whatsapp_phone_verified=True,
                whatsapp_verified_at=anchor - timedelta(days=14),
                whatsapp_verified_by=owner_id,
                created_by=owner_id,
                created_at=anchor - timedelta(days=16),
                updated_at=anchor,
            ),
            Supplier(
                id=sup_kotagede_id,
                store_id=store_id,
                user_id=None,
                supplier_code="SUP-DEMO-04",
                name="Sentra Kue Tradisional Kotagede",
                normalized_name=normalize_catalog_text("Sentra Kue Tradisional Kotagede"),
                contact_person="Ibu Wati",
                phone="081229004404",
                email="kue@kotagede.example.id",
                address="Jl. Mondorakan No. 19, Kotagede, Yogyakarta",
                business_location="Kotagede, Yogyakarta",
                cooperation_status="active",
                qr_is_active=False,
                whatsapp_phone_e164="+6281229004404",
                whatsapp_phone_verified=True,
                whatsapp_verified_at=anchor - timedelta(days=14),
                whatsapp_verified_by=owner_id,
                created_by=owner_id,
                created_at=anchor - timedelta(days=15),
                updated_at=anchor,
            ),
        ]
    )

    records.append(
        SupplierQRIdentity(
            id=qr_identity_id,
            store_id=store_id,
            supplier_id=sup_bakpia_id,
            qr_code_id="KLK_QR_DEMO_BAKPIA_BUSARI_01",
            payload_version="V1",
            is_active=True,
            issued_at=anchor - timedelta(days=16),
            issued_by=owner_id,
        )
    )

    # =========================================================================
    # 4. 16 PRODUCTS & VOICE POS ALIASES
    # =========================================================================
    # (key, name, category, unit, sale_price, catalog_type, shelf_life_days,
    #  min_stock, target_stock, pref_supplier, purchase_unit, pack_size, aliases)
    products_spec: list[tuple[Any, ...]] = [
        (
            "ayam",
            "Ayam Fillet Segar",
            "Bahan Dapur",
            "gram",
            Decimal("0.00"),
            "ingredient",
            3,
            3000,
            6000,
            sup_pangan_id,
            "kg",
            Decimal("1000.000"),
            ["ayam", "dada fillet", "ayam fillet"],
        ),
        (
            "susu",
            "Susu UHT Barista",
            "Bahan Dapur",
            "ml",
            Decimal("0.00"),
            "ingredient",
            14,
            4000,
            8000,
            sup_pangan_id,
            "liter",
            Decimal("1000.000"),
            ["susu", "uht", "susu full cream"],
        ),
        (
            "minyak",
            "Minyak Goreng Premium",
            "Bahan Dapur",
            "ml",
            Decimal("0.00"),
            "ingredient",
            60,
            3000,
            6000,
            sup_pangan_id,
            "liter",
            Decimal("1000.000"),
            ["minyak", "minyak goreng"],
        ),
        (
            "kopi_biji",
            "Biji Kopi Arabika Merapi",
            "Bahan Minuman",
            "gram",
            Decimal("0.00"),
            "ingredient",
            45,
            1500,
            4000,
            sup_kopi_id,
            "kg",
            Decimal("1000.000"),
            ["kopi bubuk", "biji kopi", "arabika merapi"],
        ),
        (
            "gula_aren",
            "Gula Aren Cair Organik",
            "Bahan Minuman",
            "ml",
            Decimal("0.00"),
            "ingredient",
            30,
            2000,
            5000,
            sup_kopi_id,
            "liter",
            Decimal("1000.000"),
            ["gula aren", "sirup aren"],
        ),
        (
            "beras",
            "Beras Pulen Delanggu",
            "Bahan Dapur",
            "gram",
            Decimal("0.00"),
            "ingredient",
            90,
            5000,
            15000,
            sup_pangan_id,
            "kg",
            Decimal("1000.000"),
            ["beras", "beras pulen"],
        ),
        (
            "sate",
            "Paket Sate Taichan",
            "Menu Kuliner",
            "porsi",
            Decimal("28000.00"),
            "menu",
            1,
            None,
            None,
            None,
            None,
            None,
            ["taichan", "sate", "sate taichan"],
        ),
        (
            "geprek",
            "Nasi Ayam Geprek Sambal Bawang",
            "Menu Kuliner",
            "porsi",
            Decimal("26000.00"),
            "menu",
            1,
            None,
            None,
            None,
            None,
            None,
            ["geprek", "ayam geprek", "nasi geprek"],
        ),
        (
            "kopi_susu",
            "Kopi Susu Merapi",
            "Minuman",
            "gelas",
            Decimal("22000.00"),
            "menu",
            1,
            None,
            None,
            None,
            None,
            None,
            ["kopi susu", "kopi merapi", "es kopi"],
        ),
        (
            "matcha",
            "Es Matcha Latte Aren",
            "Minuman",
            "gelas",
            Decimal("24000.00"),
            "menu",
            1,
            None,
            None,
            None,
            None,
            None,
            ["matcha", "matcha latte", "es matcha"],
        ),
        (
            "americano",
            "Americano Dingin Merapi",
            "Minuman",
            "gelas",
            Decimal("18000.00"),
            "menu",
            1,
            None,
            None,
            None,
            None,
            None,
            ["americano", "kopi hitam", "es americano"],
        ),
        (
            "bakpia_hijau",
            "Bakpia Kacang Hijau",
            "Oleh-Oleh Konsinyasi",
            "kotak",
            Decimal("38000.00"),
            "standard",
            5,
            8,
            24,
            sup_bakpia_id,
            "kotak",
            Decimal("1.000"),
            ["bakpia", "bakpia ijo", "bakpia loro"],
        ),
        (
            "bakpia_cokelat",
            "Bakpia Cokelat Keju",
            "Oleh-Oleh Konsinyasi",
            "kotak",
            Decimal("42000.00"),
            "standard",
            6,
            6,
            18,
            sup_bakpia_id,
            "kotak",
            Decimal("1.000"),
            ["bakpia cokelat", "bakpia keju"],
        ),
        (
            "geplak",
            "Geplak Bantul Asli",
            "Oleh-Oleh Konsinyasi",
            "pak",
            Decimal("28000.00"),
            "standard",
            10,
            6,
            20,
            sup_bakpia_id,
            "pak",
            Decimal("1.000"),
            ["geplak", "geplak bantul"],
        ),
        (
            "yangko",
            "Yangko Khas Kotagede",
            "Oleh-Oleh Konsinyasi",
            "kotak",
            Decimal("25000.00"),
            "standard",
            4,
            5,
            15,
            sup_kotagede_id,
            "kotak",
            Decimal("1.000"),
            ["yangko", "yangko kotagede"],
        ),
        (
            "kripik_tempe",
            "Kripik Tempe Sagu",
            "Oleh-Oleh Konsinyasi",
            "pak",
            Decimal("18000.00"),
            "standard",
            21,
            8,
            24,
            sup_kotagede_id,
            "pak",
            Decimal("1.000"),
            ["kripik tempe", "keripik tempe", "tempe sagu"],
        ),
    ]

    prod_meta: dict[str, tuple[str, str, str, Decimal]] = {}
    for (
        key,
        name,
        cat,
        unit,
        price,
        ctype,
        shelf,
        min_stk,
        target_stk,
        pref_sup,
        p_unit,
        p_pack,
        aliases,
    ) in products_spec:
        pid = prod_ids[key]
        prod_meta[key] = (name, cat, unit, price)
        records.append(
            Product(
                id=pid,
                store_id=store_id,
                name=name,
                normalized_name=normalize_catalog_text(name),
                category=cat,
                unit=unit,
                sale_price=price,
                status="active",
                catalog_type=ctype,
                shelf_life_days=shelf,
                min_stock_threshold=min_stk,
                target_stock_level=target_stk,
                preferred_supplier_id=pref_sup,
                default_purchase_unit=p_unit,
                default_purchase_pack_size=p_pack,
                created_by=owner_id,
                updated_by=owner_id,
                created_at=anchor - timedelta(days=15),
                updated_at=anchor,
            )
        )
        for alias in aliases:
            records.append(
                ProductAlias(
                    id=_did(f"alias:{pid}:{alias}"),
                    product_id=pid,
                    alias=alias,
                    normalized_alias=normalize_catalog_text(alias),
                    is_active=True,
                    created_at=anchor - timedelta(days=15),
                )
            )

    # =========================================================================
    # 5. SUPPLIER PRODUCTS & CONSIGNMENT AGREEMENTS
    # =========================================================================
    supplier_prod_links = [
        (sup_bakpia_id, "bakpia_hijau", "Titipan rutin harian pukul 08:00 WIB"),
        (sup_bakpia_id, "bakpia_cokelat", "Varian premium kotak 15 pcs"),
        (sup_bakpia_id, "geplak", "Kemasan besek bambu 300g"),
        (sup_kotagede_id, "yangko", "Kirim pagi 2 hari sekali"),
        (sup_kotagede_id, "kripik_tempe", "Kemasan pouch 200g zipper"),
    ]
    for sup_id, pkey, note in supplier_prod_links:
        records.append(
            SupplierProduct(
                id=_did(f"sp:{sup_id}:{pkey}"),
                store_id=store_id,
                supplier_id=sup_id,
                product_id=prod_ids[pkey],
                relationship_status="active",
                notes=note,
                created_by=owner_id,
                created_at=anchor - timedelta(days=14),
                updated_at=anchor,
            )
        )

    ag_sari_id = _did("agreement:bu-sari-v1")
    ag_kotagede_id = _did("agreement:kotagede-v1")
    records.extend(
        [
            ConsignmentAgreement(
                id=ag_sari_id,
                store_id=store_id,
                supplier_id=sup_bakpia_id,
                agreement_number="AGR-DEMO-2026-01",
                terms_summary=(
                    "Bagi hasil 80% Mitra Pemasok / 20% Komisi Kedai Kulakan, "
                    "settlement mingguan tiap Senin, retur H+0 ED."
                ),
                terms_data={
                    "supplier_share_percent": 80,
                    "store_commission_percent": 20,
                    "settlement_cycle": "weekly",
                    "return_policy": "Retur produk kedaluwarsa ditanggung pemasok",
                },
                effective_from=today - timedelta(days=14),
                effective_until=today + timedelta(days=180),
                status="active",
                version=1,
                approved_by=owner_id,
                approved_at=anchor - timedelta(days=14),
                created_by=owner_id,
                updated_by=owner_id,
                created_at=anchor - timedelta(days=14),
                updated_at=anchor,
            ),
            ConsignmentAgreement(
                id=ag_kotagede_id,
                store_id=store_id,
                supplier_id=sup_kotagede_id,
                agreement_number="AGR-DEMO-2026-02",
                terms_summary=(
                    "Bagi hasil 75% Mitra Pemasok / 25% Komisi Kedai Kulakan, "
                    "settlement mingguan via transfer bank."
                ),
                terms_data={
                    "supplier_share_percent": 75,
                    "store_commission_percent": 25,
                    "settlement_cycle": "weekly",
                    "return_policy": "Tukar baru untuk kemasan bocor/rusak",
                },
                effective_from=today - timedelta(days=12),
                effective_until=today + timedelta(days=180),
                status="active",
                version=1,
                approved_by=owner_id,
                approved_at=anchor - timedelta(days=12),
                created_by=owner_id,
                updated_by=owner_id,
                created_at=anchor - timedelta(days=12),
                updated_at=anchor,
            ),
        ]
    )

    # =========================================================================
    # 6. PURCHASES (6 POs across 12 days: 5 confirmed + 1 awaiting_review)
    # =========================================================================
    po_ids = {
        "po1": _did("purchase:001"),
        "po2": _did("purchase:002"),
        "po3": _did("purchase:003"),
        "po4": _did("purchase:004"),
        "po5": _did("purchase:005"),
        "po6": _did("purchase:006"),
    }
    purchases_spec = [
        (
            "po1",
            sup_pangan_id,
            "PO-DEMO-2026-001",
            "CV Pangan Segar Jogja",
            "INV-PSG-1129",
            12,
            Decimal("394000.00"),
            "confirmed",
            "manual",
            "posted_to_inventory",
            "Belanja awal stok dapur & sembako minggu lalu",
            owner_id,
        ),
        (
            "po2",
            sup_kopi_id,
            "PO-DEMO-2026-002",
            "Roastery Merapi Coffee",
            "INV-RMC-1201",
            10,
            Decimal("426000.00"),
            "confirmed",
            "ocr_receipt",
            "posted_to_inventory",
            "Restock biji kopi arabika & gula aren batch 1",
            owner_id,
        ),
        (
            "po3",
            sup_pangan_id,
            "PO-DEMO-2026-003",
            "CV Pangan Segar Jogja",
            "INV-PSG-1205",
            6,
            Decimal("325000.00"),
            "confirmed",
            "manual",
            "posted_to_inventory",
            "Belanja bahan segar pertengahan minggu",
            owner_id,
        ),
        (
            "po4",
            sup_kopi_id,
            "PO-DEMO-2026-004",
            "Roastery Merapi Coffee",
            "INV-RMC-1208",
            3,
            Decimal("470000.00"),
            "confirmed",
            "ocr_receipt",
            "posted_to_inventory",
            "Nota OCR gula aren & kopi (terdeteksi kenaikan harga gula aren)",
            owner_id,
        ),
        (
            "po5",
            sup_pangan_id,
            "PO-DEMO-2026-005",
            "CV Pangan Segar Jogja",
            "INV-PSG-1210",
            1,
            Decimal("340000.00"),
            "confirmed",
            "ocr_receipt",
            "posted_to_inventory",
            "Nota OCR restock dapur (terverifikasi HITL Administrator & disetujui Owner)",
            owner_id,
        ),
        (
            "po6",
            sup_pangan_id,
            "PO-DEMO-2026-006",
            "CV Pangan Segar Jogja",
            "INV-PSG-1211-DRAFT",
            0,
            Decimal("216000.00"),
            "awaiting_review",
            "ocr_receipt",
            "not_posted",
            "Disiapkan Administrator dari foto nota pagi ini, menunggu approval Owner",
            None,
        ),
    ]
    for (
        pkey,
        sup_id,
        po_num,
        sup_name,
        inv_num,
        days_ago,
        total,
        status,
        src_type,
        post_status,
        notes,
        conf_by,
    ) in purchases_spec:
        ts = anchor - timedelta(days=days_ago)
        records.append(
            Purchase(
                id=po_ids[pkey],
                store_id=store_id,
                supplier_id=sup_id,
                purchase_number=po_num,
                supplier_name_snapshot=sup_name,
                invoice_number=inv_num,
                transaction_date=today - timedelta(days=days_ago),
                subtotal_amount=total,
                discount_amount=Decimal("0.00"),
                tax_amount=Decimal("0.00"),
                additional_fee_amount=Decimal("0.00"),
                total_amount=total,
                currency="IDR",
                status=status,
                source_type=src_type,
                inventory_posting_status=post_status,
                notes=notes,
                confirmed_by=conf_by,
                confirmed_at=ts if conf_by else None,
                created_by=admin_id,
                created_at=ts,
                updated_at=ts,
            )
        )

    # =========================================================================
    # 7. CONSIGNMENT RECEIPTS (3 confirmed receipts)
    # =========================================================================
    rec_1_id = _did("consign-receipt:001")
    rec_2_id = _did("consign-receipt:002")
    rec_3_id = _did("consign-receipt:003")

    records.extend(
        [
            ConsignmentReceipt(
                id=rec_1_id,
                store_id=store_id,
                supplier_id=sup_bakpia_id,
                agreement_id=ag_sari_id,
                receipt_number="KNS-REC-DEMO-001",
                received_at=anchor - timedelta(days=6),
                status="confirmed",
                inventory_posting_status="posted",
                notes="Titipan awal minggu UMKM Bakpia Bu Sari via QR",
                created_by=admin_id,
                updated_by=owner_id,
                confirmed_by=owner_id,
                confirmed_at=anchor - timedelta(days=6),
                created_at=anchor - timedelta(days=6),
                updated_at=anchor - timedelta(days=6),
            ),
            ConsignmentReceipt(
                id=rec_2_id,
                store_id=store_id,
                supplier_id=sup_bakpia_id,
                agreement_id=ag_sari_id,
                receipt_number="KNS-REC-DEMO-002",
                received_at=anchor - timedelta(days=2),
                status="confirmed",
                inventory_posting_status="posted",
                notes="Serah terima QR Pemasok terverifikasi di toko",
                created_by=admin_id,
                updated_by=owner_id,
                confirmed_by=owner_id,
                confirmed_at=anchor - timedelta(days=2),
                created_at=anchor - timedelta(days=2),
                updated_at=anchor - timedelta(days=2),
            ),
            ConsignmentReceipt(
                id=rec_3_id,
                store_id=store_id,
                supplier_id=sup_kotagede_id,
                agreement_id=ag_kotagede_id,
                receipt_number="KNS-REC-DEMO-003",
                received_at=anchor - timedelta(days=2),
                status="confirmed",
                inventory_posting_status="posted",
                notes="Penerimaan kue tradisional Kotagede (1 item perlu cek ED)",
                created_by=admin_id,
                updated_by=owner_id,
                confirmed_by=owner_id,
                confirmed_at=anchor - timedelta(days=2),
                created_at=anchor - timedelta(days=2),
                updated_at=anchor - timedelta(days=2),
            ),
        ]
    )

    ri_ids = {
        "r1_bkp": _did("cri:r1-bakpia"),
        "r1_bkc": _did("cri:r1-bakpia-cokelat"),
        "r2_bkp1": _did("cri:r2-bakpia-1"),
        "r2_bkp2": _did("cri:r2-bakpia-2"),
        "r2_bkc": _did("cri:r2-bakpia-cokelat"),
        "r2_gpl": _did("cri:r2-geplak"),
        "r3_ygk": _did("cri:r3-yangko"),
        "r3_krp1": _did("cri:r3-kripik-1"),
        "r3_krp2": _did("cri:r3-kripik-2"),
    }
    cri_specs = [
        (
            "r1_bkp",
            rec_1_id,
            "bakpia_hijau",
            1,
            20,
            "BCH-DEMO-BKP00",
            today - timedelta(days=1),
            "known",
            False,
            6,
        ),
        (
            "r1_bkc",
            rec_1_id,
            "bakpia_cokelat",
            2,
            12,
            "BCH-DEMO-BKC00",
            today,
            "known",
            False,
            6,
        ),
        (
            "r2_bkp1",
            rec_2_id,
            "bakpia_hijau",
            1,
            18,
            "BCH-DEMO-BKP01",
            today + timedelta(days=2),
            "known",
            False,
            2,
        ),
        (
            "r2_bkp2",
            rec_2_id,
            "bakpia_hijau",
            2,
            16,
            "BCH-DEMO-BKP02",
            today + timedelta(days=5),
            "known",
            False,
            1,
        ),
        (
            "r2_bkc",
            rec_2_id,
            "bakpia_cokelat",
            3,
            14,
            "BCH-DEMO-BKC01",
            today + timedelta(days=2),
            "known",
            False,
            2,
        ),
        (
            "r2_gpl",
            rec_2_id,
            "geplak",
            4,
            20,
            "BCH-DEMO-GPL01",
            today + timedelta(days=8),
            "known",
            False,
            2,
        ),
        (
            "r3_ygk",
            rec_3_id,
            "yangko",
            1,
            15,
            "BCH-DEMO-YGK01",
            today + timedelta(days=1),
            "known",
            False,
            2,
        ),
        (
            "r3_krp1",
            rec_3_id,
            "kripik_tempe",
            2,
            20,
            "BCH-DEMO-KRP01",
            today + timedelta(days=18),
            "known",
            False,
            2,
        ),
        (
            "r3_krp2",
            rec_3_id,
            "kripik_tempe",
            3,
            10,
            "BCH-DEMO-KRP02",
            None,
            "unknown_needs_inspection",
            True,
            1,
        ),
    ]
    for (
        ri_key,
        rec_id,
        pkey,
        line_no,
        qty,
        bref,
        exp_dt,
        exp_st,
        req_insp,
        d_ago,
    ) in cri_specs:
        pname, _, punit, _ = prod_meta[pkey]
        ts = anchor - timedelta(days=d_ago)
        records.append(
            ConsignmentReceiptItem(
                id=ri_ids[ri_key],
                receipt_id=rec_id,
                product_id=prod_ids[pkey],
                line_number=line_no,
                quantity=qty,
                product_name_snapshot=pname,
                unit_snapshot=punit,
                batch_reference=bref,
                expiration_date=exp_dt,
                expiration_status=exp_st,
                requires_expiry_inspection=req_insp,
                created_at=ts,
                updated_at=ts,
            )
        )

    # =========================================================================
    # 8. 18 INVENTORY BATCHES (FEFO Urgent + Needs Inspection + Low Stock + Healthy + Depleted)
    # =========================================================================
    batch_ids = {
        "ayam_old": _did("batch:ayam-depleted"),
        "ayam_urgent": _did("batch:ayam-urgent"),
        "ayam_fresh": _did("batch:ayam-fresh"),
        "susu_low": _did("batch:susu-low"),
        "minyak_1": _did("batch:minyak-1"),
        "minyak_2": _did("batch:minyak-2"),
        "kopi_low": _did("batch:kopi-low"),
        "aren_1": _did("batch:aren-1"),
        "aren_2": _did("batch:aren-2"),
        "beras_1": _did("batch:beras-1"),
        "beras_2": _did("batch:beras-2"),
        "bkp_old": _did("batch:bakpia-depleted"),
        "bkp_1": _did("batch:bakpia-urgent"),
        "bkp_2": _did("batch:bakpia-fresh"),
        "bkc_1": _did("batch:bakpia-cokelat-urgent"),
        "gpl_1": _did("batch:geplak-fresh"),
        "ygk_1": _did("batch:yangko-urgent"),
        "krp_1": _did("batch:kripik-fresh"),
        "krp_2": _did("batch:kripik-inspect"),
    }

    # (bkey, pkey, sup_id, rec_id, cri_key, po_key, code, src_type, origin,
    #  d_ago, init_q, rem_q, unit_cost, exp_days, exp_st, exp_src, exp_conf, req_insp, status)
    batches_spec: list[tuple[Any, ...]] = [
        (
            "ayam_old",
            "ayam",
            sup_pangan_id,
            None,
            None,
            "po1",
            "BCH-DEMO-AYM00",
            "store_owned",
            "verified_purchase",
            12,
            4000,
            0,
            Decimal("41.00"),
            -9,
            "known",
            "manual",
            True,
            False,
            "depleted",
        ),
        (
            "ayam_urgent",
            "ayam",
            sup_pangan_id,
            None,
            None,
            "po3",
            "BCH-DEMO-AYM01",
            "store_owned",
            "verified_purchase",
            3,
            4000,
            1850,
            Decimal("42.00"),
            1,  # H+1 -> Pakai Dulu
            "known",
            "manual",
            True,
            False,
            "active",
        ),
        (
            "ayam_fresh",
            "ayam",
            sup_pangan_id,
            None,
            None,
            "po5",
            "BCH-DEMO-AYM02",
            "store_owned",
            "verified_purchase",
            1,
            3000,
            3000,
            Decimal("42.00"),
            3,
            "known",
            "ocr_explicit",
            True,
            False,
            "active",
        ),
        (
            "susu_low",
            "susu",
            sup_pangan_id,
            None,
            None,
            "po3",
            "BCH-DEMO-SSU01",
            "store_owned",
            "verified_purchase",
            6,
            6000,
            2100,  # 2100 < min 4000 -> Beli Dulu!
            Decimal("19.00"),
            9,
            "known",
            "ocr_explicit",
            True,
            False,
            "active",
        ),
        (
            "minyak_1",
            "minyak",
            sup_pangan_id,
            None,
            None,
            "po1",
            "BCH-DEMO-MNY01",
            "store_owned",
            "verified_purchase",
            12,
            4000,
            1600,
            Decimal("16.00"),
            45,
            "known",
            "manual",
            True,
            False,
            "active",
        ),
        (
            "minyak_2",
            "minyak",
            sup_pangan_id,
            None,
            None,
            "po5",
            "BCH-DEMO-MNY02",
            "store_owned",
            "verified_purchase",
            1,
            4000,
            4000,
            Decimal("17.50"),
            60,
            "known",
            "ocr_explicit",
            True,
            False,
            "active",
        ),
        (
            "kopi_low",
            "kopi_biji",
            sup_kopi_id,
            None,
            None,
            "po2",
            "BCH-DEMO-KPI01",
            "store_owned",
            "verified_purchase",
            10,
            2000,
            950,  # 950 < min 1500 -> Beli Dulu!
            Decimal("150.00"),
            32,
            "known",
            "ocr_explicit",
            True,
            False,
            "active",
        ),
        (
            "aren_1",
            "gula_aren",
            sup_kopi_id,
            None,
            None,
            "po2",
            "BCH-DEMO-ARN01",
            "store_owned",
            "verified_purchase",
            10,
            3000,
            1100,
            Decimal("36.00"),
            14,
            "known",
            "manual",
            True,
            False,
            "active",
        ),
        (
            "aren_2",
            "gula_aren",
            sup_kopi_id,
            None,
            None,
            "po4",
            "BCH-DEMO-ARN02",
            "store_owned",
            "verified_purchase",
            3,
            3000,
            3000,
            Decimal("40.00"),
            26,
            "known",
            "ocr_explicit",
            True,
            False,
            "active",
        ),
        (
            "beras_1",
            "beras",
            sup_pangan_id,
            None,
            None,
            "po1",
            "BCH-DEMO-BRS01",
            "store_owned",
            "verified_purchase",
            12,
            10000,
            4200,
            Decimal("15.00"),
            75,
            "known",
            "manual",
            True,
            False,
            "active",
        ),
        (
            "beras_2",
            "beras",
            sup_pangan_id,
            None,
            None,
            "po5",
            "BCH-DEMO-BRS02",
            "store_owned",
            "verified_purchase",
            1,
            10000,
            10000,
            Decimal("14.40"),
            88,
            "known",
            "ocr_explicit",
            True,
            False,
            "active",
        ),
        (
            "bkp_old",
            "bakpia_hijau",
            sup_bakpia_id,
            rec_1_id,
            "r1_bkp",
            None,
            "BCH-DEMO-BKP00",
            "consignment",
            "verified_consignment",
            6,
            20,
            0,
            Decimal("30400.00"),
            -1,
            "known",
            "manual",
            True,
            False,
            "depleted",
        ),
        (
            "bkp_1",
            "bakpia_hijau",
            sup_bakpia_id,
            rec_2_id,
            "r2_bkp1",
            None,
            "BCH-DEMO-BKP01",
            "consignment",
            "verified_consignment",
            2,
            18,
            7,
            Decimal("30400.00"),
            2,  # H+2 -> Pakai Dulu
            "known",
            "manual",
            True,
            False,
            "active",
        ),
        (
            "bkp_2",
            "bakpia_hijau",
            sup_bakpia_id,
            rec_2_id,
            "r2_bkp2",
            None,
            "BCH-DEMO-BKP02",
            "consignment",
            "verified_consignment",
            1,
            16,
            16,
            Decimal("30400.00"),
            5,
            "known",
            "manual",
            True,
            False,
            "active",
        ),
        (
            "bkc_1",
            "bakpia_cokelat",
            sup_bakpia_id,
            rec_2_id,
            "r2_bkc",
            None,
            "BCH-DEMO-BKC01",
            "consignment",
            "verified_consignment",
            2,
            14,
            8,
            Decimal("33600.00"),
            2,  # H+2 -> Pakai Dulu
            "known",
            "manual",
            True,
            False,
            "active",
        ),
        (
            "gpl_1",
            "geplak",
            sup_bakpia_id,
            rec_2_id,
            "r2_gpl",
            None,
            "BCH-DEMO-GPL01",
            "consignment",
            "verified_consignment",
            2,
            20,
            12,
            Decimal("22400.00"),
            8,
            "known",
            "manual",
            True,
            False,
            "active",
        ),
        (
            "ygk_1",
            "yangko",
            sup_kotagede_id,
            rec_3_id,
            "r3_ygk",
            None,
            "BCH-DEMO-YGK01",
            "consignment",
            "verified_consignment",
            2,
            15,
            6,
            Decimal("18750.00"),
            1,  # H+1 -> Pakai Dulu
            "known",
            "manual",
            True,
            False,
            "active",
        ),
        (
            "krp_1",
            "kripik_tempe",
            sup_kotagede_id,
            rec_3_id,
            "r3_krp1",
            None,
            "BCH-DEMO-KRP01",
            "consignment",
            "verified_consignment",
            2,
            20,
            14,
            Decimal("13500.00"),
            18,
            "known",
            "manual",
            True,
            False,
            "active",
        ),
        (
            "krp_2",
            "kripik_tempe",
            sup_kotagede_id,
            rec_3_id,
            "r3_krp2",
            None,
            "BCH-DEMO-KRP02",
            "consignment",
            "verified_consignment",
            1,
            10,
            10,
            Decimal("13500.00"),
            None,
            "unknown_needs_inspection",
            "none",
            False,
            True,
            "pending_inspection",
        ),
    ]

    for (
        bkey,
        pkey,
        sup_id,
        rec_id,
        cri_key,
        po_key,
        code,
        src_type,
        origin,
        d_ago,
        init_q,
        rem_q,
        ucost,
        exp_days,
        exp_st,
        exp_src,
        exp_conf,
        req_insp,
        status,
    ) in batches_spec:
        pname, _, punit, _ = prod_meta[pkey]
        ts = anchor - timedelta(days=d_ago)
        records.append(
            InventoryBatch(
                id=batch_ids[bkey],
                store_id=store_id,
                product_id=prod_ids[pkey],
                supplier_id=sup_id,
                consignment_receipt_id=rec_id,
                consignment_receipt_item_id=ri_ids[cri_key] if cri_key else None,
                purchase_id=po_ids[po_key] if po_key else None,
                batch_code=code,
                source_type=src_type,
                origin_classification=origin,
                product_name_snapshot=pname,
                unit_snapshot=punit,
                received_at=ts,
                initial_quantity=init_q,
                remaining_quantity=rem_q,
                unit_cost=ucost,
                expiry_date=(today + timedelta(days=exp_days)) if exp_days is not None else None,
                expiration_status=exp_st,
                expiry_source=exp_src,
                expiry_confirmed=exp_conf,
                requires_expiry_inspection=req_insp,
                status=status,
                created_by=admin_id,
                created_at=ts,
                updated_at=anchor,
            )
        )

    # =========================================================================
    # 9. PURCHASE ITEMS (13 lines) & PRICE CHANGE ALERTS (3 alerts)
    # =========================================================================
    pi_ids = {
        "po1_minyak": _did("pi:po1-minyak"),
        "po1_beras": _did("pi:po1-beras"),
        "po1_ayam": _did("pi:po1-ayam"),
        "po2_kopi": _did("pi:po2-kopi"),
        "po2_aren": _did("pi:po2-aren"),
        "po3_ayam": _did("pi:po3-ayam"),
        "po3_susu": _did("pi:po3-susu"),
        "po4_aren": _did("pi:po4-aren"),
        "po4_kopi": _did("pi:po4-kopi"),
        "po5_minyak": _did("pi:po5-minyak"),
        "po5_ayam": _did("pi:po5-ayam"),
        "po5_beras": _did("pi:po5-beras"),
        "po6_susu": _did("pi:po6-susu"),
        "po6_ayam": _did("pi:po6-ayam"),
    }
    pi_specs = [
        (
            "po1_minyak",
            "po1",
            "minyak",
            "minyak_1",
            1,
            "Minyak Goreng 4 Liter",
            4,
            "liter",
            Decimal("16000.00"),
            Decimal("64000.00"),
            45,
            "manual",
            "manual",
            12,
        ),
        (
            "po1_beras",
            "po1",
            "beras",
            "beras_1",
            2,
            "Beras Pulen Delanggu 10kg",
            10,
            "kg",
            Decimal("15000.00"),
            Decimal("150000.00"),
            75,
            "manual",
            "manual",
            12,
        ),
        (
            "po1_ayam",
            "po1",
            "ayam",
            "ayam_old",
            3,
            "Dada Ayam Fillet 4kg",
            4,
            "kg",
            Decimal("45000.00"),
            Decimal("180000.00"),
            -9,
            "manual",
            "manual",
            12,
        ),
        (
            "po2_kopi",
            "po2",
            "kopi_biji",
            "kopi_low",
            1,
            "Arabika Merapi Roast 2kg",
            2,
            "kg",
            Decimal("159000.00"),
            Decimal("318000.00"),
            32,
            "ocr_explicit",
            "ocr_corrected",
            10,
        ),
        (
            "po2_aren",
            "po2",
            "gula_aren",
            "aren_1",
            2,
            "Gula Aren Cair Organik 3L",
            3,
            "liter",
            Decimal("36000.00"),
            Decimal("108000.00"),
            14,
            "manual",
            "ocr_corrected",
            10,
        ),
        (
            "po3_ayam",
            "po3",
            "ayam",
            "ayam_urgent",
            1,
            "Ayam Fillet Segar 4kg",
            4,
            "kg",
            Decimal("42000.00"),
            Decimal("168000.00"),
            1,
            "manual",
            "manual",
            6,
        ),
        (
            "po3_susu",
            "po3",
            "susu",
            "susu_low",
            2,
            "Susu UHT Barista 6L",
            6,
            "liter",
            Decimal("19000.00"),
            Decimal("114000.00"),
            9,
            "ocr_explicit",
            "manual",
            6,
        ),
        (
            "po4_aren",
            "po4",
            "gula_aren",
            "aren_2",
            1,
            "Gula Aren Cair Organik 3L",
            3,
            "liter",
            Decimal("40000.00"),
            Decimal("120000.00"),
            26,
            "ocr_explicit",
            "ocr_corrected",
            3,
        ),
        (
            "po4_kopi",
            "po4",
            "kopi_biji",
            None,
            2,
            "Arabika Merapi House Blend 2kg",
            2,
            "kg",
            Decimal("175000.00"),
            Decimal("350000.00"),
            40,
            "ocr_explicit",
            "ocr_corrected",
            3,
        ),
        (
            "po5_minyak",
            "po5",
            "minyak",
            "minyak_2",
            1,
            "Minyak Goreng Premium 4L",
            4,
            "liter",
            Decimal("17500.00"),
            Decimal("70000.00"),
            60,
            "ocr_explicit",
            "ocr_corrected",
            1,
        ),
        (
            "po5_ayam",
            "po5",
            "ayam",
            "ayam_fresh",
            2,
            "Dada Ayam Fillet 3kg",
            3,
            "kg",
            Decimal("42000.00"),
            Decimal("126000.00"),
            3,
            "ocr_explicit",
            "ocr_corrected",
            1,
        ),
        (
            "po5_beras",
            "po5",
            "beras",
            "beras_2",
            3,
            "Beras Pulen Delanggu 10kg",
            10,
            "kg",
            Decimal("14400.00"),
            Decimal("144000.00"),
            88,
            "ocr_explicit",
            "ocr_corrected",
            1,
        ),
        (
            "po6_susu",
            "po6",
            "susu",
            None,
            1,
            "Susu UHT Barista 6L",
            6,
            "liter",
            Decimal("19500.00"),
            Decimal("117000.00"),
            14,
            "ocr_explicit",
            "ocr",
            0,
        ),
        (
            "po6_ayam",
            "po6",
            "ayam",
            None,
            2,
            "Ayam Fillet Segar 2kg",
            2,
            "kg",
            Decimal("42000.00"),
            Decimal("84000.00"),
            3,
            "manual",
            "ocr_corrected",
            0,
        ),
    ]
    for (
        pikey,
        po_key,
        pkey,
        bkey,
        lno,
        raw_name,
        qty,
        unit,
        uprice,
        sub,
        exp_days,
        exp_src,
        entry_src,
        d_ago,
    ) in pi_specs:
        ts = anchor - timedelta(days=d_ago)
        pname, _, _, _ = prod_meta[pkey]
        records.append(
            PurchaseItem(
                id=pi_ids[pikey],
                store_id=store_id,
                purchase_id=po_ids[po_key],
                product_id=prod_ids[pkey],
                inventory_batch_id=batch_ids[bkey] if bkey else None,
                line_number=lno,
                raw_item_name=raw_name,
                normalized_item_name=normalize_catalog_text(pname),
                quantity=qty,
                unit=unit,
                unit_price=uprice,
                subtotal=sub,
                expiration_status="known",
                expiration_date=today + timedelta(days=exp_days),
                expiry_source=exp_src,
                entry_source=entry_src,
                mapping_status="mapped",
                created_at=ts,
                updated_at=ts,
            )
        )

    records.extend(
        [
            PriceChangeAlert(
                id=_did("price-alert:minyak-naik"),
                store_id=store_id,
                product_id=prod_ids["minyak"],
                supplier_id=sup_pangan_id,
                comparison_scope="same_supplier",
                baseline_purchase_item_id=pi_ids["po1_minyak"],
                latest_purchase_item_id=pi_ids["po5_minyak"],
                normalized_unit="liter",
                previous_unit_price=Decimal("16000.00"),
                current_unit_price=Decimal("17500.00"),
                price_delta=Decimal("1500.00"),
                change_percentage=Decimal("9.38"),
                direction="increase",
                severity="warning",
                status="open",
                dedup_key=f"demo:{store_id}:{pi_ids['po5_minyak']}",
                note="Harga Minyak Goreng di CV Pangan Segar Jogja naik Rp 1.500/liter.",
                created_at=anchor - timedelta(days=1),
                updated_at=anchor - timedelta(days=1),
            ),
            PriceChangeAlert(
                id=_did("price-alert:aren-naik"),
                store_id=store_id,
                product_id=prod_ids["gula_aren"],
                supplier_id=sup_kopi_id,
                comparison_scope="same_supplier",
                baseline_purchase_item_id=pi_ids["po2_aren"],
                latest_purchase_item_id=pi_ids["po4_aren"],
                normalized_unit="liter",
                previous_unit_price=Decimal("36000.00"),
                current_unit_price=Decimal("40000.00"),
                price_delta=Decimal("4000.00"),
                change_percentage=Decimal("11.11"),
                direction="increase",
                severity="high",
                status="open",
                dedup_key=f"demo:{store_id}:{pi_ids['po4_aren']}",
                note="Harga Gula Aren Cair naik Rp 4.000/liter (+11,11%). Perlu negosiasi WA.",
                created_at=anchor - timedelta(days=3),
                updated_at=anchor - timedelta(days=3),
            ),
            PriceChangeAlert(
                id=_did("price-alert:beras-turun"),
                store_id=store_id,
                product_id=prod_ids["beras"],
                supplier_id=sup_pangan_id,
                comparison_scope="same_supplier",
                baseline_purchase_item_id=pi_ids["po1_beras"],
                latest_purchase_item_id=pi_ids["po5_beras"],
                normalized_unit="kg",
                previous_unit_price=Decimal("15000.00"),
                current_unit_price=Decimal("14400.00"),
                price_delta=Decimal("-600.00"),
                change_percentage=Decimal("-4.00"),
                direction="decrease",
                severity="info",
                status="acknowledged",
                acknowledged_by=owner_id,
                acknowledged_at=anchor - timedelta(hours=18),
                dedup_key=f"demo:{store_id}:{pi_ids['po5_beras']}",
                note="Diskon panen raya Beras Pulen Delanggu (-4%).",
                created_at=anchor - timedelta(days=1),
                updated_at=anchor - timedelta(hours=18),
            ),
        ]
    )

    # =========================================================================
    # 10. CONSIGNMENT SHIPMENTS (5 shipments for Supplier Portal + Revisions)
    # =========================================================================
    ship_specs = [
        (
            "s38",
            "SHP-DEMO-2026-038",
            "KLK_BATCH_DEMO_SHP_2026_038",
            "whatsapp",
            "received_full",
            6,
            rec_1_id,
            admin_id,
            "Kirim pagi Senin: Bakpia Kacang Hijau 20 kotak & Bakpia Cokelat 12 kotak",
            "Diterima penuh oleh Kedai Kulakan Malioboro.",
            "Batch minggu lalu sudah habis terjual 100%.",
            [
                ("bakpia_hijau", 20, 20, 0, 0, -1, "accepted", "r1_bkp"),
                ("bakpia_cokelat", 12, 12, 0, 0, 0, "accepted", "r1_bkc"),
            ],
        ),
        (
            "s39",
            "SHP-DEMO-2026-039",
            "KLK_BATCH_DEMO_SHP_2026_039",
            "whatsapp",
            "received_full",
            4,
            None,
            admin_id,
            "Titip tambahan Geplak Bantul 10 pak untuk akhir pekan",
            "Diterima penuh dan langsung masuk display oleh-oleh.",
            "Pengiriman tambahan akhir pekan.",
            [
                ("geplak", 10, 10, 0, 0, 6, "accepted", None),
            ],
        ),
        (
            "s40",
            "SHP-DEMO-2026-040",
            "KLK_BATCH_DEMO_SHP_2026_040",
            "manual",
            "received_partial",
            3,
            None,
            admin_id,
            None,
            "Diterima sebagian (1 kotak penyok saat pengiriman motor).",
            "1 kotak Bakpia Cokelat dikembalikan ke kurir.",
            [
                ("bakpia_cokelat", 10, 9, 1, 0, 3, "partial", None),
            ],
        ),
        (
            "s41",
            "SHP-DEMO-2026-041",
            "KLK_BATCH_DEMO_SHP_2026_041",
            "whatsapp",
            "received_full",
            2,
            rec_2_id,
            admin_id,
            "Kirim pagi: Bakpia Hijau 18 kotak, Bakpia Cokelat 14 kotak, Geplak 20 pak",
            "Diterima penuh oleh Kedai Kulakan Malioboro.",
            "Masuk ke antrean FEFO utama.",
            [
                ("bakpia_hijau", 18, 18, 0, 0, 2, "accepted", "r2_bkp1"),
                ("bakpia_cokelat", 14, 14, 0, 0, 2, "accepted", "r2_bkc"),
                ("geplak", 20, 20, 0, 0, 8, "accepted", "r2_gpl"),
            ],
        ),
        (
            "s42",
            "SHP-DEMO-2026-042",
            "KLK_BATCH_DEMO_SHP_2026_042",
            "manual",
            "awaiting_receipt",
            0,
            None,
            None,
            None,
            "Dalam perjalanan ke Kedai Kulakan Malioboro.",
            "Titipan sore siap di-scan QR saat tiba di toko.",
            [
                ("bakpia_hijau", 12, 0, 0, 0, 5, "pending", None),
                ("bakpia_cokelat", 8, 0, 0, 0, 5, "pending", None),
            ],
        ),
    ]
    for (
        skey,
        snum,
        sqr,
        chan,
        st,
        d_ago,
        rec_id,
        acc_by,
        raw_msg,
        conf_msg,
        notes,
        items,
    ) in ship_specs:
        sid = _did(f"shipment:{skey}")
        ts = anchor - timedelta(days=d_ago, hours=2 if d_ago == 0 else 0)
        records.append(
            ConsignmentShipment(
                id=sid,
                store_id=store_id,
                supplier_id=sup_bakpia_id,
                agreement_id=ag_sari_id,
                shipment_number=snum,
                batch_qr_code=sqr,
                source_channel=chan,
                is_demo=False,
                status=st,
                whatsapp_sender_e164="+6281229001101",
                raw_message_text=raw_msg,
                confirmation_message_text=conf_msg,
                confirmed_by_supplier_at=ts,
                received_receipt_id=rec_id,
                accepted_by_user_id=acc_by,
                accepted_at=(ts + timedelta(hours=1)) if acc_by else None,
                notes=notes,
                created_at=ts,
                updated_at=ts + timedelta(hours=1),
            )
        )
        for idx, (pkey, dec_q, acc_q, dmg_q, rej_q, exp_d, insp_st, cri_key) in enumerate(
            items, start=1
        ):
            pname, _, punit, _ = prod_meta[pkey]
            records.append(
                ConsignmentShipmentItem(
                    id=_did(f"ship-item:{skey}-{idx}"),
                    shipment_id=sid,
                    line_number=idx,
                    declared_product_id=prod_ids[pkey],
                    declared_product_name=pname,
                    declared_quantity=dec_q,
                    declared_unit=punit,
                    received_product_id=prod_ids[pkey] if acc_q > 0 else None,
                    received_product_name_snapshot=pname if acc_q > 0 else None,
                    accepted_quantity=acc_q,
                    damaged_quantity=dmg_q,
                    rejected_quantity=rej_q,
                    expiration_date=today + timedelta(days=exp_d),
                    expiration_status="known",
                    inspection_status=insp_st,
                    consignment_receipt_item_id=ri_ids[cri_key] if cri_key else None,
                    created_at=ts,
                    updated_at=ts + timedelta(hours=1),
                )
            )
        records.append(
            ConsignmentShipmentRevision(
                id=_did(f"ship-rev:{skey}-created"),
                shipment_id=sid,
                store_id=store_id,
                actor_user_id=supplier_user_id,
                actor_type="supplier_whatsapp" if chan == "whatsapp" else "supplier_portal",
                event_type="shipment_declared",
                previous_status=None,
                new_status="awaiting_receipt",
                changes_json={"shipment_number": snum, "items_count": len(items)},
                reason="Deklarasi pengiriman konsinyasi oleh Mitra Pemasok",
                created_at=ts,
            )
        )
        if acc_by is not None:
            records.append(
                ConsignmentShipmentRevision(
                    id=_did(f"ship-rev:{skey}-accepted"),
                    shipment_id=sid,
                    store_id=store_id,
                    actor_user_id=acc_by,
                    actor_type="umkm_user",
                    event_type="shipment_accepted",
                    previous_status="awaiting_receipt",
                    new_status=st,
                    changes_json={"status": st, "accepted_by": "admin.demo@kulakan.id"},
                    reason=conf_msg,
                    created_at=ts + timedelta(hours=1),
                )
            )

    # =========================================================================
    # 11. 5 BOM RECIPES + INGREDIENTS (All 5 culinary/beverage menus covered!)
    # =========================================================================
    recipes_spec = [
        (
            "sate",
            "porsi",
            "Resep standar 150g dada ayam fillet + 20ml minyak per porsi",
            [
                ("ayam", Decimal("150.000"), "gram", "Potong dadu & marinasi jeruk nipis"),
                ("minyak", Decimal("20.000"), "ml", "Olesan panggangan & sambal"),
            ],
        ),
        (
            "geprek",
            "porsi",
            "Resep standar 160g ayam + 180g beras + 30ml minyak per porsi",
            [
                ("ayam", Decimal("160.000"), "gram", "Fillet crispy goreng tepung"),
                ("beras", Decimal("180.000"), "gram", "Nasi putih pulen hangat"),
                ("minyak", Decimal("30.000"), "ml", "Minyak goreng & siraman sambal bawang"),
            ],
        ),
        (
            "kopi_susu",
            "gelas",
            "Takaran 150ml Susu UHT + 18g Arabika Merapi + 25ml Gula Aren",
            [
                ("susu", Decimal("150.000"), "ml", "Susu UHT barista dingin"),
                ("kopi_biji", Decimal("18.000"), "gram", "Double shot espresso Merapi"),
                ("gula_aren", Decimal("25.000"), "ml", "Sirup gula aren organik"),
            ],
        ),
        (
            "matcha",
            "gelas",
            "Takaran 160ml Susu UHT + 20ml Gula Aren per gelas",
            [
                ("susu", Decimal("160.000"), "ml", "Susu UHT dingin"),
                ("gula_aren", Decimal("20.000"), "ml", "Pemanis aren organik"),
            ],
        ),
        (
            "americano",
            "gelas",
            "Takaran 18g Biji Kopi Arabika Merapi double shot",
            [
                ("kopi_biji", Decimal("18.000"), "gram", "Ekstraksi 36ml espresso"),
            ],
        ),
    ]
    for mkey, out_unit, cnote, ings in recipes_spec:
        rid = _did(f"recipe:{mkey}")
        records.append(
            Recipe(
                id=rid,
                store_id=store_id,
                menu_product_id=prod_ids[mkey],
                recipe_version=1,
                output_quantity=Decimal("1.000"),
                output_unit=out_unit,
                effective_from=anchor - timedelta(days=14),
                status="active",
                change_note=cnote,
                is_complete=True,
                created_by=owner_id,
                updated_by=owner_id,
                activated_by=owner_id,
                activated_at=anchor - timedelta(days=14),
                created_at=anchor - timedelta(days=14),
                updated_at=anchor - timedelta(days=14),
            )
        )
        for line_no, (ikey, qty, unit, pnote) in enumerate(ings, start=1):
            records.append(
                RecipeIngredient(
                    id=_did(f"recipe-ing:{mkey}:{ikey}"),
                    store_id=store_id,
                    recipe_id=rid,
                    ingredient_product_id=prod_ids[ikey],
                    line_number=line_no,
                    quantity=qty,
                    unit=unit,
                    preparation_notes=pnote,
                    created_at=anchor - timedelta(days=14),
                    updated_at=anchor - timedelta(days=14),
                )
            )

    # =========================================================================
    # 12. 7 CASHIER SHIFTS (6 closed H-6..H-1 + 1 active open shift today)
    #     & 28 SALES ACROSS 7 DAYS (Cash + Midtrans QRIS + Voice POS)
    # =========================================================================
    # Each sale tuple:
    # (tx_idx, days_ago, mins_offset, input_src, pay_method, status, [(prod_key, qty), ...])
    sales_plan: list[tuple[int, int, int, str, str, str, list[tuple[str, int]]]] = [
        # Day -6 (3 sales)
        (1, 6, 420, "manual", "cash", "paid", [("bakpia_hijau", 3), ("kopi_susu", 2)]),
        (2, 6, 300, "voice", "qris", "paid", [("sate", 3), ("matcha", 2), ("geplak", 2)]),
        (3, 6, 150, "manual", "cash", "paid", [("geprek", 4), ("americano", 3)]),
        # Day -5 (4 sales)
        (4, 5, 450, "manual", "cash", "paid", [("bakpia_hijau", 4), ("bakpia_cokelat", 2)]),
        (5, 5, 340, "voice", "qris", "paid", [("geprek", 3), ("kopi_susu", 3)]),
        (6, 5, 210, "manual", "qris", "paid", [("sate", 4), ("yangko", 2), ("americano", 2)]),
        (7, 5, 95, "manual", "cash", "paid", [("kripik_tempe", 4), ("matcha", 3)]),
        # Day -4 (4 sales)
        (8, 4, 460, "voice", "cash", "paid", [("bakpia_hijau", 5), ("geplak", 3)]),
        (9, 4, 330, "manual", "qris", "paid", [("sate", 3), ("geprek", 3), ("kopi_susu", 4)]),
        (10, 4, 200, "mixed", "qris", "paid", [("bakpia_cokelat", 3), ("matcha", 2)]),
        (11, 4, 80, "manual", "cash", "paid", [("yangko", 3), ("americano", 4)]),
        # Day -3 (4 sales)
        (12, 3, 440, "manual", "cash", "paid", [("bakpia_hijau", 4), ("kripik_tempe", 3)]),
        (13, 3, 310, "voice", "qris", "paid", [("geprek", 5), ("kopi_susu", 4)]),
        (14, 3, 190, "manual", "qris", "paid", [("sate", 4), ("matcha", 3), ("geplak", 2)]),
        (15, 3, 75, "manual", "cash", "paid", [("bakpia_cokelat", 3), ("americano", 2)]),
        # Day -2 (5 sales: 4 paid + 1 cancelled for realistic audit/history)
        (16, 2, 470, "manual", "cash", "paid", [("bakpia_hijau", 4), ("yangko", 3)]),
        (17, 2, 360, "voice", "qris", "paid", [("sate", 4), ("kopi_susu", 4)]),
        (18, 2, 260, "manual", "cash", "cancelled", [("geprek", 2), ("americano", 1)]),
        (19, 2, 210, "mixed", "qris", "paid", [("geprek", 4), ("matcha", 3), ("geplak", 3)]),
        (20, 2, 90, "manual", "cash", "paid", [("bakpia_cokelat", 2), ("kripik_tempe", 3)]),
        # Day -1 (4 sales)
        (21, 1, 430, "manual", "cash", "paid", [("bakpia_hijau", 3), ("geplak", 3), ("sate", 2)]),
        (22, 1, 320, "voice", "qris", "paid", [("geprek", 5), ("kopi_susu", 5)]),
        (
            23,
            1,
            190,
            "manual",
            "qris",
            "paid",
            [("bakpia_cokelat", 2), ("yangko", 3), ("matcha", 2)],
        ),
        (24, 1, 85, "manual", "cash", "paid", [("sate", 3), ("americano", 3), ("kripik_tempe", 2)]),
        # Today (4 paid sales in active open shift SHF-DEMO-001!)
        (25, 0, 175, "manual", "cash", "paid", [("bakpia_hijau", 4), ("sate", 2)]),
        (
            26,
            0,
            130,
            "voice",
            "qris",
            "paid",
            [("bakpia_hijau", 2), ("kopi_susu", 3), ("yangko", 2)],
        ),
        (27, 0, 80, "mixed", "qris", "paid", [("geprek", 3), ("matcha", 2), ("bakpia_cokelat", 2)]),
        (28, 0, 35, "manual", "cash", "paid", [("geplak", 3), ("sate", 2), ("kopi_susu", 3)]),
    ]

    # Group totals per day to build 100% arithmetically consistent shifts
    shift_stats: dict[int, dict[str, Any]] = {
        d: {"cash": Decimal("0.00"), "qris": Decimal("0.00"), "count": 0} for d in range(7)
    }
    sale_totals: dict[int, Decimal] = {}
    for tx_idx, d_ago, _, _, pay_m, st, lines in sales_plan:
        total = sum((prod_meta[pk][3] * q for pk, q in lines), Decimal("0.00"))
        sale_totals[tx_idx] = total
        if st == "paid":
            shift_stats[d_ago][pay_m] += total
            shift_stats[d_ago]["count"] += 1

    shift_ids: dict[int, uuid.UUID] = {}
    for d_ago in range(6, -1, -1):
        sid = _did("shift:demo-001") if d_ago == 0 else _did(f"shift:demo-h{d_ago:02d}")
        shift_ids[d_ago] = sid
        snum = "SHF-DEMO-001" if d_ago == 0 else f"SHF-DEMO-H{d_ago:02d}"
        opening = Decimal("300000.00")
        cash_tot = shift_stats[d_ago]["cash"]
        qris_tot = shift_stats[d_ago]["qris"]
        exp_cash = opening + cash_tot
        if d_ago == 0:
            records.append(
                CashierShift(
                    id=sid,
                    store_id=store_id,
                    cashier_id=cashier_id,
                    shift_number=snum,
                    status="open",
                    opened_at=anchor - timedelta(hours=4),
                    opening_cash=opening,
                    expected_cash=exp_cash,
                    cash_sales_total=cash_tot,
                    qris_sales_total=qris_tot,
                    total_transactions_count=shift_stats[d_ago]["count"],
                    opening_notes="Kas awal modal laci shift pagi hari ini",
                    created_at=anchor - timedelta(hours=4),
                    updated_at=anchor,
                )
            )
        else:
            variance = Decimal("-2000.00") if d_ago == 3 else Decimal("0.00")
            actual = exp_cash + variance
            opened = anchor - timedelta(days=d_ago, hours=9)
            closed = anchor - timedelta(days=d_ago, hours=1)
            records.append(
                CashierShift(
                    id=sid,
                    store_id=store_id,
                    cashier_id=cashier_id,
                    shift_number=snum,
                    status="closed",
                    opened_at=opened,
                    closed_at=closed,
                    opening_cash=opening,
                    expected_cash=exp_cash,
                    actual_cash=actual,
                    cash_variance=variance,
                    cash_sales_total=cash_tot,
                    qris_sales_total=qris_tot,
                    total_transactions_count=shift_stats[d_ago]["count"],
                    opening_notes=f"Modal awal shift harian H-{d_ago}",
                    closing_notes=(
                        "Selisih uang kembalian koin Rp 2.000 dicatat saat tutup laci"
                        if variance != 0
                        else "Kas fisik cocok 100% dengan catatan sistem"
                    ),
                    created_at=opened,
                    updated_at=closed,
                )
            )

    sale_ids: dict[int, uuid.UUID] = {}
    for tx_idx, d_ago, mins_off, in_src, pay_m, st, lines in sales_plan:
        sid = _did(f"sale:demo-{tx_idx:03d}")
        sale_ids[tx_idx] = sid
        tx_num = f"KUL-DEMO-2026-{tx_idx:03d}"
        ts = anchor - timedelta(days=d_ago, minutes=mins_off)
        total = sale_totals[tx_idx]
        is_paid = st == "paid"
        is_cancelled = st == "cancelled"
        gw_order = f"KLK-DEMO2026{tx_idx:04d}-P01" if (is_paid and pay_m == "qris") else None
        gw_tx = f"tx-demo-qris-{tx_idx:04d}" if (is_paid and pay_m == "qris") else None

        records.append(
            Sale(
                id=sid,
                store_id=store_id,
                cashier_id=cashier_id,
                shift_id=shift_ids[d_ago],
                transaction_number=tx_num,
                status=st,
                input_source=in_src,
                transaction_date=ts,
                subtotal=total,
                grand_total=total,
                currency="IDR",
                confirmed_by=cashier_id if is_paid else None,
                confirmed_at=(ts - timedelta(minutes=1)) if is_paid else None,
                cancelled_by=cashier_id if is_cancelled else None,
                cancelled_at=ts if is_cancelled else None,
                cancellation_reason=(
                    "Pelanggan mengganti pesanan sebelum bayar" if is_cancelled else None
                ),
                stock_deduction_status="deducted" if is_paid else "not_deducted",
                ingredient_deduction_status="completed" if is_paid else "not_applicable",
                refund_status="none",
                stock_deducted_at=ts if is_paid else None,
                paid_at=ts if is_paid else None,
                payment_reference=gw_order,
                payment_method=pay_m if is_paid else None,
                created_at=ts - timedelta(minutes=2),
                updated_at=ts,
            )
        )

        item_src = "voice" if in_src == "voice" else "manual"
        for lno, (pkey, qty) in enumerate(lines, start=1):
            pname, pcat, punit, uprice = prod_meta[pkey]
            records.append(
                SaleItem(
                    id=_did(f"sale-item:{tx_idx}-{lno}"),
                    sale_id=sid,
                    product_id=prod_ids[pkey],
                    line_number=lno,
                    product_name_snapshot=pname,
                    product_category_snapshot=pcat,
                    unit_snapshot=punit,
                    quantity=qty,
                    unit_price_snapshot=uprice,
                    subtotal=uprice * qty,
                    item_source=item_src,
                    created_at=ts - timedelta(minutes=2),
                    updated_at=ts,
                )
            )

        if is_paid:
            pay_id = _did(f"payment:{tx_idx:03d}")
            records.append(
                Payment(
                    id=pay_id,
                    store_id=store_id,
                    sale_id=sid,
                    provider="midtrans" if pay_m == "qris" else "cash",
                    payment_method=pay_m,
                    amount=total,
                    currency="IDR",
                    status="paid",
                    reconciliation_status="reconciled" if pay_m == "qris" else "none",
                    gateway_order_id=gw_order,
                    gateway_transaction_id=gw_tx,
                    paid_at=ts,
                    created_by=cashier_id,
                    created_at=ts - timedelta(minutes=1),
                    updated_at=ts,
                )
            )
            if pay_m == "qris":
                att_id = _did(f"payment-attempt:{tx_idx:03d}")
                records.append(
                    PaymentAttempt(
                        id=att_id,
                        store_id=store_id,
                        payment_id=pay_id,
                        sale_id=sid,
                        attempt_number=1,
                        provider="midtrans",
                        payment_method="qris",
                        acquirer="gopay",
                        amount=total,
                        currency="IDR",
                        gateway_order_id=gw_order,
                        gateway_transaction_id=gw_tx,
                        idempotency_key=f"demo-idem-qris-{tx_idx:04d}",
                        status="paid",
                        gateway_transaction_status="settlement",
                        fraud_status="accept",
                        gateway_status_code="200",
                        gateway_status_message="Success, transaction is found",
                        paid_at=ts,
                        created_by=cashier_id,
                        gateway_environment="sandbox",
                        created_at=ts - timedelta(minutes=1),
                        updated_at=ts,
                    )
                )
                records.append(
                    PaymentStatusHistory(
                        id=_did(f"payment-hist:{tx_idx:03d}"),
                        store_id=store_id,
                        payment_id=pay_id,
                        payment_attempt_id=att_id,
                        previous_status="pending",
                        new_status="paid",
                        gateway_transaction_status="settlement",
                        source="webhook",
                        reason="Midtrans QRIS webhook settlement verified",
                        actor_id=None,
                        created_at=ts,
                    )
                )

    # =========================================================================
    # 13. STOCK MOVEMENTS (16 ledger rows) & KITCHEN WASTE (4 records)
    # =========================================================================
    mv_waste_ayam = _did("movement:waste-ayam")
    mv_waste_susu = _did("movement:waste-susu")
    mv_waste_bakpia = _did("movement:waste-bakpia")
    mv_waste_beras = _did("movement:waste-beras")
    mv_opname_kopi = _did("movement:opname-kopi")

    movements_spec: list[tuple[Any, ...]] = [
        (
            _did("mv:in-ayam"),
            "ayam_urgent",
            "ayam",
            sup_pangan_id,
            "stock_in",
            4000,
            0,
            4000,
            "purchase",
            str(po_ids["po3"]),
            "Penerimaan PO-DEMO-2026-003",
            admin_id,
            "demo-mv-in-ayam",
            6,
        ),
        (
            _did("mv:in-susu"),
            "susu_low",
            "susu",
            sup_pangan_id,
            "stock_in",
            6000,
            0,
            6000,
            "purchase",
            str(po_ids["po3"]),
            "Penerimaan Susu UHT PO-DEMO-2026-003",
            admin_id,
            "demo-mv-in-susu",
            6,
        ),
        (
            _did("mv:in-bakpia"),
            "bkp_1",
            "bakpia_hijau",
            sup_bakpia_id,
            "stock_in",
            18,
            0,
            18,
            "consignment_receipt",
            str(rec_2_id),
            "Serah terima QR KNS-REC-DEMO-002",
            admin_id,
            "demo-mv-in-bakpia",
            2,
        ),
        (
            _did("mv:sale-bkp-1"),
            "bkp_1",
            "bakpia_hijau",
            sup_bakpia_id,
            "sale_deduction",
            -5,
            18,
            13,
            "sale",
            str(sale_ids[16]),
            "Penjualan POS FEFO Batch #1 (H-2)",
            cashier_id,
            "demo-mv-sale-bkp-1",
            2,
        ),
        (
            _did("mv:sale-bkp-2"),
            "bkp_1",
            "bakpia_hijau",
            sup_bakpia_id,
            "sale_deduction",
            -6,
            13,
            7,
            "sale",
            str(sale_ids[25]),
            "Penjualan POS FEFO Batch #1 (Hari Ini)",
            cashier_id,
            "demo-mv-sale-bkp-2",
            0,
        ),
        (
            _did("mv:sale-bkc"),
            "bkc_1",
            "bakpia_cokelat",
            sup_bakpia_id,
            "sale_deduction",
            -6,
            14,
            8,
            "sale",
            str(sale_ids[27]),
            "Penjualan POS Bakpia Cokelat",
            cashier_id,
            "demo-mv-sale-bkc",
            0,
        ),
        (
            _did("mv:sale-gpl"),
            "gpl_1",
            "geplak",
            sup_bakpia_id,
            "sale_deduction",
            -8,
            20,
            12,
            "sale",
            str(sale_ids[28]),
            "Penjualan POS Geplak Bantul",
            cashier_id,
            "demo-mv-sale-gpl",
            0,
        ),
        (
            _did("mv:sale-ygk"),
            "ygk_1",
            "yangko",
            sup_kotagede_id,
            "sale_deduction",
            -9,
            15,
            6,
            "sale",
            str(sale_ids[26]),
            "Penjualan POS Yangko Kotagede",
            cashier_id,
            "demo-mv-sale-ygk",
            0,
        ),
        (
            _did("mv:sale-krp"),
            "krp_1",
            "kripik_tempe",
            sup_kotagede_id,
            "sale_deduction",
            -6,
            20,
            14,
            "sale",
            str(sale_ids[24]),
            "Penjualan POS Kripik Tempe",
            cashier_id,
            "demo-mv-sale-krp",
            1,
        ),
        (
            _did("mv:bom-ayam"),
            "ayam_urgent",
            "ayam",
            sup_pangan_id,
            "recipe_consumption",
            -2000,
            4000,
            2000,
            "sale",
            str(sale_ids[25]),
            "Konsumsi BOM Sate Taichan & Ayam Geprek",
            cashier_id,
            "demo-mv-bom-ayam",
            0,
        ),
        (
            mv_waste_ayam,
            "ayam_urgent",
            "ayam",
            sup_pangan_id,
            "kitchen_waste",
            -150,
            2000,
            1850,
            "kitchen_waste",
            None,
            "Trimming lemak & susut persiapan dapur",
            admin_id,
            "demo-mv-waste-ayam",
            0,
        ),
        (
            _did("mv:bom-susu"),
            "susu_low",
            "susu",
            sup_pangan_id,
            "recipe_consumption",
            -3600,
            6000,
            2400,
            "sale",
            str(sale_ids[26]),
            "Konsumsi BOM Kopi Susu & Matcha Latte",
            cashier_id,
            "demo-mv-bom-susu",
            0,
        ),
        (
            mv_waste_susu,
            "susu_low",
            "susu",
            sup_pangan_id,
            "kitchen_waste",
            -300,
            2400,
            2100,
            "kitchen_waste",
            None,
            "Sisa foaming pitcher & tumpahan bar",
            admin_id,
            "demo-mv-waste-susu",
            1,
        ),
        (
            mv_waste_bakpia,
            "bkp_old",
            "bakpia_hijau",
            sup_bakpia_id,
            "kitchen_waste",
            -1,
            1,
            0,
            "kitchen_waste",
            None,
            "1 kotak pecah kemasan saat display",
            admin_id,
            "demo-mv-waste-bakpia",
            3,
        ),
        (
            mv_waste_beras,
            "beras_1",
            "beras",
            sup_pangan_id,
            "kitchen_waste",
            -400,
            4600,
            4200,
            "kitchen_waste",
            None,
            "Nasi berkerak di dasar rice cooker",
            admin_id,
            "demo-mv-waste-beras",
            2,
        ),
        (
            mv_opname_kopi,
            "kopi_low",
            "kopi_biji",
            sup_kopi_id,
            "stock_opname",
            -50,
            1000,
            950,
            "stock_count",
            None,
            "Selisih kalibrasi grinder saat Stock Opname OPN-DEMO-2026-001",
            owner_id,
            "demo-mv-opname-kopi",
            3,
        ),
    ]
    for (
        mvid,
        bkey,
        pkey,
        sup_id,
        mtype,
        qchg,
        qbef,
        qaft,
        rtype,
        rid,
        reason,
        actor,
        ikey,
        d_ago,
    ) in movements_spec:
        _, _, punit, _ = prod_meta[pkey]
        records.append(
            StockMovement(
                id=mvid,
                store_id=store_id,
                batch_id=batch_ids[bkey],
                product_id=prod_ids[pkey],
                supplier_id=sup_id,
                movement_type=mtype,
                quantity_change=qchg,
                quantity_before=qbef,
                quantity_after=qaft,
                unit_snapshot=punit,
                reference_type=rtype,
                reference_id=rid,
                reason=reason,
                actor_id=actor,
                idempotency_key=ikey,
                created_at=anchor - timedelta(days=d_ago, minutes=20),
            )
        )

    waste_specs = [
        (
            "ayam-001",
            "ayam",
            "ayam_urgent",
            "BCH-DEMO-AYM01",
            Decimal("150.000"),
            150,
            "prep_loss",
            "Trimming lemak & susut persiapan dapur",
            Decimal("42.00"),
            Decimal("6300.00"),
            mv_waste_ayam,
            0,
        ),
        (
            "susu-002",
            "susu",
            "susu_low",
            "BCH-DEMO-SSU01",
            Decimal("300.000"),
            300,
            "unused",
            "Sisa foaming pitcher & tumpahan bar",
            Decimal("19.00"),
            Decimal("5700.00"),
            mv_waste_susu,
            1,
        ),
        (
            "beras-003",
            "beras",
            "beras_1",
            "BCH-DEMO-BRS01",
            Decimal("400.000"),
            400,
            "cooking_error",
            "Nasi berkerak di dasar rice cooker saat jam makan siang",
            Decimal("15.00"),
            Decimal("6000.00"),
            mv_waste_beras,
            2,
        ),
        (
            "bakpia-004",
            "bakpia_hijau",
            "bkp_old",
            "BCH-DEMO-BKP00",
            Decimal("1.000"),
            1,
            "damaged",
            "1 kotak kemasan penyok sebelum retur",
            Decimal("30400.00"),
            Decimal("30400.00"),
            mv_waste_bakpia,
            3,
        ),
    ]
    for (
        wkey,
        pkey,
        bkey,
        bcode,
        q_in,
        q_base,
        wcat,
        reason,
        ucost,
        est_val,
        mvid,
        d_ago,
    ) in waste_specs:
        pname, _, punit, _ = prod_meta[pkey]
        ts = anchor - timedelta(days=d_ago, minutes=20)
        records.append(
            KitchenWasteRecord(
                id=_did(f"waste:{wkey}"),
                store_id=store_id,
                ingredient_product_id=prod_ids[pkey],
                ingredient_name_snapshot=pname,
                batch_id=batch_ids[bkey],
                batch_code_snapshot=bcode,
                allocation_status="allocated",
                quantity_input=q_in,
                unit_input=punit,
                conversion_factor=Decimal("1.000000"),
                quantity_base=q_base,
                base_unit=punit,
                waste_category=wcat,
                reason=reason,
                unit_cost_snapshot=ucost,
                estimated_cost_value=est_val,
                movement_id=mvid,
                idempotency_key=f"demo-waste-{wkey}",
                recorded_at=ts,
                recorded_by=admin_id,
                created_at=ts,
                updated_at=ts,
            )
        )

    # =========================================================================
    # 14. STOCK OPNAME SESSIONS (1 approved + 1 awaiting_approval)
    # =========================================================================
    opn_1_id = _did("opname:001")
    opn_2_id = _did("opname:002")
    records.extend(
        [
            StockCountSession(
                id=opn_1_id,
                store_id=store_id,
                count_number="OPN-DEMO-2026-001",
                count_date=today - timedelta(days=3),
                period_start_utc=anchor - timedelta(days=4),
                period_end_utc=anchor - timedelta(days=3),
                status="approved",
                notes="Stock opname mingguan dapur & bar kopi selesai diverifikasi Owner",
                created_by=admin_id,
                approved_by=owner_id,
                approved_at=anchor - timedelta(days=3),
                created_at=anchor - timedelta(days=3, hours=1),
                updated_at=anchor - timedelta(days=3),
            ),
            StockCountSession(
                id=opn_2_id,
                store_id=store_id,
                count_number="OPN-DEMO-2026-002",
                count_date=today,
                period_start_utc=anchor - timedelta(days=1),
                period_end_utc=anchor,
                status="awaiting_approval",
                notes="Stock opname harian sore diajukan Administrator, menunggu persetujuan Owner",
                created_by=admin_id,
                created_at=anchor - timedelta(minutes=45),
                updated_at=anchor - timedelta(minutes=30),
            ),
            StockCountItem(
                id=_did("opname-item:001-kopi"),
                store_id=store_id,
                session_id=opn_1_id,
                product_id=prod_ids["kopi_biji"],
                batch_id=batch_ids["kopi_low"],
                product_name_snapshot="Biji Kopi Arabika Merapi",
                batch_code_snapshot="BCH-DEMO-KPI01",
                unit_snapshot="gram",
                opening_stock=1400,
                purchase_receipt_in=0,
                adjustment_in=0,
                sales_consumption_out=400,
                waste_out=0,
                other_out=0,
                theoretical_closing_stock=1000,
                system_current_stock=1000,
                physical_closing_stock=950,
                variance_quantity=-50,
                variance_reason="Kalibrasi dial-in espresso pagi",
                adjustment_movement_id=mv_opname_kopi,
                created_at=anchor - timedelta(days=3, hours=1),
                updated_at=anchor - timedelta(days=3),
            ),
            StockCountItem(
                id=_did("opname-item:002-susu"),
                store_id=store_id,
                session_id=opn_2_id,
                product_id=prod_ids["susu"],
                batch_id=batch_ids["susu_low"],
                product_name_snapshot="Susu UHT Barista",
                batch_code_snapshot="BCH-DEMO-SSU01",
                unit_snapshot="ml",
                opening_stock=3300,
                purchase_receipt_in=0,
                adjustment_in=0,
                sales_consumption_out=900,
                waste_out=300,
                other_out=0,
                theoretical_closing_stock=2100,
                system_current_stock=2100,
                physical_closing_stock=2050,
                variance_quantity=-50,
                variance_reason="Sisa di karton terakhir sedikit berkurang",
                created_at=anchor - timedelta(minutes=45),
                updated_at=anchor - timedelta(minutes=30),
            ),
            StockCountItem(
                id=_did("opname-item:002-bakpia"),
                store_id=store_id,
                session_id=opn_2_id,
                product_id=prod_ids["bakpia_hijau"],
                batch_id=batch_ids["bkp_1"],
                product_name_snapshot="Bakpia Kacang Hijau",
                batch_code_snapshot="BCH-DEMO-BKP01",
                unit_snapshot="kotak",
                opening_stock=13,
                purchase_receipt_in=0,
                adjustment_in=0,
                sales_consumption_out=6,
                waste_out=0,
                other_out=0,
                theoretical_closing_stock=7,
                system_current_stock=7,
                physical_closing_stock=7,
                variance_quantity=0,
                variance_reason="Cocok 100%",
                created_at=anchor - timedelta(minutes=45),
                updated_at=anchor - timedelta(minutes=30),
            ),
        ]
    )

    # =========================================================================
    # 15. PROCUREMENT SHOPPING LISTS (2 lists: 1 purchased + 1 ready_for_review)
    # =========================================================================
    shl_1_id = _did("shl:001")
    shl_2_id = _did("shl:002")
    records.extend(
        [
            ShoppingList(
                id=shl_1_id,
                store_id=store_id,
                list_number="SHL-DEMO-2026-001",
                title="Belanja Restock Dapur Awal Minggu",
                status="purchased",
                planned_for_date=today - timedelta(days=1),
                notes="Sudah dibeli via PO-DEMO-2026-005",
                total_estimated_cost=Decimal("340000.00"),
                linked_purchase_id=po_ids["po5"],
                created_by=admin_id,
                approved_by=owner_id,
                approved_at=anchor - timedelta(days=2),
                updated_by=owner_id,
                created_at=anchor - timedelta(days=2),
                updated_at=anchor - timedelta(days=1),
            ),
            ShoppingList(
                id=shl_2_id,
                store_id=store_id,
                list_number="SHL-DEMO-2026-002",
                title="Rencana Belanja Besok Pagi (Prioritas Stok Menipis)",
                status="ready_for_review",
                planned_for_date=today + timedelta(days=1),
                notes="Auto-rekomendasi untuk Susu UHT & Biji Kopi yang di bawah batas minimum",
                total_estimated_cost=Decimal("644000.00"),
                created_by=admin_id,
                updated_by=admin_id,
                created_at=anchor - timedelta(hours=1),
                updated_at=anchor - timedelta(minutes=30),
            ),
            ShoppingListItem(
                id=_did("shl-item:002-1"),
                store_id=store_id,
                shopping_list_id=shl_2_id,
                line_number=1,
                product_id=prod_ids["susu"],
                item_name_snapshot="Susu UHT Barista",
                preferred_supplier_id=sup_pangan_id,
                recommended_quantity=Decimal("6.000"),
                planned_quantity=Decimal("6.000"),
                purchased_quantity=Decimal("0.000"),
                unit="liter",
                estimated_unit_price=Decimal("19000.00"),
                estimated_subtotal=Decimal("114000.00"),
                reason_code="low_stock",
                reason_detail="Stok 2.100 ml di bawah batas minimum 4.000 ml",
                status="pending",
                created_at=anchor - timedelta(hours=1),
                updated_at=anchor - timedelta(hours=1),
            ),
            ShoppingListItem(
                id=_did("shl-item:002-2"),
                store_id=store_id,
                shopping_list_id=shl_2_id,
                line_number=2,
                product_id=prod_ids["kopi_biji"],
                item_name_snapshot="Biji Kopi Arabika Merapi",
                preferred_supplier_id=sup_kopi_id,
                recommended_quantity=Decimal("3.000"),
                planned_quantity=Decimal("3.000"),
                purchased_quantity=Decimal("0.000"),
                unit="kg",
                estimated_unit_price=Decimal("150000.00"),
                estimated_subtotal=Decimal("450000.00"),
                reason_code="low_stock",
                reason_detail="Stok 950 g di bawah batas minimum 1.500 g",
                status="pending",
                created_at=anchor - timedelta(hours=1),
                updated_at=anchor - timedelta(hours=1),
            ),
            ShoppingListItem(
                id=_did("shl-item:002-3"),
                store_id=store_id,
                shopping_list_id=shl_2_id,
                line_number=3,
                product_id=prod_ids["gula_aren"],
                item_name_snapshot="Gula Aren Cair Organik",
                preferred_supplier_id=sup_kopi_id,
                recommended_quantity=Decimal("2.000"),
                planned_quantity=Decimal("2.000"),
                purchased_quantity=Decimal("0.000"),
                unit="liter",
                estimated_unit_price=Decimal("40000.00"),
                estimated_subtotal=Decimal("80000.00"),
                reason_code="price_watch",
                reason_detail="Konfirmasi harga dulu via WA karena naik +11,11%",
                status="pending",
                created_at=anchor - timedelta(hours=1),
                updated_at=anchor - timedelta(hours=1),
            ),
        ]
    )

    # =========================================================================
    # 16. OPERATIONAL EXPENSES (8 expenses across 7 days)
    # =========================================================================
    expenses_spec = [
        (
            "001",
            6,
            "utilities",
            "Token listrik toko & air PDAM mingguan",
            "PLN / PDAM Jogja",
            Decimal("150000.00"),
            "bank_transfer",
            owner_id,
        ),
        (
            "002",
            5,
            "packaging",
            "Gelas cup 16oz, tutup dome & sedotan kertas",
            "Toko Kemasan Beringharjo",
            Decimal("95000.00"),
            "cash",
            admin_id,
        ),
        (
            "003",
            4,
            "supplies",
            "Es batu kristal 20kg & tisu makan",
            "Depot Es Malioboro",
            Decimal("45000.00"),
            "cash",
            admin_id,
        ),
        (
            "004",
            3,
            "transport",
            "Bensin & parkir belanja pasar Kranggan",
            "SPBU Tugu Jogja",
            Decimal("35000.00"),
            "cash",
            admin_id,
        ),
        (
            "005",
            2,
            "maintenance",
            "Servis karet gasket mesin espresso",
            "Teknisi Kopi Jogja",
            Decimal("110000.00"),
            "qris",
            owner_id,
        ),
        (
            "006",
            1,
            "marketing",
            "Cetak standing banner promo paket kopi + bakpia",
            "Percetakan Gejayan",
            Decimal("85000.00"),
            "qris",
            owner_id,
        ),
        (
            "007",
            0,
            "utilities",
            "Isi ulang LPG 12kg dapur hari ini",
            "Agen Gas Malioboro",
            Decimal("120000.00"),
            "cash",
            admin_id,
        ),
        (
            "008",
            0,
            "packaging",
            "Paper bowl, tusuk sate & kantong takeaway",
            "Toko Plastik Beringharjo",
            Decimal("65000.00"),
            "cash",
            owner_id,
        ),
    ]
    for code, d_ago, cat, desc, vendor, amt, pmethod, creator in expenses_spec:
        ts = anchor - timedelta(days=d_ago, hours=3)
        records.append(
            Expense(
                id=_did(f"expense:{code}"),
                store_id=store_id,
                expense_number=f"EXP-DEMO-2026-{code}",
                expense_date=today - timedelta(days=d_ago),
                category=cat,
                description=desc,
                vendor_name=vendor,
                amount=amt,
                currency="IDR",
                payment_method=pmethod,
                status="recorded",
                created_by=creator,
                created_at=ts,
                updated_at=ts,
            )
        )

    # =========================================================================
    # 17. FINANCIAL REPORTS (2 reports) & SUPPLIER SETTLEMENTS (2 statements)
    # =========================================================================
    fin_prev_id = _did("fin-report:prev-week")
    fin_curr_id = _did("fin-report:curr-week")

    records.extend(
        [
            FinancialReport(
                id=fin_prev_id,
                store_id=store_id,
                report_number="FIN-DEMO-2026-W49",
                report_type="weekly",
                period_start=today - timedelta(days=13),
                period_end=today - timedelta(days=7),
                timezone="Asia/Jakarta",
                currency="IDR",
                status="approved",
                version=1,
                verified_transaction_count=24,
                excluded_unverified_transaction_count=0,
                total_units_sold=118,
                gross_sales=Decimal("4850000.00"),
                discount_total=Decimal("0.00"),
                returns_adjustment_total=Decimal("0.00"),
                net_sales=Decimal("4850000.00"),
                cash_payments_received=Decimal("2790000.00"),
                digital_payments_received=Decimal("2060000.00"),
                total_payments_received=Decimal("4850000.00"),
                store_owned_net_sales=Decimal("3150000.00"),
                consignment_net_sales=Decimal("1700000.00"),
                store_owned_cogs=Decimal("1260000.00"),
                supplier_entitlement_total=Decimal("1340000.00"),
                store_consignment_commission=Decimal("360000.00"),
                gross_profit=Decimal("2250000.00"),
                total_operating_expenses=Decimal("620000.00"),
                estimated_net_profit=Decimal("1630000.00"),
                cogs_completeness_status="complete",
                missing_cost_units_count=0,
                has_unresolved_issues=False,
                data_quality_warnings_json=[],
                report_snapshot_json={
                    "summary": "Laporan keuangan mingguan periode lalu telah disetujui Owner.",
                    "margin_pct": 33.6,
                },
                prepared_by=owner_id,
                prepared_at=anchor - timedelta(days=6),
                approved_by=owner_id,
                approved_at=anchor - timedelta(days=6),
                approval_note="Cocok dengan mutasi rekening & laci kas.",
                created_at=anchor - timedelta(days=6),
                updated_at=anchor - timedelta(days=6),
            ),
            FinancialReport(
                id=fin_curr_id,
                store_id=store_id,
                report_number="FIN-DEMO-2026-W50",
                report_type="weekly",
                period_start=today - timedelta(days=6),
                period_end=today,
                timezone="Asia/Jakarta",
                currency="IDR",
                status="draft",
                version=1,
                verified_transaction_count=27,
                excluded_unverified_transaction_count=0,
                total_units_sold=186,
                gross_sales=Decimal("5980000.00"),
                discount_total=Decimal("0.00"),
                returns_adjustment_total=Decimal("0.00"),
                net_sales=Decimal("5980000.00"),
                cash_payments_received=Decimal("2862000.00"),
                digital_payments_received=Decimal("3118000.00"),
                total_payments_received=Decimal("5980000.00"),
                store_owned_net_sales=Decimal("3420000.00"),
                consignment_net_sales=Decimal("2560000.00"),
                store_owned_cogs=Decimal("1340000.00"),
                supplier_entitlement_total=Decimal("2014000.00"),
                store_consignment_commission=Decimal("546000.00"),
                gross_profit=Decimal("2626000.00"),
                total_operating_expenses=Decimal("705000.00"),
                estimated_net_profit=Decimal("1921000.00"),
                cogs_completeness_status="complete",
                missing_cost_units_count=0,
                has_unresolved_issues=False,
                data_quality_warnings_json=[],
                report_snapshot_json={
                    "summary": "Draft laporan mingguan berjalan siap direview Owner.",
                    "margin_pct": 32.1,
                },
                prepared_by=owner_id,
                prepared_at=anchor - timedelta(minutes=25),
                created_at=anchor - timedelta(minutes=25),
                updated_at=anchor - timedelta(minutes=25),
            ),
        ]
    )

    stl_1_id = _did("settlement:sari-w49")
    stl_2_id = _did("settlement:sari-w50")
    records.extend(
        [
            SupplierSettlementStatement(
                id=stl_1_id,
                store_id=store_id,
                financial_report_id=fin_prev_id,
                supplier_id=sup_bakpia_id,
                statement_number="STL-DEMO-2026-W49-01",
                period_start=today - timedelta(days=13),
                period_end=today - timedelta(days=7),
                currency="IDR",
                status="settled",
                consignment_units_sold=34,
                consignment_units_returned=0,
                consignment_units_damaged=0,
                gross_consignment_sales=Decimal("1264000.00"),
                discount_adjustment=Decimal("0.00"),
                return_damage_adjustment=Decimal("0.00"),
                net_consignment_sales=Decimal("1264000.00"),
                supplier_entitlement_amount=Decimal("1011200.00"),
                store_commission_amount=Decimal("252800.00"),
                has_unresolved_terms=False,
                unresolved_issues_json=[],
                agreement_snapshots_json=[
                    {
                        "agreement_number": "AGR-DEMO-2026-01",
                        "supplier_share_percent": 80,
                        "store_commission_percent": 20,
                    }
                ],
                settled_by=owner_id,
                settled_at=anchor - timedelta(days=6),
                settlement_method="bank_transfer_manual",
                settlement_reference="TRF-BCA-20261206-BUSARI",
                settlement_note="Transfer bagi hasil minggu lalu ke rekening BCA Ibu Sari Dewi",
                created_at=anchor - timedelta(days=6),
                updated_at=anchor - timedelta(days=6),
            ),
            SupplierSettlementStatement(
                id=stl_2_id,
                store_id=store_id,
                financial_report_id=fin_curr_id,
                supplier_id=sup_bakpia_id,
                statement_number="STL-DEMO-2026-W50-01",
                period_start=today - timedelta(days=6),
                period_end=today,
                currency="IDR",
                status="ready_for_settlement",
                consignment_units_sold=54,
                consignment_units_returned=0,
                consignment_units_damaged=1,
                gross_consignment_sales=Decimal("1960000.00"),
                discount_adjustment=Decimal("0.00"),
                return_damage_adjustment=Decimal("0.00"),
                net_consignment_sales=Decimal("1960000.00"),
                supplier_entitlement_amount=Decimal("1568000.00"),
                store_commission_amount=Decimal("392000.00"),
                has_unresolved_terms=False,
                unresolved_issues_json=[],
                agreement_snapshots_json=[
                    {
                        "agreement_number": "AGR-DEMO-2026-01",
                        "supplier_share_percent": 80,
                        "store_commission_percent": 20,
                    }
                ],
                created_at=anchor - timedelta(minutes=25),
                updated_at=anchor - timedelta(minutes=25),
            ),
            SupplierSettlementLine(
                id=_did("stl-line:w50-bakpia-hijau"),
                store_id=store_id,
                statement_id=stl_2_id,
                sale_id=sale_ids[25],
                batch_id=batch_ids["bkp_1"],
                product_id=prod_ids["bakpia_hijau"],
                agreement_id=ag_sari_id,
                agreement_version=1,
                line_type="sale",
                product_name_snapshot="Bakpia Kacang Hijau",
                quantity=29,
                unit_sale_price=Decimal("38000.00"),
                gross_amount=Decimal("1102000.00"),
                net_amount=Decimal("1102000.00"),
                sharing_scheme="percentage",
                supplier_rate_pct=Decimal("80.000"),
                store_rate_pct=Decimal("20.000"),
                supplier_share_amount=Decimal("881600.00"),
                store_commission_amount=Decimal("220400.00"),
                note="Akumulasi penjualan Bakpia Kacang Hijau minggu ini",
                created_at=anchor - timedelta(minutes=25),
            ),
            SupplierSettlementLine(
                id=_did("stl-line:w50-bakpia-cokelat"),
                store_id=store_id,
                statement_id=stl_2_id,
                sale_id=sale_ids[27],
                batch_id=batch_ids["bkc_1"],
                product_id=prod_ids["bakpia_cokelat"],
                agreement_id=ag_sari_id,
                agreement_version=1,
                line_type="sale",
                product_name_snapshot="Bakpia Cokelat Keju",
                quantity=12,
                unit_sale_price=Decimal("42000.00"),
                gross_amount=Decimal("504000.00"),
                net_amount=Decimal("504000.00"),
                sharing_scheme="percentage",
                supplier_rate_pct=Decimal("80.000"),
                store_rate_pct=Decimal("20.000"),
                supplier_share_amount=Decimal("403200.00"),
                store_commission_amount=Decimal("100800.00"),
                note="Akumulasi penjualan Bakpia Cokelat Keju minggu ini",
                created_at=anchor - timedelta(minutes=25),
            ),
            SupplierSettlementLine(
                id=_did("stl-line:w50-geplak"),
                store_id=store_id,
                statement_id=stl_2_id,
                sale_id=sale_ids[28],
                batch_id=batch_ids["gpl_1"],
                product_id=prod_ids["geplak"],
                agreement_id=ag_sari_id,
                agreement_version=1,
                line_type="sale",
                product_name_snapshot="Geplak Bantul Asli",
                quantity=13,
                unit_sale_price=Decimal("28000.00"),
                gross_amount=Decimal("364000.00"),
                net_amount=Decimal("364000.00"),
                sharing_scheme="percentage",
                supplier_rate_pct=Decimal("80.000"),
                store_rate_pct=Decimal("20.000"),
                supplier_share_amount=Decimal("291200.00"),
                store_commission_amount=Decimal("72800.00"),
                note="Akumulasi penjualan Geplak Bantul minggu ini",
                created_at=anchor - timedelta(minutes=25),
            ),
        ]
    )

    # =========================================================================
    # 18. IN-APP NOTIFICATIONS (6 notifications across Owner & Admin)
    # =========================================================================
    notifs_spec = [
        (
            "expiry-ayam",
            owner_id,
            UserRole.STORE_OWNER.value,
            "expiry_warning",
            "critical",
            "Batch Ayam Fillet Segar mendekati kedaluwarsa (H+1)",
            "Batch BCH-DEMO-AYM01 tersisa 1.850 gram dan perlu diprioritaskan hari ini.",
            "inventory_batch",
            batch_ids["ayam_urgent"],
            60,
        ),
        (
            "expiry-yangko",
            admin_id,
            UserRole.STORE_ADMIN.value,
            "expiry_warning",
            "critical",
            "Yangko Khas Kotagede mendekati kedaluwarsa (H+1)",
            "Batch BCH-DEMO-YGK01 tersisa 6 kotak. Dorong promo bundel di kasir.",
            "inventory_batch",
            batch_ids["ygk_1"],
            50,
        ),
        (
            "low-susu",
            admin_id,
            UserRole.STORE_ADMIN.value,
            "low_stock",
            "warning",
            "Stok Susu UHT Barista di bawah batas minimum",
            "Tersisa 2.100 ml dari batas minimum 4.000 ml. Sudah masuk SHL-DEMO-2026-002.",
            "product",
            prod_ids["susu"],
            40,
        ),
        (
            "low-kopi",
            owner_id,
            UserRole.STORE_OWNER.value,
            "low_stock",
            "warning",
            "Stok Biji Kopi Arabika Merapi menipis",
            "Tersisa 950 gram dari batas minimum 1.500 gram. Hubungi Roastery Merapi.",
            "product",
            prod_ids["kopi_biji"],
            35,
        ),
        (
            "opname-approval",
            owner_id,
            UserRole.STORE_OWNER.value,
            "report_approval_required",
            "info",
            "Stock Opname OPN-DEMO-2026-002 menunggu persetujuan",
            "Diajukan oleh Rina Wijaya (Administrator) untuk verifikasi akhir hari.",
            "stock_count_session",
            opn_2_id,
            25,
        ),
        (
            "qris-settled",
            owner_id,
            UserRole.STORE_OWNER.value,
            "transaction_status",
            "info",
            "Pembayaran QRIS KUL-DEMO-2026-027 terverifikasi otomatis",
            "Settlement Midtrans senilai Rp 210.000 tercatat pada shift SHF-DEMO-001.",
            "sale",
            sale_ids[27],
            15,
        ),
    ]
    for (
        nkey,
        rec_uid,
        rec_role,
        ntype,
        sev,
        title,
        msg,
        ent_type,
        ent_id,
        mins_ago,
    ) in notifs_spec:
        ts = anchor - timedelta(minutes=mins_ago)
        records.append(
            Notification(
                id=_did(f"notif:{nkey}"),
                store_id=store_id,
                recipient_user_id=rec_uid,
                recipient_role=rec_role,
                notification_type=ntype,
                severity=sev,
                title=title,
                message=msg,
                related_entity_type=ent_type,
                related_entity_id=ent_id,
                deduplication_key=f"demo-notif:{nkey}",
                channel="in_app",
                is_read=False,
                created_at=ts,
                updated_at=ts,
            )
        )

    # =========================================================================
    # 19. AUDIT LOGS (10 rich cross-role audit entries)
    # =========================================================================
    audits_spec = [
        (
            "create-admin",
            owner_id,
            UserRole.STORE_OWNER.value,
            "user.created",
            "user",
            admin_id,
            {"email": "admin.demo@kulakan.id", "role": "store_admin"},
            {"created_by_owner": "owner.demo@kulakan.id"},
            18,
        ),
        (
            "create-kasir",
            owner_id,
            UserRole.STORE_OWNER.value,
            "user.created",
            "user",
            cashier_id,
            {"email": "kasir.demo@kulakan.id", "role": "cashier"},
            {"created_by_owner": "owner.demo@kulakan.id"},
            18,
        ),
        (
            "verify-wa-busari",
            owner_id,
            UserRole.STORE_OWNER.value,
            "supplier.whatsapp_verified",
            "supplier",
            sup_bakpia_id,
            {"whatsapp_phone_e164": "+6281229001101", "verified": True},
            {"supplier_code": "SUP-DEMO-01"},
            16,
        ),
        (
            "partner-token-gen",
            owner_id,
            UserRole.STORE_OWNER.value,
            "store.partner_token_refreshed",
            "store",
            store_id,
            {"partner_token": DEMO_PARTNER_TOKEN},
            {"store_name": "Kedai Kulakan Malioboro (Demo)"},
            2,
        ),
        (
            "purchase-confirm-5",
            owner_id,
            UserRole.STORE_OWNER.value,
            "purchase.confirmed",
            "purchase",
            po_ids["po5"],
            {"status": "confirmed", "total_amount": "340000.00"},
            {"prepared_by_admin": "admin.demo@kulakan.id"},
            1,
        ),
        (
            "purchase-submit-6",
            admin_id,
            UserRole.STORE_ADMIN.value,
            "purchase.submitted_for_review",
            "purchase",
            po_ids["po6"],
            {"status": "awaiting_review", "total_amount": "216000.00"},
            {"invoice_number": "INV-PSG-1211-DRAFT"},
            0,
        ),
        (
            "waste-record-ayam",
            admin_id,
            UserRole.STORE_ADMIN.value,
            "waste.recorded",
            "kitchen_waste_record",
            _did("waste:ayam-001"),
            {"ingredient": "Ayam Fillet Segar", "quantity_base": 150, "category": "prep_loss"},
            {"batch_code": "BCH-DEMO-AYM01"},
            0,
        ),
        (
            "opname-submit-2",
            admin_id,
            UserRole.STORE_ADMIN.value,
            "stock_count.submitted",
            "stock_count_session",
            opn_2_id,
            {"count_number": "OPN-DEMO-2026-002", "status": "awaiting_approval"},
            {"items_counted": 2},
            0,
        ),
        (
            "shift-close-h01",
            cashier_id,
            UserRole.CASHIER.value,
            "shift.closed",
            "cashier_shift",
            shift_ids[1],
            {"shift_number": "SHF-DEMO-H01", "status": "closed", "cash_variance": "0.00"},
            {"cashier": "kasir.demo@kulakan.id"},
            1,
        ),
        (
            "shift-open-001",
            cashier_id,
            UserRole.CASHIER.value,
            "shift.opened",
            "cashier_shift",
            shift_ids[0],
            {"shift_number": "SHF-DEMO-001", "opening_cash": "300000.00"},
            {"cashier": "kasir.demo@kulakan.id"},
            0,
        ),
    ]
    for akey, act_id, act_role, action, etype, eid, new_v, meta_v, d_ago in audits_spec:
        records.append(
            AuditLog(
                id=_did(f"audit:{akey}"),
                store_id=store_id,
                actor_id=act_id,
                actor_role=act_role,
                action=action,
                entity_type=etype,
                entity_id=eid,
                new_value=new_v,
                metadata_json=meta_v,
                created_at=anchor - timedelta(days=d_ago, minutes=10),
            )
        )

    return records


def _format_pg_literal(value: Any, column_type: Any) -> str:
    """Format a Python value cleanly as a Supabase/PostgreSQL SQL literal."""
    if value is None:
        return "NULL"
    if isinstance(column_type, Boolean) or isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(column_type, Uuid) or isinstance(value, uuid.UUID):
        return f"'{value}'"
    if isinstance(column_type, (JSON, JSONB)) or isinstance(value, (dict, list)):
        escaped = json.dumps(value, ensure_ascii=False).replace("'", "''")
        return f"'{escaped}'::jsonb"
    if isinstance(column_type, Numeric) or isinstance(value, Decimal):
        return str(value)
    if isinstance(column_type, Integer) or isinstance(value, int):
        return str(value)
    if isinstance(value, datetime):
        dt = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
        return f"'{dt.isoformat()}'::timestamptz"
    if isinstance(value, date):
        if isinstance(column_type, DateTime):
            dt = datetime(value.year, value.month, value.day, tzinfo=UTC)
            return f"'{dt.isoformat()}'::timestamptz"
        return f"'{value.isoformat()}'::date"
    escaped_str = str(value).replace("'", "''")
    return f"'{escaped_str}'"


def generate_supabase_sql(output_path: Path, now: datetime | None = None) -> str:
    """Emit an idempotent PostgreSQL SQL script for Supabase SQL Editor."""
    records = build_demo_records(now=now)
    lines: list[str] = [
        "-- =============================================================================",
        "-- Kulakan Rich Demo Dataset (4 Akun Siap Demo + Riwayat 7-14 Hari Lengkap)",
        "-- Jalankan AFTER `schema_supabase.sql` (atau `alembic upgrade head`).",
        "-- Idempotent (ON CONFLICT DO NOTHING) sehingga aman dijalankan ulang.",
        "--",
        "-- Akun Demo (Password semua akun: KulakanDemo2026!):",
        "--   1. Mitra UMKM (Owner):  owner.demo@kulakan.id",
        "--   2. Administrator:        admin.demo@kulakan.id",
        "--   3. Kasir (POS):          kasir.demo@kulakan.id",
        "--   4. Mitra Supplier:       supplier.demo@kulakan.id",
        f"--   Partner Token UMKM:     {DEMO_PARTNER_TOKEN}",
        f"--   Total Record SQL:       {len(records)} baris lintas seluruh modul",
        "-- =============================================================================",
        "",
        "BEGIN;",
        "",
    ]

    for obj in records:
        table: Table = obj.__table__
        cols: list[str] = []
        vals: list[str] = []
        for col in table.columns:
            val = getattr(obj, col.name)
            if val is None and col.server_default is not None:
                continue
            cols.append(f'"{col.name}"')
            vals.append(_format_pg_literal(val, col.type))
        lines.append(
            f'INSERT INTO "{table.name}" ({", ".join(cols)}) '
            f"VALUES ({', '.join(vals)}) ON CONFLICT DO NOTHING;"
        )

    lines.extend(["", "COMMIT;", ""])
    sql_text = "\n".join(lines)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(sql_text, encoding="utf-8")
    return sql_text


def seed_demo_to_session(session: Session, now: datetime | None = None) -> dict[str, int]:
    """Seed all 4 demo accounts & operational records idempotently into `session`."""
    records = build_demo_records(now=now)
    inserted = 0
    for obj in records:
        table: Table = obj.__table__
        pk_col = next(iter(table.primary_key.columns))
        pk_val = getattr(obj, pk_col.name)
        existing = session.scalars(select(obj.__class__).where(pk_col == pk_val)).first()
        if existing is None:
            session.add(obj)
            session.flush()
            inserted += 1
    session.commit()
    return {"total_records": len(records), "inserted": inserted}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Kulakan 4-Account Rich Demo Seeder & SQL")
    parser.add_argument(
        "--emit-sql",
        default="scripts/seed_demo_supabase.sql",
        help="Output path for Supabase SQL script",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Also insert directly into configured DATABASE_URL",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow --apply even when APP_ENV=production",
    )
    args = parser.parse_args(argv)

    out_path = Path(args.emit_sql)
    generate_supabase_sql(out_path)
    print(f"Generated Supabase SQL seed at: {out_path}")

    if args.apply:
        settings = get_settings()
        if settings.app_env == "production" and not args.force:
            print(
                "Refusing --apply in APP_ENV=production without --force. "
                "Use the generated SQL in Supabase SQL Editor instead.",
                file=sys.stderr,
            )
            return 2
        db_manager = DatabaseManager(settings)
        try:
            Base.metadata.create_all(db_manager.engine)
            with db_manager.session_factory() as session:
                stats = seed_demo_to_session(session)
                print(f"Seed applied cleanly: {stats}")
        finally:
            db_manager.dispose()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
