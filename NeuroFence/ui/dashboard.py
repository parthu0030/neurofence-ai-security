"""Main dashboard compositor for NeuroFence.

Assembles the sidebar, header, stat cards, quick-scan panel,
recent-activity table, right-side info panel, bottom status bar,
the Prompt Engine panel, and the Activation Tracking panel — all
navigable via the sidebar using a ``QStackedWidget``.
"""

from __future__ import annotations

import logging
from datetime import datetime

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QSpacerItem,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config.settings import ThemeColors
from database.models import ModelRecord
from services.scan_history_service import ScanHistoryService
from services.scan_notification_service import ScanNotificationService
from ui.activation_panel import ActivationPanel
from ui.analytics_page import AnalyticsPage
from ui.cards import InfoPanelCard, QuickScanCard, RecentActivityCard, ScanHighlightsCard, StatCard
from ui.comparison_page import ComparisonPage
from ui.header import HeaderWidget
from ui.history_page import ScanHistoryPage
from ui.notification_manager import NotificationManager
from ui.prompt_panel import PromptPanel
from ui.reports_page import ReportsPage
from ui.scanner_page import ModelScannerPage
from ui.settings_page import SettingsPage
from ui.sidebar import SidebarWidget
from ui.statusbar import StatusBarWidget

log = logging.getLogger(__name__)
_T = ThemeColors()


# ═══════════════════════════════════════════════════════════════════════════
#  Background Dashboard Scan Worker Thread
# ═══════════════════════════════════════════════════════════════════════════


