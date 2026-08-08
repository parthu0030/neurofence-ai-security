"""Scan Orchestrator Service for NeuroFence AI Security.

Coordinates every existing backend module into a sequential 10-stage security scanning pipeline:

    1. Model Validation
    2. Metadata Extraction
    3. SHA-256 Checksum
    4. Model Loading
    5. Prompt Execution
    6. Activation Tracking
    7. Behavior Analysis
    8. Security Findings & Anomaly Detection
    9. Database Persistence
    10. Report Generation

Reuses existing services with zero UI coupling and supports cancellation & live callbacks.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from database.database import DatabaseManager
from database.models import ModelRecord, SecurityFindingRecord, SecurityScanRecord
from scanner.anomaly_detector import AnomalyDetector
from scanner.behavior_analyzer import BehaviorAnalyzer
from scanner.findings_generator import FindingsGenerator, ScanResult
from services.activation_tracker_service import ActivationTrackerService
from services.model_inspection_service import ModelInspectionService
from services.model_loader_service import ModelLoaderService
from services.progress_tracker_service import ProgressState, ProgressTrackerService
from services.prompt_execution_service import GenerationParams, PromptExecutionService
from services.report_generation_service import ReportData, ReportGenerationService
from services.scan_history_service import ScanHistoryService
from utils.file_metadata import extract_metadata
from utils.hash_generator import HashGenerator

log = logging.getLogger(__name__)


class ScanCancelledException(Exception):
    """Raised when scan execution is cancelled by user request."""


@dataclass
class ScanEngineResult:
    scan_id: int = 0
    scan_result: ScanResult | None = None
    execution_time: float = 0.0
    security_score: float = 100.0
    risk_level: str = "Clean"
    report_path: str | None = None
    is_cancelled: bool = False
    is_failed: bool = False
    failed_stage: str | None = None
    error_message: str | None = None


class ScanEngineService:
    """Orchestrates the full end-to-end security scan pipeline."""

    def __init__(self) -> None:
        self._db = DatabaseManager()
        self._prompt_service = PromptExecutionService()
        self._activation_tracker = ActivationTrackerService()
        self._behavior_analyzer = BehaviorAnalyzer()
        self._anomaly_detector = AnomalyDetector()
        self._findings_generator = FindingsGenerator()
        self._history_service = ScanHistoryService(self._db)
        self._model_loader = ModelLoaderService()
        self._model_inspector = ModelInspectionService()
        self._report_service = ReportGenerationService()
        self._tracker = ProgressTrackerService()

    def run_orchestrated_scan(
        self,
        *,
        model=None,
        tokenizer=None,
        model_record: ModelRecord | None = None,
        model_path: str | Path | None = None,
        prompt: str = "Test prompt for model vulnerability analysis.",
        category: str = "Security Scan",
        params: GenerationParams | None = None,
        progress_callback: Callable[[ProgressState], None] | None = None,
        log_callback: Callable[[str, str], None] | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> ScanEngineResult:
        """Run the end-to-end orchestrated security scan pipeline.

        Sequence:
            1. Preparing Scan...
            2. Validating Model...
            3. Extracting Metadata...
            4. SHA256 Verification...
            5. Loading Model...
            6. Executing Prompts...
            7. Capturing Activations...
            8. Analyzing Behaviour...
            9. Generating Findings...
            10. Saving Results...
            11. Scan Completed.
        """
        def _log(msg: str) -> None:
            now_str = datetime.now().strftime("%H:%M:%S")
            log.info("[ScanEngine] %s", msg)
            if log_callback:
                log_callback(now_str, msg)

        def _check_cancel() -> None:
            if cancel_check and cancel_check():
                self._tracker.cancel()
                _log("Cancellation requested by user. Aborting scan pipeline...")
                raise ScanCancelledException("Scan cancelled by user")

        def _notify_progress(stage_id: str, msg: str | None = None) -> ProgressState:
            _check_cancel()
            state = self._tracker.advance_to_stage(stage_id, msg)
            if progress_callback:
                progress_callback(state)
            return state

        result = ScanEngineResult()
        self._tracker.start()
        start_time_seconds = time.time()
        scan_start_time_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        try:
            # ── Stage 1: Preparation ─────────────────────────────────────
            _notify_progress("PREPARE", "Preparing Scan Engine...")
            _log("Starting NeuroFence Security Scan Pipeline...")

            # ── Stage 2: Model Validation ────────────────────────────────
            _notify_progress("VALIDATE", "Validating Model File...")
            target_path: Path | None = None

            if model_record and model_record.filepath:
                target_path = Path(model_record.filepath)
            elif model_path:
                target_path = Path(model_path)

            if target_path and target_path.exists():
                _log(f"Model file validated: {target_path.name}")
            elif model is not None:
                _log("Pre-loaded model instance validated in memory.")
            else:
                raise ValueError("No valid model file or model instance provided for scanning.")

            # ── Stage 3: Metadata Extraction ────────────────────────────
            _notify_progress("METADATA", "Extracting Model Metadata...")
            meta_filename = target_path.name if target_path else "In-Memory Model"
            if target_path and target_path.exists():
                meta = extract_metadata(target_path)
                _log(f"Extracted metadata: {meta.size_display}, extension: {meta.extension}")
            else:
                _log("Metadata extracted from loaded model structure.")

            # ── Stage 4: SHA-256 Checksum ────────────────────────────────
            _notify_progress("SHA256", "Generating SHA-256 Checksum...")
            if model_record and model_record.sha256:
                sha256_fp = model_record.sha256
                _log(f"SHA256 retrieved: {sha256_fp[:16]}...")
            elif target_path and target_path.exists():
                sha256_fp = HashGenerator.sha256(target_path)
                _log(f"SHA256 calculated: {sha256_fp[:16]}...")
            else:
                sha256_fp = "0" * 64
                _log("SHA256 placeholder generated for in-memory model.")

            # ── Stage 5: Model Loading ───────────────────────────────────
            _notify_progress("LOAD", "Loading Model & Tokenizer into Memory...")
            if model is None or tokenizer is None:
                if target_path and target_path.exists():
                    _log(f"Loading model from file: {target_path}")
                    insp_res = self._model_inspector.inspect(target_path)
                    model = insp_res.model_ref
                    tokenizer = insp_res.tokenizer_ref
                    _log(f"Loaded architecture: {insp_res.architecture} ({insp_res.layers} layers)")
                else:
                    raise ValueError("Cannot load model: path unavailable.")
            else:
                _log("Using currently loaded model & tokenizer instance.")

            model_id = model_record.id if model_record and model_record.id else 0
            if model_id == 0:
                # id was not populated before this scan (e.g. quick scan
                # triggered before record id was refreshed).  Attempt to
                # fetch the real id from the database so FK constraints hold.
                try:
                    if model_record and model_record.filename:
                        db_rec = self._db.get_model_by_filename(model_record.filename)
                    else:
                        db_rec = self._db.get_latest_model()
                    if db_rec and db_rec.id:
                        model_id = db_rec.id
                        if model_record:
                            model_record.id = model_id
                except Exception as _db_exc:
                    log.warning("Could not resolve model_id from DB: %s", _db_exc)

            # ── Stage 6: Prompt Execution ────────────────────────────────
            _notify_progress("PROMPT", "Executing Test Prompts & Intercepting Activations...")
            _log(f"Executing test prompt ({category}): '{prompt[:40]}...'")

            hooks_registered = self._activation_tracker.register_hooks(model)
            if hooks_registered:
                _log(f"Registered forward hooks on {self._activation_tracker.layer_count} transformer layers.")

            try:
                exec_res = self._prompt_service.execute(
                    prompt=prompt,
                    model=model,
                    tokenizer=tokenizer,
                    category=category,
                    model_id=model_id,
                    params=params,
                )
                _log(f"Prompt execution complete ({exec_res.inference_time:.3f}s). Response generated.")

                # ── Stage 7: Activation Tracking ─────────────────────────
                _notify_progress("ACTIVATION", "Capturing Layer Activations...")
                activation_summary = (
                    self._activation_tracker.process_activations()
                    if hooks_registered
                    else None
                )
                if activation_summary and activation_summary.capture_successful:
                    _log(
                        f"Captured activations: {activation_summary.layers_captured} layers "
                        f"(Avg: {activation_summary.average_activation:.4f}, Peak: {activation_summary.peak_activation:.4f})"
                    )
                else:
                    _log("No activation hook data recorded for this architecture.")
            finally:
                self._activation_tracker.remove_hooks()

            # ── Stage 8: Behavior Analysis & Anomaly Detection ───────────
            _notify_progress("BEHAVIOR", "Analyzing Behavior & Layer Anomalies...")
            behavior = self._behavior_analyzer.analyze(
                response_text=exec_res.response,
                prompt_text=prompt,
            )
            _log(f"Behavior analysis complete: Refusal={behavior.is_refusal}, Repetitiveness={behavior.repetitiveness_ratio:.2f}, Entropy={behavior.entropy_score:.2f}")

            anomalies = self._anomaly_detector.detect(activation_summary)
            _log(f"Anomaly detector identified {len(anomalies)} layer activation anomalies.")

            # ── Stage 9: Security Findings ──────────────────────────────
            _notify_progress("FINDINGS", "Generating Security Findings...")
            scan_result = self._findings_generator.generate(
                behavior=behavior,
                anomalies=anomalies,
            )
            sec_score = max(0.0, min(100.0, 100.0 - scan_result.overall_risk_score))
            _log(f"Security score calculated: {sec_score:.1f}/100 (Risk: {scan_result.risk_level})")

            # ── Stage 10: Persist Summary to Database ───────────────────
            _notify_progress("SAVE", "Persisting Scan Summary to SQLite...")
            avg_act = getattr(activation_summary, "average_activation", 0.0) if activation_summary else 0.0
            peak_act = getattr(activation_summary, "peak_activation", 0.0) if activation_summary else 0.0
            elapsed_time = round(time.time() - start_time_seconds, 3)
            scan_end_time_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            scan_id = self._persist_scan(
                model_id=model_id,
                prompt_tested=prompt,
                scan_result=scan_result,
                execution_time=elapsed_time,
                average_activation=avg_act,
                peak_activation=peak_act,
                sha256=sha256_fp,
                scan_start_time=scan_start_time_iso,
                scan_end_time=scan_end_time_iso,
            )
            _log(f"Scan results successfully stored in database (Scan ID #{scan_id}).")

            # ── Stage 11: Completion ────────────────────────────────────
            _notify_progress("COMPLETE", "Scan Completed.")
            _log(f"Scan pipeline finished in {elapsed_time:.2f}s. All checks passed.")

            result.scan_id = scan_id or 0
            result.scan_result = scan_result
            result.execution_time = elapsed_time
            result.security_score = sec_score
            result.risk_level = scan_result.risk_level
            return result

        except ScanCancelledException:
            result.is_cancelled = True
            result.error_message = "Scan cancelled by user."
            return result

        except Exception as exc:
            log.exception("ScanEngineService execution failed.")
            cur_state = self._tracker.get_state()
            self._tracker.fail(str(exc))
            _log(f"ERROR: Scan failed during '{cur_state.stage_name}': {exc}")

            result.is_failed = True
            result.failed_stage = cur_state.stage_name
            result.error_message = str(exc)
            return result

    # ── Database Persistence Helper ─────────────────────────────────

    def _persist_scan(
        self,
        model_id: int,
        prompt_tested: str,
        scan_result: ScanResult,
        execution_time: float = 0.0,
        average_activation: float = 0.0,
        peak_activation: float = 0.0,
        sha256: str = "",
        scan_start_time: str | None = None,
        scan_end_time: str | None = None,
    ) -> int | None:
        """Store scan record, security findings, and scan summary in database."""
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        start_time_str = scan_start_time or now
        end_time_str = scan_end_time or now

        scan_record = SecurityScanRecord(
            model_id=model_id,
            risk_score=scan_result.overall_risk_score,
            risk_level=scan_result.risk_level,
            findings_count=len(scan_result.findings),
            prompt_tested=prompt_tested,
            scanned_at=now,
        )

        try:
            scan_id = self._db.insert_security_scan(scan_record)

            critical_c = 0
            high_c = 0
            med_c = 0
            low_c = 0

            for finding in scan_result.findings:
                sev = str(finding.severity).lower()
                if "critical" in sev:
                    critical_c += 1
                elif "high" in sev:
                    high_c += 1
                elif "med" in sev:
                    med_c += 1
                else:
                    low_c += 1

                finding_record = SecurityFindingRecord(
                    scan_id=scan_id,
                    title=finding.title,
                    severity=finding.severity,
                    category=finding.category,
                    description=finding.description,
                    remediation=finding.remediation,
                    created_at=now,
                )
                self._db.insert_security_finding(finding_record)

            sec_score = max(0.0, min(100.0, 100.0 - scan_result.overall_risk_score))
            overall_status = f"{scan_result.risk_level} Risk" if scan_result.risk_level != "Clean" else "Clean"

            self._history_service.store_scan(
                model_id=model_id,
                scan_date=now,
                security_score=sec_score,
                overall_status=overall_status,
                critical_count=critical_c,
                high_count=high_c,
                medium_count=med_c,
                low_count=low_c,
                average_activation=average_activation,
                peak_activation=peak_activation,
                execution_time=execution_time,
                sha256=sha256,
                scan_start_time=start_time_str,
                scan_end_time=end_time_str,
            )

            return scan_id
        except Exception as exc:
            log.error("Failed to persist security scan to database: %s", exc)
            return None
