"""Unit and Integration Tests for Model Inspection Pipeline."""

from __future__ import annotations

import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path

# Bootstrap sys.path so test discovery works regardless of working directory
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from PyQt6.QtWidgets import QApplication

_app = QApplication.instance() or QApplication(sys.argv)

from database.database import DatabaseManager
from database.models import ModelInspectionResult, ModelRecord
from services.model_inspection_service import ModelInspectionService
from services.model_loader_service import ModelLoaderService
from ui.cards import InfoPanelCard

logging.basicConfig(level=logging.INFO)


class TestModelInspectionPipeline(unittest.TestCase):
    """Test suite verifying the Model Inspection pipeline from loading to UI updates."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_neurofence.db"
        self.db = DatabaseManager(self.db_path)

        # Setup mock model files
        self.model_dir = Path(self.temp_dir.name) / "mock_model"
        self.model_dir.mkdir(parents=True, exist_ok=True)

        config_file = self.model_dir / "config.json"
        config_file.write_text(
            '{\n'
            '  "architectures": ["LlamaForCausalLM"],\n'
            '  "model_type": "llama",\n'
            '  "num_hidden_layers": 12,\n'
            '  "hidden_size": 2048,\n'
            '  "vocab_size": 32000,\n'
            '  "max_position_embeddings": 2048,\n'
            '  "num_attention_heads": 16,\n'
            '  "torch_dtype": "float32"\n'
            '}'
        )

        dummy_weight = self.model_dir / "model.safetensors"
        dummy_weight.write_bytes(b"dummy safetensors content")

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_model_inspection_service_stage_execution(self) -> None:
        """Verify inspect() loads config and returns populated ModelInspectionResult."""
        from unittest.mock import MagicMock, patch
        import torch.nn as nn

        mock_model = MagicMock()
        mock_model.num_parameters = MagicMock(return_value=1_100_000_000)
        mock_model.dtype = "torch.float32"

        service = ModelInspectionService()

        with patch("services.model_inspection_service.AutoModelForCausalLM.from_pretrained", return_value=mock_model):
            result = service.inspect(self.model_dir)

        # Verify all 9 requested attributes are populated
        self.assertIsNotNone(result)
        self.assertEqual(result.architecture, "LlamaForCausalLM")
        self.assertEqual(result.layers, 12)
        self.assertEqual(result.hidden_size, 2048)
        self.assertEqual(result.vocab_size, 32000)
        self.assertEqual(result.context_length, 2048)
        self.assertEqual(result.attention_heads, 16)
        self.assertTrue(result.model_loaded)
        self.assertIsNotNone(result.device)
        self.assertIsInstance(result.tokenizer_loaded, bool)

    def test_model_loader_service(self) -> None:
        """Verify ModelLoaderService inspects and persists record to SQLite."""
        from unittest.mock import MagicMock, patch
        import torch.nn as nn

        mock_model = MagicMock()
        mock_model.num_parameters = MagicMock(return_value=1_100_000_000)
        mock_model.dtype = "torch.float32"

        loader = ModelLoaderService()
        # Override db
        loader._db = self.db

        record = ModelRecord(
            filename="mock_model",
            filepath=str(self.model_dir),
            extension="",
            size=100,
            sha256="0" * 64,
            created_at="2026-08-04 12:00:00",
            modified_at="2026-08-04 12:00:00",
            uploaded_at="2026-08-04 12:00:00",
        )
        self.db.insert_model(record)
        model_in_db = self.db.get_latest_model()
        self.assertIsNotNone(model_in_db)

        with patch("services.model_inspection_service.AutoModelForCausalLM.from_pretrained", return_value=mock_model):
            res = loader.load_and_inspect(model_in_db)
        self.assertEqual(res.architecture, "LlamaForCausalLM")

        inspection_record = self.db.get_latest_inspection()
        self.assertIsNotNone(inspection_record)
        self.assertEqual(inspection_record.architecture, "LlamaForCausalLM")
        self.assertEqual(inspection_record.layers, 12)

    def test_ui_model_inspection_card_labels(self) -> None:
        """Verify every QLabel in the Model Inspection panel updates."""
        card = InfoPanelCard()

        dummy_result = ModelInspectionResult(
            model_name="mock_model",
            architecture="LlamaForCausalLM",
            layers=12,
            hidden_size=2048,
            vocab_size=32000,
            context_length=2048,
            attention_heads=16,
            parameter_count=1_100_000_000,
            dtype="torch.float32",
            device="CPU",
            model_loaded=True,
            tokenizer_loaded=True,
        )

        card.update_inspection_info(dummy_result)

        # Check every QLabel value in _inspection_labels
        self.assertEqual(card._inspection_labels["Model Loaded"].text(), "YES")
        self.assertEqual(card._inspection_labels["Architecture"].text(), "LlamaForCausalLM")
        self.assertEqual(card._inspection_labels["Tokenizer Loaded"].text(), "YES")
        self.assertEqual(card._inspection_labels["Device"].text(), "CPU")
        self.assertEqual(card._inspection_labels["Model Status"].text(), "Ready")
        self.assertEqual(card._inspection_labels["Layers"].text(), "12")
        self.assertEqual(card._inspection_labels["Hidden Size"].text(), "2,048")
        self.assertEqual(card._inspection_labels["Vocab Size"].text(), "32,000")
        self.assertEqual(card._inspection_labels["Context Length"].text(), "2,048")
        self.assertEqual(card._inspection_labels["Attention Heads"].text(), "16")
        self.assertEqual(card._inspection_labels["Parameters"].text(), "1.10B")
        self.assertEqual(card._inspection_labels["Dtype"].text(), "torch.float32")


if __name__ == "__main__":
    unittest.main()