class DashboardScanWorker(QThread):
    """Executes ScanEngineService in background for Dashboard Quick Scan."""

    progress_updated = pyqtSignal(object)  # ProgressState
    finished = pyqtSignal(object)          # ScanEngineResult

    def __init__(
        self,
        model=None,
        tokenizer=None,
        model_record: ModelRecord | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._model = model
        self._tokenizer = tokenizer
        self._model_record = model_record

    def run(self) -> None:
        try:
            from services.scan_engine_service import ScanEngineService
            engine = ScanEngineService()
            result = engine.run_orchestrated_scan(
                model=self._model,
                tokenizer=self._tokenizer,
                model_record=self._model_record,
                progress_callback=self.progress_updated.emit,
            )
            self.finished.emit(result)
        except Exception as exc:
            log.exception("DashboardScanWorker unhandled exception.")
            from services.scan_engine_service import ScanEngineResult
            self.finished.emit(ScanEngineResult(is_failed=True, error_message=str(exc)))


class DashboardWindow(QWidget):
    """Top-level widget compositing every dashboard component.

    This widget is set as the ``centralWidget`` of the ``QMainWindow``
    in ``app.py``.  It owns the sidebar, header, content area, and
    status bar and wires them together with layout managers.

    A ``QStackedWidget`` is used so the sidebar can swap between the
    main dashboard overview, Prompt Engine, Activation Tracking, Scan History,
    Multi-Scan Comparison, Model Scanner, Analytics, Reports, and Settings pages.
    """

    # Map sidebar page_key → QStackedWidget index
    _PAGE_INDEX: dict[str, int] = {
        "dashboard": 0,
        "prompt_engine": 1,
        "activations": 2,
        "history": 3,
        "comparison": 4,
        "reports": 5,
        "scanner": 6,
        "analytics": 7,
        "settings": 8,
    }

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        # Activation tracker — initialised when a model is loaded
        self._activation_tracker = None

        # Shared database manager — avoid re-instantiation per call
        from database.database import DatabaseManager
        self._db = DatabaseManager()

        self._notifier = ScanNotificationService.get_instance()
        self._history_service = ScanHistoryService(self._db)

        self._build_ui()
        self._connect_signals()
        self._update_stat_cards()

    # ── Layout construction ────────────────────────────────────────

    def _build_ui(self) -> None:
        # Root layout — sidebar | right column
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Sidebar ──
        self.sidebar = SidebarWidget()
        root.addWidget(self.sidebar)

        # ── Right column: header + stacked content + status bar ──
        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(0)

        # Header
        self.header = HeaderWidget()
        right_col.addWidget(self.header)

        # ── Stacked content area ──
        self._stack = QStackedWidget()

        # Page 0 — Dashboard overview (wrapped in a scroll area)
        dash_scroll = QScrollArea()
        dash_scroll.setWidgetResizable(True)
        dash_scroll.setFrameShape(QFrame.Shape.NoFrame)
        dash_scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
        )
        dash_scroll.setWidget(self._build_content_area())
        self._stack.addWidget(dash_scroll)  # index 0

        # Page 1 — Prompt Engine
        self.prompt_panel = PromptPanel()
        self._stack.addWidget(self.prompt_panel)  # index 1

        # Page 2 — Activation Tracking
        self.activation_panel = ActivationPanel()
        self._stack.addWidget(self.activation_panel)  # index 2

        # Page 3 — Scan History
        self.history_page = ScanHistoryPage()
        self._stack.addWidget(self.history_page)  # index 3

        # Page 4 — Multi-Scan Comparison
        self.comparison_page = ComparisonPage()
        self._stack.addWidget(self.comparison_page)  # index 4

        # Page 5 — Reports
        self.reports_page = ReportsPage()
        self._stack.addWidget(self.reports_page)  # index 5

        # Page 6 — Model Scanner
        self.scanner_page = ModelScannerPage()
        self._stack.addWidget(self.scanner_page)  # index 6

        # Page 7 — Analytics
        self.analytics_page = AnalyticsPage()
        self._stack.addWidget(self.analytics_page)  # index 7

        # Page 8 — Settings
        self.settings_page = SettingsPage()
        self._stack.addWidget(self.settings_page)  # index 8

        right_col.addWidget(self._stack, stretch=1)

        # Status bar
        self.status_bar = StatusBarWidget()
        right_col.addWidget(self.status_bar)

        root.addLayout(right_col, stretch=1)

        # Notification Toast Overlay Manager
        self.notification_manager = NotificationManager(self)
        self.notification_manager.raise_()

    def resizeEvent(self, event) -> None:
        """Keep notification overlay anchored top-right on resize."""
        super().resizeEvent(event)
        if hasattr(self, "notification_manager"):
            self.notification_manager.setGeometry(
                self.width() - 440, 20, 420, self.height() - 40
            )


    # ── Content area (dashboard overview) ──────────────────────────

    def _build_content_area(self) -> QWidget:
        """Construct the main content body inside the scroll area."""
        container = QWidget()
        container.setStyleSheet(f"background-color: {_T.bg_dark};")

        outer = QHBoxLayout(container)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(20)

        # ── Centre column (stat cards + quick scan + activity + highlights) ──
        centre = QVBoxLayout()
        centre.setSpacing(20)

        # Stat cards row
        centre.addLayout(self._build_stat_cards())

        # Quick scan + Activity side-by-side
        mid_row = QHBoxLayout()
        mid_row.setSpacing(20)

        self.quick_scan = QuickScanCard()
        self.quick_scan.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        mid_row.addWidget(self.quick_scan, stretch=1)

        self.activity = RecentActivityCard()
        self.activity.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        mid_row.addWidget(self.activity, stretch=1)

        centre.addLayout(mid_row)

        # Scan Highlights & Quick Compare section
        self.highlights_card = ScanHighlightsCard()
        centre.addWidget(self.highlights_card)

        # Stretch remaining vertical space
        centre.addItem(
            QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)
        )

        outer.addLayout(centre, stretch=1)

        # ── Right info panel ──
        self.info_panel = InfoPanelCard()
        outer.addWidget(self.info_panel)

        return container

    # ── Signal wiring ──────────────────────────────────────────────

    def _connect_signals(self) -> None:
        """Wire child-widget signals to the upload and scan handlers."""
        self.quick_scan.upload_requested.connect(self._handle_upload)
        self.quick_scan.file_dropped.connect(self._handle_drop)  # Drag & Drop path
        self.quick_scan.scan_requested.connect(self._handle_scan)
        self.sidebar.page_changed.connect(self._on_page_changed)

        # Prompt execution → activation tracking pipeline
        self.prompt_panel.prompt_executed.connect(self._on_prompt_executed)

        # Scanner pipeline → Dashboard synchronization & status bar
        self.scanner_page.scan_completed.connect(self._on_scan_completed)
        self.scanner_page.open_history_requested.connect(self._on_open_history_nav_requested)
        self.scanner_page.status_changed.connect(self._on_scanner_status_changed)

        # Scan History → Multi-Scan Comparison pipeline
        self.history_page.compare_requested.connect(self._on_compare_scans_requested)

        # Dashboard Highlights Quick Compare trigger
        self.highlights_card.quick_compare_requested.connect(self._on_quick_compare_clicked)

    def _on_scanner_status_changed(self, state: str, details: str) -> None:
        """Update bottom status bar from ModelScannerPage events."""
        self.status_bar.set_status_state(state, details)

    def _on_open_history_nav_requested(self) -> None:
        """Switch navigation stack to history page."""
        self._stack.setCurrentIndex(self._PAGE_INDEX["history"])
        self.sidebar._on_nav_click("history")
        self.history_page.refresh_data()

    # ── Navigation handlers ────────────────────────────────────────

    def _on_page_changed(self, page_key: str) -> None:
        """Switch the stacked widget to the requested page and refresh data."""
        index = self._PAGE_INDEX.get(page_key)
        if index is not None:
            self._stack.setCurrentIndex(index)

            # Refresh dynamic page contents
            if page_key == "history":
                self.history_page.refresh_data()
            elif page_key == "comparison":
                self.comparison_page.refresh_scans_list()
            elif page_key == "reports":
                self.reports_page.refresh_data()
            elif page_key == "analytics":
                self.analytics_page.refresh_data()
            elif page_key == "scanner":
                if hasattr(self, "_loaded_model") and self._loaded_model is not None:
                    self.scanner_page.set_model(
                        self._loaded_model,
                        self._loaded_tokenizer,
                        getattr(self, "_latest_record", None),
                        getattr(self, "_latest_inspection_result", None),
                    )
            elif page_key == "dashboard":
                self.activity.refresh_scans()
                self.highlights_card.refresh_highlights()
                self._update_stat_cards()

    def _on_compare_scans_requested(self, scan_id_a: int, scan_id_b: int) -> None:
        """Switch to Comparison page and load specified scan comparison."""
        self._stack.setCurrentIndex(self._PAGE_INDEX["comparison"])
        self.sidebar._on_nav_click("comparison")
        self.comparison_page.load_comparison(scan_id_a, scan_id_b)

    def _on_quick_compare_clicked(self) -> None:
        """Navigate to comparison page from dashboard Quick Compare button."""
        self._stack.setCurrentIndex(self._PAGE_INDEX["comparison"])
        self.sidebar._on_nav_click("comparison")
        self.comparison_page.refresh_scans_list()

    # ── Scan Synchronization ───────────────────────────────────────

    def _on_scan_completed(self, scan_result) -> None:
        """Automatically synchronize status across all UI components after a scan."""
        # 1. Update status bar
        self.status_bar.set_status_state(
            "Completed", f"Risk: {scan_result.risk_level} ({scan_result.overall_risk_score:.1f}%)"
        )

        # 2. Update dashboard stat cards
        self._update_stat_cards()

        # 3. Refresh dynamic pages automatically
        self.activity.refresh_scans()
        self.highlights_card.refresh_highlights()
        self.history_page.refresh_data()
        self.analytics_page.refresh_data()
        self.reports_page.refresh_data()

    # ── Upload handler ─────────────────────────────────────────────

    def _handle_upload(self) -> None:
        """Orchestrate the model upload pipeline (Upload button path — shows file dialog)."""
        from services.model_upload_service import ModelUploadService

        service = ModelUploadService()
        record = service.process_upload(parent=self)

        if record is None:
            # User cancelled the dialog or file was invalid
            return

        self._post_upload_pipeline(record)

    def _handle_drop(self, path_str: str) -> None:
        """Orchestrate the model upload pipeline (Drag & Drop path — no file dialog)."""
        import logging as _logging
        from pathlib import Path
        from services.model_upload_service import ModelUploadService

        _logging.getLogger(__name__).info(
            "[Dashboard] _handle_drop received path: %s", path_str
        )

        service = ModelUploadService()
        record = service.process_upload_from_path(Path(path_str), parent=self)

        if record is None:
            # Invalid extension — error dialog already shown by the service
            return

        self._post_upload_pipeline(record)

    def _post_upload_pipeline(self, record) -> None:
        """Common UI update steps after any successful model upload.

        Called by both :meth:`_handle_upload` (button) and
        :meth:`_handle_drop` (drag-and-drop) to guarantee a single
        consistent upload pipeline.
        """
        # Stash the latest record for the scan handler
        self._latest_record = record

        # Update the right-side info panel with model metadata
        self.info_panel.update_model_info(record)

        # Enable the Scan button and show a success message
        self.quick_scan.enable_scan_button()
        self.quick_scan.show_success(record.filename)

        # Status bar update & Trigger Toast Notification
        self.status_bar.set_status_state("Ready", f"Model '{record.filename}' uploaded")
        self._notifier.notify_model_uploaded(record.filename)

        # Trigger model loading & inspection dialog
        log.info("[Dashboard] Launching LoadingDialog for model record: %s", record.filename)
        from ui.loading_dialog import LoadingDialog

        dialog = LoadingDialog(record=record, parent=self)
        dialog.model_loaded.connect(self._on_model_loaded)
        dialog.exec()
        log.info("[Dashboard] LoadingDialog closed after processing %s", record.filename)

    # ── Scan handler ───────────────────────────────────────────────

    def _handle_scan(self) -> None:
        """Orchestrate the full backend security scan pipeline and track progress."""
        record = getattr(self, "_latest_record", None)
        if record is None:
            record = self._db.get_latest_model()

        if record is None:
            QMessageBox.warning(
                self,
                "No Model",
                "Please upload a model file before scanning.",
            )
            return

        # Disable button & set initial progress UI state
        self.quick_scan.set_scanning_state(True)
        self.status_bar.set_status_state("Scanning...", record.filename)
        self._notifier.notify_scan_started(record.filename)

        model = getattr(self, "_loaded_model", None)
        tokenizer = getattr(self, "_loaded_tokenizer", None)

        self._dashboard_worker = DashboardScanWorker(
            model=model,
            tokenizer=tokenizer,
            model_record=record,
            parent=self,
        )
        self._dashboard_worker.progress_updated.connect(self._on_dashboard_progress_updated)
        self._dashboard_worker.finished.connect(self._on_dashboard_scan_finished)
        self._dashboard_worker.start()

    def _on_dashboard_progress_updated(self, state) -> None:
        self.quick_scan.update_progress_ui(state)
        if state.stage_id == "SAVE":
            self.status_bar.set_status_state("Saving...", "Writing SQLite record")

    def _on_dashboard_scan_finished(self, result) -> None:
        """Handle dashboard scan pipeline completion."""
        self.quick_scan.set_scanning_state(False)

        if getattr(result, "is_failed", False):
            err_msg = getattr(result, "error_message", "Unknown error")
            self.status_bar.set_status_state("Failed", err_msg)
            self._notifier.notify_scan_failed("Quick Scan", err_msg)
        else:
            sec_score = getattr(result, "security_score", 100.0)
            risk_lvl = getattr(result, "risk_level", "Clean")
            self.status_bar.set_status_state("Completed", f"Risk: {risk_lvl} ({sec_score:.1f}/100)")
            self._notifier.notify_scan_completed(sec_score, risk_lvl)

        # Automatic Refresh across all pages
        self._update_stat_cards()
        self.activity.refresh_scans()
        self.highlights_card.refresh_highlights()
        self.history_page.refresh_data()
        self.analytics_page.refresh_data()
        self.reports_page.refresh_data()

    def _on_model_loaded(self, result) -> None:
        """Handle a successful model load — update all UI panels."""
        log.info("[Dashboard] _on_model_loaded received ModelInspectionResult: arch=%s, layers=%s, device=%s",
                 result.architecture, result.layers, result.device)
        self._loaded_model = result.model_ref
        self._loaded_tokenizer = result.tokenizer_ref
        self._latest_inspection_result = result

        # Update the inspection section in the info panel
        self.info_panel.update_inspection_info(result)
        log.info("[Dashboard] Updated info_panel with inspection result.")

        # Update the quick scan card
        self.quick_scan.show_model_loaded()

        # Flash status bar update
        self.status_bar.set_status_state("Ready", f"Model '{result.model_name}' loaded")

        # Provide the model and tokenizer to the prompt panel
        model_id = getattr(self._latest_record, "id", 0) or 0
        self.prompt_panel.set_model(
            model=result.model_ref,
            tokenizer=result.tokenizer_ref,
            model_id=model_id,
        )

        # Provide model to Model Scanner page
        self.scanner_page.set_model(
            model=result.model_ref,
            tokenizer=result.tokenizer_ref,
            model_record=getattr(self, "_latest_record", None),
            inspection_result=result,
        )

        # ── Register activation hooks ────────────────────────────────
        self._setup_activation_tracker(result.model_ref)

    # ── Activation tracking ────────────────────────────────────────

    def _setup_activation_tracker(self, model) -> None:
        """Create the activation tracker and register hooks on the model."""
        from services.activation_tracker_service import ActivationTrackerService

        # Remove old hooks if re-loading
        if self._activation_tracker is not None:
            self._activation_tracker.remove_hooks()

        self._activation_tracker = ActivationTrackerService()
        success = self._activation_tracker.register_hooks(model)

        if success:
            log.info(
                "ActivationTrackerService registered hooks on %d layers.",
                self._activation_tracker.layer_count,
            )
            self.activation_panel.set_tracker(self._activation_tracker)

    def _on_prompt_executed(self, result) -> None:
        """Forward prompt execution results to the Activation Tracking panel."""
        if self._activation_tracker is not None:
            summary = self._activation_tracker.process_activations()
            self.activation_panel.update_activations(summary, result.response)

    # ── Stat Cards Helper ──────────────────────────────────────────

    def _build_stat_cards(self) -> QHBoxLayout:
        cards_layout = QHBoxLayout()
        cards_layout.setSpacing(16)

        self.card_total_scans = StatCard(
            icon="🔍",
            value="0",
            label="TOTAL SCANS",
            accent_color=_T.accent,
        )
        cards_layout.addWidget(self.card_total_scans)

        self.card_sec_score = StatCard(
            icon="🛡️",
            value="100",
            label="SECURITY SCORE",
            accent_color=_T.success,
        )
        cards_layout.addWidget(self.card_sec_score)

        self.card_threats = StatCard(
            icon="⚠️",
            value="0",
            label="THREATS DETECTED",
            accent_color=_T.warning,
        )
        cards_layout.addWidget(self.card_threats)

        self.card_active_model = StatCard(
            icon="🧠",
            value="None",
            label="ACTIVE MODEL",
            accent_color=_T.info,
        )
        cards_layout.addWidget(self.card_active_model)

        return cards_layout

    def _update_stat_cards(self) -> None:
        """Fetch summary stats from database and refresh stat cards."""
        try:
            scans = self._history_service.get_all_scans()
            metrics = self._history_service.get_scan_metrics(scans)

            self.card_total_scans.set_value(str(metrics.total_scans))
            self.card_sec_score.set_value(f"{metrics.average_security_score:.0f}")

            threats_count = sum(
                int(s.get("critical_count", 0)) + int(s.get("high_count", 0))
                for s in scans
            )
            self.card_threats.set_value(str(threats_count))

            latest_model = self._db.get_latest_model()
            if latest_model:
                self.card_active_model.set_value(latest_model.filename)
            else:
                self.card_active_model.set_value("None")

            if scans:
                latest_scan_date = str(scans[0].get("scan_date", "Never"))[:16]
                self.info_panel.update_last_scan_time(latest_scan_date)
            else:
                self.info_panel.update_last_scan_time("Never")
        except Exception:
            log.exception("Failed to update dashboard stat cards from database.")
