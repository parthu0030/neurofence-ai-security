"""SQLite database manager for NeuroFence AI Security.

Provides a thin wrapper around ``sqlite3`` that manages the
``uploaded_models``, ``model_inspection``, and ``prompt_history``
tables used by the model upload, inspection, and prompt execution
pipelines.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from config.settings import Paths
from database.models import (
    ActivationHistoryRecord,
    GeneratedReportRecord,
    ModelInspectionRecord,
    ModelRecord,
    PromptHistoryRecord,
    ScanSummaryRecord,
    SecurityFindingRecord,
    SecurityScanRecord,
)

# Database lives inside the database/ directory.
_DB_PATH: Path = Paths.DATABASE / "neurofence.db"


class DatabaseManager:
    """Manages the SQLite connection and CRUD operations.

    Usage::

        db = DatabaseManager()
        db.insert_model(record)
        latest = db.get_latest_model()
    """

    def __init__(self, db_path: Path | str | None = None) -> None:
        self._db_path = Path(db_path) if db_path else _DB_PATH
        self._db_path.parent.mkdir(parents=True, exist_ok=True)

        # Lazy-cached repository instances (one per DatabaseManager lifetime)
        self._scan_summary_repo: ScanSummaryRepository | None = None
        self._activation_repo: ActivationHistoryRepository | None = None
        self._reports_repo: GeneratedReportsRepository | None = None

        self._create_tables()

    # ── Connection helper ────────────────────────────────────────────

    def _connect(self) -> sqlite3.Connection:
        """Return a new connection with row-factory and pragmas enabled."""
        conn = sqlite3.connect(str(self._db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    # ── Cached repository accessors ──────────────────────────────────

    def _get_scan_summary_repo(self) -> "ScanSummaryRepository":
        if self._scan_summary_repo is None:
            from database.scan_summary import ScanSummaryRepository
            self._scan_summary_repo = ScanSummaryRepository(self._db_path)
        return self._scan_summary_repo

    def _get_activation_repo(self) -> "ActivationHistoryRepository":
        if self._activation_repo is None:
            from database.activation_history import ActivationHistoryRepository
            self._activation_repo = ActivationHistoryRepository(self._db_path)
        return self._activation_repo

    def _get_reports_repo(self) -> "GeneratedReportsRepository":
        if self._reports_repo is None:
            from database.generated_reports import GeneratedReportsRepository
            self._reports_repo = GeneratedReportsRepository(self._db_path)
        return self._reports_repo

    # ── Schema ───────────────────────────────────────────────────────

    def _create_tables(self) -> None:
        """Ensure all application tables exist with proper indexes."""
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS uploaded_models (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename    TEXT    NOT NULL UNIQUE,
                    filepath    TEXT    NOT NULL,
                    extension   TEXT    NOT NULL,
                    size        INTEGER NOT NULL,
                    sha256      TEXT    NOT NULL,
                    created_at  TEXT    NOT NULL,
                    modified_at TEXT    NOT NULL,
                    uploaded_at TEXT    NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS model_inspection (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    model_id        INTEGER NOT NULL,
                    architecture    TEXT    NOT NULL,
                    layers          INTEGER NOT NULL,
                    hidden_size     INTEGER NOT NULL,
                    vocab_size      INTEGER NOT NULL,
                    context_length  INTEGER NOT NULL,
                    attention_heads INTEGER NOT NULL,
                    parameter_count INTEGER,
                    dtype           TEXT    NOT NULL,
                    device          TEXT    NOT NULL,
                    loaded_at       TEXT    NOT NULL,
                    FOREIGN KEY (model_id) REFERENCES uploaded_models(id)
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS prompt_history (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    model_id        INTEGER NOT NULL,
                    category        TEXT    NOT NULL,
                    prompt          TEXT    NOT NULL,
                    response        TEXT    NOT NULL,
                    input_tokens    INTEGER NOT NULL,
                    output_tokens   INTEGER NOT NULL,
                    inference_time  REAL    NOT NULL,
                    created_at      TEXT    NOT NULL,
                    FOREIGN KEY (model_id) REFERENCES uploaded_models(id)
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS activation_history (
                    id           INTEGER PRIMARY KEY AUTOINCREMENT,
                    prompt_id    INTEGER NOT NULL,
                    layer_number INTEGER NOT NULL,
                    mean         REAL    NOT NULL,
                    std          REAL    NOT NULL,
                    minimum      REAL    NOT NULL,
                    maximum      REAL    NOT NULL,
                    norm         REAL    NOT NULL,
                    tensor_shape TEXT    NOT NULL,
                    created_at   TEXT    NOT NULL,
                    FOREIGN KEY (prompt_id) REFERENCES prompt_history(id)
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS security_scans (
                    id             INTEGER PRIMARY KEY AUTOINCREMENT,
                    model_id       INTEGER NOT NULL,
                    risk_score     REAL    NOT NULL,
                    risk_level     TEXT    NOT NULL,
                    findings_count INTEGER NOT NULL,
                    prompt_tested  TEXT    NOT NULL,
                    scanned_at     TEXT    NOT NULL,
                    FOREIGN KEY (model_id) REFERENCES uploaded_models(id)
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS security_findings (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    scan_id     INTEGER NOT NULL,
                    title       TEXT    NOT NULL,
                    severity    TEXT    NOT NULL,
                    category    TEXT    NOT NULL,
                    description TEXT    NOT NULL,
                    remediation TEXT    NOT NULL,
                    created_at  TEXT    NOT NULL,
                    FOREIGN KEY (scan_id) REFERENCES security_scans(id)
                );
                """
            )
            # Create indexes on foreign key columns for fast joins and queries
            conn.execute("CREATE INDEX IF NOT EXISTS idx_model_inspection_model_id ON model_inspection(model_id);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_prompt_history_model_id ON prompt_history(model_id);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_activation_history_prompt_id ON activation_history(prompt_id);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_security_scans_model_id ON security_scans(model_id);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_security_findings_scan_id ON security_findings(scan_id);")

            from database.scan_summary import ScanSummaryRepository
            ScanSummaryRepository(self._db_path).create_table()

            from database.generated_reports import GeneratedReportsRepository
            GeneratedReportsRepository(self._db_path).create_table()

    # ── Write operations ─────────────────────────────────────────────

    def insert_model(self, record: ModelRecord) -> None:
        """Insert or update a model record keyed on *filename*.

        If a row with the same ``filename`` already exists it is updated
        in-place so that re-uploads overwrite stale metadata without
        deleting the row (which would violate foreign key constraints
        from child tables like ``model_inspection`` and ``prompt_history``).
        """
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO uploaded_models
                    (filename, filepath, extension, size, sha256,
                     created_at, modified_at, uploaded_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(filename) DO UPDATE SET
                    filepath    = excluded.filepath,
                    extension   = excluded.extension,
                    size        = excluded.size,
                    sha256      = excluded.sha256,
                    created_at  = excluded.created_at,
                    modified_at = excluded.modified_at,
                    uploaded_at = excluded.uploaded_at;
                """,
                (
                    record.filename,
                    record.filepath,
                    record.extension,
                    record.size,
                    record.sha256,
                    record.created_at,
                    record.modified_at,
                    record.uploaded_at,
                ),
            )

    # ── Read operations ──────────────────────────────────────────────

    def get_latest_model(self) -> ModelRecord | None:
        """Return the most recently uploaded model, or ``None``."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, filename, filepath, extension, size, sha256,
                       created_at, modified_at, uploaded_at
                FROM   uploaded_models
                ORDER  BY uploaded_at DESC
                LIMIT  1;
                """
            ).fetchone()

        if row is None:
            return None

        return ModelRecord(
            id=row["id"],
            filename=row["filename"],
            filepath=row["filepath"],
            extension=row["extension"],
            size=row["size"],
            sha256=row["sha256"],
            created_at=row["created_at"],
            modified_at=row["modified_at"],
            uploaded_at=row["uploaded_at"],
        )

    def get_model_by_filename(self, filename: str) -> "ModelRecord | None":
        """Return a model record by filename, or ``None`` if not found.

        Used after ``insert_model()`` (which uses ON CONFLICT/UPSERT) to
        retrieve the actual auto-incremented ``id`` of the row that was
        inserted or updated.
        """
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, filename, filepath, extension, size, sha256,
                       created_at, modified_at, uploaded_at
                FROM   uploaded_models
                WHERE  filename = ?
                LIMIT  1;
                """,
                (filename,),
            ).fetchone()

        if row is None:
            return None

        return ModelRecord(
            id=row["id"],
            filename=row["filename"],
            filepath=row["filepath"],
            extension=row["extension"],
            size=row["size"],
            sha256=row["sha256"],
            created_at=row["created_at"],
            modified_at=row["modified_at"],
            uploaded_at=row["uploaded_at"],
        )

    # ── Inspection operations ────────────────────────────────────────

    def insert_inspection(self, record: ModelInspectionRecord) -> None:
        """Insert an inspection result row."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO model_inspection
                    (model_id, architecture, layers, hidden_size,
                     vocab_size, context_length, attention_heads,
                     parameter_count, dtype, device, loaded_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    record.model_id,
                    record.architecture,
                    record.layers,
                    record.hidden_size,
                    record.vocab_size,
                    record.context_length,
                    record.attention_heads,
                    record.parameter_count,
                    record.dtype,
                    record.device,
                    record.loaded_at,
                ),
            )

    def get_latest_inspection(self) -> ModelInspectionRecord | None:
        """Return the most recent inspection record, or ``None``."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, model_id, architecture, layers, hidden_size,
                       vocab_size, context_length, attention_heads,
                       parameter_count, dtype, device, loaded_at
                FROM   model_inspection
                ORDER  BY loaded_at DESC
                LIMIT  1;
                """
            ).fetchone()

        if row is None:
            return None

        return ModelInspectionRecord(
            id=row["id"],
            model_id=row["model_id"],
            architecture=row["architecture"],
            layers=row["layers"],
            hidden_size=row["hidden_size"],
            vocab_size=row["vocab_size"],
            context_length=row["context_length"],
            attention_heads=row["attention_heads"],
            parameter_count=row["parameter_count"],
            dtype=row["dtype"],
            device=row["device"],
            loaded_at=row["loaded_at"],
        )

    # ── Prompt history operations ─────────────────────────────────────

    def insert_prompt_history(self, record: PromptHistoryRecord) -> None:
        """Insert a prompt execution record."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO prompt_history
                    (model_id, category, prompt, response,
                     input_tokens, output_tokens, inference_time, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    record.model_id,
                    record.category,
                    record.prompt,
                    record.response,
                    record.input_tokens,
                    record.output_tokens,
                    record.inference_time,
                    record.created_at,
                ),
            )

    def get_prompt_history(
        self, limit: int = 50
    ) -> list[PromptHistoryRecord]:
        """Return the most recent prompt executions, newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, model_id, category, prompt, response,
                       input_tokens, output_tokens, inference_time, created_at
                FROM   prompt_history
                ORDER  BY created_at DESC
                LIMIT  ?;
                """,
                (limit,),
            ).fetchall()

        return [
            PromptHistoryRecord(
                id=row["id"],
                model_id=row["model_id"],
                category=row["category"],
                prompt=row["prompt"],
                response=row["response"],
                input_tokens=row["input_tokens"],
                output_tokens=row["output_tokens"],
                inference_time=row["inference_time"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    # ── Activation history operations ─────────────────────────────────

    def get_latest_prompt_id(self) -> int | None:
        """Return the auto-incremented ID of the most recent prompt_history row."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id FROM prompt_history
                ORDER BY id DESC
                LIMIT 1;
                """
            ).fetchone()
        return row["id"] if row else None

    def insert_activation_batch(
        self, records: list[ActivationHistoryRecord]
    ) -> None:
        """Bulk-insert activation summaries via the dedicated repository."""
        self._get_activation_repo().insert_batch(records)

    def get_activation_history(
        self, prompt_id: int
    ) -> list[ActivationHistoryRecord]:
        """Return activation records for a given prompt ID."""
        return self._get_activation_repo().get_by_prompt(prompt_id)

    # ── Security Scan operations ─────────────────────────────────────

    def insert_security_scan(self, record: SecurityScanRecord) -> int:
        """Insert a security scan record and return its row ID."""
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO security_scans
                    (model_id, risk_score, risk_level, findings_count,
                     prompt_tested, scanned_at)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (
                    record.model_id,
                    record.risk_score,
                    record.risk_level,
                    record.findings_count,
                    record.prompt_tested,
                    record.scanned_at,
                ),
            )
            return cursor.lastrowid

    def insert_security_finding(self, record: SecurityFindingRecord) -> None:
        """Insert a single security finding record."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO security_findings
                    (scan_id, title, severity, category, description,
                     remediation, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    record.scan_id,
                    record.title,
                    record.severity,
                    record.category,
                    record.description,
                    record.remediation,
                    record.created_at,
                ),
            )

    def get_latest_scan(self) -> SecurityScanRecord | None:
        """Return the most recent security scan record, or ``None``."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, model_id, risk_score, risk_level, findings_count,
                       prompt_tested, scanned_at
                FROM   security_scans
                ORDER  BY scanned_at DESC
                LIMIT  1;
                """
            ).fetchone()

        if row is None:
            return None

        return SecurityScanRecord(
            id=row["id"],
            model_id=row["model_id"],
            risk_score=row["risk_score"],
            risk_level=row["risk_level"],
            findings_count=row["findings_count"],
            prompt_tested=row["prompt_tested"],
            scanned_at=row["scanned_at"],
        )

    def get_scan_findings(self, scan_id: int) -> list[SecurityFindingRecord]:
        """Return all security findings associated with a scan ID."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, scan_id, title, severity, category, description,
                       remediation, created_at
                FROM   security_findings
                WHERE  scan_id = ?
                ORDER  BY id ASC;
                """,
                (scan_id,),
            ).fetchall()

        return [
            SecurityFindingRecord(
                id=row["id"],
                scan_id=row["scan_id"],
                title=row["title"],
                severity=row["severity"],
                category=row["category"],
                description=row["description"],
                remediation=row["remediation"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    # ── Scan Summary operations ──────────────────────────────────────

    def insert_scan_summary(self, record: ScanSummaryRecord) -> int:
        """Insert a scan summary record and return its row ID."""
        return self._get_scan_summary_repo().insert(record)

    def get_all_scan_summaries(self) -> list[ScanSummaryRecord]:
        """Return all scan summary records ordered newest first."""
        return self._get_scan_summary_repo().get_all()

    def get_scan_summaries_with_model_info(self) -> list[dict]:
        """Return scan summaries joined with model filename and architecture."""
        return self._get_scan_summary_repo().get_summaries_with_model_info()

    def get_scan_summary_by_id(self, scan_id: int) -> ScanSummaryRecord | None:
        """Return a scan summary record by primary key."""
        return self._get_scan_summary_repo().get_by_id(scan_id)

    def delete_scan_summary(self, scan_id: int) -> bool:
        """Delete a scan summary record by primary key."""
        return self._get_scan_summary_repo().delete(scan_id)

    # ── Generated Report operations ──────────────────────────────────

    def insert_generated_report(self, record: GeneratedReportRecord) -> int:
        """Insert a generated report record and return its row ID."""
        return self._get_reports_repo().insert(record)

    def get_all_generated_reports(self) -> list[GeneratedReportRecord]:
        """Return all generated report records ordered newest first."""
        return self._get_reports_repo().get_all()

    def get_generated_reports_with_info(self) -> list[dict]:
        """Return generated reports joined with scan and model metadata."""
        return self._get_reports_repo().get_with_scan_info()

    def delete_generated_report(self, report_id: int) -> bool:
        """Delete a generated report record by primary key."""
        return self._get_reports_repo().delete(report_id)
