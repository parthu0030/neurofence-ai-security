"""Analytics page for NeuroFence AI Security.

Full-page dashboard displaying:
- Top-level analytics summary cards (Total Scans, Avg Security Score, Highest Score, Lowest Score)
- Embedded 2x2 matplotlib history trend charts (Score Trend, Findings Distribution, Timeline, Activation Trend)
- Recent Scan Metrics table

Reuses existing backend services (ScanHistoryService) and HistoryChartWidget.
"""

from __future__ import annotations

import logging
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QSpacerItem,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from config.settings import ThemeColors
from database.database import DatabaseManager
from services.scan_history_service import ScanHistoryService
from ui.cards import StatCard
from ui.styles import ANALYTICS_STYLESHEET
from visualization.history_charts import HistoryChartWidget

log = logging.getLogger(__name__)
_T = ThemeColors()


class AnalyticsPage(QWidget):
    """Full-page Analytics dashboard widget."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AnalyticsPageContainer")
        self.setStyleSheet(ANALYTICS_STYLESHEET)

        self._db = DatabaseManager()
        self._history_service = ScanHistoryService(self._db)

        self._build_ui()
        self.refresh_data()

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

        # Title
        title = QLabel("📊  Security Analytics & Intelligence")
        title.setStyleSheet(f"color: {_T.text_primary}; font-size: 20px; font-weight: 700;")
        layout.addWidget(title)

        sub = QLabel("Aggregate security trends, risk distributions, and longitudinal model statistics.")
        sub.setStyleSheet(f"color: {_T.text_secondary}; font-size: 13px;")
        layout.addWidget(sub)

        # Row 1: Summary Cards
        layout.addLayout(self._build_stat_cards())

        # Row 2: History Charts (2x2 Grid)
        layout.addWidget(self._build_charts_card())

        # Row 3: Recent Scan Metrics Table
        layout.addWidget(self._build_metrics_table_card())

        layout.addItem(QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding))

        scroll.setWidget(container)
        outer.addWidget(scroll)

    # ── Stat Cards ───────────────────────────────────────────────────

    def _build_stat_cards(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(16)

        self._card_total_scans = StatCard("🔬", "0", "Total Scans Run", _T.accent)
        self._card_avg_score = StatCard("🛡️", "0.0", "Avg Security Score", _T.success)
        self._card_models_tested = StatCard("📊", "0", "Models Evaluated", _T.info)
        self._card_last_scan = StatCard("⏱️", "N/A", "Most Recent Scan", _T.warning)

        for card in (
            self._card_total_scans,
            self._card_avg_score,
            self._card_models_tested,
            self._card_last_scan,
        ):
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            row.addWidget(card)

        return row

    # ── Charts Card ──────────────────────────────────────────────────

    def _build_charts_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("AnalyticsChartCard")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        title = QLabel("📈  Longitudinal Trend Analysis")
        title.setObjectName("AnalyticsSectionTitle")
        layout.addWidget(title)

        self._chart_widget = HistoryChartWidget()
        self._chart_widget.setMinimumHeight(480)
        layout.addWidget(self._chart_widget)

        return card

    # ── Metrics Table Card ───────────────────────────────────────────

    def _build_metrics_table_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("AnalyticsTableCard")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        title = QLabel("📋  Recent Security Scan Metrics")
        title.setObjectName("AnalyticsSectionTitle")
        layout.addWidget(title)

        headers = [
            "Scan Date",
            "Model Name",
            "Security Score",
            "Overall Status",
            "Findings",
            "Avg Activation",
            "Execution Time",
        ]
        self._table = QTableWidget(0, len(headers))
        self._table.setObjectName("AnalyticsMetricsTable")
        self._table.setHorizontalHeaderLabels(headers)
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setShowGrid(False)
        self._table.setMinimumHeight(200)

        hh = self._table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)

        layout.addWidget(self._table)
        return card

    # ── Refresh Data ─────────────────────────────────────────────────

    def refresh_data(self) -> None:
        """Fetch latest SQLite scan records and refresh cards, charts, and table."""
        try:
            scans = self._history_service.get_all_scans()
            metrics = self._history_service.get_scan_metrics(scans)

            # Update Stat Cards
            self._card_total_scans.set_value(str(metrics.total_scans))
            self._card_avg_score.set_value(f"{metrics.average_security_score:.1f}")
            self._card_models_tested.set_value(str(metrics.total_models_tested))
            self._card_last_scan.set_value(metrics.last_scan_date.split(" ")[0] if metrics.last_scan_date != "N/A" else "N/A")

            # Update Charts
            self._chart_widget.update_charts(scans)

            # Update Table
            self._populate_table(scans)

        except Exception as exc:
            log.exception("Failed to refresh analytics page data: %s", exc)

    def _populate_table(self, scans: list[dict[str, Any]]) -> None:
        recent = scans[:15]  # show top 15
        self._table.setRowCount(len(recent))

        for row, s in enumerate(recent):
            # Scan Date
            d_item = QTableWidgetItem(str(s.get("scan_date", "—")))
            d_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self._table.setItem(row, 0, d_item)

            # Model Name
            m_item = QTableWidgetItem(str(s.get("filename", "Unknown Model")))
            m_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self._table.setItem(row, 1, m_item)

            # Security Score
            score = float(s.get("security_score", 0.0))
            score_item = QTableWidgetItem(f"{score:.1f}")
            score_color = _T.success if score >= 80 else (_T.warning if score >= 50 else _T.danger)
            score_item.setForeground(QColor(score_color))
            score_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self._table.setItem(row, 2, score_item)

            # Overall Status
            status_item = QTableWidgetItem(str(s.get("overall_status", "Clean")))
            status_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self._table.setItem(row, 3, status_item)

            # Total Findings
            findings_count = (
                int(s.get("critical_count", 0))
                + int(s.get("high_count", 0))
                + int(s.get("medium_count", 0))
                + int(s.get("low_count", 0))
            )
            f_item = QTableWidgetItem(str(findings_count))
            f_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self._table.setItem(row, 4, f_item)

            # Avg Activation
            avg_act = float(s.get("average_activation", 0.0))
            act_item = QTableWidgetItem(f"{avg_act:.6f}")
            act_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self._table.setItem(row, 5, act_item)

            # Execution Time
            ex_time = float(s.get("execution_time", 0.0))
            t_item = QTableWidgetItem(f"{ex_time:.2f}s")
            t_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self._table.setItem(row, 6, t_item)
