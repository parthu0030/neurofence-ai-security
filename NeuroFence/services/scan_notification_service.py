"""Scan Notification Service for NeuroFence AI Security.

Centralized service emitting PyQt6 signals for toast and status bar notifications:
- Model uploaded successfully
- Scan started
- Scan completed
- Scan cancelled
- Scan failed
"""

from __future__ import annotations

import logging
from typing import Optional

from PyQt6.QtCore import QObject, pyqtSignal

log = logging.getLogger(__name__)


class ScanNotificationService(QObject):
    """Singleton-styled PyQt6 notification service emitting UI event signals."""

    notification_emitted = pyqtSignal(str, str, str)  # (title, message, level: "success"|"warning"|"error"|"info")

    _instance: Optional[ScanNotificationService] = None

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)

    @classmethod
    def get_instance(cls) -> ScanNotificationService:
        """Retrieve shared singleton instance."""
        if cls._instance is None:
            cls._instance = ScanNotificationService()
        return cls._instance

    def notify(self, title: str, message: str, level: str = "info") -> None:
        """Emit a custom notification event."""
        log.info("[Notification %s] %s: %s", level.upper(), title, message)
        self.notification_emitted.emit(title, message, level)

    def notify_model_uploaded(self, filename: str) -> None:
        """Trigger 'Model uploaded successfully' notification."""
        self.notify(
            title="Model Uploaded",
            message=f"✔ Model '{filename}' uploaded successfully.",
            level="success",
        )

    def notify_scan_started(self, model_name: str = "Target Model") -> None:
        """Trigger 'Scan started' notification."""
        self.notify(
            title="Scan Initiated",
            message=f"✔ Security scan started for {model_name}.",
            level="info",
        )

    def notify_scan_completed(self, score: float, risk_level: str = "Clean") -> None:
        """Trigger 'Scan completed' notification."""
        self.notify(
            title="Scan Completed",
            message=f"✔ Scan completed successfully (Score: {score:.1f}/100, Risk: {risk_level}).",
            level="success",
        )

    def notify_scan_cancelled(self) -> None:
        """Trigger 'Scan cancelled' notification."""
        self.notify(
            title="Scan Cancelled",
            message="⚠ Security scan cancelled by user.",
            level="warning",
        )

    def notify_scan_failed(self, stage: str, error_message: str) -> None:
        """Trigger 'Scan failed' notification."""
        self.notify(
            title="Scan Failed",
            message=f"❌ Scan failed during '{stage}': {error_message}",
            level="error",
        )
