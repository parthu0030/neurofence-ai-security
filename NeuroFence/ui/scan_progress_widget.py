"""Scan Progress Widget for NeuroFence AI Security.

Renders an animated progress bar, percentage indicator, stage title, elapsed time,
estimated remaining time, and an interactive Cancel Scan action button.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal, pyqtSlot
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSpacerItem,
    QVBoxLayout,
    QWidget,
)

from config.settings import ThemeColors
from services.progress_tracker import ProgressState, ProgressTracker

_T = ThemeColors()


class ScanProgressWidget(QWidget):
    """Animated progress bar and live telemetry widget.

    Signals:
        cancel_requested: Emitted when the user clicks the 'Cancel Scan' button.
    """

    cancel_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # Header row: Stage label & timer indicators
        head_row = QHBoxLayout()
        head_row.setSpacing(12)

        self.lbl_stage = QLabel("Current Stage: Ready to initiate security scan")
        self.lbl_stage.setStyleSheet(
            f"color: {_T.text_primary}; font-size: 13px; font-weight: 600;"
        )
        head_row.addWidget(self.lbl_stage)

        head_row.addItem(QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum))

        # Elapsed & Remaining Time labels
        timer_box = QHBoxLayout()
        timer_box.setSpacing(16)

        self.lbl_elapsed = QLabel("⏱️ Elapsed: 00:00")
        self.lbl_elapsed.setStyleSheet(
            f"color: {_T.text_muted}; font-size: 11px; font-weight: 500;"
        )
        timer_box.addWidget(self.lbl_elapsed)

        self.lbl_remaining = QLabel("⏳ Remaining: --:--")
        self.lbl_remaining.setStyleSheet(
            f"color: {_T.accent_light}; font-size: 11px; font-weight: 600;"
        )
        timer_box.addWidget(self.lbl_remaining)

        head_row.addLayout(timer_box)
        layout.addLayout(head_row)

        # Progress bar row with % readout & Cancel button
        prog_row = QHBoxLayout()
        prog_row.setSpacing(12)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("ScanProgressBar")
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(24)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFormat("%p%")
        self.progress_bar.setStyleSheet(
            f"QProgressBar {{"
            f"  background-color: {_T.bg_panel_alt};"
            f"  border: 1px solid {_T.border};"
            f"  border-radius: 6px;"
            f"  text-align: center;"
            f"  color: {_T.text_primary};"
            f"  font-weight: bold;"
            f"  font-size: 11px;"
            f"}}"
            f"QProgressBar::chunk {{"
            f"  background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {_T.accent}, stop:1 {_T.info});"
            f"  border-radius: 5px;"
            f"}}"
        )
        prog_row.addWidget(self.progress_bar, stretch=1)

        self.btn_cancel = QPushButton("⏹️ Cancel Scan")
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.setFixedHeight(26)
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.setStyleSheet(
            f"QPushButton {{"
            f"  background-color: rgba(239, 68, 68, 0.15);"
            f"  color: {_T.danger};"
            f"  border: 1px solid {_T.danger};"
            f"  border-radius: 6px;"
            f"  padding: 2px 12px;"
            f"  font-weight: 600;"
            f"  font-size: 11px;"
            f"}}"
            f"QPushButton:hover {{"
            f"  background-color: {_T.danger};"
            f"  color: #ffffff;"
            f"}}"
            f"QPushButton:disabled {{"
            f"  background-color: transparent;"
            f"  color: {_T.text_muted};"
            f"  border-color: {_T.border_light};"
            f"}}"
        )
        self.btn_cancel.clicked.connect(self.cancel_requested.emit)
        prog_row.addWidget(self.btn_cancel)

        layout.addLayout(prog_row)

    @pyqtSlot(object)
    def update_progress(self, state: ProgressState) -> None:
        """Update progress bar percentage, stage description, and time readouts."""
        self.progress_bar.setValue(state.percentage_complete)
        self.lbl_stage.setText(f"Current Stage: {state.stage_name}")

        el_str = ProgressTracker.format_time(state.elapsed_seconds)
        self.lbl_elapsed.setText(f"⏱️ Elapsed: {el_str}")

        if state.estimated_remaining_seconds > 0 and state.percentage_complete < 100:
            rem_str = ProgressTracker.format_time(state.estimated_remaining_seconds)
            self.lbl_remaining.setText(f"⏳ Est. Remaining: {rem_str}")
        else:
            self.lbl_remaining.setText("⏳ Est. Remaining: 00:00" if state.percentage_complete >= 100 else "⏳ Remaining: --:--")

        if state.is_cancelled:
            self.lbl_stage.setText("Current Stage: Scan Cancelled")
            self.btn_cancel.setEnabled(False)
        elif state.is_failed:
            self.lbl_stage.setText(f"Current Stage: Scan Failed ({state.error_message or 'Error'})")
            self.btn_cancel.setEnabled(False)

    def set_scanning_state(self, scanning: bool) -> None:
        """Enable or disable active scan controls."""
        self.btn_cancel.setEnabled(scanning)
        if scanning:
            self.progress_bar.setValue(0)
            self.lbl_elapsed.setText("⏱️ Elapsed: 00:00")
            self.lbl_remaining.setText("⏳ Remaining: Calculating...")

    def reset(self) -> None:
        """Reset progress UI to default state."""
        self.progress_bar.setValue(0)
        self.lbl_stage.setText("Current Stage: Ready to initiate security scan")
        self.lbl_elapsed.setText("⏱️ Elapsed: 00:00")
        self.lbl_remaining.setText("⏳ Remaining: --:--")
        self.btn_cancel.setEnabled(False)
