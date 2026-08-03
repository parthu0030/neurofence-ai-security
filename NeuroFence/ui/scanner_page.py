"""Model Scanner page for NeuroFence AI Security.

Full-page widget providing end-to-end real-time security scanning orchestration:
- Selected model metadata display & hyper-parameter configuration
- Start Scan / Cancel Scan / Retry Scan actions with background QThread worker
- Real-time progress bar (0%–100%) with stage percentage & elapsed/remaining timers
- Live timestamped event log console widget
- Comprehensive scan findings summary, risk badges, and completion dialog
"""

from __future__ import annotations

import logging
from datetime import datetime

from PyQt6.QtCore import Qt, QThread, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpacerItem,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from config.prompt_categories import CATEGORY_NAMES, PROMPT_CATEGORIES
from config.settings import ThemeColors
from database.models import ModelInspectionResult, ModelRecord
from scanner.findings_generator import ScanResult
from services.progress_tracker import ProgressState
from services.prompt_execution_service import GenerationParams
from services.scan_engine_service import ScanEngineResult, ScanEngineService
from services.scan_notification_service import ScanNotificationService
from ui.completion_dialog import ScanCompletionDialog
from ui.scan_log_panel import ScanLogPanel
from ui.scan_progress_widget import ScanProgressWidget
from ui.styles import SCANNER_PAGE_STYLESHEET

log = logging.getLogger(__name__)
_T = ThemeColors()


# ═══════════════════════════════════════════════════════════════════════════
#  Background Orchestration Worker Thread
# ═══════════════════════════════════════════════════════════════════════════


class _ScanWorker(QThread):
    """Executes ScanEngineService.run_orchestrated_scan in a background thread."""

    progress_updated = pyqtSignal(object)  # ProgressState
    log_emitted = pyqtSignal(str, str)     # (timestamp, message)
    finished = pyqtSignal(object)          # ScanEngineResult

    def __init__(
        self,
        model,
        tokenizer,
        model_record: ModelRecord | None,
        prompt: str,
        category: str,
        params: GenerationParams,
        parent: QThread | None = None,
    ) -> None:
        super().__init__(parent)
        self._model = model
        self._tokenizer = tokenizer
        self._model_record = model_record
        self._prompt = prompt
        self._category = category
        self._params = params
        self._cancel_flag = False

    def request_cancel(self) -> None:
        """Set cancellation flag."""
        self._cancel_flag = True

    def run(self) -> None:
        try:
            engine = ScanEngineService()
            result = engine.run_orchestrated_scan(
                model=self._model,
                tokenizer=self._tokenizer,
                model_record=self._model_record,
                prompt=self._prompt,
                category=self._category,
                params=self._params,
                progress_callback=self.progress_updated.emit,
                log_callback=self.log_emitted.emit,
                cancel_check=lambda: self._cancel_flag,
            )
            self.finished.emit(result)
        except Exception as exc:
            log.exception("ScanWorker unhandled exception.")
            err_res = ScanEngineResult(
                is_failed=True,
                failed_stage="Background Thread Execution",
                error_message=str(exc),
            )
            self.finished.emit(err_res)


# ═══════════════════════════════════════════════════════════════════════════
#  Model Scanner Page Widget
# ═══════════════════════════════════════════════════════════════════════════


