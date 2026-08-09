"""Dashboard card widgets for NeuroFence.

Contains reusable card components:
- StatCard           — single metric (icon + value + label)
- QuickScanCard      — model upload / drag-drop area
- RecentActivityCard — recent scan activity table (live from SQLite)
- ScanHighlightsCard — latest/best/worst scan highlights with Quick Compare
- InfoPanelCard      — right-side project & system information
"""

from __future__ import annotations

import logging

from PyQt6.QtCore import Qt, QMimeData, pyqtSignal
from PyQt6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDragMoveEvent, QDropEvent
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSpacerItem,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from config.settings import ThemeColors
from services.progress_tracker_service import ProgressState
from ui.styles import (
    ACTIVITY_STYLESHEET,
    CARD_STYLESHEET,
    INFO_PANEL_STYLESHEET,
    QUICK_SCAN_STYLESHEET,
)

_T = ThemeColors()
_log = logging.getLogger(__name__)

# Allowed model file extensions (kept in sync with ModelUploadService)
_ALLOWED_DROP_EXTENSIONS: frozenset[str] = frozenset({".safetensors", ".bin", ".pt"})


# ═══════════════════════════════════════════════════════════════════════════
#  Drag-and-Drop Zone Widget
# ═══════════════════════════════════════════════════════════════════════════


