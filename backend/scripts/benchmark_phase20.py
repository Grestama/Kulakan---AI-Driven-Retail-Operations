"""Phase 20 — Comprehensive Isolated Latency Audit & Performance Benchmark Script.

Measures actual backend, API, database, OpenCV preprocessing, internal rule-based NLU,
idempotency, FEFO scaling, and concurrency latencies across all 12 Kulakan modules using
monotonic `time.perf_counter()` and SQLAlchemy cursor event hooks.

SAFETY GUARANTEES:
- Strictly uses an isolated temporary file-backed SQLite database for all write/CRUD benchmarks.
- NEVER writes to, mutates, or deletes data on the configured Supabase PostgreSQL database.
- Optional read-only probe against Supabase executes ONLY `SELECT 1`, catalog reads, and `EXPLAIN`.
- NEVER calls paid external AI APIs (Whisper / PaddleOCR / LLM) or real Midtrans endpoints.
- NEVER prints credentials or secrets.

Usage:
    cd backend
    .\\.venv\\Scripts\\python.exe scripts/benchmark_phase20.py
"""

from __future__ import annotations

import concurrent.futures
import csv
import io
import json
import math
import os
import re
import statistics
import struct
import sys
import tempfile
import threading
import time
import uuid
import wave
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFilter
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import Session

# Ensure backend root is importable when executed directly
BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config.settings import Settings, get_settings  # noqa: E402
from app.core.security.password import hash_password  # noqa: E402
from app.core.security.permissions import UserRole  # noqa: E402
from app.db.models import (  # noqa: E402
    AuditLog,
    Base,
    ConsignmentAgreement,
    ConsignmentReceipt,
    ConsignmentReceiptItem,
    Expense,
    InventoryBatch,
    Notification,
    Payment,
    PaymentAttempt,
    Product,
    ProductAlias,
    Sale,
    SaleItem,
    StockMovement,
    Store,
    Supplier,
    SupplierProduct,
    User,
)
from app.db.session import DatabaseManager  # noqa: E402
from app.integrations.midtrans import (  # noqa: E402
    MidtransSignatureVerifier,
    MockPaymentProvider,
    compute_midtrans_signature,
)
from app.integrations.object_storage import LocalPrivateObjectStorage  # noqa: E402
from app.integrations.ocr_provider import MockOCRProvider  # noqa: E402
from app.main import create_app  # noqa: E402

# ---------------------------------------------------------------------------
# SQLAlchemy Per-Thread Query Profiler (zero business-logic impact)
# ---------------------------------------------------------------------------

_SQL_WS_RE = re.compile(r"\s+")
_SQL_IN_RE = re.compile(r"IN\s*\([^)]+\)", re.IGNORECASE)


def _normalize_sql(stmt: str) -> str:
    compact = _SQL_WS_RE.sub(" ", stmt.strip())
    compact = _SQL_IN_RE.sub("IN (?)", compact)
    return compact[:180]


@dataclass
class QueryBucket:
    active: bool = False
    count: int = 0
    total_ms: float = 0.0
    templates: list[str] = field(default_factory=list)
    durations_ms: list[tuple[float, str]] = field(default_factory=list)


class SQLProfiler:
    """Thread-safe SQLAlchemy execution timer capturing FastAPI AnyIO worker threads."""

    def __init__(self, engine: Any) -> None:
        self._lock = threading.Lock()
        self._bucket = QueryBucket()
        event.listen(engine, "before_cursor_execute", self._before)
        event.listen(engine, "after_cursor_execute", self._after)

    def _before(
        self, conn: Any, cursor: Any, stmt: str, params: Any, context: Any, execmany: bool
    ) -> None:
        if self._bucket.active:
            context._p20_start = time.perf_counter()

    def _after(
        self, conn: Any, cursor: Any, stmt: str, params: Any, context: Any, execmany: bool
    ) -> None:
        start = getattr(context, "_p20_start", None)
        if start is not None and self._bucket.active:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            norm = _normalize_sql(stmt)
            with self._lock:
                self._bucket.count += 1
                self._bucket.total_ms += elapsed_ms
                self._bucket.templates.append(norm)
                self._bucket.durations_ms.append((elapsed_ms, norm))

    def start(self) -> None:
        with self._lock:
            self._bucket.active = True
            self._bucket.count = 0
            self._bucket.total_ms = 0.0
            self._bucket.templates.clear()
            self._bucket.durations_ms.clear()

    def stop(self) -> tuple[int, float, int, list[tuple[str, int]], list[tuple[float, str]]]:
        with self._lock:
            self._bucket.active = False
            counts = Counter(self._bucket.templates)
            duplicates = sum(c - 1 for c in counts.values() if c > 1)
            top_repeated = [(sql, c) for sql, c in counts.most_common(4) if c > 1]
            slowest = sorted(self._bucket.durations_ms, key=lambda x: x[0], reverse=True)[:3]
            return self._bucket.count, self._bucket.total_ms, duplicates, top_repeated, slowest


# ---------------------------------------------------------------------------
# Synthetic Assets (Deterministic, Local, Zero Paid Calls)
# ---------------------------------------------------------------------------


def make_synthetic_wav(duration_sec: float = 1.6, sample_rate: int = 16000) -> bytes:
    num_frames = int(duration_sec * sample_rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        # Gentle 440Hz sine wave representing a short valid voice capture
        frames = bytearray()
        for i in range(num_frames):
            val = int(4000 * math.sin(2 * math.pi * 440.0 * i / sample_rate))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


def make_receipt_png(*, variant: str = "clean", idx: int = 0) -> bytes:
    bg = (248, 248, 248)
    fg = (18, 18, 18)
    if variant == "dark":
        bg = (42, 42, 46)
        fg = (195, 195, 200)
    elif variant == "bright":
        bg = (254, 254, 250)
        fg = (120, 120, 120)

    img = Image.new("RGB", (680, 900), color=bg)
    draw = ImageDraw.Draw(img)
    lines = [
        f"TOKO PLASTIK & KEMASAN JAYA #{idx}",
        f"No Nota: EXP-2026-{idx:04d}",
        "Tanggal: 2026-12-06",
        "----------------------------------------",
        "Kantong Kraft Premium  20 x 2.500 = 50.000",
        "Kotak Bakpia Isi 15    10 x 2.500 = 25.000",
        "----------------------------------------",
        "GRAND TOTAL: Rp 75.000",
        "Tunai: Rp 100.000 | Kembali: Rp 25.000",
    ]
    y = 65 + (idx % 7) * 4
    for line in lines:
        draw.text((55, y), line, fill=fg)
        y += 56
    draw.rectangle([32, 32, 648, 860], outline=fg, width=2)

    if variant == "blurry":
        img = img.filter(ImageFilter.GaussianBlur(radius=3.5))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Isolated Dataset Seeder (Realistic MSME Scale)
# ---------------------------------------------------------------------------


def make_sqlite_engine(db_path: Path, *, wal: bool = True) -> Any:
    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
        pool_size=10,
        max_overflow=10,
    )

    @event.listens_for(engine, "connect")
    def _configure_sqlite(dbapi_conn: Any, _conn_record: Any) -> None:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        if wal:
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()

    return engine


