"""Notification Manager for NeuroFence AI Security.

Provides floating animated toast notifications for desktop security events:
- Model uploaded successfully
- Scan started
- Scan completed
- Scan cancelled
- Scan failed
"""

from __future__ import annotations

from PyQt6.QtCore import QPoint, QPropertyAnimation, QRect, Qt, QTimer, pyqtSlot
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from config.settings import ThemeColors
from services.scan_notification_service import ScanNotificationService

_T = ThemeColors()


class NotificationToast(QFrame):
    """Single floating toast notification banner with custom level styles."""

    def __init__(
        self,
        title: str,
        message: str,
        level: str = "info",
        duration_ms: int = 4000,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.SubWindow)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)

        self._level = level
        self._duration_ms = duration_ms

        self._build_ui(title, message)
        self._setup_timer()

    def _build_ui(self, title: str, message: str) -> None:
        border_colors = {
            "success": _T.success,
            "warning": _T.warning,
            "error": _T.danger,
            "info": _T.accent_light,
        }
        icons = {
            "success": "✔",
            "warning": "⚠",
            "error": "❌",
            "info": "ℹ",
        }

        accent_color = border_colors.get(self._level, _T.accent_light)
        icon_str = icons.get(self._level, "ℹ")

        self.setStyleSheet(
            f"QFrame {{"
            f"  background-color: {_T.bg_panel};"
            f"  border: 1px solid {_T.border_light};"
            f"  border-left: 5px solid {accent_color};"
            f"  border-radius: 8px;"
            f"}}"
        )
        self.setMinimumWidth(340)
        self.setMaximumWidth(420)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(12)

        # Icon Label
        lbl_icon = QLabel(icon_str)
        lbl_icon.setStyleSheet(f"color: {accent_color}; font-size: 18px; font-weight: bold; border: none; background: transparent;")
        layout.addWidget(lbl_icon)

        # Content Box
        text_box = QVBoxLayout()
        text_box.setSpacing(2)

        lbl_title = QLabel(title)
        lbl_title.setStyleSheet(f"color: {_T.text_primary}; font-size: 13px; font-weight: 700; border: none; background: transparent;")
        text_box.addWidget(lbl_title)

        lbl_msg = QLabel(message)
        lbl_msg.setWordWrap(True)
        lbl_msg.setStyleSheet(f"color: {_T.text_secondary}; font-size: 11px; border: none; background: transparent;")
        text_box.addWidget(lbl_msg)

        layout.addLayout(text_box, stretch=1)

        # Close Button
        btn_close = QPushButton("✕")
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.setFixedSize(20, 20)
        btn_close.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {_T.text_muted}; border: none; font-size: 12px; font-weight: bold; }}"
            f"QPushButton:hover {{ color: {_T.text_primary}; }}"
        )
        btn_close.clicked.connect(self.close_toast)
        layout.addWidget(btn_close)

    def _setup_timer(self) -> None:
        if self._duration_ms > 0:
            QTimer.singleShot(self._duration_ms, self.close_toast)

    @pyqtSlot()
    def close_toast(self) -> None:
        """Close and remove toast from display."""
        self.hide()
        self.deleteLater()


class NotificationManager(QWidget):
    """Manager widget attached to parent layout positioning toast popups top-right."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)

        # Root layout for toast stacking
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(10, 10, 20, 10)
        self._layout.setSpacing(10)
        self._layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)

        # Connect to ScanNotificationService singleton
        self._service = ScanNotificationService.get_instance()
        self._service.notification_emitted.connect(self.show_notification)

    @pyqtSlot(str, str, str)
    def show_notification(self, title: str, message: str, level: str = "info") -> None:
        """Construct and display a new toast notification."""
        toast = NotificationToast(
            title=title,
            message=message,
            level=level,
            duration_ms=4500,
            parent=self,
        )
        self._layout.addWidget(toast)
        toast.show()
