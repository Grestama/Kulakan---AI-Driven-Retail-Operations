"""Unit tests for SQLAlchemy engine, DatabaseManager, dependencies, and BaseRepository."""

from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import String, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.pool import StaticPool

from app.core.config.settings import Settings
from app.db.models import Base as AppDeclarativeBase
from app.db.repositories.base import BaseRepository
from app.db.session import DatabaseManager, create_db_engine
from app.shared.dependencies.database import get_db_session
from app.shared.exceptions.base import DatabaseConnectionError


class _RepoTestBase(DeclarativeBase):
    """Isolated declarative base for testing BaseRepository without polluting app metadata."""


class _DummyRecord(_RepoTestBase):
    __tablename__ = "dummy_records"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)


@pytest.mark.unit
def test_app_metadata_contains_expected_phase12_tables() -> None:
    assert set(AppDeclarativeBase.metadata.tables.keys()) == {
        "stores",
        "users",
        "user_sessions",
        "refresh_tokens",
        "products",
        "product_aliases",
        "audit_logs",
        "suppliers",
        "supplier_qr_identities",
        "supplier_products",
        "consignment_agreements",
        "consignment_receipts",
        "consignment_receipt_items",
        "inventory_batches",
        "stock_movements",
        "sales",
        "sale_items",
        "payments",
        "payment_attempts",
        "payment_notification_events",
        "payment_status_histories",
        "stock_reservations",
        "ocr_documents",
        "ocr_extractions",
        "ocr_extraction_fields",
        "ocr_extraction_line_items",
        "ocr_revision_histories",
        "ocr_duplicate_matches",
        "expenses",
        "financial_reports",
        "supplier_settlement_statements",
        "supplier_settlement_lines",
        "financial_report_revisions",
        "notifications",
    }


@pytest.mark.unit
def test_sqlite_in_memory_engine_uses_static_pool_and_foreign_keys() -> None:
    from sqlalchemy import text as sa_text

    settings = Settings(_env_file=None, database_url="sqlite:///:memory:")
    engine = create_db_engine(settings)
    try:
        assert isinstance(engine.pool, StaticPool)
        with engine.connect() as conn:
            fk_status = conn.execute(sa_text("PRAGMA foreign_keys")).scalar()
            assert fk_status == 1
    finally:
        engine.dispose()