class _DropZone(QFrame):
    """Drag-and-drop target that accepts AI model files.

    Emits :attr:`file_dropped` with the absolute local file path whenever
    a valid model file (*.safetensors, *.bin, *.pt) is dropped.

    Visual feedback:
      - Default:  dashed border, muted icon + label.
      - Dragging over (valid):  accent glow border, highlight background.
      - Dragging over (invalid): danger border, warning label.

    All drag events are logged at DEBUG level for easy debugging.
    """

    file_dropped = pyqtSignal(str)  # Absolute local path of the dropped file

    # ── Stylesheet constants ─────────────────────────────────────────
    _STYLE_DEFAULT = (
        f"QFrame#DropZone {{"
        f"  border: 2px dashed {_T.border};"
        f"  border-radius: 10px;"
        f"  background-color: transparent;"
        f"}}"
    )
    _STYLE_HOVER_OK = (
        f"QFrame#DropZone {{"
        f"  border: 2px dashed {_T.accent};"
        f"  border-radius: 10px;"
        f"  background-color: rgba(59,130,246,0.10);"
        f"}}"
    )
    _STYLE_HOVER_BAD = (
        f"QFrame#DropZone {{"
        f"  border: 2px dashed {_T.danger};"
        f"  border-radius: 10px;"
        f"  background-color: rgba(239,68,68,0.08);"
        f"}}"
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setMinimumHeight(90)
        self.setAcceptDrops(True)  # CRITICAL: must be True for drag events to fire
        self.setStyleSheet(self._STYLE_DEFAULT)

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(4)

        self._icon = QLabel("📂")
        self._icon.setStyleSheet("font-size: 28px; background: transparent;")
        self._icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._icon)

        self._label = QLabel("Drag & Drop Model File Here")
        self._label.setObjectName("DropZoneText")
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._label)

    # ── Drag event overrides ─────────────────────────────────────────

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # type: ignore[override]
        """Accept the drag if it contains at least one valid model file URL."""
        _log.debug("[DropZone] dragEnterEvent — formats: %s", event.mimeData().formats())

        path = self._extract_first_path(event.mimeData())
        if path is not None and path.suffix.lower() in _ALLOWED_DROP_EXTENSIONS:
            _log.info("[DropZone] Drag accepted: %s", path)
            event.acceptProposedAction()
            self._set_hover_state(valid=True)
        else:
            _log.info("[DropZone] Drag rejected (unsupported type): %s", path)
            event.acceptProposedAction()  # Accept so we can show the bad-hover style
            self._set_hover_state(valid=False)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:  # type: ignore[override]
        """Keep accepting the drag while the cursor moves over the zone."""
        _log.debug("[DropZone] dragMoveEvent")
        path = self._extract_first_path(event.mimeData())
        if path is not None and path.suffix.lower() in _ALLOWED_DROP_EXTENSIONS:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:  # type: ignore[override]
        """Restore default appearance when the drag leaves."""
        _log.debug("[DropZone] dragLeaveEvent")
        self._reset_style()
        event.accept()

    def dropEvent(self, event: QDropEvent) -> None:  # type: ignore[override]
        """Process the drop: validate extension then emit file_dropped."""
        _log.debug("[DropZone] dropEvent")
        self._reset_style()

        path = self._extract_first_path(event.mimeData())
        if path is None:
            _log.warning("[DropZone] dropEvent: could not extract file path from MIME data")
            event.ignore()
            return

        _log.info("[DropZone] File dropped: %s (suffix=%s)", path, path.suffix)

        ext = path.suffix.lower()
        if ext not in _ALLOWED_DROP_EXTENSIONS:
            _log.warning("[DropZone] Invalid extension dropped: %s", ext)
            self._show_invalid_type_error(path)
            event.ignore()
            return

        event.acceptProposedAction()
        _log.info("[DropZone] Emitting file_dropped: %s", path)
        self.file_dropped.emit(str(path))

    # ── Private helpers ──────────────────────────────────────────────

    @staticmethod
    def _extract_first_path(mime: QMimeData):
        """Return the first local-file Path from MIME data, or None."""
        from pathlib import Path
        if mime.hasUrls():
            for url in mime.urls():
                _log.debug("[DropZone] URL in mime: %s (isLocalFile=%s)", url.toString(), url.isLocalFile())
                if url.isLocalFile():
                    return Path(url.toLocalFile())
        return None

    def _set_hover_state(self, *, valid: bool) -> None:
        """Apply visual highlight depending on whether the drag is valid."""
        if valid:
            self.setStyleSheet(self._STYLE_HOVER_OK)
            self._icon.setText("⬇️")
            self._label.setText("Release to upload model")
        else:
            self.setStyleSheet(self._STYLE_HOVER_BAD)
            self._icon.setText("⛔")
            self._label.setText("Unsupported file type")

    def _reset_style(self) -> None:
        """Restore the default (no drag) appearance."""
        self.setStyleSheet(self._STYLE_DEFAULT)
        self._icon.setText("📂")
        self._label.setText("Drag & Drop Model File Here")

    def _show_invalid_type_error(self, path) -> None:
        """Show a friendly error dialog for unsupported extensions."""
        from pathlib import Path
        path = Path(path)
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Icon.Critical)
        msg.setWindowTitle("Invalid File Type")
        msg.setText(f'Cannot upload "{path.name}"')
        msg.setInformativeText(
            f'The extension "{path.suffix.lower()}" is not supported.\n\n'
            f"NeuroFence only accepts:\n\n"
            f"    •  .safetensors\n"
            f"    •  .bin\n"
            f"    •  .pt\n\n"
            f"Please drag a valid model file."
        )
        msg.setStandardButtons(QMessageBox.StandardButton.Ok)
        msg.exec()


# ═══════════════════════════════════════════════════════════════════════════
#  Stat Card
# ═══════════════════════════════════════════════════════════════════════════


