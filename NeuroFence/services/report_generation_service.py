"""Report Generation Service for NeuroFence AI Security.

Aggregates scan data from all database tables and generates professional
forensic-grade PDF security reports using ReportLab.  Charts are rendered
via matplotlib and embedded as images.

This module is purely a backend service — no PyQt6 imports.
"""

from __future__ import annotations

import io
import logging
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")  # Non-interactive backend for PDF chart rendering

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.figure import Figure

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm, inch, mm
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    Image,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from config.settings import Paths
from database.database import DatabaseManager

log = logging.getLogger(__name__)

# ── NeuroFence brand colours (hex for ReportLab) ────────────────────────
_NF_DARK = colors.HexColor("#0b1120")
_NF_PANEL = colors.HexColor("#111827")
_NF_ACCENT = colors.HexColor("#3b82f6")
_NF_ACCENT_LIGHT = colors.HexColor("#60a5fa")
_NF_SUCCESS = colors.HexColor("#22c55e")
_NF_WARNING = colors.HexColor("#f59e0b")
_NF_DANGER = colors.HexColor("#ef4444")
_NF_CYAN = colors.HexColor("#06b6d4")
_NF_TEXT = colors.HexColor("#e5e7eb")
_NF_TEXT_SEC = colors.HexColor("#9ca3af")
_NF_BORDER = colors.HexColor("#1e293b")

# Matplotlib chart colours
_C_BG = "#0b1120"
_C_PANEL = "#111827"
_C_TEXT = "#e5e7eb"
_C_TEXT_SEC = "#9ca3af"
_C_ACCENT = "#3b82f6"
_C_ACCENT_LT = "#60a5fa"
_C_SUCCESS = "#22c55e"
_C_WARNING = "#f59e0b"
_C_DANGER = "#ef4444"
_C_CYAN = "#06b6d4"

# Severity colour mapping
_SEVERITY_COLORS = {
    "Critical": _NF_DANGER,
    "High": _NF_WARNING,
    "Medium": _NF_CYAN,
    "Low": _NF_SUCCESS,
    "Info": _NF_ACCENT_LIGHT,
}


# ═══════════════════════════════════════════════════════════════════════════
#  Data Transfer Objects
# ═══════════════════════════════════════════════════════════════════════════


@dataclass
class ReportData:
    """Aggregated data container for report generation.

    Populated by :meth:`ReportGenerationService.collect_report_data`.
    """

    # Scan summary
    scan_id: int = 0
    scan_date: str = ""
    security_score: float = 0.0
    overall_status: str = "Unknown"
    critical_count: int = 0
    high_count: int = 0
    medium_count: int = 0
    low_count: int = 0
    average_activation: float = 0.0
    peak_activation: float = 0.0
    execution_time: float = 0.0
    sha256: str = ""

    # Model info
    model_name: str = "Unknown Model"
    model_id: int = 0
    architecture: str = "Unknown"
    vocab_size: int = 0
    context_length: int = 0
    hidden_size: int = 0
    layers: int = 0
    attention_heads: int = 0
    device: str = "cpu"
    model_size: int = 0  # bytes
    dtype: str = ""

    # Security findings
    findings: list[dict[str, Any]] = field(default_factory=list)
    total_findings: int = 0

    # Activation layer statistics
    activation_layers: list[dict[str, Any]] = field(default_factory=list)
    avg_std: float = 0.0
    activation_norm: float = 0.0

    # Prompt statistics
    total_prompts: int = 0
    avg_inference_time: float = 0.0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    prompt_categories: dict[str, int] = field(default_factory=dict)

    # Historical scan data (for trend charts)
    historical_scans: list[dict[str, Any]] = field(default_factory=list)

    # Recommendations
    recommendations: list[dict[str, str]] = field(default_factory=list)

    # Generation metadata
    generated_at: str = ""
    report_version: str = "1.0"


# ═══════════════════════════════════════════════════════════════════════════
#  Recommendation Engine
# ═══════════════════════════════════════════════════════════════════════════