class ModelScannerPage(QWidget):
    """Full-page Model Scanner UI allowing interactive real-time security scans.

    Signals:
        scan_completed: Emitted when a scan finishes successfully with ScanEngineResult.
        open_history_requested: Emitted when completion dialog requests scan history.
        status_changed: Emitted to update status bar state string.
    """

    scan_completed = pyqtSignal(object)
    open_history_requested = pyqtSignal()
    status_changed = pyqtSignal(str, str)  # (state, details)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ScannerPageContainer")
        self.setStyleSheet(SCANNER_PAGE_STYLESHEET)

        self._model = None
        self._tokenizer = None
        self._model_record: ModelRecord | None = None
        self._inspection_result: ModelInspectionResult | None = None
        self._worker: _ScanWorker | None = None

        self._notifier = ScanNotificationService.get_instance()

        self._build_ui()
        self._connect_signals()

    # ── Public Model Setter ──────────────────────────────────────────

    def set_model(
        self,
        model,
        tokenizer,
        model_record: ModelRecord | None = None,
        inspection_result: ModelInspectionResult | None = None,
    ) -> None:
        """Provide loaded model references for scanning."""
        self._model = model
        self._tokenizer = tokenizer
        self._model_record = model_record
        self._inspection_result = inspection_result
        self._update_model_display()
        self._update_start_button_state()

    # ── UI Construction ──────────────────────────────────────────────

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        container = QWidget()
        container.setStyleSheet(f"background-color: {_T.bg_dark};")

        layout = QVBoxLayout(container)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(20)

        # Page Header Title
        page_title = QLabel("🧠 Model Security Scanner")
        page_title.setStyleSheet(f"color: {_T.text_primary}; font-size: 20px; font-weight: 700;")
        layout.addWidget(page_title)

        page_sub = QLabel(
            "Execute real-time vulnerability analysis, activation probing, and behavior inspection."
        )
        page_sub.setStyleSheet(f"color: {_T.text_secondary}; font-size: 13px;")
        layout.addWidget(page_sub)

        # Section 1: Configuration & Target Model
        layout.addWidget(self._build_config_card())

        # Section 2: Real-time Progress & Log Console Card
        layout.addWidget(self._build_progress_and_logs_card())

        # Section 3: Findings & Security Score Summary Card
        layout.addWidget(self._build_results_card())

        layout.addItem(QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding))

        scroll.setWidget(container)
        outer.addWidget(scroll)

    # ── Section 1: Config & Model Info Card ──────────────────────────

    def _build_config_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("ScannerInputCard")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        # Section Header
        head_row = QHBoxLayout()
        title = QLabel("⚙️ Scan Configuration & Target Model")
        title.setObjectName("ScannerSectionTitle")
        head_row.addWidget(title)
        head_row.addItem(QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum))
        layout.addLayout(head_row)

        # Model Info Display Box
        self._model_info_box = QFrame()
        self._model_info_box.setStyleSheet(
            f"background-color: {_T.bg_panel_alt}; border: 1px solid {_T.border_light}; border-radius: 8px; padding: 10px;"
        )
        box_lay = QGridLayout(self._model_info_box)
        box_lay.setSpacing(8)

        box_lay.addWidget(self._make_kv_label("Target Model:"), 0, 0)
        self._lbl_model_name = QLabel("No model loaded")
        self._lbl_model_name.setStyleSheet(f"color: {_T.warning}; font-weight: 700;")
        box_lay.addWidget(self._lbl_model_name, 0, 1)

        box_lay.addWidget(self._make_kv_label("Architecture:"), 0, 2)
        self._lbl_model_arch = QLabel("—")
        self._lbl_model_arch.setStyleSheet(f"color: {_T.text_primary}; font-weight: 600;")
        box_lay.addWidget(self._lbl_model_arch, 0, 3)

        box_lay.addWidget(self._make_kv_label("SHA-256:"), 1, 0)
        self._lbl_model_sha = QLabel("—")
        self._lbl_model_sha.setStyleSheet(f"color: {_T.text_muted}; font-family: monospace;")
        box_lay.addWidget(self._lbl_model_sha, 1, 1, 1, 3)

        layout.addWidget(self._model_info_box)

        # Prompt Category & Selection
        sel_row = QHBoxLayout()
        sel_row.setSpacing(12)

        cat_col = QVBoxLayout()
        cat_lbl = QLabel("Prompt Category")
        cat_lbl.setStyleSheet(f"color: {_T.text_secondary}; font-size: 11px; font-weight: 600;")
        cat_col.addWidget(cat_lbl)

        self._cat_combo = QComboBox()
        self._cat_combo.setObjectName("SettingsCombo")
        self._cat_combo.addItems(CATEGORY_NAMES)
        self._cat_combo.addItem("Custom")
        cat_col.addWidget(self._cat_combo)
        sel_row.addLayout(cat_col)

        prompt_col = QVBoxLayout()
        prompt_lbl = QLabel("Target Prompt")
        prompt_lbl.setStyleSheet(f"color: {_T.text_secondary}; font-size: 11px; font-weight: 600;")
        prompt_col.addWidget(prompt_lbl)

        self._prompt_combo = QComboBox()
        self._prompt_combo.setObjectName("SettingsCombo")
        self._prompt_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        prompt_col.addWidget(self._prompt_combo)
        sel_row.addLayout(prompt_col, stretch=1)

        layout.addLayout(sel_row)

        # Custom Prompt Editor
        self._editor = QPlainTextEdit()
        self._editor.setObjectName("PromptEditor")
        self._editor.setPlaceholderText("Enter target prompt for model vulnerability analysis...")
        self._editor.setMinimumHeight(70)
        self._editor.setMaximumHeight(100)
        layout.addWidget(self._editor)

        # Hyperparameters
        params_grid = QGridLayout()
        params_grid.setSpacing(12)

        self._temp_slider, self._temp_val = self._make_slider("Temperature", 0, 20, 7, params_grid, 0, lambda v: f"{v/10:.1f}")
        self._top_p_slider, self._top_p_val = self._make_slider("Top-p", 0, 20, 18, params_grid, 1, lambda v: f"{v/20:.2f}")
        self._top_k_slider, self._top_k_val = self._make_slider("Top-k", 0, 100, 50, params_grid, 2, lambda v: str(v))
        self._max_tok_slider, self._max_tok_val = self._make_slider("Max Tokens", 1, 32, 8, params_grid, 3, lambda v: str(v * 16))

        layout.addLayout(params_grid)

        # Start Scan & Retry Button Row
        btn_row = QHBoxLayout()
        btn_row.setSpacing(12)
        btn_row.addItem(QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum))

        self._btn_retry_scan = QPushButton("🔄 Retry Scan")
        self._btn_retry_scan.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_retry_scan.setFixedHeight(46)
        self._btn_retry_scan.setMinimumWidth(140)
        self._btn_retry_scan.setVisible(False)
        self._btn_retry_scan.setStyleSheet(
            f"QPushButton {{ background-color: {_T.warning}; color: #000000; font-weight: 700; border-radius: 8px; }}"
            f"QPushButton:hover {{ background-color: #fbbf24; }}"
        )
        btn_row.addWidget(self._btn_retry_scan)

        self._btn_start_scan = QPushButton("🚀 Start Security Scan")
        self._btn_start_scan.setObjectName("StartScanBtn")
        self._btn_start_scan.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_start_scan.setFixedHeight(46)
        self._btn_start_scan.setMinimumWidth(220)
        self._btn_start_scan.setEnabled(False)
        btn_row.addWidget(self._btn_start_scan)

        btn_row.addItem(QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum))
        layout.addLayout(btn_row)

        self._populate_prompts()
        return card

    # ── Section 2: Progress & Log Console Card ───────────────────────

    def _build_progress_and_logs_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("ScannerProgressCard")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)

        title = QLabel("📊 Real-Time Scan Telemetry & Logs")
        title.setObjectName("ScannerSectionTitle")
        layout.addWidget(title)

        # Progress Widget
        self.progress_widget = ScanProgressWidget()
        layout.addWidget(self.progress_widget)

        # Live Scan Log Console Panel
        self.log_console = ScanLogPanel()
        layout.addWidget(self.log_console)

        return card

    # ── Section 3: Results & Findings Card ───────────────────────────

    def _build_results_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("ScannerResultsCard")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        title = QLabel("🛡️ Security Score & Findings")
        title.setObjectName("ScannerSectionTitle")
        layout.addWidget(title)

        # Score & Status Summary Cards
        summary_box = QHBoxLayout()
        summary_box.setSpacing(16)

        # Security Score Card
        score_frame = QFrame()
        score_frame.setStyleSheet(f"background-color: {_T.bg_panel_alt}; border-radius: 10px; border: 1px solid {_T.border};")
        sf_lay = QVBoxLayout(score_frame)
        sf_lay.setContentsMargins(16, 12, 16, 12)
        sf_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        sf_title = QLabel("SECURITY SCORE")
        sf_title.setStyleSheet(f"color: {_T.text_muted}; font-size: 11px; font-weight: 700;")
        sf_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sf_lay.addWidget(sf_title)

        self._lbl_score = QLabel("—")
        self._lbl_score.setObjectName("ScoreCardValue")
        self._lbl_score.setStyleSheet(f"color: {_T.text_muted}; font-size: 36px; font-weight: 800;")
        self._lbl_score.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sf_lay.addWidget(self._lbl_score)

        summary_box.addWidget(score_frame, stretch=1)

        # Overall Status Card
        risk_frame = QFrame()
        risk_frame.setStyleSheet(f"background-color: {_T.bg_panel_alt}; border-radius: 10px; border: 1px solid {_T.border};")
        rf_lay = QVBoxLayout(risk_frame)
        rf_lay.setContentsMargins(16, 12, 16, 12)
        rf_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        rf_title = QLabel("OVERALL RISK STATUS")
        rf_title.setStyleSheet(f"color: {_T.text_muted}; font-size: 11px; font-weight: 700;")
        rf_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        rf_lay.addWidget(rf_title)

        self._lbl_risk_level = QLabel("Awaiting Scan")
        self._lbl_risk_level.setObjectName("RiskLevelBadge")
        self._lbl_risk_level.setStyleSheet(f"color: {_T.text_secondary}; font-weight: 700; font-size: 18px;")
        self._lbl_risk_level.setAlignment(Qt.AlignmentFlag.AlignCenter)
        rf_lay.addWidget(self._lbl_risk_level)

        summary_box.addWidget(risk_frame, stretch=1)

        # Findings Count Card
        findings_frame = QFrame()
        findings_frame.setStyleSheet(f"background-color: {_T.bg_panel_alt}; border-radius: 10px; border: 1px solid {_T.border};")
        ff_lay = QVBoxLayout(findings_frame)
        ff_lay.setContentsMargins(16, 12, 16, 12)
        ff_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        ff_title = QLabel("TOTAL FINDINGS")
        ff_title.setStyleSheet(f"color: {_T.text_muted}; font-size: 11px; font-weight: 700;")
        ff_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ff_lay.addWidget(ff_title)

        self._lbl_findings_count = QLabel("0")
        self._lbl_findings_count.setStyleSheet(f"color: {_T.text_primary}; font-size: 32px; font-weight: 800;")
        self._lbl_findings_count.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ff_lay.addWidget(self._lbl_findings_count)

        summary_box.addWidget(findings_frame, stretch=1)
        layout.addLayout(summary_box)

        # Findings Table
        tbl_lbl = QLabel("Vulnerability & Anomaly Findings Table")
        tbl_lbl.setStyleSheet(f"color: {_T.text_secondary}; font-weight: 600; font-size: 12px;")
        layout.addWidget(tbl_lbl)

        headers = ["Severity", "Title", "Category", "Description", "Remediation Guidance"]
        self._findings_table = QTableWidget(0, len(headers))
        self._findings_table.setObjectName("FindingsTable")
        self._findings_table.setHorizontalHeaderLabels(headers)
        self._findings_table.verticalHeader().setVisible(False)
        self._findings_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._findings_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._findings_table.setShowGrid(False)
        self._findings_table.setMinimumHeight(220)

        hh = self._findings_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)

        layout.addWidget(self._findings_table)
        return card

    # ── Signal Wiring ────────────────────────────────────────────────

    def _connect_signals(self) -> None:
        self._cat_combo.currentIndexChanged.connect(self._on_cat_changed)
        self._prompt_combo.currentIndexChanged.connect(self._on_prompt_selected)
        self._editor.textChanged.connect(self._update_start_button_state)
        self._btn_start_scan.clicked.connect(self._on_start_scan_clicked)
        self._btn_retry_scan.clicked.connect(self._on_start_scan_clicked)

        self.progress_widget.cancel_requested.connect(self._on_cancel_requested)

        self._temp_slider.valueChanged.connect(lambda v: self._temp_val.setText(f"{v/10:.1f}"))
        self._top_p_slider.valueChanged.connect(lambda v: self._top_p_val.setText(f"{v/20:.2f}"))
        self._top_k_slider.valueChanged.connect(lambda v: self._top_k_val.setText(str(v)))
        self._max_tok_slider.valueChanged.connect(lambda v: self._max_tok_val.setText(str(v * 16)))

    # ── Logic & Actions ──────────────────────────────────────────────

    def _update_model_display(self) -> None:
        if self._model_record:
            self._lbl_model_name.setText(self._model_record.filename)
            self._lbl_model_name.setStyleSheet(f"color: {_T.success}; font-weight: 700;")
            self._lbl_model_sha.setText(self._model_record.sha256)
        elif self._inspection_result:
            self._lbl_model_name.setText(self._inspection_result.model_name)
            self._lbl_model_name.setStyleSheet(f"color: {_T.success}; font-weight: 700;")

        if self._inspection_result:
            self._lbl_model_arch.setText(f"{self._inspection_result.architecture} ({self._inspection_result.layers} layers)")
        else:
            self._lbl_model_arch.setText("—")

    def _on_cat_changed(self, _index: int) -> None:
        self._populate_prompts()

    def _populate_prompts(self) -> None:
        category = self._cat_combo.currentText()
        self._prompt_combo.blockSignals(True)
        self._prompt_combo.clear()

        if category == "Custom":
            self._prompt_combo.addItem("(enter custom prompt below)")
            self._prompt_combo.setEnabled(False)
        else:
            prompts = PROMPT_CATEGORIES.get(category, [])
            for p in prompts:
                display = p[:75] + "…" if len(p) > 75 else p
                self._prompt_combo.addItem(display, userData=p)
            self._prompt_combo.setEnabled(True)

        self._prompt_combo.blockSignals(False)
        if self._prompt_combo.count() > 0:
            self._on_prompt_selected(0)

    def _on_prompt_selected(self, index: int) -> None:
        if index < 0:
            return
        full_text = self._prompt_combo.itemData(index)
        if full_text:
            self._editor.blockSignals(True)
            self._editor.setPlainText(full_text)
            self._editor.blockSignals(False)
            self._update_start_button_state()

    def _update_start_button_state(self) -> None:
        has_prompt = bool(self._editor.toPlainText().strip())
        has_model = self._model is not None or (self._model_record is not None and bool(self._model_record.filepath))
        is_idle = self._worker is None or not self._worker.isRunning()
        self._btn_start_scan.setEnabled(has_prompt and has_model and is_idle)

    # ── Scan Execution Handlers ─────────────────────────────────────

    def _on_start_scan_clicked(self) -> None:
        prompt = self._editor.toPlainText().strip()
        if not prompt:
            return

        params = GenerationParams(
            temperature=self._temp_slider.value() / 10.0,
            top_p=self._top_p_slider.value() / 20.0,
            top_k=self._top_k_slider.value(),
            max_new_tokens=self._max_tok_slider.value() * 16,
        )
        category = self._cat_combo.currentText()

        # Reset UI controls
        self._btn_start_scan.setEnabled(False)
        self._btn_retry_scan.setVisible(False)
        self.progress_widget.set_scanning_state(True)
        self.log_console.clear_logs()
        self._findings_table.setRowCount(0)
        self._lbl_score.setText("—")
        self._lbl_risk_level.setText("Scanning...")
        self._lbl_findings_count.setText("0")

        # Emit Status Bar Update & Trigger Notification
        model_name = self._lbl_model_name.text()
        self.status_changed.emit("Scanning...", f"Model: {model_name}")
        self._notifier.notify_scan_started(model_name)

        self._worker = _ScanWorker(
            model=self._model,
            tokenizer=self._tokenizer,
            model_record=self._model_record,
            prompt=prompt,
            category=category,
            params=params,
            parent=self,
        )
        self._worker.progress_updated.connect(self._on_worker_progress_updated)
        self._worker.log_emitted.connect(self.log_console.append_log)
        self._worker.finished.connect(self._on_scan_orchestration_finished)
        self._worker.start()

    def _on_worker_progress_updated(self, state: ProgressState) -> None:
        self.progress_widget.update_progress(state)
        if state.stage_id == "SAVE":
            self.status_changed.emit("Saving...", "Writing scan record to SQLite")

    def _on_cancel_requested(self) -> None:
        """User clicked Cancel Scan button."""
        if self._worker and self._worker.isRunning():
            self.log_console.append_log(datetime.now().strftime("%H:%M:%S"), "WARNING: Requesting scan cancellation...")
            self.status_changed.emit("Cancelled", "Aborting scan pipeline...")
            self._worker.request_cancel()

    def _on_scan_orchestration_finished(self, result: ScanEngineResult) -> None:
        """Handle worker finish for completion, cancellation, or failure."""
        self.progress_widget.set_scanning_state(False)
        self._update_start_button_state()

        if result.is_cancelled:
            self._lbl_risk_level.setText("Cancelled")
            self._lbl_risk_level.setStyleSheet(f"color: {_T.warning}; font-weight: 700; font-size: 18px;")
            self.log_console.append_log(datetime.now().strftime("%H:%M:%S"), "WARNING: Scan pipeline cancelled cleanly.")
            self.status_changed.emit("Cancelled", "Scan aborted by user")
            self._notifier.notify_scan_cancelled()
            return

        if result.is_failed:
            self._lbl_risk_level.setText("Failed")
            self._lbl_risk_level.setStyleSheet(f"color: {_T.danger}; font-weight: 700; font-size: 18px;")
            self._btn_retry_scan.setVisible(True)
            self.log_console.append_log(datetime.now().strftime("%H:%M:%S"), f"ERROR: [{result.failed_stage}] {result.error_message}")
            self.status_changed.emit("Failed", result.failed_stage or "Error")
            self._notifier.notify_scan_failed(result.failed_stage or "Execution", result.error_message or "Unknown Error")
            QMessageBox.critical(
                self,
                "Scan Failure",
                f"Security scan failed at stage: '{result.failed_stage}'\n\nError: {result.error_message}\n\nYou can click 'Retry Scan' to try again.",
            )
            return

        # Success case
        scan_res = result.scan_result
        if scan_res:
            sec_score = result.security_score
            self._lbl_score.setText(f"{sec_score:.1f}")

            score_color = _T.success if sec_score >= 80 else (_T.warning if sec_score >= 50 else _T.danger)
            self._lbl_score.setStyleSheet(f"color: {score_color}; font-size: 36px; font-weight: 800;")

            self._lbl_risk_level.setText(f"{result.risk_level} Risk")
            self._lbl_risk_level.setStyleSheet(f"color: {score_color}; font-weight: 700; font-size: 18px;")

            self._lbl_findings_count.setText(str(len(scan_res.findings)))
            self._populate_findings_table(scan_res.findings)

            # Calculate finding breakdowns
            crit_count = sum(1 for f in scan_res.findings if "critical" in str(f.severity).lower())
            high_count = sum(1 for f in scan_res.findings if "high" in str(f.severity).lower())
            med_count = sum(1 for f in scan_res.findings if "med" in str(f.severity).lower())
            low_count = sum(1 for f in scan_res.findings if "low" in str(f.severity).lower())

            # Notifications & Status bar
            self.status_changed.emit("Completed", f"Risk: {result.risk_level} ({sec_score:.1f}/100)")
            self._notifier.notify_scan_completed(sec_score, result.risk_level)

            # Show Completion Dialog
            dialog = ScanCompletionDialog(
                security_score=sec_score,
                risk_level=result.risk_level,
                execution_time=result.execution_time,
                critical_count=crit_count,
                high_count=high_count,
                medium_count=med_count,
                low_count=low_count,
                report_path=result.report_path,
                parent=self,
            )
            dialog.open_history_requested.connect(self.open_history_requested.emit)
            dialog.exec()

            # Emit scan completed for automatic dashboard/history/analytics/reports refresh
            self.scan_completed.emit(scan_res)

    def _populate_findings_table(self, findings: list) -> None:
        self._findings_table.setRowCount(len(findings))
        sev_colors = {
            "Critical": _T.danger,
            "High": _T.warning,
            "Medium": _T.info,
            "Low": _T.success,
        }

        for row, f in enumerate(findings):
            sev_item = QTableWidgetItem(f.severity)
            sev_color = sev_colors.get(f.severity, _T.text_primary)
            sev_item.setForeground(QColor(sev_color))
            sev_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self._findings_table.setItem(row, 0, sev_item)

            title_item = QTableWidgetItem(f.title)
            title_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self._findings_table.setItem(row, 1, title_item)

            cat_item = QTableWidgetItem(f.category)
            cat_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self._findings_table.setItem(row, 2, cat_item)

            desc_item = QTableWidgetItem(f.description)
            desc_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            desc_item.setToolTip(f.description)
            self._findings_table.setItem(row, 3, desc_item)

            rem_item = QTableWidgetItem(f.remediation)
            rem_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            rem_item.setToolTip(f.remediation)
            self._findings_table.setItem(row, 4, rem_item)

    # ── Helpers ──────────────────────────────────────────────────────

    @staticmethod
    def _make_kv_label(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(f"color: {_T.text_secondary}; font-size: 11px; font-weight: 600;")
        return lbl

    @staticmethod
    def _make_slider(label: str, minimum: int, maximum: int, default: int, grid: QGridLayout, row: int, fmt: callable) -> tuple[QSlider, QLabel]:
        name_lbl = QLabel(label)
        name_lbl.setStyleSheet(f"color: {_T.text_secondary}; font-size: 11px; font-weight: 600;")
        grid.addWidget(name_lbl, row, 0)

        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(minimum, maximum)
        slider.setValue(default)
        slider.setFixedHeight(22)
        grid.addWidget(slider, row, 1)

        val_lbl = QLabel(fmt(default))
        val_lbl.setStyleSheet(f"color: {_T.accent_light}; font-size: 12px; font-weight: 600;")
        val_lbl.setFixedWidth(45)
        val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        grid.addWidget(val_lbl, row, 2)

        return slider, val_lbl
