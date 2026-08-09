"""Scan summary repository for NeuroFence.

Encapsulates all SQLite operations for the ``scan_summary`` table.
Follows the repository pattern used by :mod:`database.activation_history`.
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Any

from database.models import ScanSummaryRecord

log = logging.getLogger(__name__)


class ScanSummaryRepository:
    """CRUD operations for the ``scan_summary`` table.

    Manages short-lived SQLite connections per operation to ensure
    thread safety and consistency with :class:`database.database.DatabaseManager`.

    Schema:
        id                 INTEGER PRIMARY KEY AUTOINCREMENT,
        model_id           INTEGER NOT NULL,
        scan_date          TEXT    NOT NULL,
        security_score     REAL    NOT NULL,
        overall_status     TEXT    NOT NULL,
        critical_count     INTEGER NOT NULL,
        high_count         INTEGER NOT NULL,
        medium_count       INTEGER NOT NULL,
        low_count          INTEGER NOT NULL,
        average_activation REAL    NOT NULL,
        peak_activation    REAL    NOT NULL,
        execution_time     REAL    NOT NULL,
        sha256             TEXT    NOT NULL
    """

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = str(db_path)

    # ── Connection helper ────────────────────────────────────────────

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    # ── Schema initialization ────────────────────────────────────────

    def create_table(self) -> None:
        """Ensure the ``scan_summary`` table exists with all required columns."""
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS scan_summary (
                    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
                    model_id           INTEGER NOT NULL,
                    scan_date          TEXT    NOT NULL,
                    security_score     REAL    NOT NULL,
                    overall_status     TEXT    NOT NULL,
                    critical_count     INTEGER NOT NULL,
                    high_count         INTEGER NOT NULL,
                    medium_count       INTEGER NOT NULL,
                    low_count          INTEGER NOT NULL,
                    average_activation REAL    NOT NULL,
                    peak_activation    REAL    NOT NULL,
                    execution_time     REAL    NOT NULL,
                    sha256             TEXT    NOT NULL,
                    scan_start_time    TEXT    DEFAULT '',
                    scan_end_time      TEXT    DEFAULT '',
                    FOREIGN KEY (model_id) REFERENCES uploaded_models(id)
                );
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_scan_summary_model_id ON scan_summary(model_id);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_scan_summary_scan_date ON scan_summary(scan_date);")
            # Ensure optional migration columns exist for existing database files
            cursor = conn.execute("PRAGMA table_info(scan_summary);")
            columns = {row["name"] for row in cursor.fetchall()}
            if "scan_start_time" not in columns:
                conn.execute("ALTER TABLE scan_summary ADD COLUMN scan_start_time TEXT DEFAULT '';")
            if "scan_end_time" not in columns:
                conn.execute("ALTER TABLE scan_summary ADD COLUMN scan_end_time TEXT DEFAULT '';")

    # ── Write operations ─────────────────────────────────────────────

    def insert(self, record: ScanSummaryRecord) -> int:
        """Insert a scan summary record and return its row ID."""
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO scan_summary
                    (model_id, scan_date, security_score, overall_status,
                     critical_count, high_count, medium_count, low_count,
                     average_activation, peak_activation, execution_time, sha256,
                     scan_start_time, scan_end_time)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    record.model_id,
                    record.scan_date,
                    record.security_score,
                    record.overall_status,
                    record.critical_count,
                    record.high_count,
                    record.medium_count,
                    record.low_count,
                    record.average_activation,
                    record.peak_activation,
                    record.execution_time,
                    record.sha256,
                    record.scan_start_time or record.scan_date,
                    record.scan_end_time or record.scan_date,
                ),
            )
            return cursor.lastrowid

    def delete(self, scan_id: int) -> bool:
        """Delete a scan summary by ID."""
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM scan_summary WHERE id = ?;",
                (scan_id,),
            )
            return cursor.rowcount > 0

    # ── Read operations ──────────────────────────────────────────────

    def get_by_id(self, scan_id: int) -> ScanSummaryRecord | None:
        """Return a scan summary record by primary key."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, model_id, scan_date, security_score, overall_status,
                       critical_count, high_count, medium_count, low_count,
                       average_activation, peak_activation, execution_time, sha256,
                       scan_start_time, scan_end_time
                FROM   scan_summary
                WHERE  id = ?;
                """,
                (scan_id,),
            ).fetchone()

        if row is None:
            return None

        keys = row.keys()
        return ScanSummaryRecord(
            id=row["id"],
            model_id=row["model_id"],
            scan_date=row["scan_date"],
            security_score=row["security_score"],
            overall_status=row["overall_status"],
            critical_count=row["critical_count"],
            high_count=row["high_count"],
            medium_count=row["medium_count"],
            low_count=row["low_count"],
            average_activation=row["average_activation"],
            peak_activation=row["peak_activation"],
            execution_time=row["execution_time"],
            sha256=row["sha256"],
            scan_start_time=row["scan_start_time"] if "scan_start_time" in keys else row["scan_date"],
            scan_end_time=row["scan_end_time"] if "scan_end_time" in keys else row["scan_date"],
        )

    def get_all(self) -> list[ScanSummaryRecord]:
        """Return all scan summary records ordered newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, model_id, scan_date, security_score, overall_status,
                       critical_count, high_count, medium_count, low_count,
                       average_activation, peak_activation, execution_time, sha256,
                       scan_start_time, scan_end_time
                FROM   scan_summary
                ORDER  BY scan_date DESC, id DESC;
                """
            ).fetchall()

        if not rows:
            return []

        keys = rows[0].keys()
        return [
            ScanSummaryRecord(
                id=row["id"],
                model_id=row["model_id"],
                scan_date=row["scan_date"],
                security_score=row["security_score"],
                overall_status=row["overall_status"],
                critical_count=row["critical_count"],
                high_count=row["high_count"],
                medium_count=row["medium_count"],
                low_count=row["low_count"],
                average_activation=row["average_activation"],
                peak_activation=row["peak_activation"],
                execution_time=row["execution_time"],
                sha256=row["sha256"],
                scan_start_time=row["scan_start_time"] if "scan_start_time" in keys else row["scan_date"],
                scan_end_time=row["scan_end_time"] if "scan_end_time" in keys else row["scan_date"],
            )
            for row in rows
        ]

    def get_summaries_with_model_info(self) -> list[dict[str, Any]]:
        """Return scan summaries joined with model filename and inspection architecture.
        
        Uses subqueries and GROUP BY s.id to prevent duplicate rows when multiple
        inspection records exist for the same model_id.
        """
        query = """
            SELECT
                s.id AS id,
                s.model_id AS model_id,
                COALESCE(m.filename, 'Unknown Model') AS filename,
                COALESCE(i.architecture, 'Standard Transformer') AS architecture,
                s.scan_date AS scan_date,
                s.security_score AS security_score,
                s.overall_status AS overall_status,
                s.critical_count AS critical_count,
                s.high_count AS high_count,
                s.medium_count AS medium_count,
                s.low_count AS low_count,
                (s.critical_count + s.high_count + s.medium_count + s.low_count) AS total_findings,
                s.average_activation AS average_activation,
                s.peak_activation AS peak_activation,
                s.execution_time AS execution_time,
                s.sha256 AS sha256,
                COALESCE(s.scan_start_time, s.scan_date) AS scan_start_time,
                COALESCE(s.scan_end_time, s.scan_date) AS scan_end_time
            FROM scan_summary s
            LEFT JOIN uploaded_models m ON s.model_id = m.id
            LEFT JOIN (
                SELECT model_id, MAX(architecture) AS architecture
                FROM model_inspection
                GROUP BY model_id
            ) i ON s.model_id = i.model_id
            GROUP BY s.id
            ORDER BY s.scan_date DESC, s.id DESC;
        """
        with self._connect() as conn:
            rows = conn.execute(query).fetchall()

        return [dict(row) for row in rows]