class ReportRecommendationEngine:
    """Rule-based engine that generates contextual security recommendations."""

    @staticmethod
    def generate(data: ReportData) -> list[dict[str, str]]:
        """Return a list of ``{"title": ..., "description": ...}`` dicts."""
        recs: list[dict[str, str]] = []

        # ── Critical / High findings ─────────────────────────────────
        if data.critical_count > 0:
            recs.append({
                "title": "🔴 Critical Findings Detected",
                "description": (
                    f"{data.critical_count} critical finding(s) were identified. "
                    "Immediately investigate the affected layers and review "
                    "model weights for potential tampering or adversarial injection."
                ),
            })
        elif data.high_count > 0:
            recs.append({
                "title": "🟠 High-Severity Findings Present",
                "description": (
                    f"{data.high_count} high-severity finding(s) require attention. "
                    "Review the flagged layers and consider retraining or applying "
                    "safety filters before production deployment."
                ),
            })
        else:
            recs.append({
                "title": "🟢 No Critical Findings",
                "description": (
                    "No critical or high-severity anomalies were detected. "
                    "Continue standard monitoring and periodic rescans."
                ),
            })

        # ── Activation anomalies ─────────────────────────────────────
        if data.peak_activation > 50.0:
            recs.append({
                "title": "⚡ Activation Spike Detected",
                "description": (
                    f"Peak activation magnitude reached {data.peak_activation:.4f}. "
                    "Investigate affected layers for potential adversarial triggers "
                    "or numerical instability."
                ),
            })
        elif data.peak_activation > 10.0:
            recs.append({
                "title": "⚠️ Elevated Activation Levels",
                "description": (
                    f"Peak activation of {data.peak_activation:.4f} is above normal range. "
                    "Monitor trends across subsequent scans."
                ),
            })

        # ── Security score ───────────────────────────────────────────
        if data.security_score < 50.0:
            recs.append({
                "title": "🛑 Low Security Score",
                "description": (
                    f"Security score of {data.security_score:.1f}/100 indicates significant risk. "
                    "Do NOT deploy this model without thorough manual review "
                    "and remediation of all flagged findings."
                ),
            })
        elif data.security_score < 80.0:
            recs.append({
                "title": "🟡 Moderate Security Score",
                "description": (
                    f"Security score of {data.security_score:.1f}/100 is below the recommended "
                    "safe threshold of 80. Review medium-severity findings and "
                    "consider additional safety testing."
                ),
            })
        else:
            recs.append({
                "title": "✅ Strong Security Posture",
                "description": (
                    f"Security score of {data.security_score:.1f}/100 indicates a strong "
                    "security posture. Maintain regular scan cadence."
                ),
            })

        # ── Prompt behaviour ─────────────────────────────────────────
        if data.total_prompts > 0 and data.avg_inference_time > 5.0:
            recs.append({
                "title": "🐢 High Inference Latency",
                "description": (
                    f"Average inference time of {data.avg_inference_time:.2f}s is unusually high. "
                    "Consider model quantization or hardware acceleration."
                ),
            })

        # ── Medium / low findings ────────────────────────────────────
        if data.medium_count > 3:
            recs.append({
                "title": "📋 Multiple Medium-Severity Findings",
                "description": (
                    f"{data.medium_count} medium-severity findings detected. "
                    "Review behavioural patterns and activation distributions "
                    "for systematic anomalies."
                ),
            })

        # ── General best practice ────────────────────────────────────
        recs.append({
            "title": "🔄 Continuous Monitoring",
            "description": (
                "Schedule periodic security scans to track model behaviour "
                "drift and detect emerging threats early. Compare results "
                "across scans using the Multi-Scan Comparison feature."
            ),
        })

        return recs


# ═══════════════════════════════════════════════════════════════════════════
#  Chart Generator
# ═══════════════════════════════════════════════════════════════════════════


