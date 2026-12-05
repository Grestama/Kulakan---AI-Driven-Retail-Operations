"""Unit tests for Phase 12 Dashboard periods, Notification deduplication, Alerts & Audit safety."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.logging.logger import request_id_ctx
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import (
    Base,
    InventoryBatch,
    Notification,
    Payment,
    PaymentAttempt,
    Product,
    Sale,
    SaleItem,
    StockReservation,
    Store,
    User,
)
from app.modules.audit.service import AuditService
from app.modules.dashboard.enums import DashboardPeriodPreset
from app.modules.dashboard.exceptions import InvalidDashboardFilterError
from app.modules.dashboard.service import resolve_dashboard_period
from app.modules.notifications.alert_engine import OperationalAlertEngine
from app.modules.notifications.enums import NotificationSeverity, NotificationType
from app.modules.notifications.service import NotificationService


def _make_sqlite_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _conn_record):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(engine)
    return engine


@pytest.mark.unit
def test_dashboard_period_resolution_handles_presets_timezones_and_validation() -> None:
    ref = date(2026, 12, 5)
    p_start, p_end, s_utc, e_utc = resolve_dashboard_period(
        preset=DashboardPeriodPreset.TODAY,
        timezone_name="Asia/Jakarta",
        as_of_date=ref,
    )
    assert p_start == date(2026, 12, 5)
    assert p_end == date(2026, 12, 5)
    # 2026-12-05 00:00 WIB == 2026-12-04 17:00 UTC
    assert s_utc == datetime(2026, 12, 4, 17, 0, tzinfo=UTC)
    assert e_utc == datetime(2026, 12, 5, 17, 0, tzinfo=UTC)

    y_start, y_end, _, _ = resolve_dashboard_period(
        preset=DashboardPeriodPreset.YESTERDAY,
        timezone_name="Asia/Jakarta",
        as_of_date=ref,
    )
    assert y_start == date(2026, 12, 4)
    assert y_end == date(2026, 12, 4)

    w_start, w_end, _, _ = resolve_dashboard_period(
        preset=DashboardPeriodPreset.LAST_7_DAYS,
        timezone_name="Asia/Jakarta",
        as_of_date=ref,
    )
    assert w_start == date(2026, 11, 29)
    assert w_end == date(2026, 12, 5)

    m_start, m_end, _, _ = resolve_dashboard_period(
        preset=DashboardPeriodPreset.CURRENT_MONTH,
        timezone_name="Asia/Jakarta",
        as_of_date=ref,
    )
    assert m_start == date(2026, 12, 1)
    assert m_end == date(2026, 12, 5)

    with pytest.raises(InvalidDashboardFilterError):
        resolve_dashboard_period(
            preset=DashboardPeriodPreset.CUSTOM,
            timezone_name="Asia/Jakarta",
            start_date=None,
            end_date=date(2026, 12, 5),
        )
    with pytest.raises(InvalidDashboardFilterError):
        resolve_dashboard_period(
            preset=DashboardPeriodPreset.CUSTOM,
            timezone_name="Asia/Jakarta",
            start_date=date(2026, 12, 6),
            end_date=date(2026, 12, 5),
        )


@pytest.mark.unit
def test_notification_db_constraints_and_active_deduplication() -> None:
    engine = _make_sqlite_engine()
    try:
        with Session(engine) as db:
            store = Store(name="Toko Notif", status="active")
            db.add(store)
            db.flush()
            owner = User(
                store_id=store.id,
                email="owner_n@toko.id",
                full_name="Owner Notif",
                password_hash=hash_password("StrongPass123!"),
                role=UserRole.STORE_OWNER.value,
                is_active=True,
            )
            db.add(owner)
            db.commit()

            # 1. Invalid read state (is_read=True without read_at) blocked by CheckConstraint
            bad_read = Notification(
                store_id=store.id,
                recipient_user_id=owner.id,
                recipient_role=owner.role,
                notification_type=NotificationType.LOW_STOCK.value,
                severity=NotificationSeverity.WARNING.value,
                title="Test",
                message="Invalid read state",
                deduplication_key="low_stock:bad",
                is_read=True,
                read_at=None,
            )
            db.add(bad_read)
            with pytest.raises(IntegrityError):
                db.flush()
            db.rollback()

            # 2. Active dedup unique index blocks duplicate active alert for same recipient+key
            n1 = Notification(
                store_id=store.id,
                recipient_user_id=owner.id,
                recipient_role=owner.role,
                notification_type=NotificationType.LOW_STOCK.value,
                severity=NotificationSeverity.WARNING.value,
                title="Stok Kritis",
                message="Alert pertama",
                deduplication_key="low_stock:prod-1",
            )
            db.add(n1)
            db.commit()

            n2_dup = Notification(
                store_id=store.id,
                recipient_user_id=owner.id,
                recipient_role=owner.role,
                notification_type=NotificationType.LOW_STOCK.value,
                severity=NotificationSeverity.WARNING.value,
                title="Stok Kritis Duplikat",
                message="Harus ditolak DB",
                deduplication_key="low_stock:prod-1",
            )
            db.add(n2_dup)
            with pytest.raises(IntegrityError):
                db.flush()
            db.rollback()

            # 3. Once resolved, a new alert with the same dedup key IS allowed if issue recurs!
            n1_loaded = db.get(Notification, n1.id)
            assert n1_loaded is not None
            n1_loaded.resolved_at = datetime.now(UTC)
            n1_loaded.resolution_reason = "Stok diisi ulang"
            db.commit()

            n3_recur = Notification(
                store_id=store.id,
                recipient_user_id=owner.id,
                recipient_role=owner.role,
                notification_type=NotificationType.LOW_STOCK.value,
                severity=NotificationSeverity.CRITICAL.value,
                title="Stok Kritis Kembali",
                message="Stok turun lagi",
                deduplication_key="low_stock:prod-1",
            )
            db.add(n3_recur)
            db.commit()
            assert n3_recur.id != n1.id
    finally:
        engine.dispose()


@pytest.mark.unit
def test_expiry_and_critical_stock_alert_engine_rules_and_idempotency() -> None:
    engine = _make_sqlite_engine()
    try:
        with Session(engine) as db:
            store = Store(
                name="Toko Alert Engine",
                status="active",
                timezone="Asia/Jakarta",
                expiry_warning_days=3,
                default_min_stock_threshold=None,  # Explicitly unconfigured!
            )
            db.add(store)
            db.flush()
            owner = User(
                store_id=store.id,
                email="owner_a@toko.id",
                full_name="Owner Alert",
                password_hash=hash_password("StrongPass123!"),
                role=UserRole.STORE_OWNER.value,
                is_active=True,
            )
            db.add(owner)
            db.flush()

            # Product 1: explicit product threshold = 5
            p_cfg = Product(
                store_id=store.id,
                name="Bakpia Kritis",
                normalized_name="bakpia kritis",
                category="Oleh-Oleh",
                unit="kotak",
                sale_price=Decimal("25000.00"),
                status="active",
                min_stock_threshold=5,
            )
            # Product 2: NO threshold configured (neither product nor store) -> MUST NOT alert!
            p_uncfg = Product(
                store_id=store.id,
                name="Keripik Tanpa Ambang",
                normalized_name="keripik tanpa ambang",
                category="Snack",
                unit="bungkus",
                sale_price=Decimal("15000.00"),
                status="active",
                min_stock_threshold=None,
            )
            db.add_all([p_cfg, p_uncfg])
            db.flush()

            as_of = date(2026, 12, 5)
            # Near-expiry batch (2 days left) with 7 remaining, BUT 3 reserved => 4 available <= 5!
            b_near = InventoryBatch(
                store_id=store.id,
                product_id=p_cfg.id,
                batch_code="BCH-NEAR-01",
                source_type="store_owned",
                product_name_snapshot=p_cfg.name,
                unit_snapshot=p_cfg.unit,
                received_at=datetime(2026, 12, 4, 2, 0, tzinfo=UTC),
                initial_quantity=10,
                remaining_quantity=7,
                expiry_date=date(2026, 12, 7),
                expiration_status="known",
                status="active",
            )
            # Expired batch -> critical expiry alert, excluded from sellable stock!
            b_exp = InventoryBatch(
                store_id=store.id,
                product_id=p_cfg.id,
                batch_code="BCH-EXP-01",
                source_type="store_owned",
                product_name_snapshot=p_cfg.name,
                unit_snapshot=p_cfg.unit,
                received_at=datetime(2026, 12, 1, 2, 0, tzinfo=UTC),
                initial_quantity=5,
                remaining_quantity=5,
                expiry_date=date(2026, 12, 4),
                expiration_status="known",
                status="active",
            )
            # Batch with NULL expiry date on unconfigured product -> ZERO alerts!
            b_null = InventoryBatch(
                store_id=store.id,
                product_id=p_uncfg.id,
                batch_code="BCH-NULL-01",
                source_type="store_owned",
                product_name_snapshot=p_uncfg.name,
                unit_snapshot=p_uncfg.unit,
                received_at=datetime(2026, 12, 4, 2, 0, tzinfo=UTC),
                initial_quantity=1,
                remaining_quantity=1,
                expiry_date=None,
                expiration_status="not_applicable",
                status="active",
            )
            db.add_all([b_near, b_exp, b_null])
            db.flush()

            # Active StockReservation locking 3 units of b_near -> sellable = 7 - 3 = 4 <= 5!
            sale = Sale(
                store_id=store.id,
                cashier_id=owner.id,
                transaction_number="TRX-RES-001",
                status="awaiting_payment",
                transaction_date=datetime(2026, 12, 5, 3, 0, tzinfo=UTC),
                subtotal=Decimal("75000.00"),
                grand_total=Decimal("75000.00"),
            )
            db.add(sale)
            db.flush()
            si = SaleItem(
                sale_id=sale.id,
                product_id=p_cfg.id,
                line_number=1,
                product_name_snapshot=p_cfg.name,
                product_category_snapshot=p_cfg.category,
                unit_snapshot=p_cfg.unit,
                quantity=3,
                unit_price_snapshot=Decimal("25000.00"),
                subtotal=Decimal("75000.00"),
            )
            pay = Payment(
                store_id=store.id,
                sale_id=sale.id,
                provider="midtrans",
                payment_method="qris",
                amount=Decimal("75000.00"),
                status="pending",
            )
            db.add_all([si, pay])
            db.flush()
            att = PaymentAttempt(
                store_id=store.id,
                payment_id=pay.id,
                sale_id=sale.id,
                attempt_number=1,
                gateway_order_id="KUL-ORD-RES-1",
                idempotency_key="idem-ord-res-1",
                amount=Decimal("75000.00"),
                status="pending",
                qris_expires_at=datetime(2026, 12, 5, 4, 0, tzinfo=UTC),
            )
            db.add(att)
            db.flush()
            res = StockReservation(
                store_id=store.id,
                sale_id=sale.id,
                sale_item_id=si.id,
                payment_attempt_id=att.id,
                batch_id=b_near.id,
                product_id=p_cfg.id,
                reserved_quantity=3,
                status="active",
                expires_at=datetime(2026, 12, 5, 4, 0, tzinfo=UTC),
            )
            db.add(res)
            db.commit()

            alert_engine = OperationalAlertEngine(db)
            run1 = alert_engine.evaluate_store_alerts(store.id, as_of_date=as_of)
            # Expect 3 alerts for owner: near_expiry (b_near), expired (b_exp), low_stock (p_cfg)
            assert run1.created_count == 3
            assert run1.expiry_alerts_active == 2
            assert run1.low_stock_alerts_active == 1
            assert run1.unconfigured_min_stock_products_count == 1

            # Verify batches were NOT mutated by alert processing!
            db.refresh(b_near)
            db.refresh(b_exp)
            assert b_near.remaining_quantity == 7
            assert b_exp.remaining_quantity == 5
            assert b_exp.status == "active"

            # Second run MUST be 100% idempotent (0 created, 3 deduplicated)
            run2 = alert_engine.evaluate_store_alerts(store.id, as_of_date=as_of)
            assert run2.created_count == 0
            assert run2.deduplicated_existing_count == 3
            assert run2.auto_resolved_count == 0

            # Replenish stock (release reservation -> 7 > 5) & shrink expiry_warning_days to 1
            res.status = "released"
            store.expiry_warning_days = 1
            db.commit()

            run3 = alert_engine.evaluate_store_alerts(store.id, as_of_date=as_of)
            # Both low_stock (7 > 5) and near_expiry (2 days > 1 day) auto-resolve!
            assert run3.auto_resolved_count == 2
            assert run3.low_stock_alerts_active == 0
            assert run3.expiry_alerts_active == 1  # b_exp still expired!
    finally:
        engine.dispose()


@pytest.mark.unit
def test_audit_service_redacts_secrets_and_captures_role_and_correlation() -> None:
    engine = _make_sqlite_engine()
    token_ctx = request_id_ctx.set("req-audit-corr-999")
    try:
        with Session(engine) as db:
            store = Store(name="Toko Audit", status="active")
            db.add(store)
            db.flush()
            owner = User(
                store_id=store.id,
                email="owner_aud@toko.id",
                full_name="Owner Audit",
                password_hash=hash_password("StrongPass123!"),
                role=UserRole.STORE_OWNER.value,
                is_active=True,
            )
            db.add(owner)
            db.commit()

            svc = AuditService(db)
            entry = svc.record_event(
                store_id=store.id,
                actor_id=owner.id,
                action="product.price_changed",
                entity_type="product",
                entity_id=uuid.uuid4(),
                previous_value={"sale_price": Decimal("20000.00"), "password": "raw-secret-pw"},
                new_value={"sale_price": Decimal("25000.00"), "access_token": "jwt-super-secret"},
                metadata={"secret_key": "must-be-redacted", "note": "Koreksi harga"},
            )
            db.commit()

            assert entry.actor_role == UserRole.STORE_OWNER.value
            assert entry.correlation_id == "req-audit-corr-999"
            assert entry.previous_value is not None
            assert entry.previous_value["sale_price"] == "20000.00"
            assert "raw-secret-pw" not in str(entry.previous_value)
            assert entry.new_value is not None
            assert entry.new_value["sale_price"] == "25000.00"
            assert "jwt-super-secret" not in str(entry.new_value)
            assert entry.metadata_json is not None
            assert "must-be-redacted" not in str(entry.metadata_json)
            assert NotificationService is not None
    finally:
        request_id_ctx.reset(token_ctx)
        engine.dispose()


@pytest.mark.unit
def test_scheduled_alert_cli_runner_executes_idempotently(
    tmp_path: object,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import json
    from pathlib import Path

    from app.core.config.settings import Settings
    from app.db.session import DatabaseManager
    from scripts import run_alert_checks

    db_file = (Path(str(tmp_path)) / "cli_alerts.db").as_posix()
    cli_settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url=f"sqlite:///{db_file}",
        secret_key="phase12-cli-alert-runner-test-secret-key-entropy-32b",
    )
    db_manager = DatabaseManager(cli_settings)
    try:
        Base.metadata.create_all(db_manager.engine)
        with db_manager.session_factory() as db:
            store = Store(
                name="Toko CLI Cron",
                status="active",
                timezone="Asia/Jakarta",
                expiry_warning_days=3,
                default_min_stock_threshold=5,
            )
            db.add(store)
            db.flush()
            owner = User(
                store_id=store.id,
                email="owner_cli@toko.id",
                full_name="Owner CLI",
                password_hash=hash_password("StrongPass123!"),
                role=UserRole.STORE_OWNER.value,
                is_active=True,
            )
            prod = Product(
                store_id=store.id,
                name="Dodol Garut",
                normalized_name="dodol garut",
                category="Oleh-Oleh",
                unit="pak",
                sale_price=Decimal("15000.00"),
                status="active",
            )
            db.add_all([owner, prod])
            db.flush()
            db.add(
                InventoryBatch(
                    store_id=store.id,
                    product_id=prod.id,
                    batch_code="BCH-CLI-1",
                    source_type="store_owned",
                    product_name_snapshot=prod.name,
                    unit_snapshot=prod.unit,
                    received_at=datetime(2026, 12, 1, 2, 0, tzinfo=UTC),
                    initial_quantity=10,
                    remaining_quantity=3,
                    unit_cost=Decimal("9000.00"),
                    expiry_date=date(2026, 12, 7),
                    expiration_status="known",
                    status="active",
                )
            )
            db.commit()
    finally:
        db_manager.dispose()

    monkeypatch.setattr(run_alert_checks, "get_settings", lambda: cli_settings)
    rc1 = run_alert_checks.main(["--as-of-date", "2026-12-05"])
    assert rc1 == 0
    out1 = json.loads(capsys.readouterr().out)
    assert out1["evaluated_stores"] == 1
    assert out1["results"][0]["created_count"] == 2  # near_expiry + low_stock

    rc2 = run_alert_checks.main(["--as-of-date", "2026-12-05"])
    assert rc2 == 0
    out2 = json.loads(capsys.readouterr().out)
    assert out2["results"][0]["created_count"] == 0
    assert out2["results"][0]["deduplicated_existing_count"] == 2