@pytest.mark.unit
def test_alembic_phase5_migration_upgrade_and_downgrade_cycle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from sqlalchemy import inspect as sa_inspect

    from app.core.config.settings import get_settings

    db_file = tmp_path / "migration_test.db"
    sqlite_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", sqlite_url)
    get_settings.cache_clear()

    backend_root = Path(__file__).resolve().parents[2]
    alembic_cfg = Config(str(backend_root / "alembic.ini"))
    try:
        command.upgrade(alembic_cfg, "head")

        engine = create_engine(sqlite_url)
        try:
            inspector = sa_inspect(engine)
            assert set(inspector.get_table_names()) >= {
                "stores",
                "users",
                "user_sessions",
                "refresh_tokens",
                "products",
                "product_aliases",
                "audit_logs",
                "suppliers",
                "supplier_qr_identities",
                "supplier_products",
                "consignment_agreements",
                "consignment_receipts",
                "consignment_receipt_items",
                "inventory_batches",
                "stock_movements",
                "sales",
                "sale_items",
                "payments",
                "payment_attempts",
                "payment_notification_events",
                "payment_status_histories",
                "stock_reservations",
                "ocr_documents",
                "ocr_extractions",
                "ocr_extraction_fields",
                "ocr_extraction_line_items",
                "ocr_revision_histories",
                "ocr_duplicate_matches",
                "expenses",
                "financial_reports",
                "supplier_settlement_statements",
                "supplier_settlement_lines",
                "financial_report_revisions",
                "notifications",
                "alembic_version",
            }
            qr_indexes = {i["name"] for i in inspector.get_indexes("supplier_qr_identities")}
            assert "uq_supplier_qr_identities_one_active_per_supplier" in qr_indexes
            mv_indexes = {i["name"] for i in inspector.get_indexes("stock_movements")}
            assert "uq_stock_movements_store_idempotency_key" in mv_indexes
            sale_indexes = {i["name"] for i in inspector.get_indexes("sales")}
            assert "uq_sales_transaction_number" in sale_indexes
            assert "uq_sales_store_checkout_idempotency_key" in sale_indexes
            attempt_indexes = {i["name"] for i in inspector.get_indexes("payment_attempts")}
            assert "uq_payment_attempts_one_active_per_payment" in attempt_indexes
            assert "uq_payment_attempts_gateway_transaction_id" in attempt_indexes
            ocr_doc_indexes = {i["name"] for i in inspector.get_indexes("ocr_documents")}
            assert "uq_ocr_documents_store_upload_idempotency_key" in ocr_doc_indexes
            fin_indexes = {i["name"] for i in inspector.get_indexes("financial_reports")}
            assert "uq_financial_reports_one_approved_per_period" in fin_indexes
            exp_indexes = {i["name"] for i in inspector.get_indexes("expenses")}
            assert "uq_expenses_ocr_document_id" in exp_indexes
            notif_indexes = {i["name"] for i in inspector.get_indexes("notifications")}
            assert "uq_notifications_store_recipient_active_dedup" in notif_indexes
            batch_cols = {c["name"] for c in inspector.get_columns("inventory_batches")}
            assert "unit_cost" in batch_cols
            store_cols = {c["name"] for c in inspector.get_columns("stores")}
            assert "default_min_stock_threshold" in store_cols
            assert "notification_preferences_json" in store_cols
            prod_cols = {c["name"] for c in inspector.get_columns("products")}
            assert "min_stock_threshold" in prod_cols
            audit_cols = {c["name"] for c in inspector.get_columns("audit_logs")}
            assert {"actor_role", "previous_value", "new_value", "correlation_id"} <= audit_cols
            with engine.connect() as conn:
                mc = MigrationContext.configure(conn)
                diffs = compare_metadata(mc, AppDeclarativeBase.metadata)
                # Ensure no missing tables/columns vs ORM metadata.
                table_or_col_diffs = [
                    d
                    for d in diffs
                    if isinstance(d, tuple)
                    and d[0] in {"add_table", "remove_table", "add_column", "remove_column"}
                ]
                assert table_or_col_diffs == []
        finally:
            engine.dispose()

        command.downgrade(alembic_cfg, "20261205_0009")
        engine_phase11 = create_engine(sqlite_url)
        try:
            insp_11 = sa_inspect(engine_phase11)
            tables_11 = set(insp_11.get_table_names()) - {"alembic_version"}
            assert "notifications" not in tables_11
            assert "financial_reports" in tables_11
            assert "default_min_stock_threshold" not in {
                c["name"] for c in insp_11.get_columns("stores")
            }
            assert "min_stock_threshold" not in {c["name"] for c in insp_11.get_columns("products")}
            assert "actor_role" not in {c["name"] for c in insp_11.get_columns("audit_logs")}
        finally:
            engine_phase11.dispose()

        command.downgrade(alembic_cfg, "20261205_0008")
        engine_phase10 = create_engine(sqlite_url)
        try:
            insp_10 = sa_inspect(engine_phase10)
            tables_10 = set(insp_10.get_table_names()) - {"alembic_version"}
            assert "expenses" not in tables_10
            assert "financial_reports" not in tables_10
            assert "supplier_settlement_statements" not in tables_10
            assert "ocr_documents" in tables_10
            assert "unit_cost" not in {c["name"] for c in insp_10.get_columns("inventory_batches")}
        finally:
            engine_phase10.dispose()

        command.downgrade(alembic_cfg, "20261205_0007")
        engine_phase9 = create_engine(sqlite_url)
        try:
            tables_9 = set(sa_inspect(engine_phase9).get_table_names()) - {"alembic_version"}
            assert "ocr_documents" not in tables_9
            assert "ocr_extractions" not in tables_9
            assert "ocr_duplicate_matches" not in tables_9
            assert "payments" in tables_9
        finally:
            engine_phase9.dispose()

        command.downgrade(alembic_cfg, "20261205_0006")
        engine_phase8 = create_engine(sqlite_url)
        try:
            tables_8 = set(sa_inspect(engine_phase8).get_table_names()) - {"alembic_version"}
            assert "payments" not in tables_8
            assert "payment_attempts" not in tables_8
            assert "payment_notification_events" not in tables_8
            assert "payment_status_histories" not in tables_8
            assert "stock_reservations" not in tables_8
            assert "sales" in tables_8
            assert "sale_items" in tables_8
        finally:
            engine_phase8.dispose()

        command.downgrade(alembic_cfg, "20261205_0005")
        engine_phase6 = create_engine(sqlite_url)
        try:
            tables_6 = set(sa_inspect(engine_phase6).get_table_names()) - {"alembic_version"}
            assert "sales" not in tables_6
            assert "sale_items" not in tables_6
            assert "inventory_batches" in tables_6
            assert "stock_movements" in tables_6
        finally:
            engine_phase6.dispose()

        command.downgrade(alembic_cfg, "20261204_0004")
        engine_phase55 = create_engine(sqlite_url)
        try:
            tables_55 = set(sa_inspect(engine_phase55).get_table_names()) - {"alembic_version"}
            assert "inventory_batches" not in tables_55
            assert "stock_movements" not in tables_55
            assert "suppliers" in tables_55
        finally:
            engine_phase55.dispose()

        command.downgrade(alembic_cfg, "20261204_0003")
        engine_phase5 = create_engine(sqlite_url)
        try:
            inspector_5 = sa_inspect(engine_phase5)
            assert "suppliers" in inspector_5.get_table_names()
            idx_5 = {i["name"] for i in inspector_5.get_indexes("supplier_qr_identities")}
            assert "uq_supplier_qr_identities_one_active_per_supplier" not in idx_5
        finally:
            engine_phase5.dispose()

        command.downgrade(alembic_cfg, "20261204_0002")
        engine_phase4 = create_engine(sqlite_url)
        try:
            phase4_tables = set(sa_inspect(engine_phase4).get_table_names()) - {"alembic_version"}
            assert phase4_tables == {
                "stores",
                "users",
                "user_sessions",
                "refresh_tokens",
                "products",
                "product_aliases",
                "audit_logs",
            }
        finally:
            engine_phase4.dispose()

        command.downgrade(alembic_cfg, "20261204_0001")
        engine_mid = create_engine(sqlite_url)
        try:
            mid_tables = set(sa_inspect(engine_mid).get_table_names()) - {"alembic_version"}
            assert mid_tables == {"stores", "users", "user_sessions", "refresh_tokens"}
        finally:
            engine_mid.dispose()

        command.downgrade(alembic_cfg, "base")
        engine_after = create_engine(sqlite_url)
        try:
            inspector_after = sa_inspect(engine_after)
            remaining = set(inspector_after.get_table_names()) - {"alembic_version"}
            assert remaining == set()
        finally:
            engine_after.dispose()
    finally:
        get_settings.cache_clear()


