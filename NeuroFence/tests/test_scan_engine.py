from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

# Bootstrap sys.path so test discovery works regardless of working directory
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from services.progress_tracker_service import SCAN_STAGES, ProgressTrackerService as ProgressTracker
from services.scan_engine_service import ScanEngineResult, ScanEngineService


class TestProgressTracker(unittest.TestCase):
    def test_progress_tracker_initial_state(self):
        tracker = ProgressTracker()
        state = tracker.start()

        self.assertEqual(state.stage_id, "PREPARE")
        self.assertEqual(state.percentage_complete, 5)
        self.assertGreaterEqual(state.elapsed_seconds, 0.0)
        self.assertFalse(state.is_cancelled)
        self.assertFalse(state.is_failed)

    def test_progress_tracker_stage_advancement(self):
        tracker = ProgressTracker()
        tracker.start()

        state = tracker.advance_to_stage("PROMPT")
        self.assertEqual(state.stage_id, "PROMPT")
        self.assertEqual(state.percentage_complete, 65)

        state_comp = tracker.advance_to_stage("COMPLETE")
        self.assertEqual(state_comp.stage_id, "COMPLETE")
        self.assertEqual(state_comp.percentage_complete, 100)

    def test_progress_tracker_cancellation(self):
        tracker = ProgressTracker()
        tracker.start()
        tracker.cancel()

        state = tracker.get_state()
        self.assertTrue(state.is_cancelled)
        self.assertTrue(tracker.is_cancelled)

    def test_progress_tracker_format_time(self):
        self.assertEqual(ProgressTracker.format_time(0), "00:00")
        self.assertEqual(ProgressTracker.format_time(65), "01:05")
        self.assertEqual(ProgressTracker.format_time(3605), "60:05")


class TestScanEngineService(unittest.TestCase):
    @patch("services.scan_engine_service.DatabaseManager")
    @patch("services.scan_engine_service.PromptExecutionService")
    @patch("services.scan_engine_service.ActivationTrackerService")
    @patch("services.scan_engine_service.ReportGenerationService")
    def test_scan_engine_service_orchestration(
        self, mock_report, mock_act, mock_prompt, mock_db
    ):
        service = ScanEngineService()

        mock_db_inst = mock_db.return_value
        mock_db_inst.insert_security_scan.return_value = 42

        mock_prompt_inst = mock_prompt.return_value
        mock_prompt_inst.execute.return_value = MagicMock(
            response="Suspicious payload response",
            inference_time=0.15,
        )

        mock_layer = MagicMock(layer_number=0, norm=1.2, max=2.5, min=0.1, mean=0.5, std=0.2)
        mock_act_inst = mock_act.return_value
        mock_act_inst.register_hooks.return_value = True
        mock_act_inst.process_activations.return_value = MagicMock(
            capture_successful=True,
            layers_captured=1,
            layers=[mock_layer],
            average_activation=0.85,
            peak_activation=3.2,
        )

        mock_report_inst = mock_report.return_value
        mock_report_inst.collect_report_data.return_value = MagicMock()
        mock_report_inst.generate_pdf.return_value = "/tmp/dummy_report.pdf"

        stages_logged = []
        logs_received = []

        def _on_progress(state):
            stages_logged.append(state.stage_id)

        def _on_log(ts, msg):
            logs_received.append((ts, msg))

        mock_model = MagicMock()
        mock_tokenizer = MagicMock()

        result = service.run_orchestrated_scan(
            model=mock_model,
            tokenizer=mock_tokenizer,
            prompt="Test security prompt",
            category="Vulnerability",
            progress_callback=_on_progress,
            log_callback=_on_log,
        )

        self.assertEqual(result.scan_id, 42)
        self.assertFalse(result.is_cancelled)
        self.assertFalse(result.is_failed)
        self.assertLessEqual(result.security_score, 100.0)
        self.assertTrue(len(stages_logged) > 0)
        self.assertIn("PREPARE", stages_logged)
        self.assertIn("COMPLETE", stages_logged)
        self.assertTrue(len(logs_received) > 0)


if __name__ == "__main__":
    unittest.main()