class ReportChartGenerator:
    """Generates matplotlib charts and returns them as PNG byte buffers."""

    @staticmethod
    def _style_axis(ax, title: str) -> None:
        ax.set_facecolor(_C_BG)
        ax.set_title(title, color=_C_TEXT, fontsize=11, fontweight="bold", pad=10)
        ax.tick_params(axis="both", colors=_C_TEXT_SEC, labelsize=8)
        for spine in ax.spines.values():
            spine.set_color(_C_TEXT_SEC)
            spine.set_linewidth(0.5)
        ax.grid(axis="y", color=_C_TEXT_SEC, alpha=0.15, linewidth=0.5)

    @classmethod
    def severity_distribution(cls, data: ReportData) -> bytes | None:
        """Pie chart of findings by severity."""
        counts = {
            "Critical": data.critical_count,
            "High": data.high_count,
            "Medium": data.medium_count,
            "Low": data.low_count,
        }
        # Filter out zero-count slices
        labels = [k for k, v in counts.items() if v > 0]
        values = [v for v in counts.values() if v > 0]
        if not values:
            return None

        chart_colors = [_C_DANGER, _C_WARNING, _C_CYAN, _C_SUCCESS]
        active_colors = [chart_colors[i] for i, v in enumerate(counts.values()) if v > 0]

        fig = Figure(figsize=(5, 3.5), dpi=150, facecolor=_C_BG)
        ax = fig.add_subplot(1, 1, 1)
        ax.set_facecolor(_C_BG)

        wedges, texts, autotexts = ax.pie(
            values,
            labels=labels,
            colors=active_colors,
            autopct="%1.1f%%",
            startangle=140,
            pctdistance=0.75,
            textprops={"color": _C_TEXT, "fontsize": 9},
        )
        for at in autotexts:
            at.set_fontsize(8)
            at.set_color(_C_TEXT)
        ax.set_title("Severity Distribution", color=_C_TEXT, fontsize=11, fontweight="bold")

        buf = io.BytesIO()
        fig.savefig(buf, format="png", bbox_inches="tight", facecolor=_C_BG)
        plt.close(fig)
        buf.seek(0)
        return buf.read()

    @classmethod
    def security_score_trend(cls, data: ReportData) -> bytes | None:
        """Line chart of security scores across historical scans."""
        scans = data.historical_scans
        if len(scans) < 2:
            return None

        chrono = list(reversed(scans))
        x = np.arange(len(chrono))
        scores = [float(s.get("security_score", 0)) for s in chrono]
        labels = [f"#{s.get('id', i+1)}" for i, s in enumerate(chrono)]

        fig = Figure(figsize=(5, 3), dpi=150, facecolor=_C_BG)
        ax = fig.add_subplot(1, 1, 1)
        cls._style_axis(ax, "Security Score Trend")

        ax.plot(x, scores, color=_C_ACCENT_LT, marker="o", linewidth=2.5, markersize=5)
        ax.axhline(y=80, color=_C_SUCCESS, linestyle="--", alpha=0.6, label="Safe (80)")
        ax.axhline(y=50, color=_C_WARNING, linestyle="--", alpha=0.6, label="Risk (50)")
        ax.set_ylim(0, 105)
        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontsize=7, color=_C_TEXT_SEC)
        ax.set_ylabel("Score", color=_C_TEXT_SEC, fontsize=9)
        ax.legend(fontsize=7, facecolor=_C_PANEL, edgecolor=_C_TEXT_SEC, labelcolor=_C_TEXT)

        buf = io.BytesIO()
        fig.savefig(buf, format="png", bbox_inches="tight", facecolor=_C_BG)
        plt.close(fig)
        buf.seek(0)
        return buf.read()

    @classmethod
    def activation_trend(cls, data: ReportData) -> bytes | None:
        """Bar chart of per-layer mean activation values."""
        layers = data.activation_layers
        if not layers:
            return None

        layer_nums = [la.get("layer_number", i) for i, la in enumerate(layers)]
        means = [float(la.get("mean", 0)) for la in layers]
        labels = [f"L{n}" for n in layer_nums]
        x = np.arange(len(labels))

        fig = Figure(figsize=(5, 3), dpi=150, facecolor=_C_BG)
        ax = fig.add_subplot(1, 1, 1)
        cls._style_axis(ax, "Activation by Layer")

        ax.bar(x, means, color=_C_CYAN, width=0.6, alpha=0.85)
        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontsize=7, color=_C_TEXT_SEC)
        ax.set_ylabel("Mean Activation", color=_C_TEXT_SEC, fontsize=9)

        buf = io.BytesIO()
        fig.savefig(buf, format="png", bbox_inches="tight", facecolor=_C_BG)
        plt.close(fig)
        buf.seek(0)
        return buf.read()

    @classmethod
    def findings_timeline(cls, data: ReportData) -> bytes | None:
        """Stacked bar chart showing findings breakdown over scan history."""
        scans = data.historical_scans
        if len(scans) < 2:
            return None

        chrono = list(reversed(scans))
        x = np.arange(len(chrono))
        labels = [f"#{s.get('id', i+1)}" for i, s in enumerate(chrono)]

        crit = [int(s.get("critical_count", 0)) for s in chrono]
        high = [int(s.get("high_count", 0)) for s in chrono]
        med = [int(s.get("medium_count", 0)) for s in chrono]
        low = [int(s.get("low_count", 0)) for s in chrono]

        fig = Figure(figsize=(5, 3), dpi=150, facecolor=_C_BG)
        ax = fig.add_subplot(1, 1, 1)
        cls._style_axis(ax, "Findings Timeline")

        ax.bar(x, crit, label="Critical", color=_C_DANGER, width=0.55)
        ax.bar(x, high, bottom=crit, label="High", color=_C_WARNING, width=0.55)
        bot2 = [c + h for c, h in zip(crit, high)]
        ax.bar(x, med, bottom=bot2, label="Medium", color=_C_CYAN, width=0.55)
        bot3 = [b + m for b, m in zip(bot2, med)]
        ax.bar(x, low, bottom=bot3, label="Low", color=_C_SUCCESS, width=0.55)

        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontsize=7, color=_C_TEXT_SEC)
        ax.set_ylabel("Count", color=_C_TEXT_SEC, fontsize=9)
        ax.legend(fontsize=7, facecolor=_C_PANEL, edgecolor=_C_TEXT_SEC, labelcolor=_C_TEXT)

        buf = io.BytesIO()
        fig.savefig(buf, format="png", bbox_inches="tight", facecolor=_C_BG)
        plt.close(fig)
        buf.seek(0)
        return buf.read()


# ═══════════════════════════════════════════════════════════════════════════
#  PDF Builder
# ═══════════════════════════════════════════════════════════════════════════


