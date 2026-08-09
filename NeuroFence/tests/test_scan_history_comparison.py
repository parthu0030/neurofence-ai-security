"""Unit test suite for NeuroFence Scan History & Multi-Scan Comparison System.

Tests database repository, service business logic, filter/search/sort, metrics,
and side-by-side comparison calculations.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

# Bootstrap sys.path so test discovery works regardless of working directory
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from database.database import DatabaseManager
from database.models import ModelRecord, ScanSummaryRecord
from database.scan_summary import ScanSummaryRepository
from services.comparison_service import ComparisonService
from services.scan_history_service import ScanHistoryService


class TestScanHistoryAndComparison(unittest.TestCase):
    """Test cases for scan summary repository, history service, and comparison service."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_neurofence.db"
        self.db = DatabaseManager(self.db_path)
        self.history_service = ScanHistoryService(self.db)
        self.comparison_service = ComparisonService(self.history_service)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    # ── Database & Repository Tests ───────────────────────────────────

    def test_repository_crud(self) -> None:
        repo = ScanSummaryRepository(self.db_path)
        repo.create_table()

        # Insert parent model record to satisfy FK constraint
        self.db.insert_model(ModelRecord(
            filename="test_model.safetensors",
            filepath="/tmp/test_model.safetensors",
            extension=".safetensors",
            size=100,
            sha256="abc",
            created_at="2026-07-24",
            modified_at="2026-07-24",
            uploaded_at="2026-07-24",
        ))
        m = self.db.get_latest_model()
        model_id = m.id if m else 1

        record = ScanSummaryRecord(
            model_id=model_id,
            scan_date="2026-07-24 10:00:00",
            security_score=92.5,
            overall_status="Clean",
            critical_count=0,
            high_count=0,
            medium_count=1,
            low_count=2,
            average_activation=0.01542,
            peak_activation=2.451,
            execution_time=1.25,
            sha256="abc123def4567890",
        )

        # Insert
        row_id = repo.insert(record)
        self.assertGreater(row_id, 0)

        # Get by ID
        fetched = repo.get_by_id(row_id)
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched.security_score, 92.5)
        self.assertEqual(fetched.overall_status, "Clean")
        self.assertEqual(fetched.sha256, "abc123def4567890")

        # Get All
        all_records = repo.get_all()
        self.assertEqual(len(all_records), 1)

        # Delete
        success = repo.delete(row_id)
        self.assertTrue(success)
        self.assertIsNone(repo.get_by_id(row_id))

    # ── ScanHistoryService Tests ─────────────────────────────────────

    def test_history_service_operations(self) -> None:
        # Seed two dummy model records
        m1 = ModelRecord(
            filename="tinyllama-1.1b.safetensors",
            filepath="/tmp/tinyllama.safetensors",
            extension=".safetensors",
            size=1024,
            sha256="hash111",
            created_at="2026-07-24",
            modified_at="2026-07-24",
            uploaded_at="2026-07-24",
        )
        m2 = ModelRecord(
            filename="llama-7b-vulnerable.bin",
            filepath="/tmp/llama7b.bin",
            extension=".bin",
            size=2048,
            sha256="hash222",
            created_at="2026-07-24",
            modified_at="2026-07-24",
            uploaded_at="2026-07-24",
        )
        self.db.insert_model(m1)
        self.db.insert_model(m2)

        # Store scan 1 (Good score)
        id1 = self.history_service.store_scan(
            model_id=1,
            scan_date="2026-07-24 10:00:00",
            security_score=92.0,
            overall_status="Clean",
            critical_count=0,
            high_count=0,
            medium_count=1,
            low_count=1,
            average_activation=0.012,
            peak_activation=1.8,
            execution_time=1.1,
            sha256="hash111",
        )

        # Store scan 2 (Poor score)
        id2 = self.history_service.store_scan(
            model_id=2,
            scan_date="2026-07-24 11:00:00",
            security_score=71.0,
            overall_status="High Risk",
            critical_count=2,
            high_count=3,
            medium_count=1,
            low_count=0,
            average_activation=0.045,
            peak_activation=4.5,
            execution_time=2.3,
            sha256="hash222",
        )

        scans = self.history_service.get_all_scans()
        self.assertEqual(len(scans), 2)

        # Test Search
        search_res = self.history_service.search_scans(scans, "tinyllama")
        self.assertEqual(len(search_res), 1)
        self.assertEqual(search_res[0]["filename"], "tinyllama-1.1b.safetensors")

        # Test Filter
        filter_res = self.history_service.filter_scans(scans, status="High Risk")
        self.assertEqual(len(filter_res), 1)
        self.assertEqual(filter_res[0]["security_score"], 71.0)

        # Test Sort
        sorted_scans = self.history_service.sort_scans(scans, sort_by="security_score", descending=True)
        self.assertEqual(sorted_scans[0]["security_score"], 92.0)
        self.assertEqual(sorted_scans[1]["security_score"], 71.0)

        # Test Metrics
        metrics = self.history_service.get_scan_metrics(scans)
        self.assertEqual(metrics.total_scans, 2)
        self.assertEqual(metrics.average_security_score, 81.5)
        self.assertEqual(metrics.highest_score, 92.0)
        self.assertEqual(metrics.lowest_score, 71.0)
        self.assertEqual(metrics.total_models_tested, 2)

    # ── ComparisonService Tests ──────────────────────────────────────

    def test_comparison_service(self) -> None:
        scan_a = {
            "id": 1,
            "filename": "model-v1.safetensors",
            "architecture": "LlamaForCausalLM",
            "security_score": 92.0,
            "overall_status": "Clean",
            "critical_count": 0,
            "high_count": 0,
            "medium_count": 1,
            "low_count": 2,
            "average_activation": 0.015,
            "peak_activation": 2.0,
            "total_findings": 3,
            "execution_time": 1.2,
            "sha256": "1111111111111111",
        }
        scan_b = {
            "id": 2,
            "filename": "model-v2.safetensors",
            "architecture": "LlamaForCausalLM",
            "security_score": 71.0,
            "overall_status": "High Risk",
            "critical_count": 2,
            "high_count": 1,
            "medium_count": 0,
            "low_count": 0,
            "average_activation": 0.045,
            "peak_activation": 4.5,
            "total_findings": 3,
            "execution_time": 2.5,
            "sha256": "2222222222222222",
        }

        res = self.comparison_service.compare_scan_dicts(scan_a, scan_b)

        self.assertIn("REGRESSION of -21.0 points", res.summary_verdict)

        metric_map = {item.field_name: item for item in res.metrics}
        self.assertEqual(metric_map["Security Score"].difference, -21.0)
        self.assertFalse(metric_map["Security Score"].is_improvement)  # Regression

        self.assertEqual(metric_map["Critical Findings"].difference, 2)
        self.assertFalse(metric_map["Critical Findings"].is_improvement)  # Critical findings increased = regression

        self.assertEqual(metric_map["Execution Time"].difference, 1.3)
        self.assertFalse(metric_map["Execution Time"].is_improvement)  # Slower execution time = regression

    def test_dashboard_scan_highlights_identical_and_varying_scores(self) -> None:
        """Verify Best, Worst, and Latest scan highlights for single, identical, and varying scans."""
        from ui.cards import ScanHighlightsCard

        card = ScanHighlightsCard()

        # 1. Single scan stored
        m1 = ModelRecord(filename="m1.safetensors", filepath="/tmp/m1", extension=".safetensors", size=10, sha256="1", created_at="a", modified_at="a", uploaded_at="a")
        self.db.insert_model(m1)
        rec1 = self.db.get_model_by_filename("m1.safetensors")
        mid1 = rec1.id if rec1 else 1

        self.history_service.store_scan(
            model_id=mid1,
            security_score=100.0,
            overall_status="Clean",
            critical_count=0,
            high_count=0,
            medium_count=0,
            low_count=0,
            average_activation=0.01,
            peak_activation=1.0,
            execution_time=0.5,
            sha256="1111",
        )

        card.refresh_highlights(self.history_service)
        self.assertEqual(card.latest_score.text(), "100.0")
        self.assertEqual(card.best_score.text(), "100.0")
        self.assertEqual(card.worst_model.text(), "Single Scan Tested")
        self.assertIn("Uniform", card.worst_score.text())

        # 2. Add second scan with identical score (100.0)
        m2 = ModelRecord(filename="m2.safetensors", filepath="/tmp/m2", extension=".safetensors", size=10, sha256="2", created_at="a", modified_at="a", uploaded_at="a")
        self.db.insert_model(m2)
        rec2 = self.db.get_model_by_filename("m2.safetensors")
        mid2 = rec2.id if rec2 else 2

        self.history_service.store_scan(
            model_id=mid2,
            security_score=100.0,
            overall_status="Clean",
            critical_count=0,
            high_count=0,
            medium_count=0,
            low_count=0,
            average_activation=0.01,
            peak_activation=1.0,
            execution_time=0.5,
            sha256="2222",
        )

        card.refresh_highlights(self.history_service)
        self.assertEqual(card.worst_model.text(), "All Scans Uniform")
        self.assertIn("Identical", card.worst_score.text())

        # 3. Add third scan with lower score (60.0) -> Score variance exists
        m3 = ModelRecord(filename="m3.safetensors", filepath="/tmp/m3", extension=".safetensors", size=10, sha256="3", created_at="a", modified_at="a", uploaded_at="a")
        self.db.insert_model(m3)
        rec3 = self.db.get_model_by_filename("m3.safetensors")
        mid3 = rec3.id if rec3 else 3

        self.history_service.store_scan(
            model_id=mid3,
            security_score=60.0,
            overall_status="High Risk",
            critical_count=1,
            high_count=1,
            medium_count=0,
            low_count=0,
            average_activation=0.08,
            peak_activation=4.0,
            execution_time=1.5,
            sha256="3333",
        )

        card.refresh_highlights(self.history_service)
        self.assertEqual(card.latest_score.text(), "60.0")
        self.assertEqual(card.best_score.text(), "100.0")
        self.assertEqual(card.worst_model.text(), "m3.safetensors")
        self.assertEqual(card.worst_score.text(), "60.0")

    def test_scan_history_page_with_25_scans_pagination_and_chart_rendering(self) -> None:
        """Verify ScanHistoryPage with 25 scan records: deduplication, pagination (10 per page),
        metrics calculations, and non-overlapping chart updates.
        """
        from ui.history_page import ScanHistoryPage

        # Create dummy model record
        m = ModelRecord(filename="multi_test.safetensors", filepath="/tmp/multi", extension=".safetensors", size=100, sha256="999", created_at="a", modified_at="a", uploaded_at="a")
        self.db.insert_model(m)
        rec = self.db.get_model_by_filename("multi_test.safetensors")
        mid = rec.id if rec else 1

        # Populate 25 distinct scan summaries
        for i in range(1, 26):
            self.history_service.store_scan(
                model_id=mid,
                scan_date=f"2026-08-09 12:{i:02d}:00",
                security_score=round(50.0 + (i % 50), 1),
                overall_status="Clean" if (i % 2 == 0) else "Medium Risk",
                critical_count=0 if (i % 2 == 0) else 1,
                high_count=0,
                medium_count=0 if (i % 2 == 0) else 1,
                low_count=1,
                average_activation=0.01 * i,
                peak_activation=0.1 * i,
                execution_time=0.5 + (i * 0.1),
                sha256=f"sha256_{i:03d}",
            )

        page = ScanHistoryPage(history_service=self.history_service)
        # Raw scans must be exactly 25 (deduplicated)
        self.assertEqual(len(page._raw_scans), 25)

        # Page 1: 10 items
        self.assertEqual(page._current_page, 1)
        self.assertEqual(page.table.rowCount(), 10)
        self.assertIn("Page 1 of 3", page.page_info_label.text())

        # Page 2: 10 items
        page._next_page()
        self.assertEqual(page._current_page, 2)
        self.assertEqual(page.table.rowCount(), 10)
        self.assertIn("Page 2 of 3", page.page_info_label.text())

        # Page 3: 5 items
        page._next_page()
        self.assertEqual(page._current_page, 3)
        self.assertEqual(page.table.rowCount(), 5)
        self.assertIn("Page 3 of 3", page.page_info_label.text())

        # Chart widget figure should be drawn successfully
        self.assertIsNotNone(page.charts_widget._figure)

    def test_comparison_page_workflow_and_ui_rendering(self) -> None:
        """Verify ComparisonPage load_comparison workflow, stat cards, 3 comparison charts,
        and table rows with improvement/regression evaluation badges.
        """
        from ui.comparison_page import ComparisonPage

        m1 = ModelRecord(filename="model_a.safetensors", filepath="/tmp/a", extension=".safetensors", size=10, sha256="aaa", created_at="a", modified_at="a", uploaded_at="a")
        m2 = ModelRecord(filename="model_b.safetensors", filepath="/tmp/b", extension=".safetensors", size=10, sha256="bbb", created_at="a", modified_at="a", uploaded_at="a")
        self.db.insert_model(m1)
        self.db.insert_model(m2)

        id_a = self.history_service.store_scan(
            model_id=1,
            scan_date="2026-08-09 10:00:00",
            security_score=80.0,
            overall_status="Low Risk",
            critical_count=0,
            high_count=1,
            medium_count=1,
            low_count=0,
            average_activation=0.02,
            peak_activation=2.0,
            execution_time=1.0,
            sha256="aaa",
        )

        id_b = self.history_service.store_scan(
            model_id=2,
            scan_date="2026-08-09 11:00:00",
            security_score=95.0,
            overall_status="Clean",
            critical_count=0,
            high_count=0,
            medium_count=0,
            low_count=1,
            average_activation=0.01,
            peak_activation=1.2,
            execution_time=0.8,
            sha256="bbb",
        )

        page = ComparisonPage(history_service=self.history_service)
        page.load_comparison(id_a, id_b)

        # 1. Verdict label populated
        self.assertIn("IMPROVEMENT of +15.0", page.verdict_label.text())

        # 2. Summary cards (3 cards: Baseline A, Target B, Delta)
        self.assertEqual(page._summary_cards_layout.count(), 3)

        # 3. Comparison chart widget
        self.assertIsNotNone(page.charts_widget._figure)

        # 4. Table rows (12 metric rows)
        self.assertEqual(page.table.rowCount(), 12)


if __name__ == "__main__":
    unittest.main()
