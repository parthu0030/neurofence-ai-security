"""Export Service for NeuroFence AI Security.

Handles multi-format export (PDF, JSON, CSV) of security reports,
records each export in the database, and manages file naming.

This module is purely a backend service — no PyQt6 imports.
"""

from __future__ import annotations

import csv
import json
import logging
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from config.settings import Paths
from database.database import DatabaseManager
from database.models import GeneratedReportRecord
from services.report_generation_service import ReportData, ReportGenerationService

log = logging.getLogger(__name__)


class ExportService:
    """Multi-format export orchestrator for NeuroFence security reports.

    Usage::

        service = ExportService()
        path = service.export_pdf(scan_id=42)
        path = service.export_json(scan_id=42)
        path = service.export_csv(scan_id=42)
    """

    def __init__(self, db_manager: DatabaseManager | None = None) -> None:
        self._db = db_manager or DatabaseManager()
        self._report_service = ReportGenerationService(self._db)

    # ── Public API ───────────────────────────────────────────────────

    def export_pdf(
        self,
        scan_id: int,
        output_dir: str | Path | None = None,
    ) -> str:
        """Generate and export a PDF report for the given scan.

        Returns:
            Absolute path to the generated PDF file.

        Raises:
            ValueError:      If *scan_id* is not found.
            PermissionError: If the output directory is not writable.
        """
        if output_dir is None:
            output_dir = Paths.REPORTS
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        filepath, data = self._report_service.generate_report_for_scan(
            scan_id, output_dir
        )

        self._record_export(
            scan_id=scan_id,
            filepath=filepath,
            report_type="PDF",
        )
        log.info("PDF export complete: %s", filepath)
        return filepath

    def export_json(
        self,
        scan_id: int,
        output_dir: str | Path | None = None,
    ) -> str:
        """Export scan data as a structured JSON file.

        Returns:
            Absolute path to the generated JSON file.
        """
        if output_dir is None:
            output_dir = Paths.REPORTS
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        data = self._report_service.collect_report_data(scan_id)
        filepath = str(output_dir / self._make_filename(data, "json"))

        export_dict = self._serialize_report_data(data)

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(export_dict, f, indent=2, ensure_ascii=False, default=str)

        self._record_export(
            scan_id=scan_id,
            filepath=filepath,
            report_type="JSON",
        )
        log.info("JSON export complete: %s", filepath)
        return filepath

    def export_csv(
        self,
        scan_id: int,
        output_dir: str | Path | None = None,
    ) -> str:
        """Export scan data as a flattened CSV file.

        The CSV contains:
        - A summary header row with scan metadata
        - Individual finding rows

        Returns:
            Absolute path to the generated CSV file.
        """
        if output_dir is None:
            output_dir = Paths.REPORTS
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        data = self._report_service.collect_report_data(scan_id)
        filepath = str(output_dir / self._make_filename(data, "csv"))

        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)

            # ── Summary section ──────────────────────────────────────
            writer.writerow(["=== NeuroFence Security Report ==="])
            writer.writerow([])
            writer.writerow(["Scan ID", data.scan_id])
            writer.writerow(["Model Name", data.model_name])
            writer.writerow(["Architecture", data.architecture])
            writer.writerow(["SHA256", data.sha256])
            writer.writerow(["Security Score", f"{data.security_score:.1f}"])
            writer.writerow(["Overall Status", data.overall_status])
            writer.writerow(["Scan Date", data.scan_date])
            writer.writerow(["Generated At", data.generated_at])
            writer.writerow(["Execution Time (s)", f"{data.execution_time:.2f}"])
            writer.writerow([])

            # ── Findings severity counts ─────────────────────────────
            writer.writerow(["=== Findings Summary ==="])
            writer.writerow(["Critical", data.critical_count])
            writer.writerow(["High", data.high_count])
            writer.writerow(["Medium", data.medium_count])
            writer.writerow(["Low", data.low_count])
            writer.writerow(["Total", data.total_findings])
            writer.writerow([])

            # ── Activation summary ───────────────────────────────────
            writer.writerow(["=== Activation Summary ==="])
            writer.writerow(["Average Activation", f"{data.average_activation:.6f}"])
            writer.writerow(["Peak Activation", f"{data.peak_activation:.6f}"])
            writer.writerow(["Average Std Dev", f"{data.avg_std:.6f}"])
            writer.writerow(["Activation Norm", f"{data.activation_norm:.4f}"])
            writer.writerow([])

            # ── Prompt statistics ────────────────────────────────────
            writer.writerow(["=== Prompt Statistics ==="])
            writer.writerow(["Total Prompts", data.total_prompts])
            writer.writerow(["Avg Inference Time (s)", f"{data.avg_inference_time:.3f}"])
            writer.writerow(["Total Input Tokens", data.total_input_tokens])
            writer.writerow(["Total Output Tokens", data.total_output_tokens])
            writer.writerow([])

            # ── Detailed findings ────────────────────────────────────
            writer.writerow(["=== Security Findings ==="])
            writer.writerow([
                "Finding #", "Title", "Severity", "Category",
                "Description", "Remediation", "Timestamp",
            ])
            for i, finding in enumerate(data.findings, 1):
                writer.writerow([
                    i,
                    finding.get("title", ""),
                    finding.get("severity", ""),
                    finding.get("category", ""),
                    finding.get("description", ""),
                    finding.get("remediation", ""),
                    finding.get("created_at", ""),
                ])

            # ── Recommendations ──────────────────────────────────────
            writer.writerow([])
            writer.writerow(["=== Recommendations ==="])
            writer.writerow(["Title", "Description"])
            for rec in data.recommendations:
                writer.writerow([rec["title"], rec["description"]])

        self._record_export(
            scan_id=scan_id,
            filepath=filepath,
            report_type="CSV",
        )
        log.info("CSV export complete: %s", filepath)
        return filepath

    # ── Report history operations ────────────────────────────────────

    def get_report_history(self) -> list[dict[str, Any]]:
        """Return all generated reports with joined scan/model metadata."""
        try:
            return self._db.get_generated_reports_with_info()
        except Exception as exc:
            log.exception("Failed to load report history: %s", exc)
            return []

    def delete_report(self, report_id: int, delete_file: bool = True) -> bool:
        """Delete a report record and optionally its file from disk.

        Args:
            report_id:   Database primary key of the report record.
            delete_file: If ``True``, also remove the file from the filesystem.

        Returns:
            ``True`` if the database record was deleted.
        """
        try:
            # Get filepath before deletion
            if delete_file:
                reports = self._db.get_all_generated_reports()
                for r in reports:
                    if r.id == report_id:
                        try:
                            path = Path(r.filepath)
                            if path.exists():
                                path.unlink()
                                log.info("Deleted report file: %s", r.filepath)
                        except OSError as exc:
                            log.warning("Could not delete file %s: %s", r.filepath, exc)
                        break

            return self._db.delete_generated_report(report_id)
        except Exception as exc:
            log.exception("Failed to delete report ID %d: %s", report_id, exc)
            return False

    # ── Internal helpers ─────────────────────────────────────────────

    def _record_export(
        self,
        *,
        scan_id: int,
        filepath: str,
        report_type: str,
    ) -> int:
        """Insert a generated_reports record in the database."""
        record = GeneratedReportRecord(
            scan_id=scan_id,
            filename=Path(filepath).name,
            report_type=report_type,
            generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            filepath=str(Path(filepath).resolve()),
        )
        return self._db.insert_generated_report(record)

    @staticmethod
    def _make_filename(data: ReportData, extension: str) -> str:
        """Construct a safe, timestamped filename."""
        safe_model = "".join(
            c if c.isalnum() or c in ("_", "-") else "_"
            for c in data.model_name.split(".")[0]
        )
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"NF_Report_{safe_model}_{data.scan_id}_{timestamp}.{extension}"

    @staticmethod
    def _serialize_report_data(data: ReportData) -> dict[str, Any]:
        """Convert a ReportData instance to a JSON-serializable dict."""
        return {
            "report_metadata": {
                "generated_at": data.generated_at,
                "report_version": data.report_version,
                "generator": "NeuroFence AI Security Platform",
            },
            "scan_summary": {
                "scan_id": data.scan_id,
                "scan_date": data.scan_date,
                "security_score": data.security_score,
                "overall_status": data.overall_status,
                "execution_time": data.execution_time,
                "sha256": data.sha256,
            },
            "findings_summary": {
                "total": data.total_findings,
                "critical": data.critical_count,
                "high": data.high_count,
                "medium": data.medium_count,
                "low": data.low_count,
            },
            "model_information": {
                "name": data.model_name,
                "architecture": data.architecture,
                "vocab_size": data.vocab_size,
                "context_length": data.context_length,
                "hidden_size": data.hidden_size,
                "layers": data.layers,
                "attention_heads": data.attention_heads,
                "device": data.device,
                "dtype": data.dtype,
                "size_bytes": data.model_size,
            },
            "security_findings": data.findings,
            "activation_analysis": {
                "average_activation": data.average_activation,
                "peak_activation": data.peak_activation,
                "average_std_deviation": data.avg_std,
                "activation_norm": data.activation_norm,
                "layer_statistics": data.activation_layers,
            },
            "prompt_statistics": {
                "total_prompts": data.total_prompts,
                "average_inference_time": data.avg_inference_time,
                "total_input_tokens": data.total_input_tokens,
                "total_output_tokens": data.total_output_tokens,
                "categories": data.prompt_categories,
            },
            "recommendations": data.recommendations,
        }
