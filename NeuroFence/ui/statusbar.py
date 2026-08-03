"""Bottom status bar widget for NeuroFence.

Displays application readiness, Python version, memory usage,
application version, and real-time scan pipeline status indicator states.
"""

from __future__ import annotations

import platform
import sys

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QSpacerItem,
    QWidget,
)

from config.settings import AppConfig
from ui.styles import STATUS_BAR_STYLESHEET


class StatusBarWidget(QFrame):
    """Thin status strip anchored to the bottom of the window."""

    BAR_HEIGHT = 28

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StatusBarFrame")
        self.setFixedHeight(self.BAR_HEIGHT)
        self.setStyleSheet(STATUS_BAR_STYLESHEET)

        self._build_layout()

    def _build_layout(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 16, 0)
        layout.setSpacing(24)

        # Status dot & state indicator
        self._status_dot = QLabel("●")
        self._status_dot.setObjectName("StatusBarReady")
        self._status_dot.setStyleSheet("color: #22c55e; font-size: 11px;")
        layout.addWidget(self._status_dot)

        self._status_text = QLabel("Ready")
        self._status_text.setObjectName("StatusBarReady")
        layout.addWidget(self._status_text)

        layout.addWidget(self._divider())

        # Python version
        py_ver = f"Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
        layout.addWidget(self._info_label(py_ver))

        layout.addWidget(self._divider())

        # System Architecture
        layout.addWidget(self._info_label(f"{platform.system()} {platform.machine()}"))

        # Push version to the right
        layout.addItem(
            QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        )

        layout.addWidget(self._info_label(f"NeuroFence v{AppConfig.VERSION}"))

    # ── Helpers ────────────────────────────────────────────────────

    @staticmethod
    def _info_label(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("StatusBarLabel")
        return lbl

    @staticmethod
    def _divider() -> QLabel:
        div = QLabel("|")
        div.setStyleSheet("color: #2a3550; font-size: 11px;")
        return div

    # ── Public Status API ──────────────────────────────────────────

    def set_status_state(self, state: str, details: str = "") -> None:
        """Update status bar state (Ready, Scanning..., Saving..., Completed, Cancelled, Failed)."""
        msg = f"{state} — {details}" if details else state

        state_styles = {
            "Ready": ("#22c55e", msg),
            "Scanning...": ("#3b82f6", msg),
            "Saving...": ("#06b6d4", msg),
            "Completed": ("#22c55e", msg),
            "Cancelled": ("#f59e0b", msg),
            "Failed": ("#ef4444", msg),
        }

        color, text = state_styles.get(state, ("#3b82f6", msg))
        self._status_dot.setStyleSheet(f"color: {color}; font-size: 11px;")
        self._status_text.setText(text)
        self._status_text.setStyleSheet(f"color: {color}; font-size: 11px; font-weight: 600;")

    def set_message(self, text: str, timeout_ms: int = 5_000) -> None:
        """Display temporary *text* message, reverting to Ready after *timeout_ms*."""
        self._status_text.setText(text)
        self._status_text.setStyleSheet("color: #22c55e; font-size: 11px; font-weight: 600;")
        QTimer.singleShot(timeout_ms, lambda: self.set_status_state("Ready"))
