"""Live Scan Log Console for NeuroFence AI Security.

Provides formatted real-time event log panel displaying timestamped scan progress,
system events, color-coded status messages, auto-scrolling, and export/clear controls.
"""

from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import Qt, pyqtSlot
from PyQt6.QtGui import QColor, QTextCharFormat, QTextCursor
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSpacerItem,
    QVBoxLayout,
    QWidget,
)

from config.settings import ThemeColors

_T = ThemeColors()


class ScanLogPanel(QWidget):
    """Real-time log console component displaying timestamped scan logs with auto-scroll."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        # Header bar with title and controls
        header = QHBoxLayout()
        header.setSpacing(10)

        title_lbl = QLabel("📜 Live Scan Log Console")
        title_lbl.setStyleSheet(
            f"color: {_T.text_primary}; font-size: 13px; font-weight: 700;"
        )
        header.addWidget(title_lbl)

        header.addItem(QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum))

        self.btn_copy = QPushButton("📋 Copy")
        self.btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy.setFixedHeight(26)
        self.btn_copy.setStyleSheet(
            f"QPushButton {{ background-color: {_T.bg_panel_alt}; color: {_T.text_secondary}; "
            f"border: 1px solid {_T.border_light}; border-radius: 4px; padding: 2px 8px; font-size: 11px; }} "
            f"QPushButton:hover {{ background-color: {_T.bg_hover}; color: {_T.text_primary}; }}"
        )
        self.btn_copy.clicked.connect(self._copy_to_clipboard)
        header.addWidget(self.btn_copy)

        self.btn_clear = QPushButton("🗑️ Clear")
        self.btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear.setFixedHeight(26)
        self.btn_clear.setStyleSheet(
            f"QPushButton {{ background-color: {_T.bg_panel_alt}; color: {_T.text_secondary}; "
            f"border: 1px solid {_T.border_light}; border-radius: 4px; padding: 2px 8px; font-size: 11px; }} "
            f"QPushButton:hover {{ background-color: {_T.bg_hover}; color: {_T.text_primary}; }}"
        )
        self.btn_clear.clicked.connect(self.clear_logs)
        header.addWidget(self.btn_clear)

        layout.addLayout(header)

        # Console text edit
        self._text_edit = QPlainTextEdit()
        self._text_edit.setReadOnly(True)
        self._text_edit.setMinimumHeight(140)
        self._text_edit.setMaximumHeight(220)
        self._text_edit.setPlaceholderText("Live timestamped logs will appear here during scan execution...")
        self._text_edit.setStyleSheet(
            f"QPlainTextEdit {{"
            f"  background-color: #080c16;"
            f"  color: {_T.text_primary};"
            f"  font-family: 'JetBrains Mono', 'Consolas', 'Courier New', monospace;"
            f"  font-size: 11px;"
            f"  border: 1px solid {_T.border};"
            f"  border-radius: 6px;"
            f"  padding: 8px;"
            f"}}"
        )
        layout.addWidget(self._text_edit)

    @pyqtSlot(str, str)
    def append_log(self, timestamp: str, message: str) -> None:
        """Append a timestamped log entry with level-based color highlighting and auto-scroll."""
        if not timestamp:
            timestamp = datetime.now().strftime("%H:%M:%S")

        cursor = self._text_edit.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)

        # Time format
        time_fmt = QTextCharFormat()
        time_fmt.setForeground(QColor(_T.text_muted))
        cursor.insertText(f"{timestamp}\t", time_fmt)

        # Color coding based on message keywords
        msg_fmt = QTextCharFormat()
        msg_upper = message.upper()
        if "ERROR" in msg_upper or "FAILED" in msg_upper or "EXCEPTION" in msg_upper:
            msg_fmt.setForeground(QColor(_T.danger))
        elif "SUCCESS" in msg_upper or "COMPLETE" in msg_upper or "PASSED" in msg_upper or "VALIDATED" in msg_upper:
            msg_fmt.setForeground(QColor(_T.success))
        elif "WARNING" in msg_upper or "CANCEL" in msg_upper or "NOTE" in msg_upper:
            msg_fmt.setForeground(QColor(_T.warning))
        elif "EXTRACTED" in msg_upper or "SAVED" in msg_upper or "SCORE" in msg_upper:
            msg_fmt.setForeground(QColor(_T.info))
        else:
            msg_fmt.setForeground(QColor(_T.text_secondary))

        cursor.insertText(f"{message}\n", msg_fmt)
        self._text_edit.setTextCursor(cursor)
        self._text_edit.ensureCursorVisible()

    @pyqtSlot()
    def clear_logs(self) -> None:
        """Clear all console text."""
        self._text_edit.clear()

    def _copy_to_clipboard(self) -> None:
        from PyQt6.QtWidgets import QApplication
        QApplication.clipboard().setText(self._text_edit.toPlainText())


# Re-export LogConsoleWidget alias for compatibility
LogConsoleWidget = ScanLogPanel