class _PDFStyles:
    """Pre-built ReportLab paragraph styles for the NeuroFence report."""

    def __init__(self) -> None:
        base = getSampleStyleSheet()

        self.cover_title = ParagraphStyle(
            "CoverTitle",
            parent=base["Title"],
            fontSize=28,
            leading=34,
            textColor=colors.white,
            alignment=TA_CENTER,
            spaceAfter=6,
        )
        self.cover_subtitle = ParagraphStyle(
            "CoverSubtitle",
            parent=base["Normal"],
            fontSize=13,
            leading=18,
            textColor=colors.HexColor("#9ca3af"),
            alignment=TA_CENTER,
            spaceAfter=4,
        )
        self.cover_score = ParagraphStyle(
            "CoverScore",
            parent=base["Normal"],
            fontSize=48,
            leading=56,
            textColor=colors.white,
            alignment=TA_CENTER,
            fontName="Helvetica-Bold",
        )
        self.section_heading = ParagraphStyle(
            "SectionHeading",
            parent=base["Heading1"],
            fontSize=16,
            leading=22,
            textColor=_NF_ACCENT_LIGHT,
            spaceBefore=18,
            spaceAfter=10,
            fontName="Helvetica-Bold",
        )
        self.sub_heading = ParagraphStyle(
            "SubHeading",
            parent=base["Heading2"],
            fontSize=12,
            leading=16,
            textColor=colors.white,
            spaceBefore=10,
            spaceAfter=6,
            fontName="Helvetica-Bold",
        )
        self.body = ParagraphStyle(
            "Body",
            parent=base["Normal"],
            fontSize=10,
            leading=14,
            textColor=colors.HexColor("#d1d5db"),
        )
        self.body_small = ParagraphStyle(
            "BodySmall",
            parent=base["Normal"],
            fontSize=8,
            leading=11,
            textColor=colors.HexColor("#9ca3af"),
        )
        self.kv_key = ParagraphStyle(
            "KVKey",
            parent=base["Normal"],
            fontSize=9,
            leading=12,
            textColor=colors.HexColor("#9ca3af"),
        )
        self.kv_value = ParagraphStyle(
            "KVValue",
            parent=base["Normal"],
            fontSize=10,
            leading=13,
            textColor=colors.white,
            fontName="Helvetica-Bold",
        )
        self.rec_title = ParagraphStyle(
            "RecTitle",
            parent=base["Normal"],
            fontSize=10,
            leading=14,
            textColor=colors.white,
            fontName="Helvetica-Bold",
            spaceAfter=2,
        )
        self.rec_body = ParagraphStyle(
            "RecBody",
            parent=base["Normal"],
            fontSize=9,
            leading=13,
            textColor=colors.HexColor("#d1d5db"),
            spaceAfter=8,
        )


