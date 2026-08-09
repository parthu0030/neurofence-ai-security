"""Matplotlib-based side-by-side comparison charts for NeuroFence AI Security.

Embeds comparison charts inside a PyQt6 widget:
    1. Security Score Comparison   — Bar chart comparing Scan A vs Scan B scores
    2. Findings Severity Breakdown — Grouped bar chart comparing findings by severity
    3. Performance & Activations  — Grouped bar chart comparing activations & runtime
"""

from __future__ import annotations

import logging
from typing import Any

import matplotlib
matplotlib.use("QtAgg")

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure

from PyQt6.QtWidgets import QVBoxLayout, QWidget

log = logging.getLogger(__name__)

# ── NeuroFence dark-theme colours ────────────────────────────────────────
_BG_DARK = "#0b1120"
_BG_PANEL = "#111827"
_TEXT_PRIMARY = "#e5e7eb"
_TEXT_SECONDARY = "#9ca3af"
_ACCENT = "#3b82f6"
_ACCENT_LIGHT = "#60a5fa"
_SUCCESS = "#22c55e"
_WARNING = "#f59e0b"
_DANGER = "#ef4444"
_CYAN = "#06b6d4"


class ComparisonChartWidget(QWidget):
    """A 1×3 matplotlib chart grid for side-by-side scan comparison."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        self._figure = Figure(figsize=(11, 4.2), dpi=100, facecolor=_BG_DARK)
        self._canvas = FigureCanvas(self._figure)
        self._canvas.setStyleSheet(f"background-color: {_BG_DARK};")
        self.setMinimumHeight(350)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._canvas)

        self._draw_placeholder()

    def update_charts(self, scan_a: dict[str, Any], scan_b: dict[str, Any]) -> None:
        """Redraw all subplots comparing scan_a (baseline) vs scan_b (target)."""
        if not scan_a or not scan_b:
            self._draw_placeholder()
            return

        self._figure.clear()

        name_a = str(scan_a.get("filename", "Scan A"))[:12]
        name_b = str(scan_b.get("filename", "Scan B"))[:12]
        labels = [f"A ({name_a})", f"B ({name_b})"]
        x = np.arange(len(labels))
        bar_width = 0.45

        # ── 1. Security Score Comparison ───────────────────────────────
        ax1 = self._figure.add_subplot(1, 3, 1)
        score_a = float(scan_a.get("security_score", 0.0))
        score_b = float(scan_b.get("security_score", 0.0))
        scores = [score_a, score_b]
        colors1 = [_SUCCESS if s >= 80 else (_WARNING if s >= 60 else _DANGER) for s in scores]

        bars1 = ax1.bar(x, scores, color=colors1, width=bar_width, edgecolor=_TEXT_PRIMARY, linewidth=0.8)
        ax1.axhline(y=80, color=_SUCCESS, linestyle="--", alpha=0.5, label="Safe (80)")
        ax1.set_ylim(0, 105)
        self._style_axis(ax1, "Security Score", x, labels)
        ax1.set_ylabel("Score (0-100)", color=_TEXT_SECONDARY, fontsize=8)

        # Annotate bar values
        for bar in bars1:
            h = bar.get_height()
            ax1.text(bar.get_x() + bar.get_width()/2.0, h + 2, f"{h:.1f}", ha="center", va="bottom", color=_TEXT_PRIMARY, fontsize=9, fontweight="bold")

        # ── 2. Findings Severity Breakdown ────────────────────────────
        ax2 = self._figure.add_subplot(1, 3, 2)
        severities = ["Critical", "High", "Medium", "Low"]
        x_sev = np.arange(len(severities))
        w_sev = 0.35

        counts_a = [
            int(scan_a.get("critical_count", 0)),
            int(scan_a.get("high_count", 0)),
            int(scan_a.get("medium_count", 0)),
            int(scan_a.get("low_count", 0)),
        ]
        counts_b = [
            int(scan_b.get("critical_count", 0)),
            int(scan_b.get("high_count", 0)),
            int(scan_b.get("medium_count", 0)),
            int(scan_b.get("low_count", 0)),
        ]

        ax2.bar(x_sev - w_sev/2, counts_a, w_sev, label="Scan A", color=_ACCENT, edgecolor="none")
        ax2.bar(x_sev + w_sev/2, counts_b, w_sev, label="Scan B", color=_CYAN, edgecolor="none")
        self._style_axis(ax2, "Findings Severity", x_sev, severities)
        ax2.set_ylabel("Count", color=_TEXT_SECONDARY, fontsize=8)
        ax2.legend(fontsize=7, facecolor=_BG_PANEL, edgecolor=_TEXT_SECONDARY, labelcolor=_TEXT_PRIMARY, loc="upper right")

        # ── 3. Runtime & Activation Comparison ────────────────────────
        ax3 = self._figure.add_subplot(1, 3, 3)
        perf_metrics = ["Avg Act", "Peak Act", "Exec Time (s)"]
        x_perf = np.arange(len(perf_metrics))
        w_perf = 0.35

        perf_a = [
            float(scan_a.get("average_activation", 0.0)),
            float(scan_a.get("peak_activation", 0.0)),
            float(scan_a.get("execution_time", 0.0)),
        ]
        perf_b = [
            float(scan_b.get("average_activation", 0.0)),
            float(scan_b.get("peak_activation", 0.0)),
            float(scan_b.get("execution_time", 0.0)),
        ]

        ax3.bar(x_perf - w_perf/2, perf_a, w_perf, label="Scan A", color=_WARNING, edgecolor="none")
        ax3.bar(x_perf + w_perf/2, perf_b, w_perf, label="Scan B", color=_SUCCESS, edgecolor="none")
        self._style_axis(ax3, "Activations & Runtime", x_perf, perf_metrics)
        ax3.set_ylabel("Magnitude / Seconds", color=_TEXT_SECONDARY, fontsize=8)
        ax3.legend(fontsize=7, facecolor=_BG_PANEL, edgecolor=_TEXT_SECONDARY, labelcolor=_TEXT_PRIMARY, loc="upper right")

        self._figure.tight_layout(pad=2.2)
        self._canvas.draw()

    def _draw_placeholder(self) -> None:
        """Draw placeholder message when no comparison scans are selected."""
        self._figure.clear()
        ax = self._figure.add_subplot(1, 1, 1)
        ax.set_facecolor(_BG_DARK)
        ax.text(
            0.5,
            0.5,
            "Select two scans to view comparison charts",
            ha="center",
            va="center",
            fontsize=13,
            color=_TEXT_SECONDARY,
            transform=ax.transAxes,
        )
        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_visible(False)

        self._figure.tight_layout()
        self._canvas.draw()

    @staticmethod
    def _style_axis(ax, title: str, x, x_labels: list[str]) -> None:
        """Apply the NeuroFence dark theme to a matplotlib axis."""
        ax.set_facecolor(_BG_DARK)
        ax.set_title(title, color=_TEXT_PRIMARY, fontsize=10, fontweight="bold", pad=6)
        ax.set_xticks(x)
        ax.set_xticklabels(x_labels, fontsize=8, color=_TEXT_SECONDARY)
        ax.tick_params(axis="y", colors=_TEXT_SECONDARY, labelsize=8)
        ax.tick_params(axis="x", colors=_TEXT_SECONDARY)

        for spine in ax.spines.values():
            spine.set_color(_TEXT_SECONDARY)
            spine.set_linewidth(0.5)

        ax.grid(axis="y", color=_TEXT_SECONDARY, alpha=0.15, linewidth=0.5)
