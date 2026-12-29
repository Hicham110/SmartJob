"""Initialisation de la base PostgreSQL SmartJob.

Usage :
    python database/init_db.py            # crée les tables manquantes
    python database/init_db.py --reset    # supprime puis recrée toutes les tables
    python database/init_db.py --dump-sql # régénère database/sql/schema.sql
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in ("config", "database"):
    sys.path.insert(0, str(ROOT / p))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.schema import CreateIndex, CreateTable  # noqa: E402
from sqlalchemy.dialects import postgresql  # noqa: E402

from smartjob_config import get_settings  # noqa: E402
from smartjob_db import get_engine, init_db  # noqa: E402
from smartjob_db.models import Base  # noqa: E402


def dump_sql(path: Path) -> None:
    dialect = postgresql.dialect()
    lines = ["-- Schéma SmartJob généré depuis les modèles SQLAlchemy (database/init_db.py --dump-sql)", ""]
    lines.append(
        "DO $$ BEGIN CREATE TYPE application_status AS ENUM "
        "('to_review','to_apply','sent','interview','rejected','accepted'); "
        "EXCEPTION WHEN duplicate_object THEN NULL; END $$;\n"
    )
    for table in Base.metadata.sorted_tables:
        ddl = str(CreateTable(table, if_not_exists=True).compile(dialect=dialect)).strip()
        lines.append(ddl + ";\n")
        for idx in table.indexes:
            lines.append(str(CreateIndex(idx, if_not_exists=True).compile(dialect=dialect)).strip() + ";")
        lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Schéma SQL écrit dans {path}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Initialise la base SmartJob")
    parser.add_argument("--reset", action="store_true", help="supprime et recrée les tables")
    parser.add_argument("--dump-sql", action="store_true", help="écrit database/sql/schema.sql")
    args = parser.parse_args()

    if args.dump_sql:
        dump_sql(ROOT / "database" / "sql" / "schema.sql")
        return 0

    settings = get_settings()
    engine = get_engine()
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    init_db(drop=args.reset)
    tables = sorted(Base.metadata.tables)
    print(f"Base initialisée ({settings.database_url.split('@')[-1]}) : {', '.join(tables)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