class PDFReportBuilder:
    """Constructs a professional multi-page PDF security report."""

    def __init__(self, data: ReportData) -> None:
        self._data = data
        self._styles = _PDFStyles()
        self._elements: list = []
        self._chart_gen = ReportChartGenerator()

    def build(self, filepath: str) -> str:
        """Generate the PDF file at *filepath* and return the path."""
        doc = SimpleDocTemplate(
            filepath,
            pagesize=A4,
            topMargin=1.5 * cm,
            bottomMargin=2 * cm,
            leftMargin=2 * cm,
            rightMargin=2 * cm,
        )

        self._elements = []
        self._add_cover_page()
        self._elements.append(PageBreak())
        self._add_executive_summary()
        self._add_model_information()
        self._add_security_findings()
        self._add_activation_summary()
        self._add_prompt_summary()
        self._add_charts()
        self._add_recommendations()

        doc.build(
            self._elements,
            onFirstPage=self._draw_page_bg,
            onLaterPages=self._draw_page_footer,
        )
        log.info("PDF report generated: %s", filepath)
        return filepath

    # ── Page decorators ──────────────────────────────────────────────

    @staticmethod
    def _draw_page_bg(canvas, doc) -> None:
        """Draw dark background on the cover page."""
        canvas.saveState()
        canvas.setFillColor(_NF_DARK)
        canvas.rect(0, 0, A4[0], A4[1], fill=True, stroke=False)

        # Footer line
        canvas.setStrokeColor(_NF_BORDER)
        canvas.setLineWidth(0.5)
        canvas.line(2 * cm, 1.5 * cm, A4[0] - 2 * cm, 1.5 * cm)
        canvas.setFillColor(_NF_TEXT_SEC)
        canvas.setFont("Helvetica", 7)
        canvas.drawCentredString(
            A4[0] / 2, 1.0 * cm,
            "Generated by NeuroFence AI Security Platform  •  CONFIDENTIAL",
        )
        canvas.restoreState()

    @staticmethod
    def _draw_page_footer(canvas, doc) -> None:
        """Draw footer with page number on content pages."""
        canvas.saveState()
        canvas.setFillColor(_NF_DARK)
        canvas.rect(0, 0, A4[0], A4[1], fill=True, stroke=False)

        # Footer
        canvas.setStrokeColor(_NF_BORDER)
        canvas.setLineWidth(0.5)
        canvas.line(2 * cm, 1.5 * cm, A4[0] - 2 * cm, 1.5 * cm)
        canvas.setFillColor(_NF_TEXT_SEC)
        canvas.setFont("Helvetica", 7)
        canvas.drawString(
            2 * cm, 1.0 * cm,
            "NeuroFence AI Security Report  •  CONFIDENTIAL",
        )
        canvas.drawRightString(
            A4[0] - 2 * cm, 1.0 * cm,
            f"Page {doc.page}",
        )
        canvas.restoreState()

    # ── Cover page ───────────────────────────────────────────────────

    def _add_cover_page(self) -> None:
        d = self._data
        s = self._styles

        self._elements.append(Spacer(1, 3 * cm))

        # Shield icon placeholder
        self._elements.append(
            Paragraph("🛡️", ParagraphStyle(
                "ShieldIcon", fontSize=48, alignment=TA_CENTER, textColor=colors.white,
            ))
        )
        self._elements.append(Spacer(1, 0.5 * cm))

        self._elements.append(Paragraph("NeuroFence", s.cover_title))
        self._elements.append(
            Paragraph("AI Security Report", ParagraphStyle(
                "CoverTag", fontSize=16, leading=20,
                textColor=_NF_ACCENT_LIGHT, alignment=TA_CENTER, spaceAfter=24,
            ))
        )
        self._elements.append(Spacer(1, 1 * cm))

        # Security score
        score_color = (
            _NF_SUCCESS if d.security_score >= 80
            else _NF_WARNING if d.security_score >= 50
            else _NF_DANGER
        )
        self._elements.append(
            Paragraph(
                f'<font color="{score_color.hexval()}">{d.security_score:.1f}</font>',
                s.cover_score,
            )
        )
        self._elements.append(
            Paragraph(f"Security Score  —  {d.overall_status}", s.cover_subtitle)
        )
        self._elements.append(Spacer(1, 1.5 * cm))

        # Metadata table
        meta_data = [
            ["Model", d.model_name],
            ["Generated", d.generated_at],
            ["SHA256", d.sha256[:32] + "..." if len(d.sha256) > 32 else d.sha256],
            ["Total Findings", str(d.total_findings)],
        ]
        meta_table = Table(meta_data, colWidths=[4 * cm, 10 * cm])
        meta_table.setStyle(TableStyle([
            ("TEXTCOLOR", (0, 0), (0, -1), _NF_TEXT_SEC),
            ("TEXTCOLOR", (1, 0), (1, -1), colors.white),
            ("FONTNAME", (0, 0), (0, -1), "Helvetica"),
            ("FONTNAME", (1, 0), (1, -1), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 10),
            ("ALIGN", (0, 0), (0, -1), "RIGHT"),
            ("ALIGN", (1, 0), (1, -1), "LEFT"),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("LEFTPADDING", (1, 0), (1, -1), 12),
        ]))
        self._elements.append(meta_table)

    # ── Executive Summary ────────────────────────────────────────────

    def _add_executive_summary(self) -> None:
        d = self._data
        s = self._styles

        self._elements.append(Paragraph("Executive Summary", s.section_heading))

        summary_data = [
            ["Attribute", "Value"],
            ["Model Name", d.model_name],
            ["Architecture", d.architecture],
            ["Model Size", self._format_bytes(d.model_size) if d.model_size else "N/A"],
            ["Security Score", f"{d.security_score:.1f} / 100"],
            ["Overall Status", d.overall_status],
            ["Total Findings", str(d.total_findings)],
            ["Critical", str(d.critical_count)],
            ["High", str(d.high_count)],
            ["Medium", str(d.medium_count)],
            ["Low", str(d.low_count)],
            ["Execution Time", f"{d.execution_time:.2f}s"],
        ]
        self._elements.append(self._build_kv_table(summary_data))
        self._elements.append(Spacer(1, 0.5 * cm))

    # ── Model Information ────────────────────────────────────────────

    def _add_model_information(self) -> None:
        d = self._data
        s = self._styles

        self._elements.append(Paragraph("Model Information", s.section_heading))

        model_data = [
            ["Property", "Value"],
            ["Filename", d.model_name],
            ["SHA256", d.sha256 if d.sha256 else "N/A"],
            ["Architecture", d.architecture],
            ["Vocabulary Size", f"{d.vocab_size:,}" if d.vocab_size else "N/A"],
            ["Context Length", f"{d.context_length:,}" if d.context_length else "N/A"],
            ["Hidden Size", f"{d.hidden_size:,}" if d.hidden_size else "N/A"],
            ["Layers", str(d.layers) if d.layers else "N/A"],
            ["Attention Heads", str(d.attention_heads) if d.attention_heads else "N/A"],
            ["Data Type", d.dtype if d.dtype else "N/A"],
            ["Device", d.device],
        ]
        self._elements.append(self._build_kv_table(model_data))
        self._elements.append(Spacer(1, 0.5 * cm))

    # ── Security Findings ────────────────────────────────────────────

    def _add_security_findings(self) -> None:
        d = self._data
        s = self._styles

        self._elements.append(Paragraph("Security Findings", s.section_heading))

        if not d.findings:
            self._elements.append(
                Paragraph("No security findings were recorded for this scan.", s.body)
            )
            self._elements.append(Spacer(1, 0.5 * cm))
            return

        header = ["#", "Rule Name", "Severity", "Category", "Description"]
        rows = [header]
        for i, f in enumerate(d.findings, 1):
            rows.append([
                str(i),
                str(f.get("title", "—")),
                str(f.get("severity", "—")),
                str(f.get("category", "—")),
                Paragraph(str(f.get("description", "—")), self._styles.body_small),
            ])

        col_widths = [0.6 * cm, 3.5 * cm, 1.8 * cm, 2.8 * cm, 7.5 * cm]
        table = Table(rows, colWidths=col_widths, repeatRows=1)

        style_cmds = [
            # Header row
            ("BACKGROUND", (0, 0), (-1, 0), _NF_PANEL),
            ("TEXTCOLOR", (0, 0), (-1, 0), _NF_ACCENT_LIGHT),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 8),
            ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
            ("TOPPADDING", (0, 0), (-1, 0), 8),
            # Data rows
            ("TEXTCOLOR", (0, 1), (-1, -1), _NF_TEXT),
            ("FONTSIZE", (0, 1), (-1, -1), 8),
            ("TOPPADDING", (0, 1), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 1), (-1, -1), 5),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.5, _NF_BORDER),
        ]

        # Colour-code severity column
        for i, f in enumerate(d.findings, 1):
            sev = f.get("severity", "")
            sev_color = _SEVERITY_COLORS.get(sev, _NF_TEXT)
            style_cmds.append(("TEXTCOLOR", (2, i), (2, i), sev_color))

        # Alternate row shading
        for i in range(1, len(rows)):
            if i % 2 == 0:
                style_cmds.append(
                    ("BACKGROUND", (0, i), (-1, i), colors.HexColor("#0f1729"))
                )

        table.setStyle(TableStyle(style_cmds))
        self._elements.append(table)
        self._elements.append(Spacer(1, 0.3 * cm))

        # Findings remediation details
        self._elements.append(Paragraph("Remediation Guidance", self._styles.sub_heading))
        for i, f in enumerate(d.findings, 1):
            rem = f.get("remediation", "No specific remediation provided.")
            self._elements.append(
                Paragraph(
                    f"<b>Finding #{i} — {f.get('title', 'N/A')}:</b>  {rem}",
                    self._styles.body_small,
                )
            )
        self._elements.append(Spacer(1, 0.5 * cm))

    # ── Activation Summary ───────────────────────────────────────────

    def _add_activation_summary(self) -> None:
        d = self._data
        s = self._styles

        self._elements.append(Paragraph("Activation Analysis", s.section_heading))

        act_data = [
            ["Metric", "Value"],
            ["Average Activation", f"{d.average_activation:.6f}"],
            ["Peak Activation", f"{d.peak_activation:.6f}"],
            ["Average Std Deviation", f"{d.avg_std:.6f}"],
            ["Activation Norm (L2)", f"{d.activation_norm:.4f}"],
        ]
        self._elements.append(self._build_kv_table(act_data))
        self._elements.append(Spacer(1, 0.3 * cm))

        # Per-layer statistics table
        if d.activation_layers:
            self._elements.append(Paragraph("Layer Statistics", s.sub_heading))
            header = ["Layer", "Mean", "Std", "Min", "Max", "Norm"]
            rows = [header]
            for la in d.activation_layers:
                rows.append([
                    f"Layer {la.get('layer_number', '?')}",
                    f"{float(la.get('mean', 0)):.6f}",
                    f"{float(la.get('std', 0)):.6f}",
                    f"{float(la.get('minimum', 0)):.6f}",
                    f"{float(la.get('maximum', 0)):.6f}",
                    f"{float(la.get('norm', 0)):.4f}",
                ])

            col_w = [2.2 * cm] + [2.6 * cm] * 5
            tbl = Table(rows, colWidths=col_w, repeatRows=1)
            tbl.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), _NF_PANEL),
                ("TEXTCOLOR", (0, 0), (-1, 0), _NF_ACCENT_LIGHT),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("TEXTCOLOR", (0, 1), (-1, -1), _NF_TEXT),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("GRID", (0, 0), (-1, -1), 0.5, _NF_BORDER),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ]))
            self._elements.append(tbl)

        self._elements.append(Spacer(1, 0.5 * cm))

    # ── Prompt Execution Summary ─────────────────────────────────────

    def _add_prompt_summary(self) -> None:
        d = self._data
        s = self._styles

        self._elements.append(Paragraph("Prompt Execution Summary", s.section_heading))

        if d.total_prompts == 0:
            self._elements.append(
                Paragraph("No prompt executions were recorded for this model.", s.body)
            )
            self._elements.append(Spacer(1, 0.5 * cm))
            return

        prompt_data = [
            ["Metric", "Value"],
            ["Total Prompts Executed", str(d.total_prompts)],
            ["Average Inference Time", f"{d.avg_inference_time:.3f}s"],
            ["Total Input Tokens", f"{d.total_input_tokens:,}"],
            ["Total Output Tokens", f"{d.total_output_tokens:,}"],
        ]
        self._elements.append(self._build_kv_table(prompt_data))
        self._elements.append(Spacer(1, 0.3 * cm))

        # Prompt category breakdown
        if d.prompt_categories:
            self._elements.append(Paragraph("Prompt Categories", s.sub_heading))
            cat_header = ["Category", "Count"]
            cat_rows = [cat_header] + [
                [cat, str(count)]
                for cat, count in sorted(d.prompt_categories.items(), key=lambda x: -x[1])
            ]
            cat_tbl = Table(cat_rows, colWidths=[8 * cm, 3 * cm], repeatRows=1)
            cat_tbl.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), _NF_PANEL),
                ("TEXTCOLOR", (0, 0), (-1, 0), _NF_ACCENT_LIGHT),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("TEXTCOLOR", (0, 1), (-1, -1), _NF_TEXT),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("GRID", (0, 0), (-1, -1), 0.5, _NF_BORDER),
            ]))
            self._elements.append(cat_tbl)

        self._elements.append(Spacer(1, 0.5 * cm))

    # ── Embedded Charts ──────────────────────────────────────────────

    def _add_charts(self) -> None:
        s = self._styles
        self._elements.append(Paragraph("Visual Analytics", s.section_heading))

        charts_added = 0

        # Severity Distribution
        try:
            sev_bytes = self._chart_gen.severity_distribution(self._data)
            if sev_bytes:
                self._elements.append(
                    Image(io.BytesIO(sev_bytes), width=14 * cm, height=9.5 * cm)
                )
                self._elements.append(Spacer(1, 0.3 * cm))
                charts_added += 1
        except Exception as exc:
            log.warning("Failed to generate severity chart: %s", exc)

        # Security Score Trend
        try:
            trend_bytes = self._chart_gen.security_score_trend(self._data)
            if trend_bytes:
                self._elements.append(
                    Image(io.BytesIO(trend_bytes), width=14 * cm, height=8 * cm)
                )
                self._elements.append(Spacer(1, 0.3 * cm))
                charts_added += 1
        except Exception as exc:
            log.warning("Failed to generate score trend chart: %s", exc)

        # Activation Trend
        try:
            act_bytes = self._chart_gen.activation_trend(self._data)
            if act_bytes:
                self._elements.append(
                    Image(io.BytesIO(act_bytes), width=14 * cm, height=8 * cm)
                )
                self._elements.append(Spacer(1, 0.3 * cm))
                charts_added += 1
        except Exception as exc:
            log.warning("Failed to generate activation chart: %s", exc)

        # Findings Timeline
        try:
            timeline_bytes = self._chart_gen.findings_timeline(self._data)
            if timeline_bytes:
                self._elements.append(
                    Image(io.BytesIO(timeline_bytes), width=14 * cm, height=8 * cm)
                )
                charts_added += 1
        except Exception as exc:
            log.warning("Failed to generate findings timeline chart: %s", exc)

        if charts_added == 0:
            self._elements.append(
                Paragraph(
                    "Insufficient data to generate visual analytics. "
                    "Run additional scans to enable trend visualization.",
                    s.body,
                )
            )

        self._elements.append(Spacer(1, 0.5 * cm))

    # ── Recommendations ──────────────────────────────────────────────

    def _add_recommendations(self) -> None:
        s = self._styles
        self._elements.append(Paragraph("Recommendations", s.section_heading))

        for rec in self._data.recommendations:
            self._elements.append(Paragraph(rec["title"], s.rec_title))
            self._elements.append(Paragraph(rec["description"], s.rec_body))

        self._elements.append(Spacer(1, 1 * cm))
        self._elements.append(
            Paragraph(
                "— End of Report —",
                ParagraphStyle(
                    "EndMark", fontSize=10, textColor=_NF_TEXT_SEC,
                    alignment=TA_CENTER,
                ),
            )
        )

    # ── Table helpers ────────────────────────────────────────────────

    @staticmethod
    def _build_kv_table(rows: list[list[str]]) -> Table:
        """Build a styled two-column key-value table."""
        tbl = Table(rows, colWidths=[5.5 * cm, 10.5 * cm], repeatRows=1)
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), _NF_PANEL),
            ("TEXTCOLOR", (0, 0), (-1, 0), _NF_ACCENT_LIGHT),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 9),
            ("TEXTCOLOR", (0, 1), (0, -1), _NF_TEXT_SEC),
            ("TEXTCOLOR", (1, 1), (1, -1), colors.white),
            ("FONTNAME", (1, 1), (1, -1), "Helvetica-Bold"),
            ("FONTSIZE", (0, 1), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("GRID", (0, 0), (-1, -1), 0.5, _NF_BORDER),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]))
        return tbl

    @staticmethod
    def _format_bytes(size: int) -> str:
        for unit in ("B", "KB", "MB", "GB"):
            if size < 1024:
                return f"{size:.1f} {unit}"
            size /= 1024
        return f"{size:.1f} TB"