class StatCard(QFrame):
    """A compact statistics card with icon, numeric value, and label."""

    def __init__(
        self,
        icon: str,
        value: str,
        label: str,
        accent_color: str = _T.accent,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("StatCard")
        self.setStyleSheet(CARD_STYLESHEET)
        self.setMinimumHeight(110)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(4)

        # Icon row
        icon_row = QHBoxLayout()
        icon_label = QLabel(icon)
        icon_label.setObjectName("StatCardIcon")
        icon_label.setStyleSheet(f"color: {accent_color};")
        icon_row.addWidget(icon_label)
        icon_row.addItem(
            QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        )
        layout.addLayout(icon_row)

        layout.addSpacing(4)

        # Value
        self._val_label = QLabel(value)
        self._val_label.setObjectName("StatCardValue")
        layout.addWidget(self._val_label)

        # Label
        lbl = QLabel(label)
        lbl.setObjectName("StatCardLabel")
        layout.addWidget(lbl)

    def set_value(self, value: str) -> None:
        """Dynamically update the value displayed on the card."""
        self._val_label.setText(str(value))


# ═══════════════════════════════════════════════════════════════════════════
#  Quick Scan Card
# ═══════════════════════════════════════════════════════════════════════════


class QuickScanCard(QFrame):
    """Large card with upload button, drag-drop zone, Start Scan button, and Progress UI."""

    # Emitted when the upload button is clicked.
    upload_requested = pyqtSignal()
    # Emitted when a valid model file is dropped onto the drop zone.
    # Carries the absolute local file path as a str.
    file_dropped = pyqtSignal(str)
    # Emitted when the scan button is clicked (after a model is uploaded).
    scan_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("QuickScanCard")
        self.setStyleSheet(QUICK_SCAN_STYLESHEET)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)

        # Title
        title = QLabel("⚡  Quick Scan")
        title.setObjectName("QuickScanTitle")
        layout.addWidget(title)

        # Upload button (centred)
        self.upload_btn = QPushButton("📤  Upload Model")
        self.upload_btn.setObjectName("UploadBtn")
        self.upload_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.upload_btn.setFixedHeight(48)
        self.upload_btn.clicked.connect(self.upload_requested.emit)
        layout.addWidget(self.upload_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        # Drag & Drop zone — fully functional, event-driven widget
        self._drop_zone = _DropZone()
        self._drop_zone.file_dropped.connect(self.file_dropped.emit)  # re-emit upward
        layout.addWidget(self._drop_zone)

        # Supported formats row
        fmt_label = QLabel("Supported Formats:")
        fmt_label.setObjectName("FormatsLabel")
        layout.addWidget(fmt_label)

        fmt_row = QHBoxLayout()
        fmt_row.setSpacing(8)
        for ext in (".safetensors", ".bin", ".pt"):
            badge = QLabel(ext)
            badge.setObjectName("FormatBadge")
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            fmt_row.addWidget(badge)
        fmt_row.addItem(
            QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        )
        layout.addLayout(fmt_row)

        # Success label (hidden by default)
        self._success_label = QLabel("")
        self._success_label.setObjectName("SuccessLabel")
        self._success_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._success_label.hide()
        layout.addWidget(self._success_label)

        layout.addSpacing(4)

        # Start Scan button (disabled until upload)
        self.scan_btn = QPushButton("🚀  Start Scan")
        self.scan_btn.setObjectName("ScanBtn")
        self.scan_btn.setEnabled(False)
        self.scan_btn.setFixedHeight(44)
        self.scan_btn.clicked.connect(self.scan_requested.emit)
        layout.addWidget(self.scan_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        # ── Progress UI (Feature 5) ──
        self.progress_container = QFrame()
        self.progress_container.setObjectName("DashboardProgressContainer")
        self.progress_container.setStyleSheet(
            f"QFrame#DashboardProgressContainer {{"
            f"  background-color: {_T.bg_panel_alt};"
            f"  border: 1px solid {_T.border_light};"
            f"  border-radius: 8px;"
            f"  padding: 10px;"
            f"}}"
        )
        prog_lay = QVBoxLayout(self.progress_container)
        prog_lay.setContentsMargins(12, 10, 12, 10)
        prog_lay.setSpacing(8)

        stage_head_row = QHBoxLayout()
        self.lbl_stage = QLabel("Current Stage: Ready to initiate scan")
        self.lbl_stage.setStyleSheet(
            f"color: {_T.text_primary}; font-size: 12px; font-weight: 600;"
        )
        stage_head_row.addWidget(self.lbl_stage)

        stage_head_row.addItem(
            QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        )

        self.lbl_percentage = QLabel("0%")
        self.lbl_percentage.setStyleSheet(
            f"color: {_T.accent_light}; font-size: 13px; font-weight: 700;"
        )
        stage_head_row.addWidget(self.lbl_percentage)
        prog_lay.addLayout(stage_head_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("DashboardProgressBar")
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(18)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setStyleSheet(
            f"QProgressBar {{"
            f"  background-color: {_T.bg_dark};"
            f"  border: 1px solid {_T.border};"
            f"  border-radius: 6px;"
            f"}}"
            f"QProgressBar::chunk {{"
            f"  background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {_T.accent}, stop:1 {_T.info});"
            f"  border-radius: 5px;"
            f"}}"
        )
        prog_lay.addWidget(self.progress_bar)

        layout.addWidget(self.progress_container)

    # ── Public API ────────────────────────────────────────────────────

    def enable_scan_button(self) -> None:
        """Enable the Scan button after a valid model is uploaded."""
        self.scan_btn.setEnabled(True)
        self.scan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.scan_btn.setText("🚀  Start Scan")
        self.scan_btn.style().unpolish(self.scan_btn)
        self.scan_btn.style().polish(self.scan_btn)
        self.scan_btn.update()

    def disable_scan_button(self) -> None:
        """Disable the Scan button while a scan is actively running."""
        self.scan_btn.setEnabled(False)
        self.scan_btn.setCursor(Qt.CursorShape.ForbiddenCursor)
        self.scan_btn.style().unpolish(self.scan_btn)
        self.scan_btn.style().polish(self.scan_btn)
        self.scan_btn.update()

    def show_success(self, filename: str) -> None:
        """Display a success message below the format badges."""
        self._success_label.setText(f"✔ Model uploaded: {filename}")
        self._success_label.show()

    def show_model_loaded(self) -> None:
        """Update the label after a successful model load."""
        self._success_label.setText("✔ Model loaded & inspected successfully.")
        self._success_label.show()

    def update_progress_ui(self, state: ProgressState) -> None:
        """Update stage label, percentage label, and progress bar."""
        self.progress_bar.setValue(state.percentage_complete)
        self.lbl_stage.setText(f"Current Stage: {state.stage_name}")
        self.lbl_percentage.setText(f"{state.percentage_complete}%")

    def set_scanning_state(self, scanning: bool) -> None:
        """Update UI state during active scan pipeline execution."""
        if scanning:
            self.disable_scan_button()
            self.progress_bar.setValue(0)
            self.lbl_stage.setText("Current Stage: Preparing Scan...")
            self.lbl_percentage.setText("0%")
        else:
            self.enable_scan_button()


# ═══════════════════════════════════════════════════════════════════════════
#  Recent Activity Card
# ═══════════════════════════════════════════════════════════════════════════





class RecentActivityCard(QFrame):
    """Table card showing recent model scan activity loaded from SQLite."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ActivityCard")
        self.setStyleSheet(ACTIVITY_STYLESHEET)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        header_row = QHBoxLayout()
        title = QLabel("📋  Recent Scans")
        title.setObjectName("ActivityTitle")
        header_row.addWidget(title)

        header_row.addItem(QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum))
        layout.addLayout(header_row)

        self._table = QTableWidget()
        self._table.setColumnCount(4)
        self._table.setHorizontalHeaderLabels(["Time", "Model", "Status", "Score"])
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setShowGrid(False)
        self._table.setAlternatingRowColors(False)
        self._table.setMinimumHeight(180)

        h_header = self._table.horizontalHeader()
        h_header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        h_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        h_header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        h_header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)

        layout.addWidget(self._table)
        self.refresh_scans()

    def refresh_scans(self) -> None:
        """Fetch latest scans from database and update table rows."""
        from services.scan_history_service import ScanHistoryService
        from PyQt6.QtGui import QColor

        service = ScanHistoryService()
        scans = service.get_all_scans()[:5]  # Top 5 recent scans

        if not scans:
            # Show clean empty state — no fake data
            self._table.setRowCount(1)
            item = QTableWidgetItem("No scans yet — upload a model to begin")
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            item.setForeground(QColor(_T.text_muted))
            self._table.setItem(0, 0, item)
            self._table.setSpan(0, 0, 1, 4)
            return

        self._table.setRowCount(len(scans))
        risk_colors = {
            "Clean": _T.success,
            "Low Risk": _T.success,
            "Medium Risk": _T.warning,
            "High Risk": _T.danger,
            "Critical Risk": _T.danger,
        }

        for r_idx, scan in enumerate(scans):
            t_str = str(scan.get("scan_date", ""))[:16]
            m_str = str(scan.get("filename", "Unknown"))
            st_str = str(scan.get("overall_status", "Clean"))
            score = float(scan.get("security_score", 0.0))

            items = [
                QTableWidgetItem(t_str),
                QTableWidgetItem(m_str),
                QTableWidgetItem(st_str),
                QTableWidgetItem(f"{score:.1f}"),
            ]

            items[2].setForeground(QColor(risk_colors.get(st_str, _T.text_primary)))
            items[3].setForeground(QColor(_T.success if score >= 80 else (_T.warning if score >= 60 else _T.danger)))

            for c_idx, item in enumerate(items):
                item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                self._table.setItem(r_idx, c_idx, item)


# ═══════════════════════════════════════════════════════════════════════════
#  Scan Highlights & Quick Compare Card
# ═══════════════════════════════════════════════════════════════════════════


class ScanHighlightsCard(QFrame):
    """Card displaying Latest Scan, Best Scan, Worst Scan, and Quick Compare trigger."""

    quick_compare_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ActivityCard")
        self.setStyleSheet(ACTIVITY_STYLESHEET)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        title = QLabel("🏆  Scan Highlights & Quick Compare")
        title.setObjectName("ActivityTitle")
        layout.addWidget(title)

        grid = QGridLayout()
        grid.setSpacing(10)

        # Labels
        grid.addWidget(self._make_header("Metric"), 0, 0)
        grid.addWidget(self._make_header("Model"), 0, 1)
        grid.addWidget(self._make_header("Score"), 0, 2)

        self.latest_model = QLabel("—")
        self.latest_score = QLabel("—")
        self.best_model = QLabel("—")
        self.best_score = QLabel("—")
        self.worst_model = QLabel("—")
        self.worst_score = QLabel("—")

        grid.addWidget(QLabel("🕒 Latest Scan:"), 1, 0)
        grid.addWidget(self.latest_model, 1, 1)
        grid.addWidget(self.latest_score, 1, 2)

        grid.addWidget(QLabel("🌟 Best Scan:"), 2, 0)
        grid.addWidget(self.best_model, 2, 1)
        grid.addWidget(self.best_score, 2, 2)

        grid.addWidget(QLabel("⚠️ Worst Scan:"), 3, 0)
        grid.addWidget(self.worst_model, 3, 1)
        grid.addWidget(self.worst_score, 3, 2)

        layout.addLayout(grid)

        # Quick Compare Button
        self.compare_btn = QPushButton("⚔️  Quick Compare Scans")
        self.compare_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.compare_btn.setStyleSheet(f"background-color: {_T.accent}; color: #ffffff; border: none; border-radius: 8px; padding: 10px; font-weight: 700; margin-top: 6px;")
        self.compare_btn.clicked.connect(self.quick_compare_requested.emit)
        layout.addWidget(self.compare_btn)

        self.refresh_highlights()

    @staticmethod
    def _make_header(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(f"color: {_T.text_muted}; font-size: 11px; font-weight: 700; text-transform: uppercase;")
        return lbl

    def refresh_highlights(self, service=None) -> None:
        """Fetch scans and update Latest, Best, and Worst cards."""
        if service is None:
            from services.scan_history_service import ScanHistoryService
            service = ScanHistoryService()

        scans = service.get_all_scans()

        if not scans:
            self.latest_model.setText("No Scans")
            self.latest_score.setText("—")
            self.best_model.setText("No Scans")
            self.best_score.setText("—")
            self.worst_model.setText("No Scans")
            self.worst_score.setText("—")
            return

        # Latest scan (first item as get_all_scans orders newest first)
        latest = scans[0]
        self.latest_model.setText(str(latest.get("filename", "Unknown")))
        self.latest_score.setText(f"{float(latest.get('security_score', 0)):.1f}")
        self.latest_score.setStyleSheet(f"color: {_T.accent_light}; font-weight: 700;")

        # Best scan (highest score)
        best = max(scans, key=lambda s: float(s.get("security_score", 0)))
        best_score_val = float(best.get("security_score", 0))
        self.best_model.setText(str(best.get("filename", "Unknown")))
        self.best_score.setText(f"{best_score_val:.1f}")
        self.best_score.setStyleSheet(f"color: {_T.success}; font-weight: 700;")

        # Evaluate score variation across all scans
        scores = [float(s.get("security_score", 0.0)) for s in scans]
        min_score_val = min(scores)
        max_score_val = max(scores)

        if min_score_val == max_score_val:
            # All scans have identical scores (or only 1 scan exists)
            if len(scans) == 1:
                self.worst_model.setText("Single Scan Tested")
                self.worst_score.setText(f"{min_score_val:.1f} (Uniform)")
            else:
                self.worst_model.setText("All Scans Uniform")
                self.worst_score.setText(f"{min_score_val:.1f} (Identical)")
            self.worst_score.setStyleSheet(f"color: {_T.text_muted}; font-weight: 600;")
        else:
            # Score variance exists — display the actual worst scan (lowest score)
            worst = min(scans, key=lambda s: float(s.get("security_score", 0)))
            self.worst_model.setText(str(worst.get("filename", "Unknown")))
            self.worst_score.setText(f"{float(worst.get('security_score', 0)):.1f}")
            self.worst_score.setStyleSheet(f"color: {_T.danger}; font-weight: 700;")


# ═══════════════════════════════════════════════════════════════════════════
#  Info Panel (right side)
# ═══════════════════════════════════════════════════════════════════════════


class InfoPanelCard(QFrame):
    """Right-side panel showing project info, supported models, and system status."""

    PANEL_WIDTH = 260

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("InfoPanel")
        self.setStyleSheet(INFO_PANEL_STYLESHEET)
        self.setFixedWidth(self.PANEL_WIDTH)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)

        # ── Model Information (populated after upload) ──
        layout.addWidget(self._section_title("MODEL INFORMATION"))

        self._model_info_labels: dict[str, QLabel] = {}
        for key in (
            "Model Name",
            "Filename",
            "Extension",
            "Size",
            "Created",
            "Modified",
            "Path",
        ):
            row, val_label = self._model_info_row(key)
            self._model_info_labels[key] = val_label
            layout.addLayout(row)

        # SHA-256 gets its own monospace label
        sha_header = QLabel("SHA-256")
        sha_header.setObjectName("InfoKey")
        layout.addWidget(sha_header)

        self._sha_label = QLabel("—")
        self._sha_label.setObjectName("Sha256Value")
        self._sha_label.setWordWrap(True)
        layout.addWidget(self._sha_label)

        layout.addWidget(self._separator())

        # ── Model Inspection (populated after loading) ──
        layout.addWidget(self._section_title("MODEL INSPECTION"))

        self._inspection_labels: dict[str, QLabel] = {}
        for key in (
            "Model Loaded",
            "Architecture",
            "Tokenizer Loaded",
            "Device",
            "Model Status",
            "Layers",
            "Hidden Size",
            "Vocab Size",
            "Context Length",
            "Attention Heads",
            "Parameters",
            "Dtype",
        ):
            row, val_label = self._model_info_row(key)
            self._inspection_labels[key] = val_label
            layout.addLayout(row)

        layout.addWidget(self._separator())

        # ── Project Information ──
        layout.addWidget(self._section_title("PROJECT INFORMATION"))
        layout.addLayout(self._kv_row("Application", "NeuroFence AI Security"))
        layout.addLayout(self._kv_row("Version", "v1.0"))
        layout.addLayout(self._kv_row("License", "Research / Academic"))

        layout.addWidget(self._separator())

        # ── Supported Models ──
        layout.addWidget(self._section_title("SUPPORTED MODELS"))
        models_row = QHBoxLayout()
        models_row.setSpacing(6)
        for model_name in ("TinyLlama", "Gemma", "Phi", "Llama"):
            badge = QLabel(model_name)
            badge.setObjectName("ModelBadge")
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            models_row.addWidget(badge)
        layout.addLayout(models_row)

        layout.addWidget(self._separator())

        # ── System Status ──
        layout.addWidget(self._section_title("SYSTEM STATUS"))
        self._system_status_row_layout, self._system_status_label = self._status_row_with_ref(
            "System", "Ready", _T.success
        )
        layout.addLayout(self._system_status_row_layout)
        self._gpu_status_row_layout, self._gpu_status_label = self._status_row_with_ref(
            "GPU", "Not Connected", _T.text_muted
        )
        layout.addLayout(self._gpu_status_row_layout)
        self._last_scan_row_layout, self._last_scan_label = self._status_row_with_ref(
            "Last Scan", "Never", _T.text_muted
        )
        layout.addLayout(self._last_scan_row_layout)

        # Push remaining space down
        layout.addItem(
            QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)
        )

    # ── Public API ────────────────────────────────────────────────

    def update_last_scan_time(self, last_scan_str: str) -> None:
        """Update the Last Scan timestamp displayed in System Status."""
        if hasattr(self, "_last_scan_label"):
            self._last_scan_label.setText(str(last_scan_str))
            if str(last_scan_str) != "Never":
                self._last_scan_label.setStyleSheet(f"color: {_T.text_primary};")

    def update_model_info(self, record) -> None:
        """Populate the MODEL INFORMATION section from a ModelRecord."""
        from utils.file_metadata import _humanize_size, _derive_model_name

        self._model_info_labels["Model Name"].setText(
            _derive_model_name(record.filename)
        )
        self._model_info_labels["Filename"].setText(record.filename)
        self._model_info_labels["Extension"].setText(record.extension)
        self._model_info_labels["Size"].setText(_humanize_size(record.size))
        self._model_info_labels["Created"].setText(record.created_at)
        self._model_info_labels["Modified"].setText(record.modified_at)
        self._model_info_labels["Path"].setText(record.filepath)
        self._model_info_labels["Path"].setToolTip(record.filepath)

        self._sha_label.setText(record.sha256)
        self._sha_label.setToolTip(record.sha256)

    def update_inspection_info(self, result) -> None:
        """Populate the MODEL INSPECTION section from a ModelInspectionResult."""
        import logging
        logger = logging.getLogger(__name__)
        logger.info("[ModelInfoCard] Updating MODEL INSPECTION labels with result: %s", result)

        yes_style = f"color: {_T.success}; font-size: 11px; font-weight: 600;"
        no_style = f"color: {_T.danger}; font-size: 11px; font-weight: 600;"

        # Model Loaded
        lbl = self._inspection_labels["Model Loaded"]
        lbl.setText("YES" if result.model_loaded else "NO")
        lbl.setStyleSheet(yes_style if result.model_loaded else no_style)

        # Architecture
        self._inspection_labels["Architecture"].setText(result.architecture)

        # Tokenizer Loaded
        lbl = self._inspection_labels["Tokenizer Loaded"]
        lbl.setText("YES" if result.tokenizer_loaded else "NO")
        lbl.setStyleSheet(yes_style if result.tokenizer_loaded else no_style)

        # Device
        self._inspection_labels["Device"].setText(result.device)

        # Model Status
        status_lbl = self._inspection_labels["Model Status"]
        status_lbl.setText("Ready" if result.model_loaded else "Not Loaded")
        status_lbl.setStyleSheet(yes_style if result.model_loaded else no_style)

        # Numeric fields
        self._inspection_labels["Layers"].setText(str(result.layers))
        self._inspection_labels["Hidden Size"].setText(f"{result.hidden_size:,}")
        self._inspection_labels["Vocab Size"].setText(f"{result.vocab_size:,}")
        self._inspection_labels["Context Length"].setText(f"{result.context_length:,}")
        self._inspection_labels["Attention Heads"].setText(str(result.attention_heads))

        # Parameter count
        if result.parameter_count is not None:
            param_str = self._humanize_params(result.parameter_count)
            self._inspection_labels["Parameters"].setText(param_str)
        else:
            self._inspection_labels["Parameters"].setText("—")

        # Dtype
        self._inspection_labels["Dtype"].setText(result.dtype)

        # Update system status section
        self._gpu_status_label.setText(result.device)
        if result.device in ("CUDA", "MPS"):
            self._gpu_status_label.setStyleSheet(f"color: {_T.success}; font-size: 12px; font-weight: 500;")

        logger.info("[ModelInfoCard] Successfully updated all Model Inspection QLabels.")

    @staticmethod
    def _humanize_params(count: int) -> str:
        """Convert a parameter count to a human-readable string."""
        if count >= 1_000_000_000:
            return f"{count / 1_000_000_000:.2f}B"
        if count >= 1_000_000:
            return f"{count / 1_000_000:.2f}M"
        if count >= 1_000:
            return f"{count / 1_000:.1f}K"
        return str(count)

    # ── Helper builders ────────────────────────────────────────────

    @staticmethod
    def _section_title(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("InfoSectionTitle")
        return lbl

    @staticmethod
    def _kv_row(key: str, value: str) -> QHBoxLayout:
        row = QHBoxLayout()
        k = QLabel(key)
        k.setObjectName("InfoKey")
        v = QLabel(value)
        v.setObjectName("InfoValue")
        v.setAlignment(Qt.AlignmentFlag.AlignRight)
        row.addWidget(k)
        row.addItem(
            QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        )
        row.addWidget(v)
        return row

    @staticmethod
    def _model_info_row(key: str) -> tuple[QHBoxLayout, QLabel]:
        """Build a key-value row and return both the layout and the value label."""
        row = QHBoxLayout()
        k = QLabel(key)
        k.setObjectName("InfoKey")
        v = QLabel("—")
        v.setObjectName("ModelInfoValue")
        v.setAlignment(Qt.AlignmentFlag.AlignRight)
        v.setWordWrap(True)
        row.addWidget(k)
        row.addItem(
            QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        )
        row.addWidget(v)
        return row, v

    @staticmethod
    def _status_row(key: str, value: str, color: str) -> QHBoxLayout:
        row = QHBoxLayout()
        k = QLabel(key)
        k.setObjectName("InfoKey")
        dot = QLabel("●")
        dot.setStyleSheet(f"color: {color}; font-size: 8px;")
        v = QLabel(value)
        v.setObjectName("InfoValue")
        v.setStyleSheet(f"color: {color};")
        row.addWidget(k)
        row.addItem(
            QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        )
        row.addWidget(dot)
        row.addSpacing(4)
        row.addWidget(v)
        return row

    @staticmethod
    def _status_row_with_ref(
        key: str, value: str, color: str
    ) -> tuple[QHBoxLayout, QLabel]:
        """Like _status_row but also returns a reference to the value label."""
        row = QHBoxLayout()
        k = QLabel(key)
        k.setObjectName("InfoKey")
        dot = QLabel("●")
        dot.setStyleSheet(f"color: {color}; font-size: 8px;")
        v = QLabel(value)
        v.setObjectName("InfoValue")
        v.setStyleSheet(f"color: {color};")
        row.addWidget(k)
        row.addItem(
            QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        )
        row.addWidget(dot)
        row.addSpacing(4)
        row.addWidget(v)
        return row, v

    @staticmethod
    def _separator() -> QFrame:
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {_T.border};")
        sep.setFixedHeight(1)
        return sep