@pytest.mark.unit
def test_create_db_engine_configures_postgres_pool_safely() -> None:
    settings = Settings(
        _env_file=None,
        database_url="postgresql+psycopg://postgres:secret-pw@db.example.supabase.co:5432/postgres",
        database_pool_size=7,
        database_max_overflow=14,
        database_pool_recycle=900,
        database_disable_prepared_statements=True,
    )
    engine = create_db_engine(settings)
    try:
        assert engine.dialect.name == "postgresql"
        assert engine.pool._pre_ping is True
        assert engine.pool.size() == 7
        assert engine.pool._max_overflow == 14
    finally:
        engine.dispose()


@pytest.mark.unit
def test_database_manager_handles_connection_failure_and_redacts_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_pw = "very-secret-pw-123"
    settings = Settings(
        _env_file=None,
        database_url=f"postgresql+psycopg://postgres:{secret_pw}@127.0.0.1:1/nonexistent",
        database_connect_timeout=1,
    )
    manager = DatabaseManager(settings)
    try:
        with caplog.at_level("ERROR"):
            status = manager.check_connection()

        assert status.is_healthy is False
        assert status.latency_ms is None
        assert secret_pw not in caplog.text
    finally:
        manager.dispose()


@pytest.mark.unit
def test_database_manager_session_lifecycle_and_dependency_injection() -> None:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    _RepoTestBase.metadata.create_all(engine)

    settings = Settings(_env_file=None, database_url="sqlite:///:memory:")
    manager = DatabaseManager(settings=settings, engine=engine)

    app = FastAPI()
    app.state.db = manager

    @app.get("/_test/session-check")
    def session_check(db: Session = Depends(get_db_session)) -> dict[str, int]:
        repo = BaseRepository(db, _DummyRecord)
        item = repo.add(_DummyRecord(name="Bakpia Pathok"))
        repo.flush()
        db.commit()
        fetched = repo.get_by_id(item.id)
        return {"id": fetched.id if fetched else -1}

    try:
        with TestClient(app) as client:
            response = client.get("/_test/session-check")
            assert response.status_code == 200
            assert response.json()["id"] == 1
    finally:
        manager.dispose()


