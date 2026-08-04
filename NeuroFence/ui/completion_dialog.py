"""Scan Completion Dialog for NeuroFence AI Security.

Renders a professional modal popup upon scan finish detailing:
- Scan Duration
- Security Score
- Overall Status
- Critical Findings count
- High Findings count
- Medium Findings count
- Low Findings count
And quick action buttons to open generated PDF reports, navigate to Scan History, or close.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from config.settings import ThemeColors

_T = ThemeColors()


class ScanCompletionDialog(QDialog):
    """Modal completion summary dialog shown after a scan finishes.

    Signals:
        open_history_requested: Emitted when user clicks 'Open Scan History'.
        open_report_requested: Emitted when user clicks 'Open Report'.
    """

    open_history_requested = pyqtSignal()
    open_report_requested = pyqtSignal(str)

    def __init__(
        self,
        security_score: float,
        risk_level: str,
        execution_time: float,
        critical_count: int = 0,
        high_count: int = 0,
        medium_count: int = 0,
        low_count: int = 0,
        report_path: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Scan Complete — NeuroFence Security Analysis")
        self.setMinimumWidth(540)
        self.setModal(True)
        self.setStyleSheet(f"background-color: {_T.bg_panel}; color: {_T.text_primary};")

        self._security_score = security_score
        self._risk_level = risk_level
        self._execution_time = execution_time
        self._critical_count = critical_count
        self._high_count = high_count
        self._medium_count = medium_count
        self._low_count = low_count
        self._report_path = report_path

        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(20)

        # Title / Banner Header
        header_box = QHBoxLayout()
        header_box.setSpacing(14)

        icon_lbl = QLabel("🎉" if self._security_score >= 80 else "🛡️")
        icon_lbl.setStyleSheet("font-size: 36px;")
        header_box.addWidget(icon_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        t_lbl = QLabel("Security Scan Completed")
        t_lbl.setStyleSheet(f"color: {_T.text_primary}; font-size: 18px; font-weight: 700;")
        title_col.addWidget(t_lbl)

        sub_lbl = QLabel("Model security inspection and vulnerability check complete.")
        sub_lbl.setStyleSheet(f"color: {_T.text_secondary}; font-size: 12px;")
        title_col.addWidget(sub_lbl)

        header_box.addLayout(title_col)
        layout.addLayout(header_box)

        # ── Stat Cards Grid (7 Key Metrics) ─────────────────────────
        grid = QGridLayout()
        grid.setSpacing(12)

        # Row 0: Score, Status, Duration
        score_card = self._make_card("SECURITY SCORE", f"{self._security_score:.1f}/100", self._get_score_color())
        grid.addWidget(score_card, 0, 0)

        risk_card = self._make_card("OVERALL STATUS", self._risk_level, self._get_score_color())
        grid.addWidget(risk_card, 0, 1)

        dur_card = self._make_card("SCAN DURATION", f"{self._execution_time:.2f}s", _T.accent_light)
        grid.addWidget(dur_card, 0, 2)

        # Row 1: Findings Breakdown (Critical, High, Medium, Low)
        crit_color = _T.danger if self._critical_count > 0 else _T.success
        crit_card = self._make_card("CRITICAL FINDINGS", str(self._critical_count), crit_color)
        grid.addWidget(crit_card, 1, 0)

        high_color = _T.warning if self._high_count > 0 else _T.success
        high_card = self._make_card("HIGH FINDINGS", str(self._high_count), high_color)
        grid.addWidget(high_card, 1, 1)

        med_color = _T.info if self._medium_count > 0 else _T.text_secondary
        med_card = self._make_card("MEDIUM FINDINGS", str(self._medium_count), med_color)
        grid.addWidget(med_card, 1, 2)

        # Low Findings full row card below
        low_color = _T.success if self._low_count == 0 else _T.text_secondary
        low_card = self._make_card("LOW FINDINGS", str(self._low_count), low_color)
        grid.addWidget(low_card, 2, 0, 1, 3)

        layout.addLayout(grid)

        # ── Action Buttons ──────────────────────────────────────────
        btn_row = QHBoxLayout()
        btn_row.setSpacing(12)

        # Open Report button
        self.btn_report = QPushButton("📄 Open Report")
        self.btn_report.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_report.setFixedHeight(40)
        self.btn_report.setStyleSheet(
            f"QPushButton {{ background-color: {_T.accent}; color: #ffffff; font-weight: 600; "
            f"border: none; border-radius: 6px; padding: 0 18px; font-size: 13px; }}"
            f"QPushButton:hover {{ background-color: {_T.accent_light}; }}"
        )
        self.btn_report.clicked.connect(self._on_open_report)
        btn_row.addWidget(self.btn_report)

        # Open Scan History button
        self.btn_history = QPushButton("📜 Open Scan History")
        self.btn_history.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_history.setFixedHeight(40)
        self.btn_history.setStyleSheet(
            f"QPushButton {{ background-color: {_T.bg_panel_alt}; color: {_T.text_primary}; font-weight: 600; "
            f"border: 1px solid {_T.border_light}; border-radius: 6px; padding: 0 18px; font-size: 13px; }}"
            f"QPushButton:hover {{ background-color: {_T.bg_hover}; }}"
        )
        self.btn_history.clicked.connect(self._on_open_history)
        btn_row.addWidget(self.btn_history)

        # Close button
        self.btn_close = QPushButton("Close")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setFixedHeight(40)
        self.btn_close.setStyleSheet(
            f"QPushButton {{ background-color: transparent; color: {_T.text_secondary}; font-weight: 500; "
            f"border: 1px solid {_T.border}; border-radius: 6px; padding: 0 16px; font-size: 13px; }}"
            f"QPushButton:hover {{ background-color: {_T.bg_hover}; color: {_T.text_primary}; }}"
        )
        self.btn_close.clicked.connect(self.accept)
        btn_row.addWidget(self.btn_close)

        layout.addLayout(btn_row)

    def _make_card(self, title: str, value: str, val_color: str) -> QFrame:
        card = QFrame()
        card.setStyleSheet(
            f"background-color: {_T.bg_darkest}; border: 1px solid {_T.border}; border-radius: 8px; padding: 8px;"
        )
        lay = QVBoxLayout(card)
        lay.setSpacing(4)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        t = QLabel(title)
        t.setStyleSheet(f"color: {_T.text_muted}; font-size: 10px; font-weight: 700;")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(t)

        v = QLabel(value)
        v.setStyleSheet(f"color: {val_color}; font-size: 18px; font-weight: 800;")
        v.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(v)

        return card

    def _get_score_color(self) -> str:
        if self._security_score >= 80:
            return _T.success
        if self._security_score >= 50:
            return _T.warning
        return _T.danger

    def _on_open_report(self) -> None:
        if self._report_path and os.path.exists(self._report_path):
            self.open_report_requested.emit(self._report_path)
            try:
                if sys.platform == "darwin":
                    subprocess.run(["open", self._report_path], check=False)
                elif sys.platform == "win32":
                    os.startfile(self._report_path)
                else:
                    subprocess.run(["xdg-open", self._report_path], check=False)
            except Exception:
                log.warning("Failed to open report file: %s", self._report_path, exc_info=True)
        self.accept()

    def _on_open_history(self) -> None:
        self.open_history_requested.emit()
        self.accept()