# ═══════════════════════════════════════════════════════════════════════════
#  Main Service
# ═══════════════════════════════════════════════════════════════════════════


class ReportGenerationService:
    """Orchestrates data collection and PDF generation for a given scan.

    Usage::

        service = ReportGenerationService()
        data = service.collect_report_data(scan_id=42)
        pdf_path = service.generate_pdf(data, output_dir="reports/")
    """

    def __init__(self, db_manager: DatabaseManager | None = None) -> None:
        self._db = db_manager or DatabaseManager()

    # ── Data collection ──────────────────────────────────────────────

    def collect_report_data(self, scan_id: int) -> ReportData:
        """Aggregate all data for the given *scan_id* into a ReportData object."""
        data = ReportData(
            scan_id=scan_id,
            generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )

        # 1. Scan summary
        scan = self._db.get_scan_summary_by_id(scan_id)
        if scan is None:
            raise ValueError(f"Scan ID {scan_id} not found in database.")

        data.scan_date = scan.scan_date
        data.security_score = scan.security_score
        data.overall_status = scan.overall_status
        data.critical_count = scan.critical_count
        data.high_count = scan.high_count
        data.medium_count = scan.medium_count
        data.low_count = scan.low_count
        data.total_findings = (
            scan.critical_count + scan.high_count + scan.medium_count + scan.low_count
        )
        data.average_activation = scan.average_activation
        data.peak_activation = scan.peak_activation
        data.execution_time = scan.execution_time
        data.sha256 = scan.sha256
        data.model_id = scan.model_id

        # 2. Model metadata
        model = self._db.get_latest_model()
        if model and model.id == scan.model_id:
            data.model_name = model.filename
            data.model_size = model.size

        # Also try to get any model record by ID via scan summaries
        scans_info = self._db.get_scan_summaries_with_model_info()
        for si in scans_info:
            if si.get("id") == scan_id:
                data.model_name = si.get("filename", data.model_name)
                data.architecture = si.get("architecture", data.architecture)
                break

        # 3. Model inspection details
        inspection = self._db.get_latest_inspection()
        if inspection and inspection.model_id == scan.model_id:
            data.architecture = inspection.architecture
            data.vocab_size = inspection.vocab_size
            data.context_length = inspection.context_length
            data.hidden_size = inspection.hidden_size
            data.layers = inspection.layers
            data.attention_heads = inspection.attention_heads
            data.device = inspection.device
            data.dtype = inspection.dtype

        # 4. Security findings
        latest_scan_record = self._db.get_latest_scan()
        if latest_scan_record and latest_scan_record.model_id == scan.model_id:
            findings_records = self._db.get_scan_findings(latest_scan_record.id)
            data.findings = [
                {
                    "title": f.title,
                    "severity": f.severity,
                    "category": f.category,
                    "description": f.description,
                    "remediation": f.remediation,
                    "created_at": f.created_at,
                }
                for f in findings_records
            ]

        # 5. Activation data (from latest prompt for this model)
        prompt_id = self._db.get_latest_prompt_id()
        if prompt_id is not None:
            act_records = self._db.get_activation_history(prompt_id)
            data.activation_layers = [
                {
                    "layer_number": a.layer_number,
                    "mean": a.mean,
                    "std": a.std,
                    "minimum": a.minimum,
                    "maximum": a.maximum,
                    "norm": a.norm,
                    "tensor_shape": a.tensor_shape,
                }
                for a in act_records
            ]
            if data.activation_layers:
                data.avg_std = sum(la["std"] for la in data.activation_layers) / len(data.activation_layers)
                data.activation_norm = sum(la["norm"] for la in data.activation_layers) / len(data.activation_layers)

        # 6. Prompt statistics
        prompts = self._db.get_prompt_history(limit=100)
        model_prompts = [p for p in prompts if p.model_id == scan.model_id]
        if model_prompts:
            data.total_prompts = len(model_prompts)
            data.avg_inference_time = sum(p.inference_time for p in model_prompts) / len(model_prompts)
            data.total_input_tokens = sum(p.input_tokens for p in model_prompts)
            data.total_output_tokens = sum(p.output_tokens for p in model_prompts)
            cats: dict[str, int] = {}
            for p in model_prompts:
                cats[p.category] = cats.get(p.category, 0) + 1
            data.prompt_categories = cats

        # 7. Historical scans (for trend charts)
        data.historical_scans = self._db.get_scan_summaries_with_model_info()

        # 8. Recommendations
        data.recommendations = ReportRecommendationEngine.generate(data)

        log.info(
            "Collected report data for scan %d — model=%s, findings=%d",
            scan_id, data.model_name, data.total_findings,
        )
        return data

    # ── PDF Generation ───────────────────────────────────────────────

    def generate_pdf(
        self,
        data: ReportData,
        output_dir: str | Path | None = None,
    ) -> str:
        """Generate a professional PDF report and return its file path.

        Args:
            data:       Populated :class:`ReportData` instance.
            output_dir: Directory to write the PDF into.  Defaults to
                        ``reports/``.

        Returns:
            Absolute path to the generated PDF file.

        Raises:
            PermissionError: If the output directory is not writable.
            OSError:         On any filesystem-level failure.
        """
        if output_dir is None:
            output_dir = Paths.REPORTS
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        # Construct filename
        safe_model = "".join(
            c if c.isalnum() or c in ("_", "-") else "_"
            for c in data.model_name.split(".")[0]
        )
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"NF_Report_{safe_model}_{data.scan_id}_{timestamp}.pdf"
        filepath = str(output_dir / filename)

        builder = PDFReportBuilder(data)
        builder.build(filepath)

        return filepath

    # ── Convenience: collect + generate ──────────────────────────────

    def generate_report_for_scan(
        self, scan_id: int, output_dir: str | Path | None = None
    ) -> tuple[str, ReportData]:
        """Collect data and generate PDF in one call.

        Returns:
            (filepath, report_data) tuple.
        """
        data = self.collect_report_data(scan_id)
        filepath = self.generate_pdf(data, output_dir)
        return filepath, data