@pytest.mark.unit
def test_database_manager_get_session_rolls_back_on_error() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    _RepoTestBase.metadata.create_all(engine)
    settings = Settings(_env_file=None, database_url="sqlite:///:memory:")
    manager = DatabaseManager(settings=settings, engine=engine)

    try:
        gen = manager.get_session()
        session = next(gen)
        repo = BaseRepository(session, _DummyRecord)
        repo.add(_DummyRecord(name="Uncommitted Item"))
        repo.flush()

        with pytest.raises(RuntimeError):
            gen.throw(RuntimeError("Simulated business error"))

        with manager.session_factory() as verify_session:
            verify_repo = BaseRepository(verify_session, _DummyRecord)
            assert list(verify_repo.list_all()) == []
    finally:
        manager.dispose()


@pytest.mark.unit
def test_base_repository_crud_operations() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    _RepoTestBase.metadata.create_all(engine)
    settings = Settings(_env_file=None, database_url="sqlite:///:memory:")
    manager = DatabaseManager(settings=settings, engine=engine)

    try:
        with manager.session_factory() as session:
            repo = BaseRepository(session, _DummyRecord)
            created = repo.add(_DummyRecord(name="Geplak"))
            repo.add_all([_DummyRecord(name="Yangko"), _DummyRecord(name="Wingko")])
            repo.flush()
            repo.refresh(created)
            session.commit()

            assert repo.get_by_id(created.id) is not None
            assert len(repo.list_all(offset=0, limit=10)) == 3

            repo.delete(created)
            session.commit()
            assert repo.get_by_id(created.id) is None
    finally:
        manager.dispose()


@pytest.mark.unit
def test_database_connection_error_class_properties() -> None:
    err = DatabaseConnectionError("Failed postgresql+psycopg://postgres:topsecret@host:5432/db")
    assert err.status_code == 503
    assert err.error_code == "DATABASE_UNAVAILABLE"
    assert "topsecret" not in err.message


@pytest.mark.unit
def test_alembic_versions_directory_exists_and_matches_config() -> None:
    backend_root = Path(__file__).resolve().parents[2]
    script_dir = ScriptDirectory.from_config(Config(str(backend_root / "alembic.ini")))
    versions_path = Path(script_dir.versions)
    assert versions_path.is_dir()
    assert versions_path.name == "versions"


@pytest.mark.unit
def test_alembic_env_applies_connect_timeout_for_postgresql(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import importlib
    from types import SimpleNamespace

    from alembic import context

    captured: dict[str, object] = {}

    class _DummyConn:
        def __enter__(self) -> "_DummyConn":
            return self

        def __exit__(self, *args: object) -> None:
            return None

    class _DummyEngine:
        def connect(self) -> _DummyConn:
            return _DummyConn()

    class _DummyTx:
        def __enter__(self) -> "_DummyTx":
            return self

        def __exit__(self, *args: object) -> None:
            return None

    def fake_create_engine(url: str, **kwargs: object) -> _DummyEngine:
        captured["url"] = url
        captured["kwargs"] = kwargs
        return _DummyEngine()

    fake_settings = SimpleNamespace(
        alembic_database_url="postgresql+psycopg://postgres:pw@db.example.supabase.co:5432/postgres",
        database_connect_timeout=7,
    )
    from app.core.config.settings import get_settings

    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://postgres:pw@db.example.supabase.co:5432/postgres",
    )
    get_settings.cache_clear()
    monkeypatch.setattr(context, "config", SimpleNamespace(config_file_name=None), raising=False)
    monkeypatch.setattr(context, "is_offline_mode", lambda: True, raising=False)
    monkeypatch.setattr(context, "configure", lambda **kwargs: None, raising=False)
    monkeypatch.setattr(context, "begin_transaction", lambda: _DummyTx(), raising=False)
    monkeypatch.setattr(context, "run_migrations", lambda: None, raising=False)

    import migrations.env as alembic_env

    importlib.reload(alembic_env)
    monkeypatch.setattr(alembic_env, "get_settings", lambda: fake_settings)
    monkeypatch.setattr(alembic_env, "create_engine", fake_create_engine)
    alembic_env.run_migrations_online()
    get_settings.cache_clear()

    assert captured["kwargs"] == {
        "poolclass": alembic_env.pool.NullPool,
        "connect_args": {"connect_timeout": 7},
    }
