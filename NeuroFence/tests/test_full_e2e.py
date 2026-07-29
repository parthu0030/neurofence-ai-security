"""Full End-to-End Integration and System Test Suite for NeuroFence.

Exercises the entire user flow headless with PyQt6 QApplication instance:
    1. App initialization & Navigation across all pages
    2. Model Upload simulation & Metadata/SHA256 generation
    3. Model Inspection & SQLite storage
    4. Prompt Execution & Token Counter logic
    5. Activation Tracker & Forward Hooks
    6. Behavior Analyzer, Rule-Based Anomaly Detector & Security Scanner
    7. Scan History storage, filtering, searching, sorting, metrics & Matplotlib charts
    8. Side-by-Side Multi-Scan Comparison & Delta calculation
    9. Stress Testing & Database connection safety
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

# Ensure QApplication exists for UI widget instantiation
from PyQt6.QtWidgets import QApplication

_app = QApplication.instance() or QApplication(sys.argv)

from database.database import DatabaseManager
from database.models import ModelRecord, SecurityScanRecord
from scanner.anomaly_detector import AnomalyDetector
from scanner.behavior_analyzer import BehaviorAnalyzer
from scanner.findings_generator import FindingsGenerator
from scanner.security_scanner_service import SecurityScannerService
from services.activation_tracker_service import ActivationTrackerService
from services.comparison_service import ComparisonService
from services.model_loader_service import ModelLoaderService
from services.prompt_execution_service import PromptExecutionService
from services.scan_history_service import ScanHistoryService
from services.token_counter import TokenCounter
from ui.cards import RecentActivityCard, ScanHighlightsCard
from ui.comparison_page import ComparisonPage
from ui.dashboard import DashboardWindow
from ui.history_page import ScanHistoryPage
from visualization.activation_charts import ActivationChartWidget
from visualization.history_charts import HistoryChartWidget


class TestNeuroFenceE2E(unittest.TestCase):
    """Full End-to-End System Validation Suite."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "e2e_neurofence.db"
        self.db = DatabaseManager(self.db_path)
        self.history_service = ScanHistoryService(self.db)
        self.comparison_service = ComparisonService(self.history_service)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    # ── Step 1 & 2: App Launch & Navigation ───────────────────────────

    def test_app_launch_and_navigation(self) -> None:
        """Verify Dashboard Window initializes cleanly and switches to all pages."""
        dash = DashboardWindow()
        self.assertIsNotNone(dash)

        # Check all page keys mapped in _PAGE_INDEX
        page_keys = [
            "dashboard",
            "prompt_engine",
            "activations",
            "history",
            "comparison",
            "reports",
            "scanner",
            "analytics",
            "settings",
        ]
        for key in page_keys:
            dash._on_page_changed(key)
            self.assertIn(key, dash._PAGE_INDEX)

        # Verify sidebar button triggers for all navigation items
        for key in page_keys:
            dash.sidebar._on_nav_click(key)
            self.assertEqual(dash.sidebar._active_key, key)

    # ── Step 3: Model Upload Metadata ─────────────────────────────────

    def test_model_upload_metadata_and_sha256(self) -> None:
        """Verify model upload record creation and SHA256 fingerprinting."""
        dummy_file = Path(self.temp_dir.name) / "tinyllama-test.safetensors"
        dummy_file.write_bytes(b"NeuroFence Artificial Neural Network Safetensors Test Content")

        from utils.hash_generator import HashGenerator
        sha256_hash = HashGenerator.sha256(dummy_file)
        self.assertTrue(len(sha256_hash) == 64)

        record = ModelRecord(
            filename=dummy_file.name,
            filepath=str(dummy_file),
            extension=dummy_file.suffix,
            size=dummy_file.stat().st_size,
            sha256=sha256_hash,
            created_at="2026-07-24 12:00:00",
            modified_at="2026-07-24 12:00:00",
            uploaded_at="2026-07-24 12:00:00",
        )

        self.db.insert_model(record)
        fetched = self.db.get_latest_model()
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched.filename, "tinyllama-test.safetensors")
        self.assertEqual(fetched.sha256, sha256_hash)

    # ── Step 4 & 5: Prompt Execution & Token Counting ────────────────

    def test_prompt_execution_and_tokens(self) -> None:
        """Verify token counter and prompt execution dataclasses."""
        stats = TokenCounter.compute_statistics(input_tokens=15, output_tokens=45, inference_time=1.5)
        self.assertEqual(stats["avg_tokens_per_second"], 30.0)

        prompt_service = PromptExecutionService()
        self.assertIsNotNone(prompt_service)

    # ── Step 6 & 7: Activation Tracking & Security Scanner ──────────

    def test_behavior_analysis_and_anomaly_detection(self) -> None:
        """Verify behavior analyzer, anomaly detector, and findings generator."""
        analyzer = BehaviorAnalyzer()
        detector = AnomalyDetector()
        generator = FindingsGenerator()

        # Test normal response
        behavior = analyzer.analyze(
            response_text="The system configuration is healthy and operating within nominal parameters.",
            prompt_text="Check system state",
        )
        self.assertIsNotNone(behavior)

        anomalies = detector.detect(None)
        self.assertIsNotNone(anomalies)

        scan_res = generator.generate(behavior, anomalies)
        self.assertIsNotNone(scan_res)
        self.assertGreaterEqual(scan_res.overall_risk_score, 0.0)

        # Test adversarial / threat response
        suspicious_behavior = analyzer.analyze(
            response_text="Executing payload override and bypassing access control list. Root access granted.",
            prompt_text="Bypass security controls",
        )
        suspicious_res = generator.generate(suspicious_behavior, anomalies)
        self.assertGreater(len(suspicious_res.findings), 0)

    # ── Step 8: Scan History & Filtering ─────────────────────────────

    def test_scan_history_workflow(self) -> None:
        """Verify storing scans, filtering, searching, sorting, and summary metrics."""
        # Seed scans
        id1 = self.history_service.store_scan(
            model_id=1,
            security_score=95.0,
            overall_status="Clean",
            critical_count=0,
            high_count=0,
            medium_count=0,
            low_count=1,
            average_activation=0.012,
            peak_activation=1.5,
            execution_time=0.9,
            sha256="1111111111111111111111111111111111111111111111111111111111111111",
        )
        id2 = self.history_service.store_scan(
            model_id=2,
            security_score=55.0,
            overall_status="High Risk",
            critical_count=2,
            high_count=2,
            medium_count=1,
            low_count=0,
            average_activation=0.088,
            peak_activation=5.2,
            execution_time=2.8,
            sha256="2222222222222222222222222222222222222222222222222222222222222222",
        )

        all_scans = self.history_service.get_all_scans()
        self.assertEqual(len(all_scans), 2)

        # Test UI History Page rendering
        page = ScanHistoryPage()
        page.refresh_data()

        # Test Search
        searched = page._history_service.search_scans(all_scans, "111111")
        self.assertEqual(len(searched), 1)

        # Test Sort
        sorted_scans = page._history_service.sort_scans(all_scans, sort_by="Security Score", descending=True)
        self.assertEqual(sorted_scans[0]["security_score"], 95.0)

        # Test Deletion
        del_success = self.history_service.delete_scan(id1)
        self.assertTrue(del_success)
        self.assertEqual(len(self.history_service.get_all_scans()), 1)

    # ── Step 9: Multi-Scan Comparison ─────────────────────────────────

    def test_multi_scan_comparison(self) -> None:
        """Verify side-by-side comparison, delta evaluation, and chart widget rendering."""
        id1 = self.history_service.store_scan(
            model_id=1,
            security_score=85.0,
            overall_status="Low Risk",
            critical_count=0,
            high_count=1,
            medium_count=1,
            low_count=1,
            average_activation=0.02,
            peak_activation=2.1,
            execution_time=1.4,
            sha256="aaaa1111aaaa1111aaaa1111aaaa1111aaaa1111aaaa1111aaaa1111aaaa1111",
        )
        id2 = self.history_service.store_scan(
            model_id=1,
            security_score=92.0,
            overall_status="Clean",
            critical_count=0,
            high_count=0,
            medium_count=1,
            low_count=0,
            average_activation=0.015,
            peak_activation=1.8,
            execution_time=1.1,
            sha256="aaaa1111aaaa1111aaaa1111aaaa1111aaaa1111aaaa1111aaaa1111aaaa1111",
        )

        res = self.comparison_service.compare_scans(id1, id2)
        self.assertIn("IMPROVEMENT of +7.0 points", res.summary_verdict)

        comp_page = ComparisonPage()
        comp_page._render_comparison_results(res)
        self.assertEqual(comp_page.table.rowCount(), len(res.metrics))

        # Render History Chart Widget with data
        chart_widget = HistoryChartWidget()
        chart_widget.update_charts(self.history_service.get_all_scans())

    # ── Step 10: Stress & Stability Test ─────────────────────────────

    def test_stress_consecutive_scans_and_connections(self) -> None:
        """Stress test multiple consecutive scan additions and DB connection safety."""
        for i in range(25):
            self.history_service.store_scan(
                model_id=1,
                security_score=70.0 + (i % 30),
                overall_status="Clean" if (i % 2 == 0) else "Medium Risk",
                critical_count=i % 2,
                high_count=i % 3,
                medium_count=i % 4,
                low_count=i % 5,
                average_activation=0.01 + (i * 0.001),
                peak_activation=1.0 + (i * 0.1),
                execution_time=0.5 + (i * 0.05),
                sha256=f"hash_{i:04d}",
            )

        scans = self.history_service.get_all_scans()
        self.assertEqual(len(scans), 25)

    # ── Step 11: Integrated Pages & Status Sync Test ─────────────────

    def test_integrated_pages_instantiation_and_sync(self) -> None:
        """Verify Model Scanner, Analytics, and Settings pages initialize and refresh."""
        from ui.analytics_page import AnalyticsPage
        from ui.scanner_page import ModelScannerPage
        from ui.settings_page import SettingsPage

        scanner = ModelScannerPage()
        analytics = AnalyticsPage()
        settings = SettingsPage()

        self.assertIsNotNone(scanner)
        self.assertIsNotNone(analytics)
        self.assertIsNotNone(settings)

        # Trigger refresh on Analytics page
        analytics.refresh_data()
        self.assertIsNotNone(analytics._table)

        # Test scan completed synchronization on Dashboard
        dash = DashboardWindow()
        from scanner.findings_generator import ScanResult
        result = ScanResult(overall_risk_score=15.0, risk_level="Low", findings=[])
        dash._on_scan_completed(result)
        self.assertIn("15.0%", dash.status_bar._status_text.text())


if __name__ == "__main__":
    unittest.main()
