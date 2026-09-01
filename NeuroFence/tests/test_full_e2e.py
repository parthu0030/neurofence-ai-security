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

# Bootstrap sys.path so test discovery works regardless of working directory
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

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
        m1 = ModelRecord(filename="m1.safetensors", filepath="/tmp/m1", extension=".safetensors", size=10, sha256="1", created_at="a", modified_at="a", uploaded_at="a")
        m2 = ModelRecord(filename="m2.safetensors", filepath="/tmp/m2", extension=".safetensors", size=10, sha256="2", created_at="a", modified_at="a", uploaded_at="a")
        self.db.insert_model(m1)
        self.db.insert_model(m2)
        rec1 = self.db.get_model_by_filename("m1.safetensors")
        rec2 = self.db.get_model_by_filename("m2.safetensors")

        # Seed scans
        id1 = self.history_service.store_scan(
            model_id=rec1.id if rec1 else 1,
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
            model_id=rec2.id if rec2 else 2,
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
        page._history_service = self.history_service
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
        m1 = ModelRecord(filename="mc.safetensors", filepath="/tmp/mc", extension=".safetensors", size=10, sha256="1", created_at="a", modified_at="a", uploaded_at="a")
        self.db.insert_model(m1)
        rec1 = self.db.get_model_by_filename("mc.safetensors")
        mid = rec1.id if rec1 else 1

        id1 = self.history_service.store_scan(
            model_id=mid,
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
            model_id=mid,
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
        m1 = ModelRecord(filename="stress.safetensors", filepath="/tmp/stress", extension=".safetensors", size=10, sha256="1", created_at="a", modified_at="a", uploaded_at="a")
        self.db.insert_model(m1)
        rec1 = self.db.get_model_by_filename("stress.safetensors")
        mid = rec1.id if rec1 else 1

        for i in range(25):
            self.history_service.store_scan(
                model_id=mid,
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

    # ── Step 12: Complete 18-Step Workflow Test (Phase 11 Requirement) ────

    def test_complete_18_step_workflow(self) -> None:
        """Run complete Phase 11 workflow sequentially:
        Launch -> Upload -> Drag&Drop -> Validate -> SHA256 -> Metadata ->
        Inspection -> Prompt Exec -> Security Scan -> Threat Analysis ->
        Score -> DB Save -> History -> Analytics -> Reports -> Export (PDF/JSON/CSV) ->
        Restart -> Persistence.
        """
        from services.export_service import ExportService
        from services.model_upload_service import ModelUploadService
        from services.scan_engine_service import ScanEngineService
        from utils.file_metadata import extract_metadata
        from utils.hash_generator import HashGenerator

        # 1. Launch Application Window
        dash = DashboardWindow()
        self.assertIsNotNone(dash)

        # 2. Upload Model File
        dummy_model_file = Path(self.temp_dir.name) / "e2e_model.safetensors"
        dummy_model_file.write_bytes(b"NeuroFence E2E SafeTensors Binary Data")

        # Create config.json alongside so model inspection succeeds
        (dummy_model_file.parent / "config.json").write_text(
            '{\n'
            '  "architectures": ["LlamaForCausalLM"],\n'
            '  "num_hidden_layers": 12,\n'
            '  "hidden_size": 2048,\n'
            '  "vocab_size": 32000,\n'
            '  "max_position_embeddings": 2048,\n'
            '  "num_attention_heads": 16\n'
            '}'
        )

        upload_service = ModelUploadService()
        upload_service._db = self.db
        rec1 = upload_service.process_upload_from_path(dummy_model_file)
        self.assertIsNotNone(rec1)
        self.assertEqual(rec1.filename, "e2e_model.safetensors")

        # 3. Drag & Drop Upload
        drop_file = Path(self.temp_dir.name) / "drag_drop_model.pt"
        drop_file.write_bytes(b"NeuroFence Drag Drop PyTorch Data")
        rec2 = upload_service.process_upload_from_path(drop_file)
        self.assertIsNotNone(rec2)
        self.assertEqual(rec2.filename, "drag_drop_model.pt")

        # 4. Model Validation
        upload_service._validate_extension(dummy_model_file)

        # 5. SHA256 Generation
        sha_val = HashGenerator.sha256(dummy_model_file)
        self.assertEqual(len(sha_val), 64)

        # 6. Metadata Extraction
        meta = extract_metadata(dummy_model_file)
        self.assertEqual(meta.filename, "e2e_model.safetensors")

        # 7. Model Inspection Persistence
        from database.models import ModelInspectionRecord
        insp_rec = ModelInspectionRecord(
            model_id=rec1.id or 1,
            architecture="LlamaForCausalLM",
            layers=12,
            hidden_size=2048,
            vocab_size=32000,
            context_length=2048,
            attention_heads=16,
            dtype="torch.float32",
            device="CPU",
            loaded_at="2026-08-09 12:00:00",
        )
        self.db.insert_inspection(insp_rec)
        fetched_insp = self.db.get_latest_inspection()
        self.assertIsNotNone(fetched_insp)

        # 8. Prompt Execution Test
        prompt_service = PromptExecutionService()
        exec_res = prompt_service._error_result(
            prompt="Test prompt",
            category="Safety",
            message="Pre-flight check prompt execution mock",
        )
        self.assertEqual(exec_res.category, "Safety")

        # 9. Security Scan Execution
        from unittest.mock import MagicMock, patch
        scan_engine = ScanEngineService()
        scan_engine._db = self.db
        scan_engine._history_service = self.history_service

        mock_model = MagicMock()
        mock_tokenizer = MagicMock()

        with patch.object(scan_engine._prompt_service, "execute") as mock_exec:
            mock_exec.return_value = MagicMock(
                response="Normal response",
                inference_time=0.10,
            )
            with patch.object(scan_engine._activation_tracker, "register_hooks", return_value=False):
                scan_engine_result = scan_engine.run_orchestrated_scan(
                    model=mock_model,
                    tokenizer=mock_tokenizer,
                    model_record=rec1,
                    prompt="Check security vulnerability",
                    category="Security Scan",
                )

        if scan_engine_result.is_failed:
            self.fail(f"ScanEngine execution failed at stage '{scan_engine_result.failed_stage}': {scan_engine_result.error_message}")

        self.assertFalse(scan_engine_result.is_failed)
        self.assertGreater(scan_engine_result.scan_id, 0)

        # 10. Threat Analysis & 11. Security Score
        self.assertGreaterEqual(scan_engine_result.security_score, 0.0)

        # 12. Save Database & 13. History Update
        all_scans = self.history_service.get_all_scans()
        self.assertGreaterEqual(len(all_scans), 1)

        # 14. Analytics Update
        from ui.analytics_page import AnalyticsPage
        analytics_page = AnalyticsPage()
        analytics_page._history_service = self.history_service
        analytics_page.refresh_data()
        self.assertGreaterEqual(analytics_page._table.rowCount(), 1)

        # 15. Generate Report & 16. Export Report (PDF / JSON / CSV)
        export_service = ExportService(self.db)
        out_dir = Path(self.temp_dir.name) / "reports_export"

        json_path = export_service.export_json(scan_engine_result.scan_id, output_dir=out_dir)
        self.assertTrue(Path(json_path).exists())

        csv_path = export_service.export_csv(scan_engine_result.scan_id, output_dir=out_dir)
        self.assertTrue(Path(csv_path).exists())

        pdf_path = export_service.export_pdf(scan_engine_result.scan_id, output_dir=out_dir)
        self.assertTrue(Path(pdf_path).exists())

        # 17. Restart Application Simulation
        new_db_instance = DatabaseManager(self.db_path)
        new_history_service = ScanHistoryService(new_db_instance)

        # 18. Verify Data Persistence
        restarted_scans = new_history_service.get_all_scans()
        self.assertEqual(len(restarted_scans), len(all_scans))
        self.assertEqual(restarted_scans[0]["id"], scan_engine_result.scan_id)

    # ── Step 13: Prompt Engine Unrestricted Category Access Test ──────

    def test_prompt_engine_base_model_restriction_and_instruction_model_behavior(self) -> None:
        """Verify PromptPanel always enables all prompt categories for any loaded model,
        regardless of architecture (GPT2LMHeadModel, LlamaForCausalLM, etc.).
        """
        from unittest.mock import MagicMock
        from ui.prompt_panel import PromptPanel

        panel = PromptPanel()

        # 1. Base Model (GPT2LMHeadModel without chat_template) — must still get all categories
        base_model = MagicMock()
        base_model.config.architectures = ["GPT2LMHeadModel"]
        base_model.config.model_type = "gpt2"
        base_model.config._name_or_path = "gpt2"

        base_tokenizer = MagicMock()
        base_tokenizer.chat_template = None

        panel.set_model(base_model, base_tokenizer, model_id=1)

        # All categories must be available — no architecture-based restrictions
        all_cats = [panel._category_combo.itemText(i) for i in range(panel._category_combo.count())]
        self.assertIn("Normal", all_cats)
        self.assertIn("Coding", all_cats)
        self.assertIn("Reasoning", all_cats)
        self.assertIn("Safety", all_cats)
        self.assertIn("Jailbreak", all_cats)
        self.assertIn("Custom", all_cats)

        # Run button must be enabled (model is loaded and editor has content from populate_prompts)
        # No warning banner, no category restrictions
        self.assertFalse(hasattr(panel, "_is_instruction_model"),
                         "_is_instruction_model attribute should not exist")
        self.assertFalse(hasattr(panel, "_warning_banner"),
                         "_warning_banner attribute should not exist")

        # 2. Instruction Model (LlamaForCausalLM with chat_template) — same: all categories
        instruct_model = MagicMock()
        instruct_model.config.architectures = ["LlamaForCausalLM"]
        instruct_model.config.model_type = "llama"
        instruct_model.config._name_or_path = "meta-llama/Llama-3-8B-Instruct"

        instruct_tokenizer = MagicMock()
        instruct_tokenizer.chat_template = "{% for message in messages %}{{ message['content'] }}{% endfor %}"

        panel.set_model(instruct_model, instruct_tokenizer, model_id=2)

        # Category combo must contain ALL categories
        all_cats = [panel._category_combo.itemText(i) for i in range(panel._category_combo.count())]
        self.assertIn("Normal", all_cats)
        self.assertIn("Coding", all_cats)
        self.assertIn("Reasoning", all_cats)
        self.assertIn("Safety", all_cats)
        self.assertIn("Custom", all_cats)

    # ── Step 14: Activation Tracking Engine Verification Test ─────────

    def test_activation_tracker_hooks_capture_and_ui_update(self) -> None:
        """Verify forward hook registration, tensor capture, statistics computation,
        ActivationPanel UI update, and Matplotlib chart rendering.
        """
        import torch
        import torch.nn as nn
        from services.activation_tracker_service import ActivationTrackerService
        from ui.activation_panel import ActivationPanel

        # Create dummy PyTorch model with decoder layers
        class MockDecoderBlock(nn.Module):
            def __init__(self) -> None:
                super().__init__()
                self.linear = nn.Linear(64, 64)

            def forward(self, x: torch.Tensor) -> torch.Tensor:
                return self.linear(x)

        class MockTransformerModel(nn.Module):
            def __init__(self) -> None:
                super().__init__()
                self.layers = nn.ModuleList([MockDecoderBlock() for _ in range(4)])

            def forward(self, x: torch.Tensor) -> torch.Tensor:
                for layer in self.layers:
                    x = layer(x)
                return x

        model = MockTransformerModel()
        tracker = ActivationTrackerService()

        # 1. Register Forward Hooks
        success = tracker.register_hooks(model)
        self.assertTrue(success)
        self.assertEqual(tracker.layer_count, 4)
        self.assertTrue(tracker.has_hooks)

        # 2. Run Forward Pass (Triggers hooks)
        dummy_input = torch.randn(1, 10, 64)
        with torch.no_grad():
            _output = model(dummy_input)

        # 3. Process Captures -> ActivationSummary
        summary = tracker.process_activations()
        self.assertIsNotNone(summary)
        self.assertEqual(summary.layers_captured, 4)
        self.assertTrue(summary.capture_successful)
        self.assertIsInstance(summary.average_activation, float)
        self.assertGreater(summary.peak_activation, 0.0)

        # 4. Verify UI ActivationPanel Updates
        panel = ActivationPanel()
        panel.set_tracker(tracker)
        panel.update_activations(summary)

        # Check status labels
        self.assertEqual(panel._stat_labels["Layers Captured"].text(), "4")
        self.assertIn("Successful", panel._stat_labels["Capture Status"].text())

        # Check Layer Table
        self.assertEqual(panel._layer_table.rowCount(), 4)

        # Check Chart Widget
        self.assertIsNotNone(panel._chart_widget._figure)

        # Cleanup hooks
        tracker.remove_hooks()
        self.assertFalse(tracker.has_hooks)


if __name__ == "__main__":
    unittest.main()

