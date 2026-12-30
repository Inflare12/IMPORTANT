from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from rox.server.store import SCHEMA


class Migration:
    def __init__(self, version: int, name: str, up: Callable[[sqlite3.Connection], None]):
        self.version = version
        self.name = name
        self.up = up


def _columns(db: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in db.execute(f"PRAGMA table_info({table})").fetchall()}


def _add_column_if_missing(db: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    if column not in _columns(db, table):
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _migration_1(db: sqlite3.Connection) -> None:
    _add_column_if_missing(db, "users", "stripe_customer_id", "TEXT")


def _migration_2(db: sqlite3.Connection) -> None:
    _add_column_if_missing(db, "users", "email_verified", "INTEGER DEFAULT 0")
    _add_column_if_missing(db, "users", "email_verification_token", "TEXT")


def _migration_3(db: sqlite3.Connection) -> None:
    _add_column_if_missing(db, "users", "password_reset_token", "TEXT")
    _add_column_if_missing(db, "users", "password_reset_expires", "TEXT")


def _migration_4(db: sqlite3.Connection) -> None:
    _add_column_if_missing(db, "users", "email_verification_expires", "TEXT")


def _migration_5(db: sqlite3.Connection) -> None:
    db.execute("UPDATE plans SET features_json=? WHERE id IN ('team','enterprise')", ("{\"agent\": true, \"cloud\": true}",))


MIGRATIONS = [
    Migration(1, "add_stripe_customer_id", _migration_1),
    Migration(2, "add_email_verification_columns", _migration_2),
    Migration(3, "add_password_reset_columns", _migration_3),
    Migration(4, "add_email_verification_expiry", _migration_4),
    Migration(5, "remove_unsupported_team_features", _migration_5),
]


class MigrationRunner:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.db_path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=30000")
        db.execute("PRAGMA journal_mode=WAL")
        return db

    def ensure_migrations_table(self, db: sqlite3.Connection) -> None:
        db.execute("CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY,name TEXT NOT NULL,applied_at TEXT NOT NULL)")

    def get_applied_versions(self, db: sqlite3.Connection) -> set[int]:
        return {row["version"] for row in db.execute("SELECT version FROM schema_migrations")}

    def ensure_baseline(self, db: sqlite3.Connection) -> None:
        db.executescript(SCHEMA)

    def run(self) -> None:
        with self.connect() as db:
            self.ensure_baseline(db)
            self.ensure_migrations_table(db)
            applied = self.get_applied_versions(db)
            for migration in MIGRATIONS:
                if migration.version in applied:
                    continue
                migration.up(db)
                db.execute("INSERT INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)", (migration.version, migration.name, datetime.now(timezone.utc).isoformat()))
                db.commit()


def run_migrations(db_path: Path) -> None:
    MigrationRunner(db_path).run()
