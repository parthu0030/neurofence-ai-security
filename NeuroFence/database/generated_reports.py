"""Generated reports repository for NeuroFence.

Encapsulates all SQLite operations for the ``generated_reports`` table.
Follows the repository pattern used by :mod:`database.scan_summary`.
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Any

from database.models import GeneratedReportRecord

log = logging.getLogger(__name__)


class GeneratedReportsRepository:
    """CRUD operations for the ``generated_reports`` table.

    Schema:
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        scan_id        INTEGER NOT NULL,
        filename       TEXT    NOT NULL,
        report_type    TEXT    NOT NULL,
        generated_at   TEXT    NOT NULL,
        filepath       TEXT    NOT NULL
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
        """Ensure the ``generated_reports`` table exists."""
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS generated_reports (
                    id             INTEGER PRIMARY KEY AUTOINCREMENT,
                    scan_id        INTEGER NOT NULL,
                    filename       TEXT    NOT NULL,
                    report_type    TEXT    NOT NULL,
                    generated_at   TEXT    NOT NULL,
                    filepath       TEXT    NOT NULL,
                    FOREIGN KEY (scan_id) REFERENCES scan_summary(id)
                );
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_generated_reports_scan_id ON generated_reports(scan_id);")

    # ── Write operations ─────────────────────────────────────────────

    def insert(self, record: GeneratedReportRecord) -> int:
        """Insert a generated report record and return its row ID."""
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO generated_reports
                    (scan_id, filename, report_type, generated_at, filepath)
                VALUES (?, ?, ?, ?, ?);
                """,
                (
                    record.scan_id,
                    record.filename,
                    record.report_type,
                    record.generated_at,
                    record.filepath,
                ),
            )
            log.info(
                "Inserted generated report ID %d (%s) for scan %d",
                cursor.lastrowid,
                record.report_type,
                record.scan_id,
            )
            return cursor.lastrowid

    def delete(self, report_id: int) -> bool:
        """Delete a generated report record by ID."""
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM generated_reports WHERE id = ?;",
                (report_id,),
            )
            deleted = cursor.rowcount > 0
            if deleted:
                log.info("Deleted generated report ID %d", report_id)
            return deleted

    # ── Read operations ──────────────────────────────────────────────

    def get_all(self) -> list[GeneratedReportRecord]:
        """Return all generated report records ordered newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, scan_id, filename, report_type, generated_at, filepath
                FROM   generated_reports
                ORDER  BY generated_at DESC, id DESC;
                """
            ).fetchall()

        return [
            GeneratedReportRecord(
                id=row["id"],
                scan_id=row["scan_id"],
                filename=row["filename"],
                report_type=row["report_type"],
                generated_at=row["generated_at"],
                filepath=row["filepath"],
            )
            for row in rows
        ]

    def get_by_scan_id(self, scan_id: int) -> list[GeneratedReportRecord]:
        """Return all reports generated for a specific scan."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, scan_id, filename, report_type, generated_at, filepath
                FROM   generated_reports
                WHERE  scan_id = ?
                ORDER  BY generated_at DESC;
                """,
                (scan_id,),
            ).fetchall()

        return [
            GeneratedReportRecord(
                id=row["id"],
                scan_id=row["scan_id"],
                filename=row["filename"],
                report_type=row["report_type"],
                generated_at=row["generated_at"],
                filepath=row["filepath"],
            )
            for row in rows
        ]

    def get_with_scan_info(self) -> list[dict[str, Any]]:
        """Return all reports joined with scan and model metadata for UI display."""
        query = """
            SELECT
                r.id            AS id,
                r.scan_id       AS scan_id,
                r.filename      AS filename,
                r.report_type   AS report_type,
                r.generated_at  AS generated_at,
                r.filepath      AS filepath,
                COALESCE(m.filename, 'Unknown Model') AS model_name,
                s.security_score AS security_score,
                s.overall_status AS overall_status,
                s.scan_date      AS scan_date
            FROM generated_reports r
            LEFT JOIN scan_summary s  ON r.scan_id = s.id
            LEFT JOIN uploaded_models m ON s.model_id = m.id
            ORDER BY r.generated_at DESC, r.id DESC;
        """
        with self._connect() as conn:
            rows = conn.execute(query).fetchall()

        return [dict(row) for row in rows]
