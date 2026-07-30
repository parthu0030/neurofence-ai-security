"""Scan Completion Dialog for NeuroFence AI Security.

Renders a modal popup upon scan finish detailing Security Score, Risk Status,
Critical Findings count, Execution Time, and quick actions to open generated PDF reports
or navigate to Scan History.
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
        open_history_requested: Emitted when user clicks 'Open History'.
        open_report_requested: Emitted when user clicks 'Open Report'.
    """

    open_history_requested = pyqtSignal()
    open_report_requested = pyqtSignal(str)

    def __init__(
        self,
        security_score: float,
        risk_level: str,
        critical_count: int,
        execution_time: float,
        report_path: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Scan Complete — NeuroFence Security Analysis")
        self.setMinimumWidth(480)
        self.setModal(True)
        self.setStyleSheet(f"background-color: {_T.bg_panel}; color: {_T.text_primary};")

        self._security_score = security_score
        self._risk_level = risk_level
        self._critical_count = critical_count
        self._execution_time = execution_time
        self._report_path = report_path

        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(20)

        # Title / Banner Header
        header_box = QHBoxLayout()
        header_box.setSpacing(12)

        icon_lbl = QLabel("🎉" if self._security_score >= 80 else "🛡️")
        icon_lbl.setStyleSheet("font-size: 32px;")
        header_box.addWidget(icon_lbl)

        title_col = QVBoxLayout()
        t_lbl = QLabel("Security Scan Completed")
        t_lbl.setStyleSheet(f"color: {_T.text_primary}; font-size: 18px; font-weight: 700;")
        title_col.addWidget(t_lbl)

        sub_lbl = QLabel("Model security inspection and vulnerability check complete.")
        sub_lbl.setStyleSheet(f"color: {_T.text_secondary}; font-size: 12px;")
        title_col.addWidget(sub_lbl)

        header_box.addLayout(title_col)
        layout.addLayout(header_box)

        # Stat Badges Box
        grid = QGridLayout()
        grid.setSpacing(12)

        # 1. Security Score
        score_card = self._make_card("SECURITY SCORE", f"{self._security_score:.1f}/100", self._get_score_color())
        grid.addWidget(score_card, 0, 0)

        # 2. Risk Status
        risk_card = self._make_card("OVERALL STATUS", self._risk_level, self._get_score_color())
        grid.addWidget(risk_card, 0, 1)

        # 3. Critical Findings
        crit_color = _T.danger if self._critical_count > 0 else _T.success
        crit_card = self._make_card("CRITICAL FINDINGS", str(self._critical_count), crit_color)
        grid.addWidget(crit_card, 1, 0)

        # 4. Execution Time
        time_card = self._make_card("EXECUTION TIME", f"{self._execution_time:.2f}s", _T.accent_light)
        grid.addWidget(time_card, 1, 1)

        layout.addLayout(grid)

        # Button Controls Row
        btn_row = QHBoxLayout()
        btn_row.setSpacing(12)

        # Open Report button
        self.btn_report = QPushButton("📄 Open Report")
        self.btn_report.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_report.setFixedHeight(38)
        self.btn_report.setStyleSheet(
            f"QPushButton {{ background-color: {_T.accent}; color: #ffffff; font-weight: 600; "
            f"border: none; border-radius: 6px; padding: 0 16px; }}"
            f"QPushButton:hover {{ background-color: {_T.accent_light}; }}"
        )
        self.btn_report.clicked.connect(self._on_open_report)
        btn_row.addWidget(self.btn_report)

        # Open History button
        self.btn_history = QPushButton("📜 Open History")
        self.btn_history.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_history.setFixedHeight(38)
        self.btn_history.setStyleSheet(
            f"QPushButton {{ background-color: {_T.bg_panel_alt}; color: {_T.text_primary}; font-weight: 600; "
            f"border: 1px solid {_T.border_light}; border-radius: 6px; padding: 0 16px; }}"
            f"QPushButton:hover {{ background-color: {_T.bg_hover}; }}"
        )
        self.btn_history.clicked.connect(self._on_open_history)
        btn_row.addWidget(self.btn_history)

        # Close button
        self.btn_close = QPushButton("Close")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setFixedHeight(38)
        self.btn_close.setStyleSheet(
            f"QPushButton {{ background-color: transparent; color: {_T.text_secondary}; font-weight: 500; "
            f"border: 1px solid {_T.border}; border-radius: 6px; padding: 0 16px; }}"
            f"QPushButton:hover {{ background-color: {_T.bg_hover}; color: {_T.text_primary}; }}"
        )
        self.btn_close.clicked.connect(self.accept)
        btn_row.addWidget(self.btn_close)

        layout.addLayout(btn_row)

    def _make_card(self, title: str, value: str, val_color: str) -> QFrame:
        card = QFrame()
        card.setStyleSheet(
            f"background-color: {_T.bg_darkest}; border: 1px solid {_T.border}; border-radius: 8px; padding: 10px;"
        )
        lay = QVBoxLayout(card)
        lay.setSpacing(4)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        t = QLabel(title)
        t.setStyleSheet(f"color: {_T.text_muted}; font-size: 10px; font-weight: 700;")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(t)

        v = QLabel(value)
        v.setStyleSheet(f"color: {val_color}; font-size: 20px; font-weight: 800;")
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
                pass
        self.accept()

    def _on_open_history(self) -> None:
        self.open_history_requested.emit()
        self.accept()
