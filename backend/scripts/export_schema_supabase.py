"""Export Kulakan's full PostgreSQL schema (Base.metadata) to a Supabase-ready SQL file.

Usage:
    python -m scripts.export_schema_supabase
    python -m scripts.export_schema_supabase --output scripts/schema_supabase.sql
"""

from __future__ import annotations

import argparse
from pathlib import Path

from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import AddConstraint, CreateIndex, CreateTable

from app.db.models import Base


def _resolve_alembic_head(backend_root: Path) -> str:
    alembic_cfg = AlembicConfig(str(backend_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_root / "migrations"))
    script = ScriptDirectory.from_config(alembic_cfg)
    head = script.get_current_head()
    if not head:
        raise RuntimeError("Could not resolve current Alembic head revision.")
    return head


def generate_schema_sql(backend_root: Path) -> tuple[str, int, int, int, str]:
    """Compile all tables, indexes, and deferred FKs cleanly for PostgreSQL (cycle-safe)."""
    dialect = postgresql.dialect()
    head_revision = _resolve_alembic_head(backend_root)

    lines: list[str] = [
        "-- =============================================================================",
        "-- Kulakan Full PostgreSQL Schema for Supabase SQL Editor",
        f"-- Generated from SQLAlchemy Base.metadata (Alembic head: {head_revision})",
        "--",
        "-- URUTAN EKSEKUSI DI SUPABASE SQL EDITOR:",
        "--   1. Jalankan file ini (schema_supabase.sql) terlebih dahulu.",
        "--   2. Jalankan scripts/seed_demo_supabase.sql untuk 4 akun & data demo.",
        "--",
        "-- Aman dijalankan ulang (IF NOT EXISTS & idempotent FK constraints).",
        "-- =============================================================================",
        "",
        "BEGIN;",
        "",
    ]

    tables = list(Base.metadata.tables.values())
    table_count = 0
    index_count = 0
    fk_count = 0

    # Phase 1: Create all tables without inline FKs (avoids mutual FK cycles such as
    # inventory_batches <-> purchase_items and payments <-> payment_attempts).
    for table in tables:
        ddl = str(
            CreateTable(
                table,
                if_not_exists=True,
                include_foreign_key_constraints=[],
            ).compile(dialect=dialect)
        ).strip()
        lines.append(f"{ddl};")
        lines.append("")
        table_count += 1

    # Phase 2: Create all indexes (including partial unique indexes).
    lines.append("-- =============================================================================")
    lines.append("-- Indexes")
    lines.append("-- =============================================================================")
    lines.append("")
    for table in tables:
        for idx in sorted(table.indexes, key=lambda item: item.name or ""):
            idx_ddl = str(CreateIndex(idx, if_not_exists=True).compile(dialect=dialect)).strip()
            lines.append(f"{idx_ddl};")
            index_count += 1

    # Phase 3: Add all foreign key constraints idempotently after all tables exist.
    lines.append("")
    lines.append("-- =============================================================================")
    lines.append("-- Foreign Key Constraints (idempotent)")
    lines.append("-- =============================================================================")
    lines.append("")
    for table in tables:
        for fk in sorted(table.foreign_key_constraints, key=lambda c: c.name or ""):
            fk_ddl = str(AddConstraint(fk).compile(dialect=dialect)).strip()
            lines.append(
                f"DO $$ BEGIN {fk_ddl}; EXCEPTION WHEN duplicate_object THEN NULL; END $$;"
            )
            fk_count += 1

    lines.extend(
        [
            "",
            "-- Stamp Alembic revision so future `alembic upgrade head` stays in sync",
            "CREATE TABLE IF NOT EXISTS alembic_version (",
            "    version_num VARCHAR(32) NOT NULL,",
            "    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)",
            ");",
            "DELETE FROM alembic_version;",
            f"INSERT INTO alembic_version (version_num) VALUES ('{head_revision}');",
            "",
            "COMMIT;",
            "",
        ]
    )

    return "\n".join(lines), table_count, index_count, fk_count, head_revision


def main() -> None:
    parser = argparse.ArgumentParser(description="Export PostgreSQL schema SQL for Supabase.")
    parser.add_argument(
        "--output",
        default="scripts/schema_supabase.sql",
        help="Destination path relative to backend/ (default: scripts/schema_supabase.sql)",
    )
    args = parser.parse_args()

    backend_root = Path(__file__).resolve().parents[1]
    sql_text, table_count, index_count, fk_count, head_rev = generate_schema_sql(backend_root)

    out_path = Path(args.output)
    if not out_path.is_absolute():
        out_path = backend_root / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(sql_text, encoding="utf-8")
    print(
        f"Generated {out_path} ({table_count} tables, {index_count} indexes, "
        f"{fk_count} FKs, Alembic head: {head_rev})"
    )


if __name__ == "__main__":
    main()