def seed_isolated_dataset(
    session: Session,
    *,
    num_products: int = 150,
    num_suppliers: int = 25,
    num_batches: int = 250,
    num_sales: int = 150,
    num_expenses: int = 50,
    num_notifications: int = 35,
    num_audit_logs: int = 100,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    today = date.today()

    store = Store(
        name="Oleh-Oleh Nusantara Jogja",
        status="active",
        timezone="Asia/Jakarta",
        expiry_warning_days=7,
        default_min_stock_threshold=10,
    )
    session.add(store)
    session.flush()

    owner_pw = "OwnerBench!2026"
    cashier_pw = "KasirBench!2026"
    supplier_pw = "MitraBench!2026"

    owner = User(
        store_id=store.id,
        email="owner@bench.kulakan.id",
        full_name="Pemilik Toko Bench",
        password_hash=hash_password(owner_pw),
        role=UserRole.STORE_OWNER.value,
        is_active=True,
    )
    cashier = User(
        store_id=store.id,
        email="kasir@bench.kulakan.id",
        full_name="Kasir Utama Bench",
        password_hash=hash_password(cashier_pw),
        role=UserRole.CASHIER.value,
        is_active=True,
    )
    supplier_user = User(
        store_id=store.id,
        email="mitra@bench.kulakan.id",
        full_name="Mitra Bakpia Pathok",
        password_hash=hash_password(supplier_pw),
        role=UserRole.SUPPLIER.value,
        is_active=True,
    )
    session.add_all([owner, cashier, supplier_user])
    session.flush()

    categories = [
        "Bakpia",
        "Keripik",
        "Wingko",
        "Gudeg Kaleng",
        "Minuman Tradisional",
        "Kue Kering",
        "Cokelat Lokal",
        "Sambal Kemasan",
    ]
    base_names = [
        "Bakpia Kacang Hijau",
        "Bakpia Kumbu Hitam",
        "Bakpia Keju Susu",
        "Keripik Tempe Sagu",
        "Wingko Babat Kelapa",
        "Gudeg Kaleng Asli",
        "Wedang Uwuh Instan",
        "Yangko Aneka Rasa",
        "Geplak Bantul",
        "Cokelat Monggo Mini",
    ]
    products: list[Product] = []
    aliases: list[ProductAlias] = []
    for i in range(num_products):
        cat = categories[i % len(categories)]
        label = f"{base_names[i % len(base_names)]} Varian {i + 1:03d}"
        price = Decimal(str(15000 + (i % 12) * 5000)) + Decimal("0.00")
        p = Product(
            store_id=store.id,
            name=label,
            normalized_name=label.lower(),
            category=cat,
            unit="kotak" if i % 2 == 0 else "bungkus",
            sale_price=price,
            shelf_life_days=14 + (i % 60),
            min_stock_threshold=10 + (i % 15),
            status="active",
        )
        products.append(p)
    session.add_all(products)
    session.flush()

    for i, p in enumerate(products):
        al = f"alias {base_names[i % len(base_names)].split()[0].lower()} {i + 1:03d}"
        aliases.append(
            ProductAlias(
                product_id=p.id,
                alias=al.title(),
                normalized_alias=al,
                is_active=True,
                created_by=owner.id,
            )
        )
    session.add_all(aliases)

    suppliers: list[Supplier] = []
    for i in range(num_suppliers):
        sname = f"UMKM Sentosa {i + 1:02d}"
        sup = Supplier(
            store_id=store.id,
            user_id=supplier_user.id if i == 0 else None,
            supplier_code=f"SUP-{i + 1:03d}",
            name=sname,
            normalized_name=sname.lower(),
            contact_person=f"Ibu Sari {i + 1}",
            phone=f"08123456{i:04d}",
            email=f"sup{i + 1}@mitra.id",
            address=f"Jl. Malioboro No. {i + 10}, Yogyakarta",
            cooperation_status="active",
            created_by=owner.id,
        )
        suppliers.append(sup)
    session.add_all(suppliers)
    session.flush()

    agreements: list[ConsignmentAgreement] = []
    for i, sup in enumerate(suppliers):
        terms_data = (
            {
                "settlement_scheme": "percentage",
                "supplier_share_percentage": "80.00",
                "store_commission_percentage": "20.00",
            }
            if i % 3 != 0
            else {
                "settlement_scheme": "fixed_unit_price",
                "fixed_unit_price": "18000.00",
            }
        )
        ag = ConsignmentAgreement(
            store_id=store.id,
            supplier_id=sup.id,
            agreement_number=f"AGR-2026-{i + 1:03d}",
            status="active",
            effective_from=today - timedelta(days=60),
            effective_until=today + timedelta(days=180),
            terms_summary=f"Perjanjian titip jual resmi {sup.name}",
            terms_data=terms_data,
            created_by=owner.id,
            approved_by=owner.id,
            approved_at=now - timedelta(days=59),
        )
        agreements.append(ag)
    session.add_all(agreements)
    session.flush()

    sp_rows: list[SupplierProduct] = []
    for i in range(min(num_products, num_suppliers * 4)):
        sup = suppliers[i % num_suppliers]
        prod = products[i]
        sp_rows.append(
            SupplierProduct(
                store_id=store.id,
                supplier_id=sup.id,
                product_id=prod.id,
                relationship_status="active",
                notes=f"Relasi bench #{i + 1}",
                created_by=owner.id,
            )
        )
    session.add_all(sp_rows)

    # Seed confirmed consignment receipts
    receipts: list[ConsignmentReceipt] = []
    for i in range(min(40, num_suppliers * 2)):
        sup = suppliers[i % num_suppliers]
        ag = agreements[i % num_suppliers]
        rec = ConsignmentReceipt(
            store_id=store.id,
            supplier_id=sup.id,
            agreement_id=ag.id,
            receipt_number=f"RCV-2026-{i + 1:04d}",
            status="confirmed",
            inventory_posting_status="posted",
            created_by=owner.id,
            received_at=now - timedelta(days=(i % 14) + 1),
            confirmed_by=owner.id,
            confirmed_at=now - timedelta(days=(i % 14) + 1),
            notes="Penerimaan benchmark terisolasi",
        )
        receipts.append(rec)
    session.add_all(receipts)
    session.flush()

    rec_items: list[ConsignmentReceiptItem] = []
    for i, rec in enumerate(receipts):
        prod = products[i % num_products]
        rec_items.append(
            ConsignmentReceiptItem(
                receipt_id=rec.id,
                product_id=prod.id,
                line_number=1,
                product_name_snapshot=prod.name,
                unit_snapshot=prod.unit,
                quantity=40,
                expiration_status="known",
                expiration_date=today + timedelta(days=12 + (i % 30)),
                batch_reference=f"LOT-{i + 1:04d}",
            )
        )
    session.add_all(rec_items)
    session.flush()

    # Seed inventory batches (mix store-owned & consignment, active, near-expiry, expired)
    batches: list[InventoryBatch] = []
    for i in range(num_batches):
        prod = products[i % num_products]
        is_cons = i % 2 == 0
        sup = suppliers[i % num_suppliers] if is_cons else None
        if i % 15 == 0:
            exp_date = today - timedelta(days=(i % 5) + 1)
            exp_status = "known"
            qty_rem = 5
        elif i % 6 == 0:
            exp_date = today + timedelta(days=(i % 6) + 1)
            exp_status = "known"
            qty_rem = 12
        else:
            exp_date = today + timedelta(days=15 + (i % 60))
            exp_status = "known"
            qty_rem = 250  # generous stock for benchmark checkout & FEFO testing
        b = InventoryBatch(
            store_id=store.id,
            product_id=prod.id,
            supplier_id=sup.id if sup else None,
            source_type="consignment" if is_cons else "store_owned",
            batch_code=f"BCH-2026-{i + 1:05d}",
            product_name_snapshot=prod.name,
            unit_snapshot=prod.unit,
            initial_quantity=qty_rem + 20,
            remaining_quantity=qty_rem,
            unit_cost=Decimal("12000.00") if not is_cons else None,
            expiration_status=exp_status,
            expiry_date=exp_date,
            status="active",
            received_at=now - timedelta(days=(i % 20) + 1),
            created_by=owner.id,
        )
        batches.append(b)
    session.add_all(batches)
    session.flush()

    # Seed paid sales + items + settled payments + stock movements
    sales: list[Sale] = []
    for i in range(num_sales):
        days_ago = 0 if i < (num_sales // 2) else (i % 12) + 1
        ts = now - timedelta(days=days_ago, minutes=(i * 3) % 360)
        p1 = products[i % num_products]
        p2 = products[(i + 1) % num_products]
        subtotal = p1.sale_price * 2 + p2.sale_price
        sale = Sale(
            store_id=store.id,
            transaction_number=f"INV-2026-{i + 1:05d}",
            status="paid",
            input_source="voice" if i % 3 == 0 else "manual",
            cashier_id=cashier.id,
            transaction_date=ts,
            subtotal=subtotal,
            grand_total=subtotal,
            currency="IDR",
            stock_deduction_status="deducted",
            stock_deducted_at=ts,
            payment_method="qris",
            confirmed_by=cashier.id,
            confirmed_at=ts,
            paid_at=ts,
            created_at=ts,
            updated_at=ts,
        )
        sales.append(sale)
    session.add_all(sales)
    session.flush()

    sale_items: list[SaleItem] = []
    payments: list[Payment] = []
    movements: list[StockMovement] = []
    for i, sale in enumerate(sales):
        p1 = products[i % num_products]
        p2 = products[(i + 1) % num_products]
        b1 = batches[i % num_batches]
        si1 = SaleItem(
            sale_id=sale.id,
            product_id=p1.id,
            line_number=1,
            product_name_snapshot=p1.name,
            product_category_snapshot=p1.category,
            unit_snapshot=p1.unit,
            quantity=2,
            unit_price_snapshot=p1.sale_price,
            subtotal=p1.sale_price * 2,
            item_source="voice" if i % 3 == 0 else "manual",
        )
        si2 = SaleItem(
            sale_id=sale.id,
            product_id=p2.id,
            line_number=2,
            product_name_snapshot=p2.name,
            product_category_snapshot=p2.category,
            unit_snapshot=p2.unit,
            quantity=1,
            unit_price_snapshot=p2.sale_price,
            subtotal=p2.sale_price,
            item_source="manual",
        )
        sale_items.extend([si1, si2])

        pay = Payment(
            store_id=store.id,
            sale_id=sale.id,
            provider="midtrans",
            payment_method="qris",
            amount=sale.grand_total,
            currency="IDR",
            status="paid",
            gateway_order_id=f"KUL-BENCH-{i + 1:05d}",
            gateway_transaction_id=f"MTX-BENCH-{i + 1:05d}",
            paid_at=sale.paid_at,
            created_by=cashier.id,
            created_at=sale.created_at,
            updated_at=sale.updated_at,
        )
        payments.append(pay)

        movements.append(
            StockMovement(
                store_id=store.id,
                batch_id=b1.id,
                product_id=p1.id,
                supplier_id=b1.supplier_id,
                movement_type="sale_deduction",
                quantity_change=-2,
                quantity_before=b1.remaining_quantity + 2,
                quantity_after=b1.remaining_quantity,
                reference_type="sale",
                reference_id=str(sale.id),
                actor_id=cashier.id,
                reason="Penjualan terverifikasi benchmark",
                created_at=sale.paid_at,
            )
        )
    session.add_all(sale_items)
    session.add_all(payments)
    session.flush()

    attempts = [
        PaymentAttempt(
            store_id=store.id,
            payment_id=pay.id,
            sale_id=pay.sale_id,
            attempt_number=1,
            provider="midtrans",
            payment_method="qris",
            gateway_order_id=f"KUL-BENCH-{idx + 1:05d}",
            gateway_transaction_id=f"MTX-BENCH-{idx + 1:05d}",
            idempotency_key=f"seed-att-{idx + 1:05d}",
            amount=pay.amount,
            currency="IDR",
            status="paid",
            gateway_transaction_status="settlement",
            qr_string=f"000201010212BENCH{idx + 1:05d}",
            paid_at=pay.paid_at,
            created_by=cashier.id,
            created_at=pay.created_at,
            updated_at=pay.updated_at,
        )
        for idx, pay in enumerate(payments)
    ]
    session.add_all(attempts)
    session.flush()
    for pay, att in zip(payments, attempts, strict=True):
        pay.active_attempt_id = att.id
    session.add_all(movements)

    # Operational expenses
    exp_cats = ["packaging", "utilities", "supplies", "transport", "maintenance"]
    expenses = [
        Expense(
            store_id=store.id,
            expense_number=f"EXP-2026-{i + 1:04d}",
            expense_date=today - timedelta(days=i % 10),
            category=exp_cats[i % len(exp_cats)],
            description=f"Biaya operasional #{i + 1}",
            vendor_name=f"Toko Vendor {i % 5 + 1}",
            amount=Decimal(str(25000 + (i % 8) * 15000)) + Decimal("0.00"),
            currency="IDR",
            payment_method="cash" if i % 2 == 0 else "bank_transfer",
            status="recorded",
            created_by=owner.id,
        )
        for i in range(num_expenses)
    ]
    session.add_all(expenses)

    # Notifications
    notifs = [
        Notification(
            store_id=store.id,
            recipient_user_id=owner.id,
            recipient_role=UserRole.STORE_OWNER.value,
            notification_type="expiry_warning" if i % 2 == 0 else "low_stock",
            severity="critical" if i % 5 == 0 else "warning",
            title=f"Peringatan Operasional #{i + 1}",
            message=f"Periksa batch/stok produk #{(i % num_products) + 1}",
            deduplication_key=f"bench-notif-{i + 1}",
            is_read=i % 3 == 0,
            read_at=now if i % 3 == 0 else None,
            resolved_at=now if i >= 20 else None,
        )
        for i in range(num_notifications)
    ]
    session.add_all(notifs)

    # Audit logs
    audits = [
        AuditLog(
            store_id=store.id,
            actor_id=owner.id if i % 2 == 0 else cashier.id,
            actor_role=UserRole.STORE_OWNER.value if i % 2 == 0 else UserRole.CASHIER.value,
            action="sale.paid" if i % 3 == 0 else "inventory.batch_received",
            entity_type="sale" if i % 3 == 0 else "inventory_batch",
            entity_id=sales[i % len(sales)].id if sales else uuid.uuid4(),
            metadata_json={"source": "phase20_benchmark"},
            correlation_id=f"seed-req-{i + 1:04d}",
        )
        for i in range(num_audit_logs)
    ]
    session.add_all(audits)
    session.commit()

    return {
        "store_id": str(store.id),
        "owner_email": owner.email,
        "owner_pw": owner_pw,
        "cashier_email": cashier.email,
        "cashier_pw": cashier_pw,
        "supplier_email": supplier_user.email,
        "supplier_pw": supplier_pw,
        "product_ids": [str(p.id) for p in products],
        "supplier_ids": [str(s.id) for s in suppliers],
        "agreement_ids": [str(a.id) for a in agreements],
        "receipt_ids": [str(r.id) for r in receipts],
        "batch_ids": [str(b.id) for b in batches],
        "sale_ids": [str(s.id) for s in sales],
        "payment_ids": [str(p.id) for p in payments],
        "notification_ids": [str(n.id) for n in notifs],
        "counts": {
            "products": num_products,
            "aliases": num_products,
            "suppliers": num_suppliers,
            "agreements": num_suppliers,
            "receipts": len(receipts),
            "batches": num_batches,
            "sales": num_sales,
            "sale_items": len(sale_items),
            "expenses": num_expenses,
            "notifications": num_notifications,
            "audit_logs": num_audit_logs,
        },
    }


def compute_stats(values: list[float]) -> dict[str, float]:
    if not values:
        return {"min": 0.0, "avg": 0.0, "p50": 0.0, "p95": 0.0, "p99": 0.0, "max": 0.0}
    s = sorted(values)
    n = len(s)

    def pct(p: float) -> float:
        if n == 1:
            return s[0]
        idx = (p / 100.0) * (n - 1)
        lo = math.floor(idx)
        hi = math.ceil(idx)
        if lo == hi:
            return s[lo]
        return s[lo] + (s[hi] - s[lo]) * (idx - lo)

    return {
        "min": round(s[0], 2),
        "avg": round(statistics.mean(s), 2),
        "p50": round(pct(50), 2),
        "p95": round(pct(95), 2),
        "p99": round(pct(99), 2),
        "max": round(s[-1], 2),
    }


# ---------------------------------------------------------------------------
# Main Benchmark Runner
# ---------------------------------------------------------------------------


def main() -> None:
    run_ts = datetime.now(UTC).isoformat()
    out_dir = REPO_ROOT / "docs" / "performance"
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "latency-results.csv"

    raw_rows: list[dict[str, Any]] = []
    summaries: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="kulakan_p20_", ignore_cleanup_errors=True) as tmp:
        tmp_path = Path(tmp)
        db_path = tmp_path / "bench_primary.db"
        storage_path = tmp_path / "ocr_storage"
        storage_path.mkdir(parents=True, exist_ok=True)

        engine = make_sqlite_engine(db_path, wal=True)
        Base.metadata.create_all(engine)
        profiler = SQLProfiler(engine)

        t_seed = time.perf_counter()
        with Session(engine) as sess:
            seed = seed_isolated_dataset(sess)
        seed_ms = round((time.perf_counter() - t_seed) * 1000, 2)

        sig_secret = "phase20-bench-webhook-secret-32bytes-ok"
        test_settings = Settings(
            _env_file=None,
            app_env="test",
            debug=False,
            log_level="ERROR",  # avoid log I/O distortion during timing
            database_url=f"sqlite:///{db_path.as_posix()}",
            secret_key="phase20-bench-jwt-signing-secret-with-entropy-32b",
            rate_limit_enabled=False,
            csrf_enabled=True,
            ai_inference_enabled=False,
            speech_provider="mock",
            nlu_provider="rule_based",
            ocr_provider="mock",
            storage_provider="local",
            storage_local_root=str(storage_path),
            midtrans_provider="mock",
            midtrans_environment="sandbox",
            midtrans_signature_signature_secret_key=sig_secret,
        )
        dm = DatabaseManager(test_settings, engine=engine)
        app = create_app(settings=test_settings, db_manager=dm)
        app.state.payment_provider = MockPaymentProvider()
        app.state.payment_signature_verifier = MidtransSignatureVerifier(secret_keys=(sig_secret,))
        app.state.ocr_storage = LocalPrivateObjectStorage(storage_path)
        app.state.ocr_provider = MockOCRProvider()

        # Also create a separate app instance with real production AI guard
        # (development + whisper/paddleocr)
        guard_settings = Settings(
            _env_file=None,
            app_env="development",
            debug=False,
            log_level="ERROR",
            database_url=f"sqlite:///{db_path.as_posix()}",
            secret_key="phase20-bench-jwt-signing-secret-with-entropy-32b",
            rate_limit_enabled=False,
            csrf_enabled=True,
            ai_inference_enabled=False,
            speech_provider="whisper",
            ocr_provider="paddleocr_http",
            storage_provider="local",
            storage_local_root=str(storage_path),
            midtrans_provider="mock",
            midtrans_environment="sandbox",
        )
        guard_app = create_app(settings=guard_settings, db_manager=dm)

        def record_scenario(
            feature: str,
            scenario: str,
            endpoint: str,
            fn: Any,
            *,
            warm_runs: int = 30,
            include_cold: bool = True,
            expected_codes: set[int] | None = None,
            measurement_layer: str = "api_asgi_sqlite_isolated",
            dataset_scale: str = "primary_150p_250b_150s",
            notes: str = "",
        ) -> dict[str, Any]:
            codes = expected_codes or {200, 201}
            cold_api_ms: float | None = None
            warm_api: list[float] = []
            warm_db: list[float] = []
            warm_backend: list[float] = []
            sql_counts: list[int] = []
            dup_counts: list[int] = []
            payload_sizes: list[int] = []
            ok_count = 0
            err_count = 0
            sample_repeated: list[tuple[str, int]] = []
            sample_slowest: list[tuple[float, str]] = []
            first_error = ""

            total_iters = warm_runs + (1 if include_cold else 0)
            for i in range(total_iters):
                mode = "cold" if (include_cold and i == 0) else "warm"
                iter_num = 0 if mode == "cold" else (i if include_cold else i + 1)
                profiler.start()
                t0 = time.perf_counter()
                resp = fn(i)
                api_ms = (time.perf_counter() - t0) * 1000.0
                sql_c, db_ms, dup_c, top_rep, slowest = profiler.stop()
                backend_ms = max(0.0, api_ms - db_ms)
                status = resp.status_code
                is_ok = status in codes
                plen = len(resp.content)
                req_id = resp.headers.get("x-request-id", "")

                if mode == "cold":
                    cold_api_ms = round(api_ms, 2)
                else:
                    warm_api.append(api_ms)
                    warm_db.append(db_ms)
                    warm_backend.append(backend_ms)
                    sql_counts.append(sql_c)
                    dup_counts.append(dup_c)
                    payload_sizes.append(plen)
                    if is_ok:
                        ok_count += 1
                    else:
                        err_count += 1
                        if not first_error:
                            first_error = f"HTTP {status}: {resp.text[:140]}"
                    if top_rep and not sample_repeated:
                        sample_repeated = top_rep
                    if slowest and not sample_slowest:
                        sample_slowest = slowest

                raw_rows.append(
                    {
                        "feature": feature,
                        "scenario": scenario,
                        "endpoint": endpoint,
                        "measurement_layer": measurement_layer,
                        "mode": mode,
                        "dataset_scale": dataset_scale,
                        "iteration": iter_num,
                        "api_ms": round(api_ms, 3),
                        "backend_ms": round(backend_ms, 3),
                        "db_ms": round(db_ms, 3),
                        "external_ms": "",
                        "sql_count": sql_c,
                        "duplicate_sql_count": dup_c,
                        "payload_bytes": plen,
                        "status_code": status,
                        "success": is_ok,
                        "request_id": req_id,
                        "environment": "local_windows_sqlite_wal",
                        "timestamp_utc": datetime.now(UTC).isoformat(),
                    }
                )

            api_st = compute_stats(warm_api)
            db_st = compute_stats(warm_db)
            be_st = compute_stats(warm_backend)
            med_sql = int(statistics.median(sql_counts)) if sql_counts else 0
            med_dup = int(statistics.median(dup_counts)) if dup_counts else 0
            med_bytes = int(statistics.median(payload_sizes)) if payload_sizes else 0
            sr = round((ok_count / warm_runs) * 100.0, 2) if warm_runs else 0.0

            summary = {
                "feature": feature,
                "scenario": scenario,
                "endpoint": endpoint,
                "layer": measurement_layer,
                "scale": dataset_scale,
                "n_warm": warm_runs,
                "cold_ms": cold_api_ms,
                "api": api_st,
                "backend_p50": be_st["p50"],
                "db_p50": db_st["p50"],
                "db_p95": db_st["p95"],
                "sql_median": med_sql,
                "sql_dup_median": med_dup,
                "payload_bytes": med_bytes,
                "success_rate": sr,
                "errors": err_count,
                "first_error": first_error,
                "top_repeated_sql": sample_repeated[:2],
                "notes": notes,
            }
            summaries.append(summary)
            return summary

        with TestClient(app) as client, TestClient(guard_app) as guard_client:
            # ------------------------------------------------------------------
            # 5.0 Health / Meta
            # ------------------------------------------------------------------
            record_scenario(
                "Health",
                "Liveness probe",
                "GET /health",
                lambda _: client.get("/health"),
                warm_runs=50,
            )
            record_scenario(
                "Health",
                "Readiness probe (DB SELECT 1)",
                "GET /ready",
                lambda _: client.get("/ready"),
                warm_runs=50,
            )

            # ------------------------------------------------------------------
            # 5.1 Authentication & Role Management
            # ------------------------------------------------------------------
            # Login owner (keep n=10 because Argon2id intentionally hashes CPU-heavy ~40-90ms)
            last_owner_auth: dict[str, Any] = {}

            def _login_owner(_: int) -> Any:
                r = client.post(
                    "/api/v1/auth/login",
                    json={"email": seed["owner_email"], "password": seed["owner_pw"]},
                )
                if r.status_code == 200:
                    last_owner_auth["token"] = r.json()["access_token"]
                return r

            record_scenario(
                "Auth & RBAC",
                "Login valid (Argon2id + session + JWT)",
                "POST /api/v1/auth/login",
                _login_owner,
                warm_runs=15,
            )
            owner_hdr = {"Authorization": f"Bearer {last_owner_auth['token']}"}

            record_scenario(
                "Auth & RBAC",
                "Login invalid password (Argon2id constant-work)",
                "POST /api/v1/auth/login",
                lambda _: client.post(
                    "/api/v1/auth/login",
                    json={"email": seed["owner_email"], "password": "WrongPassword!999"},
                ),
                warm_runs=10,
                expected_codes={401},
            )

            # Cashier & Supplier login
            cashier_res = client.post(
                "/api/v1/auth/login",
                json={"email": seed["cashier_email"], "password": seed["cashier_pw"]},
            )
            cashier_hdr = {"Authorization": f"Bearer {cashier_res.json()['access_token']}"}
            sup_res = client.post(
                "/api/v1/auth/login",
                json={"email": seed["supplier_email"], "password": seed["supplier_pw"]},
            )
            sup_hdr = {"Authorization": f"Bearer {sup_res.json()['access_token']}"}

            record_scenario(
                "Auth & RBAC",
                "Verify current user profile (/auth/me)",
                "GET /api/v1/auth/me",
                lambda _: client.get("/api/v1/auth/me", headers=owner_hdr),
                warm_runs=100,
            )
            record_scenario(
                "Auth & RBAC",
                "Verify supplier role context (/auth/me)",
                "GET /api/v1/auth/me",
                lambda _: client.get("/api/v1/auth/me", headers=sup_hdr),
                warm_runs=30,
            )
            record_scenario(
                "Auth & RBAC",
                "Unauthorized request rejection (401)",
                "GET /api/v1/auth/me",
                lambda _: client.get("/api/v1/auth/me"),
                warm_runs=30,
                expected_codes={401},
            )
            record_scenario(
                "Auth & RBAC",
                "RBAC forbidden check (cashier -> reports)",
                "GET /api/v1/financial/reports",
                lambda _: client.get("/api/v1/financial/reports", headers=cashier_hdr),
                warm_runs=30,
                expected_codes={403},
            )

            # Session refresh token rotation (isolated client cookie jar)
            with TestClient(app) as refresh_client:
                lr = refresh_client.post(
                    "/api/v1/auth/login",
                    json={"email": seed["owner_email"], "password": seed["owner_pw"]},
                )
                assert lr.status_code == 200

                def _do_refresh(_: int) -> Any:
                    csrf = refresh_client.cookies.get("kulakan_csrf_token", "")
                    return refresh_client.post(
                        "/api/v1/auth/refresh",
                        headers={"X-CSRF-Token": csrf},
                    )

                record_scenario(
                    "Auth & RBAC",
                    "Session refresh rotation (cookie + CSRF)",
                    "POST /api/v1/auth/refresh",
                    _do_refresh,
                    warm_runs=20,
                )

                def _do_logout(_: int) -> Any:
                    csrf = refresh_client.cookies.get("kulakan_csrf_token", "")
                    r = refresh_client.post(
                        "/api/v1/auth/logout",
                        headers={"X-CSRF-Token": csrf},
                    )
                    # re-login outside timing? No, logout is single shot; measure 10 fresh sessions
                    return r

                record_scenario(
                    "Auth & RBAC",
                    "Logout revoke session",
                    "POST /api/v1/auth/logout",
                    _do_logout,
                    warm_runs=1,
                    include_cold=False,
                    expected_codes={200, 204},
                )

            # ------------------------------------------------------------------
            # 5.2 Product Catalog Management
            # ------------------------------------------------------------------
            sample_pid = seed["product_ids"][0]
            record_scenario(
                "Products",
                "Initial paginated list (limit=15)",
                "GET /api/v1/products",
                lambda _: client.get(
                    "/api/v1/products?limit=15&offset=0&sort_by=name&sort_order=asc",
                    headers=owner_hdr,
                ),
                warm_runs=100,
            )
            record_scenario(
                "Products",
                "Full active catalog load (limit=200, POS)",
                "GET /api/v1/products",
                lambda _: client.get(
                    "/api/v1/products?status=active&limit=200&offset=0", headers=owner_hdr
                ),
                warm_runs=50,
            )
            record_scenario(
                "Products",
                "Search query ('bakpia')",
                "GET /api/v1/products?search=bakpia",
                lambda _: client.get(
                    "/api/v1/products?search=bakpia&limit=15&offset=0", headers=owner_hdr
                ),
                warm_runs=100,
            )
            record_scenario(
                "Products",
                "Category + status filter",
                "GET /api/v1/products?category=Bakpia",
                lambda _: client.get(
                    "/api/v1/products?category=Bakpia&status=active&limit=15", headers=owner_hdr
                ),
                warm_runs=50,
            )
            record_scenario(
                "Products",
                "Product lookup / matching query",
                "GET /api/v1/products/lookup",
                lambda _: client.get(
                    "/api/v1/products/lookup?q=bakpia%20kacang", headers=owner_hdr
                ),
                warm_runs=50,
            )
            record_scenario(
                "Products",
                "Product detail load",
                "GET /api/v1/products/{id}",
                lambda _: client.get(f"/api/v1/products/{sample_pid}", headers=owner_hdr),
                warm_runs=50,
            )
            record_scenario(
                "Products",
                "Product aliases list",
                "GET /api/v1/products/{id}/aliases",
                lambda _: client.get(f"/api/v1/products/{sample_pid}/aliases", headers=owner_hdr),
                warm_runs=50,
            )

            created_pids: list[str] = []

            def _create_prod(i: int) -> Any:
                r = client.post(
                    "/api/v1/products",
                    headers=owner_hdr,
                    json={
                        "name": f"Produk Uji Latensi {i:03d}-{uuid.uuid4().hex[:4]}",
                        "category": "Bakpia",
                        "unit": "kotak",
                        "sale_price": "32000.00",
                        "shelf_life_days": 14,
                        "min_stock_threshold": 8,
                    },
                )
                if r.status_code == 201:
                    created_pids.append(r.json()["id"])
                return r

            record_scenario(
                "Products",
                "Create product",
                "POST /api/v1/products",
                _create_prod,
                warm_runs=15,
            )
            record_scenario(
                "Products",
                "Update product",
                "PATCH /api/v1/products/{id}",
                lambda i: client.patch(
                    f"/api/v1/products/{created_pids[i % len(created_pids)]}",
                    headers=owner_hdr,
                    json={"sale_price": f"{33000 + i * 100}.00"},
                ),
                warm_runs=15,
            )
            record_scenario(
                "Products",
                "Deactivate product",
                "POST /api/v1/products/{id}/deactivate",
                lambda i: (
                    client.post(
                        f"/api/v1/products/{created_pids[i]}",
                        headers=owner_hdr,
                    )
                    if False
                    else client.post(
                        f"/api/v1/products/{created_pids[i]}/deactivate",
                        headers=owner_hdr,
                    )
                ),
                warm_runs=min(10, len(created_pids)),
                include_cold=False,
            )

            # ------------------------------------------------------------------
            # 5.3 Supplier Management
            # ------------------------------------------------------------------
            sample_sid = seed["supplier_ids"][0]
            record_scenario(
                "Suppliers",
                "List suppliers (limit=15)",
                "GET /api/v1/suppliers",
                lambda _: client.get("/api/v1/suppliers?limit=15&offset=0", headers=owner_hdr),
                warm_runs=50,
            )
            record_scenario(
                "Suppliers",
                "Search supplier ('Sentosa')",
                "GET /api/v1/suppliers?search=Sentosa",
                lambda _: client.get(
                    "/api/v1/suppliers?search=Sentosa&limit=15", headers=owner_hdr
                ),
                warm_runs=50,
            )
            record_scenario(
                "Suppliers",
                "Supplier detail",
                "GET /api/v1/suppliers/{id}",
                lambda _: client.get(f"/api/v1/suppliers/{sample_sid}", headers=owner_hdr),
                warm_runs=50,
            )
            record_scenario(
                "Suppliers",
                "Supplier mapped products",
                "GET /api/v1/suppliers/{id}/products",
                lambda _: client.get(f"/api/v1/suppliers/{sample_sid}/products", headers=owner_hdr),
                warm_runs=50,
            )

            created_sids: list[str] = []

            def _create_sup(i: int) -> Any:
                r = client.post(
                    "/api/v1/suppliers",
                    headers=owner_hdr,
                    json={
                        "supplier_code": f"BENCH-{i:03d}-{uuid.uuid4().hex[:3].upper()}",
                        "name": f"UMKM Bench Baru {i:03d}",
                        "contact_person": "Pak Budi",
                        "phone": f"08190000{i:04d}",
                        "cooperation_status": "active",
                    },
                )
                if r.status_code == 201:
                    created_sids.append(r.json()["id"])
                return r

            record_scenario(
                "Suppliers",
                "Register supplier",
                "POST /api/v1/suppliers",
                _create_sup,
                warm_runs=12,
            )
            record_scenario(
                "Suppliers",
                "Update supplier",
                "PATCH /api/v1/suppliers/{id}",
                lambda i: client.patch(
                    f"/api/v1/suppliers/{created_sids[i % len(created_sids)]}",
                    headers=owner_hdr,
                    json={"contact_person": f"Pak Budi Rev {i}"},
                ),
                warm_runs=12,
            )

            qr_payload_holder: dict[str, str] = {}

            def _gen_qr(i: int) -> Any:
                sid = seed["supplier_ids"][i % len(seed["supplier_ids"])]
                r = client.post(f"/api/v1/suppliers/{sid}/qr/generate", headers=owner_hdr)
                if r.status_code in (200, 201):
                    data = r.json()
                    tok = (
                        data.get("payload")
                        or data.get("qr_payload")
                        or data.get("qr_token")
                        or data.get("token")
                    )
                    if tok:
                        qr_payload_holder["payload"] = tok
                return r

            record_scenario(
                "Suppliers",
                "Generate supplier QR identity",
                "POST /api/v1/suppliers/{id}/qr/generate",
                _gen_qr,
                warm_runs=12,
            )
            if "payload" in qr_payload_holder:
                record_scenario(
                    "Suppliers",
                    "Scan & verify supplier QR",
                    "POST /api/v1/suppliers/qr/scan",
                    lambda _: client.post(
                        "/api/v1/suppliers/qr/scan",
                        headers=owner_hdr,
                        json={"payload": qr_payload_holder["payload"]},
                    ),
                    warm_runs=30,
                )

            # ------------------------------------------------------------------
            # 5.4 Consignment Management
            # ------------------------------------------------------------------
            record_scenario(
                "Consignment",
                "List agreements",
                "GET /api/v1/consignment/agreements",
                lambda _: client.get(
                    "/api/v1/consignment/agreements?limit=50&offset=0", headers=owner_hdr
                ),
                warm_runs=40,
            )
            record_scenario(
                "Consignment",
                "List consignment receipts",
                "GET /api/v1/consignment/receipts",
                lambda _: client.get(
                    "/api/v1/consignment/receipts?limit=30&offset=0", headers=owner_hdr
                ),
                warm_runs=40,
            )
            record_scenario(
                "Consignment",
                "Receipt detail",
                "GET /api/v1/consignment/receipts/{id}",
                lambda _: client.get(
                    f"/api/v1/consignment/receipts/{seed['receipt_ids'][0]}",
                    headers=owner_hdr,
                ),
                warm_runs=40,
            )

            draft_receipt_ids: list[str] = []

            def _create_receipt(i: int) -> Any:
                r = client.post(
                    "/api/v1/consignment/receipts",
                    headers=owner_hdr,
                    json={
                        "supplier_id": seed["supplier_ids"][0],
                        "agreement_id": seed["agreement_ids"][0],
                        "notes": f"Nota titip bench #{i}",
                        "items": [
                            {
                                "product_id": seed["product_ids"][0],
                                "quantity": 15,
                                "expiration_status": "known",
                                "expiration_date": (date.today() + timedelta(days=25)).isoformat(),
                                "batch_reference": f"BCH-P20-{i:03d}",
                            }
                        ],
                    },
                )
                if r.status_code == 201:
                    draft_receipt_ids.append(r.json()["id"])
                return r

            record_scenario(
                "Consignment",
                "Create draft receiving receipt",
                "POST /api/v1/consignment/receipts",
                _create_receipt,
                warm_runs=12,
            )
            if draft_receipt_ids:
                record_scenario(
                    "Consignment",
                    "Confirm receipt (+ atomic batch & stock movement)",
                    "POST /api/v1/consignment/receipts/{id}/confirm",
                    lambda i: client.post(
                        f"/api/v1/consignment/receipts/{draft_receipt_ids[i]}/confirm",
                        headers=owner_hdr,
                        json={},
                    ),
                    warm_runs=min(10, len(draft_receipt_ids)),
                    include_cold=False,
                )

            # Supplier Portal scoped queries
            record_scenario(
                "Consignment",
                "Supplier Portal: own profile",
                "GET /api/v1/suppliers/me",
                lambda _: client.get("/api/v1/suppliers/me", headers=sup_hdr),
                warm_runs=30,
            )
            record_scenario(
                "Consignment",
                "Supplier Portal: own summary",
                "GET /api/v1/dashboard/consignment-summary",
                lambda _: client.get(
                    "/api/v1/dashboard/consignment-summary?period=current_month", headers=sup_hdr
                ),
                warm_runs=30,
            )

            # ------------------------------------------------------------------
            # 5.5 Inventory & FEFO Engine
            # ------------------------------------------------------------------
            record_scenario(
                "Inventory & FEFO",
                "List batches (limit=50)",
                "GET /api/v1/inventory/batches",
                lambda _: client.get(
                    "/api/v1/inventory/batches?limit=50&offset=0", headers=owner_hdr
                ),
                warm_runs=100,
            )
            record_scenario(
                "Inventory & FEFO",
                "Filter active consignment batches",
                "GET /api/v1/inventory/batches?source_type=consignment",
                lambda _: client.get(
                    "/api/v1/inventory/batches?source_type=consignment&status=active&limit=15",
                    headers=owner_hdr,
                ),
                warm_runs=50,
            )
            record_scenario(
                "Inventory & FEFO",
                "Batch detail",
                "GET /api/v1/inventory/batches/{id}",
                lambda _: client.get(
                    f"/api/v1/inventory/batches/{seed['batch_ids'][0]}",
                    headers=owner_hdr,
                ),
                warm_runs=50,
            )
            record_scenario(
                "Inventory & FEFO",
                "Stock movement history (limit=20)",
                "GET /api/v1/inventory/movements",
                lambda _: client.get(
                    "/api/v1/inventory/movements?limit=20&offset=0", headers=owner_hdr
                ),
                warm_runs=50,
            )
            record_scenario(
                "Inventory & FEFO",
                "Near-expiry monitoring",
                "GET /api/v1/inventory/expiry/near",
                lambda _: client.get("/api/v1/inventory/expiry/near?limit=50", headers=owner_hdr),
                warm_runs=50,
            )
            record_scenario(
                "Inventory & FEFO",
                "Expired-stock checking",
                "GET /api/v1/inventory/expiry/expired",
                lambda _: client.get(
                    "/api/v1/inventory/expiry/expired?limit=50", headers=owner_hdr
                ),
                warm_runs=50,
            )
            record_scenario(
                "Inventory & FEFO",
                "Product stock availability lookup",
                "GET /api/v1/inventory/products/{id}/stock",
                lambda _: client.get(
                    f"/api/v1/inventory/products/{sample_pid}/stock",
                    headers=owner_hdr,
                ),
                warm_runs=50,
            )
            record_scenario(
                "Inventory & FEFO",
                "FEFO allocation simulation plan",
                "POST /api/v1/inventory/fefo/plan",
                lambda _: client.post(
                    "/api/v1/inventory/fefo/plan",
                    headers=owner_hdr,
                    json={"product_id": sample_pid, "quantity": 5},
                ),
                warm_runs=50,
            )
            record_scenario(
                "Inventory & FEFO",
                "Store-owned batch receiving",
                "POST /api/v1/inventory/batches",
                lambda i: client.post(
                    "/api/v1/inventory/batches",
                    headers=owner_hdr,
                    json={
                        "product_id": sample_pid,
                        "quantity": 25,
                        "unit_cost": "14000.00",
                        "expiration_status": "known",
                        "expiry_date": (date.today() + timedelta(days=45)).isoformat(),
                        "batch_code": f"OWN-P20-{i:03d}-{uuid.uuid4().hex[:3]}",
                    },
                ),
                warm_runs=12,
            )
            record_scenario(
                "Inventory & FEFO",
                "Stock adjustment (physical correction)",
                "POST /api/v1/inventory/adjustments",
                lambda i: client.post(
                    "/api/v1/inventory/adjustments",
                    headers=owner_hdr,
                    json={
                        "batch_id": seed["batch_ids"][2],
                        "adjustment_reason": "physical_correction",
                        "quantity_change": 1 if i % 2 == 0 else -1,
                        "description": f"Penyesuaian bench #{i}",
                    },
                ),
                warm_runs=12,
            )

            # ------------------------------------------------------------------
            # 5.6 Voice AI Processing (NO external Whisper API call!)
            # ------------------------------------------------------------------
            wav_bytes = make_synthetic_wav(duration_sec=1.6)
            record_scenario(
                "Voice AI",
                "Capabilities check",
                "GET /api/v1/voice/capabilities",
                lambda _: client.get("/api/v1/voice/capabilities", headers=cashier_hdr),
                warm_runs=30,
            )
            record_scenario(
                "Voice AI",
                "AI Guard fast-fail (AI_INFERENCE_ENABLED=false)",
                "POST /api/v1/voice/process",
                lambda _: guard_client.post(
                    "/api/v1/voice/process",
                    headers=cashier_hdr,
                    files={"audio": ("order.wav", wav_bytes, "audio/wav")},
                    data={"language": "id"},
                ),
                warm_runs=15,
                expected_codes={503},
                notes="Production guard active; zero Whisper API call",
            )
            record_scenario(
                "Voice AI",
                "Internal pipeline (WAV validation + NLU + catalog match, mock ASR)",
                "POST /api/v1/voice/process",
                lambda _: client.post(
                    "/api/v1/voice/process",
                    headers=cashier_hdr,
                    files={"audio": ("order.wav", wav_bytes, "audio/wav")},
                    data={"language": "id"},
                ),
                warm_runs=25,
                measurement_layer="internal_pipeline_mock_asr",
                notes="Excludes live Whisper ASR external inference (NOT MEASURED)",
            )

            # ------------------------------------------------------------------
            # 5.7 POS & Transaction Engine
            # ------------------------------------------------------------------
            active_cart_ids: list[str] = []

            def _create_cart(i: int) -> Any:
                r = client.post(
                    "/api/v1/pos/carts",
                    headers=cashier_hdr,
                    json={"idempotency_key": f"p20-cart-{i}-{uuid.uuid4().hex[:6]}"},
                )
                if r.status_code == 201:
                    active_cart_ids.append(r.json()["id"])
                return r

            record_scenario(
                "POS & Transactions",
                "Create draft cart",
                "POST /api/v1/pos/carts",
                _create_cart,
                warm_runs=20,
            )

            # Use one dedicated cart for add/update/remove/validate benchmarks
            edit_cart_id = active_cart_ids[0]
            last_item_id: dict[str, str] = {}

            def _add_item(i: int) -> Any:
                pid = seed["product_ids"][(i % 10) + 1]
                r = client.post(
                    f"/api/v1/pos/carts/{edit_cart_id}/items",
                    headers=cashier_hdr,
                    json={"product_id": pid, "quantity": 1},
                )
                if r.status_code in (200, 201):
                    items = r.json().get("items", [])
                    if items:
                        last_item_id["id"] = items[-1]["id"]
                return r

            record_scenario(
                "POS & Transactions",
                "Add product to cart + recalculate",
                "POST /api/v1/pos/carts/{id}/items",
                _add_item,
                warm_runs=20,
            )
            record_scenario(
                "POS & Transactions",
                "Update cart item quantity",
                "PATCH /api/v1/pos/carts/{id}/items/{item_id}",
                lambda i: client.patch(
                    f"/api/v1/pos/carts/{edit_cart_id}/items/{last_item_id['id']}",
                    headers=cashier_hdr,
                    json={"quantity": (i % 3) + 1},
                ),
                warm_runs=20,
            )
            record_scenario(
                "POS & Transactions",
                "Validate cart stock availability",
                "POST /api/v1/pos/carts/{id}/validate-stock",
                lambda _: client.post(
                    f"/api/v1/pos/carts/{edit_cart_id}/validate-stock",
                    headers=cashier_hdr,
                ),
                warm_runs=30,
            )
            record_scenario(
                "POS & Transactions",
                "Recalculate cart totals",
                "POST /api/v1/pos/carts/{id}/recalculate",
                lambda _: client.post(
                    f"/api/v1/pos/carts/{edit_cart_id}/recalculate",
                    headers=cashier_hdr,
                ),
                warm_runs=30,
            )

            # Prepare 16 fresh carts with 2 items each for checkout & QRIS/webhook benchmarks
            checkout_carts: list[str] = []
            for k in range(16):
                cr = client.post(
                    "/api/v1/pos/carts",
                    headers=cashier_hdr,
                    json={"idempotency_key": f"p20-chk-cart-{k}-{uuid.uuid4().hex[:5]}"},
                )
                cid = cr.json()["id"]
                client.post(
                    f"/api/v1/pos/carts/{cid}/items",
                    headers=cashier_hdr,
                    json={"product_id": seed["product_ids"][2], "quantity": 1},
                )
                client.post(
                    f"/api/v1/pos/carts/{cid}/items",
                    headers=cashier_hdr,
                    json={"product_id": seed["product_ids"][4], "quantity": 1},
                )
                checkout_carts.append(cid)

            confirmed_sales: list[dict[str, Any]] = []

            def _confirm_checkout(i: int) -> Any:
                cid = checkout_carts[i]
                r = client.post(
                    f"/api/v1/pos/carts/{cid}/confirm",
                    headers=cashier_hdr,
                    json={
                        "accept_price_changes": True,
                        "idempotency_key": f"p20-confirm-{i}-{uuid.uuid4().hex[:5]}",
                    },
                )
                if r.status_code in (200, 201):
                    confirmed_sales.append(r.json())
                return r

            record_scenario(
                "POS & Transactions",
                "Prepare checkout (re-validate price & FEFO)",
                "POST /api/v1/pos/carts/{id}/prepare-checkout",
                lambda i: client.post(
                    f"/api/v1/pos/carts/{checkout_carts[i % len(checkout_carts)]}/prepare-checkout",
                    headers=cashier_hdr,
                ),
                warm_runs=15,
                include_cold=True,
            )
            record_scenario(
                "POS & Transactions",
                "Confirm checkout (create official order)",
                "POST /api/v1/pos/carts/{id}/confirm",
                _confirm_checkout,
                warm_runs=15,
                include_cold=True,
            )

            # Remove item test (populate fresh single items)
            rm_cart = client.post("/api/v1/pos/carts", headers=cashier_hdr, json={}).json()["id"]
            rm_items = []
            for k in range(11):
                ir = client.post(
                    f"/api/v1/pos/carts/{rm_cart}/items",
                    headers=cashier_hdr,
                    json={"product_id": seed["product_ids"][20 + k], "quantity": 1},
                ).json()["items"]
                rm_items.append(ir[-1]["id"])
            record_scenario(
                "POS & Transactions",
                "Remove item from cart",
                "DELETE /api/v1/pos/carts/{id}/items/{item_id}",
                lambda i: client.delete(
                    f"/api/v1/pos/carts/{rm_cart}/items/{rm_items[i]}",
                    headers=cashier_hdr,
                ),
                warm_runs=10,
                include_cold=True,
            )

            record_scenario(
                "POS & Transactions",
                "List recent sales (limit=8)",
                "GET /api/v1/pos/sales",
                lambda _: client.get("/api/v1/pos/sales?limit=8&offset=0", headers=cashier_hdr),
                warm_runs=50,
            )
            record_scenario(
                "POS & Transactions",
                "Sale detail load",
                "GET /api/v1/pos/sales/{id}",
                lambda _: client.get(
                    f"/api/v1/pos/sales/{seed['sale_ids'][0]}", headers=cashier_hdr
                ),
                warm_runs=50,
            )
            record_scenario(
                "POS & Transactions",
                "Final receipt retrieval",
                "GET /api/v1/pos/sales/{id}/receipt/final",
                lambda _: client.get(
                    f"/api/v1/pos/sales/{seed['sale_ids'][0]}/receipt/final",
                    headers=cashier_hdr,
                ),
                warm_runs=50,
            )

            # ------------------------------------------------------------------
            # 5.8 Midtrans Dynamic QRIS (Internal Path, Mock Provider — NO live Midtrans!)
            # ------------------------------------------------------------------
            created_payments: list[dict[str, Any]] = []

            def _create_qris(i: int) -> Any:
                sale_obj = confirmed_sales[i]
                r = client.post(
                    "/api/v1/payments/qris",
                    headers=cashier_hdr,
                    json={
                        "sale_id": sale_obj["id"],
                        "idempotency_key": f"p20-qris-{i}-{uuid.uuid4().hex[:5]}",
                    },
                )
                if r.status_code in (200, 201):
                    created_payments.append(r.json())
                return r

            if len(confirmed_sales) >= 2:
                record_scenario(
                    "Midtrans QRIS",
                    "Create Dynamic QRIS payment (internal, mock gateway)",
                    "POST /api/v1/payments/qris",
                    _create_qris,
                    warm_runs=min(14, len(confirmed_sales) - 1),
                    include_cold=True,
                    measurement_layer="internal_pipeline_mock_gateway",
                    notes="Excludes live Midtrans Sandbox HTTP RTT (NOT MEASURED)",
                )

            if created_payments:
                sample_pay = created_payments[0]
                record_scenario(
                    "Midtrans QRIS",
                    "Get payment by sale ID",
                    "GET /api/v1/payments/by-sale/{sale_id}",
                    lambda _: client.get(
                        f"/api/v1/payments/by-sale/{sample_pay['sale_id']}",
                        headers=cashier_hdr,
                    ),
                    warm_runs=40,
                )
                record_scenario(
                    "Midtrans QRIS",
                    "Get QRIS display payload",
                    "GET /api/v1/payments/{id}/qris",
                    lambda _: client.get(
                        f"/api/v1/payments/{sample_pay['id']}/qris",
                        headers=cashier_hdr,
                    ),
                    warm_runs=40,
                )

                # Valid webhook settlement (SHA-512 verification + paid + atomic FEFO deduction!)
                settled_webhook_payloads: list[dict[str, Any]] = []

                def _send_webhook(i: int) -> Any:
                    pay_obj = created_payments[i]
                    att = pay_obj["active_attempt"]
                    order_id = att["gateway_order_id"]
                    gross = f"{Decimal(str(pay_obj['amount'])):.2f}"
                    sig = compute_midtrans_signature(
                        order_id=order_id,
                        status_code="200",
                        gross_amount=gross,
                        signature_secret_key=sig_secret,
                    )
                    body = {
                        "transaction_time": datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"),
                        "transaction_status": "settlement",
                        "transaction_id": att.get("gateway_transaction_id")
                        or f"mtx-p20-{i}-{uuid.uuid4().hex[:6]}",
                        "status_code": "200",
                        "signature_key": sig,
                        "payment_type": "qris",
                        "order_id": order_id,
                        "gross_amount": gross,
                        "fraud_status": "accept",
                    }
                    settled_webhook_payloads.append(body)
                    return client.post("/api/v1/payments/webhooks/midtrans", json=body)

                wh_n = min(12, max(0, len(created_payments) - 2))
                record_scenario(
                    "Midtrans QRIS",
                    "Webhook settlement (SHA-512 + paid + atomic FEFO)",
                    "POST /api/v1/payments/webhooks/midtrans",
                    _send_webhook,
                    warm_runs=wh_n,
                    include_cold=True,
                )

                if settled_webhook_payloads:
                    dup_body = settled_webhook_payloads[0]
                    record_scenario(
                        "Midtrans QRIS",
                        "Duplicate webhook idempotent replay",
                        "POST /api/v1/payments/webhooks/midtrans",
                        lambda _: client.post("/api/v1/payments/webhooks/midtrans", json=dup_body),
                        warm_runs=25,
                    )

                # Status check / reconciliation on remaining pending payment
                pending_pay = created_payments[-1]
                record_scenario(
                    "Midtrans QRIS",
                    "Status check (internal, mock gateway)",
                    "POST /api/v1/payments/{id}/status/check",
                    lambda _: client.post(
                        f"/api/v1/payments/{pending_pay['id']}/status/check",
                        headers=cashier_hdr,
                    ),
                    warm_runs=15,
                    measurement_layer="internal_pipeline_mock_gateway",
                    notes="Excludes live Midtrans Sandbox HTTP RTT",
                )

            # ------------------------------------------------------------------
            # 5.9 Vision OCR & Document Processing (NO live PaddleOCR call!)
            # ------------------------------------------------------------------
            uploaded_ocr_ids: list[str] = []

            def _upload_clean_ocr(i: int) -> Any:
                png = make_receipt_png(variant="clean", idx=i)
                r = client.post(
                    "/api/v1/ocr/documents",
                    headers=owner_hdr,
                    files={"file": (f"nota_clean_{i}.png", png, "image/png")},
                    data={
                        "document_type": "expense_receipt",
                        "notes": f"Nota bench #{i}",
                        "idempotency_key": f"p20-ocr-up-{i}-{uuid.uuid4().hex[:5]}",
                    },
                )
                if r.status_code in (200, 201):
                    uploaded_ocr_ids.append(r.json()["id"])
                return r

            record_scenario(
                "Vision OCR",
                "Upload printed receipt PNG (local storage)",
                "POST /api/v1/ocr/documents",
                _upload_clean_ocr,
                warm_runs=12,
            )

            # Measure AI guard fast-fail (AI_INFERENCE_ENABLED=false) on 1 doc
            if uploaded_ocr_ids:
                guard_doc_id = uploaded_ocr_ids[-1]
                record_scenario(
                    "Vision OCR",
                    "AI Guard fast-fail (AI_INFERENCE_ENABLED=false)",
                    "POST /api/v1/ocr/documents/{id}/process",
                    lambda _: guard_client.post(
                        f"/api/v1/ocr/documents/{guard_doc_id}/process",
                        headers=owner_hdr,
                        json={"force_reprocess": False},
                    ),
                    warm_runs=15,
                    expected_codes={503},
                    notes="Production guard active; zero PaddleOCR API call",
                )

                # Process uploaded docs (OpenCV preprocess + quality check + parse + match)
                proc_n = min(10, max(1, len(uploaded_ocr_ids) - 2))
                record_scenario(
                    "Vision OCR",
                    "Internal pipeline (OpenCV + parse + match + dup check, mock OCR)",
                    "POST /api/v1/ocr/documents/{id}/process",
                    lambda i: client.post(
                        f"/api/v1/ocr/documents/{uploaded_ocr_ids[i]}/process",
                        headers=owner_hdr,
                        json={"force_reprocess": False},
                    ),
                    warm_runs=proc_n,
                    include_cold=True,
                    measurement_layer="internal_pipeline_mock_ocr",
                    notes="Excludes live PaddleOCR PP-OCRv4 inference (NOT MEASURED)",
                )

                # Variation check: blurry / dark / bright receipt OpenCV preprocessing
                for variant in ("blurry", "dark", "bright"):
                    v_ids: list[str] = []
                    for k in range(5):
                        up = client.post(
                            "/api/v1/ocr/documents",
                            headers=owner_hdr,
                            files={
                                "file": (
                                    f"nota_{variant}_{k}.png",
                                    make_receipt_png(variant=variant, idx=100 + k),
                                    "image/png",
                                )
                            },
                            data={"document_type": "expense_receipt"},
                        )
                        if up.status_code in (200, 201):
                            v_ids.append(up.json()["id"])
                    if v_ids:
                        record_scenario(
                            "Vision OCR",
                            f"Internal pipeline ({variant} image variant, mock OCR)",
                            "POST /api/v1/ocr/documents/{id}/process",
                            lambda i, ids=v_ids: client.post(
                                f"/api/v1/ocr/documents/{ids[i]}/process",
                                headers=owner_hdr,
                                json={"force_reprocess": False},
                            ),
                            warm_runs=len(v_ids),
                            include_cold=False,
                            expected_codes={200, 201, 422},
                            measurement_layer="internal_pipeline_mock_ocr",
                            notes=f"Synthetic {variant} 680x900 PNG; excludes live OCR inference",
                        )

                sample_doc_id = uploaded_ocr_ids[0]
                record_scenario(
                    "Vision OCR",
                    "List OCR documents",
                    "GET /api/v1/ocr/documents",
                    lambda _: client.get(
                        "/api/v1/ocr/documents?limit=20&offset=0", headers=owner_hdr
                    ),
                    warm_runs=40,
                )
                record_scenario(
                    "Vision OCR",
                    "Get structured extraction workspace",
                    "GET /api/v1/ocr/documents/{id}/extraction",
                    lambda _: client.get(
                        f"/api/v1/ocr/documents/{sample_doc_id}/extraction", headers=owner_hdr
                    ),
                    warm_runs=40,
                )
                record_scenario(
                    "Vision OCR",
                    "Get raw OCR text (audit modal)",
                    "GET /api/v1/ocr/documents/{id}/raw",
                    lambda _: client.get(
                        f"/api/v1/ocr/documents/{sample_doc_id}/raw", headers=owner_hdr
                    ),
                    warm_runs=40,
                )
                record_scenario(
                    "Vision OCR",
                    "Get revision history (audit modal)",
                    "GET /api/v1/ocr/documents/{id}/history",
                    lambda _: client.get(
                        f"/api/v1/ocr/documents/{sample_doc_id}/history", headers=owner_hdr
                    ),
                    warm_runs=40,
                )
                record_scenario(
                    "Vision OCR",
                    "Download receipt binary blob",
                    "GET /api/v1/ocr/documents/{id}/file",
                    lambda _: client.get(
                        f"/api/v1/ocr/documents/{sample_doc_id}/file", headers=owner_hdr
                    ),
                    warm_runs=30,
                )
                record_scenario(
                    "Vision OCR",
                    "Human field correction (PATCH)",
                    "PATCH /api/v1/ocr/documents/{id}/fields",
                    lambda i: client.patch(
                        f"/api/v1/ocr/documents/{sample_doc_id}/fields",
                        headers=owner_hdr,
                        json={
                            "document_type": "expense_receipt",
                            "supplier_name": "Toko Plastik Jaya",
                            "grand_total": f"{75000 + i * 100}.00",
                            "reason": f"Koreksi bench #{i}",
                        },
                    ),
                    warm_runs=10,
                )
                record_scenario(
                    "Vision OCR",
                    "Approve verified OCR document",
                    "POST /api/v1/ocr/documents/{id}/approve",
                    lambda i: client.post(
                        f"/api/v1/ocr/documents/{uploaded_ocr_ids[i]}/approve",
                        headers=owner_hdr,
                        json={
                            "document_type": "expense_receipt",
                            "post_to_downstream": False,
                            "confirm_duplicate_override": True,
                            "approval_note": "Terverifikasi bench",
                        },
                    ),
                    warm_runs=min(6, proc_n),
                    include_cold=False,
                )
                record_scenario(
                    "Vision OCR",
                    "Post approved OCR to expense cashbook",
                    "POST /api/v1/financial/expenses/from-ocr/{id}",
                    lambda i: client.post(
                        f"/api/v1/financial/expenses/from-ocr/{uploaded_ocr_ids[i]}",
                        headers=owner_hdr,
                        json={
                            "category": "packaging",
                            "payment_method": "cash",
                            "idempotency_key": f"p20-ocr-exp-{uploaded_ocr_ids[i]}",
                        },
                    ),
                    warm_runs=min(5, proc_n),
                    include_cold=False,
                )

            # ------------------------------------------------------------------
            # 5.10 Financial Reporting & Settlement
            # ------------------------------------------------------------------
            today_iso = date.today().isoformat()
            week_ago_iso = (date.today() - timedelta(days=6)).isoformat()

            record_scenario(
                "Financial Reports",
                "Sales summary aggregation (7 days)",
                "GET /api/v1/financial/sales-summary",
                lambda _: client.get(
                    f"/api/v1/financial/sales-summary?period_start={week_ago_iso}&period_end={today_iso}",
                    headers=owner_hdr,
                ),
                warm_runs=30,
            )

            created_report_ids: list[str] = []

            def _prepare_report(i: int) -> Any:
                d_end = date.today() - timedelta(days=i % 5)
                d_start = d_end - timedelta(days=1 if i % 2 == 0 else 0)
                r = client.post(
                    "/api/v1/financial/reports",
                    headers=owner_hdr,
                    json={
                        "report_type": "daily" if d_start == d_end else "custom",
                        "period_start": d_start.isoformat(),
                        "period_end": d_end.isoformat(),
                        "idempotency_key": f"p20-rep-{i}-{uuid.uuid4().hex[:5]}",
                    },
                )
                if r.status_code in (200, 201):
                    created_report_ids.append(r.json()["id"])
                return r

            record_scenario(
                "Financial Reports",
                "Prepare & persist financial report (full aggregation)",
                "POST /api/v1/financial/reports",
                _prepare_report,
                warm_runs=10,
            )
            record_scenario(
                "Financial Reports",
                "List financial reports",
                "GET /api/v1/financial/reports",
                lambda _: client.get(
                    "/api/v1/financial/reports?limit=20&offset=0", headers=owner_hdr
                ),
                warm_runs=40,
            )

            if created_report_ids:
                rep_id = created_report_ids[0]
                record_scenario(
                    "Financial Reports",
                    "Report detail load",
                    "GET /api/v1/financial/reports/{id}",
                    lambda _: client.get(f"/api/v1/financial/reports/{rep_id}", headers=owner_hdr),
                    warm_runs=40,
                )
                # Submit & approve unique reports
                sub_ok = []
                for rid in created_report_ids[:5]:
                    sr = client.post(
                        f"/api/v1/financial/reports/{rid}/submit", headers=owner_hdr, json={}
                    )
                    if sr.status_code in (200, 201):
                        sub_ok.append(rid)
                if sub_ok:
                    record_scenario(
                        "Financial Reports",
                        "Approve report (+ supplier settlements)",
                        "POST /api/v1/financial/reports/{id}/approve",
                        lambda i: client.post(
                            f"/api/v1/financial/reports/{sub_ok[i]}/approve",
                            headers=owner_hdr,
                            json={
                                "approval_note": "Disetujui bench",
                                "acknowledge_unresolved_warnings": True,
                            },
                        ),
                        warm_runs=len(sub_ok),
                        include_cold=False,
                    )

                record_scenario(
                    "Financial Reports",
                    "Export report CSV (formula-safe)",
                    "GET /api/v1/financial/reports/{id}/export?format=csv",
                    lambda _: client.get(
                        f"/api/v1/financial/reports/{rep_id}/export?format=csv",
                        headers=owner_hdr,
                    ),
                    warm_runs=30,
                )
                record_scenario(
                    "Financial Reports",
                    "Export report PDF 1.4",
                    "GET /api/v1/financial/reports/{id}/export?format=pdf",
                    lambda _: client.get(
                        f"/api/v1/financial/reports/{rep_id}/export?format=pdf",
                        headers=owner_hdr,
                    ),
                    warm_runs=30,
                )

            record_scenario(
                "Financial Reports",
                "List operational expenses",
                "GET /api/v1/financial/expenses",
                lambda _: client.get(
                    "/api/v1/financial/expenses?limit=50&offset=0", headers=owner_hdr
                ),
                warm_runs=40,
            )
            record_scenario(
                "Financial Reports",
                "Create manual expense",
                "POST /api/v1/financial/expenses",
                lambda i: client.post(
                    "/api/v1/financial/expenses",
                    headers=owner_hdr,
                    json={
                        "expense_date": today_iso,
                        "category": "packaging",
                        "description": f"Kemasan bench #{i}",
                        "amount": "45000.00",
                        "payment_method": "cash",
                        "idempotency_key": f"p20-exp-{i}-{uuid.uuid4().hex[:5]}",
                    },
                ),
                warm_runs=12,
            )
            record_scenario(
                "Financial Reports",
                "List supplier settlements",
                "GET /api/v1/financial/settlements",
                lambda _: client.get(
                    "/api/v1/financial/settlements?limit=50&offset=0", headers=owner_hdr
                ),
                warm_runs=40,
            )

            # ------------------------------------------------------------------
            # 5.11 Dashboard & Notifications
            # ------------------------------------------------------------------
            record_scenario(
                "Dashboard",
                "Overview (period=today)",
                "GET /api/v1/dashboard/overview?period=today",
                lambda _: client.get("/api/v1/dashboard/overview?period=today", headers=owner_hdr),
                warm_runs=100,
            )
            record_scenario(
                "Dashboard",
                "Overview (period=last_7_days)",
                "GET /api/v1/dashboard/overview?period=last_7_days",
                lambda _: client.get(
                    "/api/v1/dashboard/overview?period=last_7_days", headers=owner_hdr
                ),
                warm_runs=40,
            )
            record_scenario(
                "Dashboard",
                "Overview (period=current_month)",
                "GET /api/v1/dashboard/overview?period=current_month",
                lambda _: client.get(
                    "/api/v1/dashboard/overview?period=current_month", headers=owner_hdr
                ),
                warm_runs=40,
            )
            record_scenario(
                "Dashboard",
                "Inventory summary (limit=200, called by /products)",
                "GET /api/v1/dashboard/inventory-summary",
                lambda _: client.get(
                    "/api/v1/dashboard/inventory-summary?limit=200&offset=0", headers=owner_hdr
                ),
                warm_runs=50,
            )
            record_scenario(
                "Dashboard",
                "Expiry summary (limit=6)",
                "GET /api/v1/dashboard/expiry-summary",
                lambda _: client.get(
                    "/api/v1/dashboard/expiry-summary?limit=6&offset=0", headers=owner_hdr
                ),
                warm_runs=50,
            )
            record_scenario(
                "Dashboard",
                "Payment summary (today)",
                "GET /api/v1/dashboard/payment-summary",
                lambda _: client.get(
                    "/api/v1/dashboard/payment-summary?period=today", headers=owner_hdr
                ),
                warm_runs=50,
            )
            record_scenario(
                "Dashboard",
                "Consignment summary (current_month)",
                "GET /api/v1/dashboard/consignment-summary",
                lambda _: client.get(
                    "/api/v1/dashboard/consignment-summary?period=current_month", headers=owner_hdr
                ),
                warm_runs=40,
            )
            record_scenario(
                "Notifications",
                "List active notifications (limit=5)",
                "GET /api/v1/notifications",
                lambda _: client.get(
                    "/api/v1/notifications?is_resolved=false&limit=5&offset=0", headers=owner_hdr
                ),
                warm_runs=100,
            )
            record_scenario(
                "Notifications",
                "Unread count (called on every route change!)",
                "GET /api/v1/notifications/unread-count",
                lambda _: client.get("/api/v1/notifications/unread-count", headers=owner_hdr),
                warm_runs=100,
            )
            notif_ids = seed["notification_ids"]
            record_scenario(
                "Notifications",
                "Mark notification as read",
                "PATCH /api/v1/notifications/{id}/read",
                lambda i: client.patch(
                    f"/api/v1/notifications/{notif_ids[i % len(notif_ids)]}/read",
                    headers=owner_hdr,
                ),
                warm_runs=20,
            )
            record_scenario(
                "Notifications",
                "Evaluate operational alerts engine",
                "POST /api/v1/notifications/evaluate",
                lambda _: client.post("/api/v1/notifications/evaluate", headers=owner_hdr),
                warm_runs=10,
            )

            # ------------------------------------------------------------------
            # 5.12 Audit & Settings
            # ------------------------------------------------------------------
            record_scenario(
                "Audit & Settings",
                "List audit logs (limit=30)",
                "GET /api/v1/audit-logs",
                lambda _: client.get("/api/v1/audit-logs?limit=30&offset=0", headers=owner_hdr),
                warm_runs=50,
            )
            record_scenario(
                "Audit & Settings",
                "Filter audit logs by action",
                "GET /api/v1/audit-logs?action=sale.paid",
                lambda _: client.get(
                    "/api/v1/audit-logs?action=sale.paid&limit=30", headers=owner_hdr
                ),
                warm_runs=40,
            )
            record_scenario(
                "Audit & Settings",
                "Store notification settings load",
                "GET /api/v1/settings/notification",
                lambda _: client.get("/api/v1/settings/notification", headers=owner_hdr),
                warm_runs=40,
            )
            record_scenario(
                "Audit & Settings",
                "Users list (owner)",
                "GET /api/v1/users",
                lambda _: client.get("/api/v1/users?limit=20&offset=0", headers=owner_hdr),
                warm_runs=40,
            )

            # Idempotency replay check on cart creation
            idem_key = f"p20-idem-fixed-{uuid.uuid4().hex[:6]}"
            client.post(
                "/api/v1/pos/carts", headers=cashier_hdr, json={"idempotency_key": idem_key}
            )
            record_scenario(
                "Audit & Settings",
                "Idempotent cart replay protection",
                "POST /api/v1/pos/carts",
                lambda _: client.post(
                    "/api/v1/pos/carts",
                    headers=cashier_hdr,
                    json={"idempotency_key": idem_key},
                ),
                warm_runs=25,
                expected_codes={200, 201},
            )

            # ------------------------------------------------------------------
            # 6.3 Concurrency Scaling (1, 4, 8 workers — isolated SQLite WAL)
            # ------------------------------------------------------------------
            concurrency_results: list[dict[str, Any]] = []
            read_targets = [
                "/api/v1/dashboard/overview?period=today",
                "/api/v1/products?search=bakpia&limit=15",
                "/api/v1/inventory/batches?limit=50",
                "/api/v1/notifications/unread-count",
            ]
            for workers in (1, 4, 8):
                total_reqs = workers * 8
                latencies: list[float] = []
                ok = 0

                def _hit(idx: int) -> tuple[float, int]:
                    url = read_targets[idx % len(read_targets)]
                    ts = time.perf_counter()
                    r = client.get(url, headers=owner_hdr)
                    return (time.perf_counter() - ts) * 1000.0, r.status_code

                t_wall0 = time.perf_counter()
                with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
                    for dur, code in ex.map(_hit, range(total_reqs)):
                        latencies.append(dur)
                        if code == 200:
                            ok += 1
                wall_ms = (time.perf_counter() - t_wall0) * 1000.0
                st = compute_stats(latencies)
                concurrency_results.append(
                    {
                        "workers": workers,
                        "total_requests": total_reqs,
                        "ok": ok,
                        "error_rate_pct": round(((total_reqs - ok) / total_reqs) * 100, 2),
                        "wall_ms": round(wall_ms, 2),
                        "throughput_rps": round(total_reqs / (wall_ms / 1000.0), 2),
                        "p50_ms": st["p50"],
                        "p95_ms": st["p95"],
                        "max_ms": st["max"],
                    }
                )

            # 8-thread duplicate webhook race integrity check
            race_result: dict[str, Any] = {}
            if created_payments and settled_webhook_payloads:
                dup_wh = settled_webhook_payloads[0]

                def _wh_hit(_: int) -> tuple[float, int]:
                    ts = time.perf_counter()
                    r = client.post("/api/v1/payments/webhooks/midtrans", json=dup_wh)
                    return (time.perf_counter() - ts) * 1000.0, r.status_code

                t_w0 = time.perf_counter()
                with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
                    res_list = list(ex.map(_wh_hit, range(8)))
                w_ms = (time.perf_counter() - t_w0) * 1000.0
                with Session(engine) as check_sess:
                    target_sale_id = created_payments[0]["sale_id"]
                    mv_cnt = check_sess.execute(
                        select(text("count(*)"))
                        .select_from(StockMovement)
                        .where(
                            StockMovement.reference_type == "sale",
                            StockMovement.reference_id == str(target_sale_id),
                        )
                    ).scalar()
                race_st = compute_stats([x[0] for x in res_list])
                race_result = {
                    "workers": 8,
                    "ok_200": sum(1 for _, c in res_list if c == 200),
                    "wall_ms": round(w_ms, 2),
                    "p50_ms": race_st["p50"],
                    "p95_ms": race_st["p95"],
                    "stock_movement_rows_for_2item_sale": mv_cnt,
                }

        # ----------------------------------------------------------------------
        # Batch Scaling Benchmark: 50 vs 250 vs 1,000 Inventory Batches
        # ----------------------------------------------------------------------
        scaling_results: list[dict[str, Any]] = []
        for b_count, s_count in ((50, 40), (250, 150), (1000, 400)):
            sc_path = tmp_path / f"scale_{b_count}.db"
            sc_engine = make_sqlite_engine(sc_path, wal=True)
            Base.metadata.create_all(sc_engine)
            sc_prof = SQLProfiler(sc_engine)
            with Session(sc_engine) as sc_sess:
                sc_seed = seed_isolated_dataset(
                    sc_sess,
                    num_products=150,
                    num_suppliers=25,
                    num_batches=b_count,
                    num_sales=s_count,
                    num_expenses=40,
                    num_notifications=25,
                    num_audit_logs=50,
                )
            sc_settings = Settings(
                _env_file=None,
                app_env="test",
                log_level="ERROR",
                database_url=f"sqlite:///{sc_path.as_posix()}",
                secret_key="phase20-bench-jwt-signing-secret-with-entropy-32b",
                rate_limit_enabled=False,
                ai_inference_enabled=False,
            )
            sc_dm = DatabaseManager(sc_settings, engine=sc_engine)
            sc_app = create_app(settings=sc_settings, db_manager=sc_dm)
            with TestClient(sc_app) as sc_client:
                tok = sc_client.post(
                    "/api/v1/auth/login",
                    json={"email": sc_seed["owner_email"], "password": sc_seed["owner_pw"]},
                ).json()["access_token"]
                hdr = {"Authorization": f"Bearer {tok}"}
                row_res: dict[str, Any] = {"batches": b_count, "sales": s_count}
                for key, call in (
                    (
                        "dashboard_overview",
                        lambda _h=hdr: sc_client.get(
                            "/api/v1/dashboard/overview?period=today", headers=_h
                        ),
                    ),
                    (
                        "inventory_summary_200",
                        lambda _h=hdr: sc_client.get(
                            "/api/v1/dashboard/inventory-summary?limit=200", headers=_h
                        ),
                    ),
                    (
                        "inventory_batches_50",
                        lambda _h=hdr: sc_client.get(
                            "/api/v1/inventory/batches?limit=50", headers=_h
                        ),
                    ),
                    (
                        "fefo_plan",
                        lambda _h=hdr, _pid=sc_seed["product_ids"][0]: sc_client.post(
                            "/api/v1/inventory/fefo/plan",
                            headers=_h,
                            json={"product_id": _pid, "quantity": 10},
                        ),
                    ),
                    (
                        "products_search",
                        lambda _h=hdr: sc_client.get(
                            "/api/v1/products?search=bakpia&limit=15", headers=_h
                        ),
                    ),
                ):
                    call()  # warm
                    t_list, db_list, q_list = [], [], []
                    for _ in range(15):
                        sc_prof.start()
                        t0 = time.perf_counter()
                        r = call()
                        dt = (time.perf_counter() - t0) * 1000.0
                        qc, dms, _, _, _ = sc_prof.stop()
                        assert r.status_code == 200
                        t_list.append(dt)
                        db_list.append(dms)
                        q_list.append(qc)
                    row_res[key] = {
                        "p50_ms": compute_stats(t_list)["p50"],
                        "p95_ms": compute_stats(t_list)["p95"],
                        "db_p50_ms": compute_stats(db_list)["p50"],
                        "sql": int(statistics.median(q_list)),
                    }
                scaling_results.append(row_res)
            sc_dm.dispose()

        # ----------------------------------------------------------------------
        # EXPLAIN QUERY PLAN (SQLite isolated)
        # ----------------------------------------------------------------------
        sqlite_plans: dict[str, list[str]] = {}
        sid_hex = seed["store_id"].replace("-", "")
        pid_hex = seed["product_ids"][0].replace("-", "")
        explain_queries = {
            "products_search_ilike": (
                "SELECT id, name FROM products "
                "WHERE store_id = :sid AND lower(name) LIKE '%bakpia%' ORDER BY name LIMIT 15",
                {"sid": sid_hex},
            ),
            "inventory_fefo_sort": (
                "SELECT id, batch_code, expiry_date FROM inventory_batches "
                "WHERE store_id = :sid AND product_id = :pid "
                "AND status = 'active' AND remaining_quantity > 0 "
                "ORDER BY expiry_date ASC, received_at ASC",
                {"sid": sid_hex, "pid": pid_hex},
            ),
            "sales_period_agg": (
                "SELECT status, count(id), sum(grand_total) FROM sales "
                "WHERE store_id = :sid AND created_at >= '2026-12-01' GROUP BY status",
                {"sid": sid_hex},
            ),
            "notifications_unread": (
                "SELECT count(id) FROM notifications "
                "WHERE store_id = :sid AND is_read = 0 AND resolved_at IS NULL",
                {"sid": sid_hex},
            ),
            "audit_logs_recent": (
                "SELECT id, action FROM audit_logs "
                "WHERE store_id = :sid ORDER BY created_at DESC LIMIT 30",
                {"sid": sid_hex},
            ),
        }
        with engine.connect() as conn:
            for qname, (sql, params) in explain_queries.items():
                rows = conn.execute(text(f"EXPLAIN QUERY PLAN {sql}"), params).fetchall()
                sqlite_plans[qname] = [str(r[-1]) for r in rows]

        dm.dispose()

    # --------------------------------------------------------------------------
    # Safe 100% READ-ONLY Supabase PostgreSQL RTT & EXPLAIN Probe
    # --------------------------------------------------------------------------
    supabase_probe: dict[str, Any] = {"status": "not_run"}
    try:
        real_settings = get_settings()
        t0 = time.perf_counter()
        supa_dm = DatabaseManager(real_settings)
        with supa_dm.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        cold_connect_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        warm_single: list[float] = []
        with supa_dm.engine.connect() as conn:
            for i in range(15):
                ts = time.perf_counter()
                conn.execute(text("SELECT 1"))
                ms = (time.perf_counter() - ts) * 1000.0
                warm_single.append(ms)
                raw_rows.append(
                    {
                        "feature": "Database (Supabase PG)",
                        "scenario": "Warm single-query SELECT 1 RTT (no pre-ping)",
                        "endpoint": "SQL SELECT 1",
                        "measurement_layer": "db_wan_supabase_tokyo_readonly",
                        "mode": "warm",
                        "dataset_scale": "live_dev_empty",
                        "iteration": i + 1,
                        "api_ms": round(ms, 3),
                        "backend_ms": 0.0,
                        "db_ms": round(ms, 3),
                        "external_ms": "",
                        "sql_count": 1,
                        "duplicate_sql_count": 0,
                        "payload_bytes": 1,
                        "status_code": 200,
                        "success": True,
                        "request_id": "",
                        "environment": "supabase_ap_northeast_1_pooler_5432",
                        "timestamp_utc": datetime.now(UTC).isoformat(),
                    }
                )

            pg_explains: dict[str, list[str]] = {}
            fake_uuid = "00000000-0000-0000-0000-000000000000"
            for qname, sql in (
                (
                    "products_search_ilike",
                    f"EXPLAIN SELECT id, name FROM products WHERE store_id = '{fake_uuid}' "
                    "AND name ILIKE '%bakpia%' ORDER BY name LIMIT 15",
                ),
                (
                    "inventory_fefo_sort",
                    "EXPLAIN SELECT id, batch_code FROM inventory_batches "
                    f"WHERE store_id = '{fake_uuid}' AND product_id = '{fake_uuid}' "
                    "AND status = 'active' AND remaining_quantity > 0 "
                    "ORDER BY expiry_date ASC, received_at ASC",
                ),
                (
                    "auth_3_table_join_candidate",
                    "EXPLAIN SELECT s.id, u.id, st.id FROM user_sessions s "
                    "JOIN users u ON u.id = s.user_id "
                    "LEFT JOIN stores st ON st.id = u.store_id "
                    f"WHERE s.id = '{fake_uuid}'",
                ),
                (
                    "pg_trgm_check",
                    "SELECT extname, extversion FROM pg_extension "
                    "WHERE extname IN ('pg_trgm', 'pg_stat_statements')",
                ),
            ):
                pg_explains[qname] = [str(r) for r in conn.execute(text(sql)).fetchall()]

        warm_checkout: list[float] = []
        for i in range(12):
            ts = time.perf_counter()
            with supa_dm.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            ms = (time.perf_counter() - ts) * 1000.0
            warm_checkout.append(ms)
            raw_rows.append(
                {
                    "feature": "Database (Supabase PG)",
                    "scenario": "Warm pooled checkout + pool_pre_ping + SELECT 1",
                    "endpoint": "SQL checkout+SELECT 1",
                    "measurement_layer": "db_wan_supabase_tokyo_readonly",
                    "mode": "warm",
                    "dataset_scale": "live_dev_empty",
                    "iteration": i + 1,
                    "api_ms": round(ms, 3),
                    "backend_ms": 0.0,
                    "db_ms": round(ms, 3),
                    "external_ms": "",
                    "sql_count": 2,
                    "duplicate_sql_count": 1,
                    "payload_bytes": 1,
                    "status_code": 200,
                    "success": True,
                    "request_id": "",
                    "environment": "supabase_ap_northeast_1_pooler_5432",
                    "timestamp_utc": datetime.now(UTC).isoformat(),
                }
            )

        supabase_probe = {
            "status": "ok",
            "region_host": "aws-1-ap-northeast-1.pooler.supabase.com:5432",
            "cold_connect_ms": cold_connect_ms,
            "warm_single_rtt": compute_stats(warm_single),
            "warm_checkout_preping": compute_stats(warm_checkout),
            "pg_explains": pg_explains,
        }
        supa_dm.dispose()
    except Exception as exc:
        supabase_probe = {"status": "error", "error": f"{type(exc).__name__}"}

    # Write raw CSV
    fieldnames = [
        "feature",
        "scenario",
        "endpoint",
        "measurement_layer",
        "mode",
        "dataset_scale",
        "iteration",
        "api_ms",
        "backend_ms",
        "db_ms",
        "external_ms",
        "sql_count",
        "duplicate_sql_count",
        "payload_bytes",
        "status_code",
        "success",
        "request_id",
        "environment",
        "timestamp_utc",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(raw_rows)

    report_json = {
        "timestamp_utc": run_ts,
        "seed_ms": seed_ms,
        "dataset": seed["counts"],
        "total_raw_observations": len(raw_rows),
        "total_scenarios": len(summaries),
        "scenarios": summaries,
        "concurrency": concurrency_results,
        "duplicate_webhook_race": race_result,
        "batch_scaling": scaling_results,
        "sqlite_explain_plans": sqlite_plans,
        "supabase_readonly_probe": supabase_probe,
        "csv_path": str(csv_path),
    }

    summary_file = Path(
        os.environ.get("P20_SUMMARY_JSON", str(out_dir / ".phase20-summary.tmp.json"))
    )
    summary_file.write_text(json.dumps(report_json, indent=2), encoding="utf-8")

    # Compact console overview
    print(f"DONE: scenarios={len(summaries)} raw_rows={len(raw_rows)} seed_ms={seed_ms}")
    bad = [s for s in summaries if s["errors"] > 0]
    print(f"SCENARIOS_WITH_ERRORS={len(bad)}")
    for b in bad:
        print(
            f"  ERR {b['feature']} | {b['scenario']}: "
            f"{b['errors']}/{b['n_warm']} -> {b['first_error']}"
        )
    print("TOP 10 BY P50 (ms):")
    for s in sorted(summaries, key=lambda x: x["api"]["p50"], reverse=True)[:10]:
        print(
            f"  {s['api']['p50']:7.2f}ms (p95={s['api']['p95']:7.2f} "
            f"sql={s['sql_median']:2d} dup={s['sql_dup_median']:2d}) | "
            f"{s['feature']} — {s['scenario']}"
        )
    print("TOP 10 BY SQL COUNT:")
    for s in sorted(summaries, key=lambda x: x["sql_median"], reverse=True)[:10]:
        print(
            f"  sql={s['sql_median']:2d} (dup={s['sql_dup_median']:2d} "
            f"p50={s['api']['p50']:6.2f}ms) | {s['feature']} — {s['scenario']}"
        )
    print(
        "SUPABASE_PROBE:",
        json.dumps({k: v for k, v in supabase_probe.items() if k != "pg_explains"}),
    )


if __name__ == "__main__":
    main()
