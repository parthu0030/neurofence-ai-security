"""Reports Page for NeuroFence AI Security.

Provides scan selection, multi-format report generation (PDF / JSON / CSV),
report history with open / delete / re-export actions, and professional
error dialogs.
"""

from __future__ import annotations

import logging
import os
import platform
import subprocess
from pathlib import Path
from typing import Any

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpacerItem,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from config.settings import ThemeColors
from ui.styles import REPORTS_STYLESHEET

log = logging.getLogger(__name__)
_T = ThemeColors()


# ═══════════════════════════════════════════════════════════════════════════
#  Background export worker (prevents UI freeze on PDF generation)
# ═══════════════════════════════════════════════════════════════════════════


class _ExportWorker(QThread):
    """Runs an export operation on a background thread."""

    finished = pyqtSignal(str)   # filepath on success
    errored = pyqtSignal(str)    # error message on failure

    def __init__(
        self,
        export_type: str,
        scan_id: int,
        parent: QThread | None = None,
    ) -> None:
        super().__init__(parent)
        self._export_type = export_type
        self._scan_id = scan_id

    def run(self) -> None:  # noqa: D102
        try:
            from services.export_service import ExportService

            service = ExportService()
            if self._export_type == "PDF":
                path = service.export_pdf(self._scan_id)
            elif self._export_type == "JSON":
                path = service.export_json(self._scan_id)
            elif self._export_type == "CSV":
                path = service.export_csv(self._scan_id)
            else:
                self.errored.emit(f"Unknown export type: {self._export_type}")
                return

            self.finished.emit(path)

        except ValueError as exc:
            self.errored.emit(f"Scan not found: {exc}")
        except PermissionError as exc:
            self.errored.emit(f"Permission denied: {exc}")
        except Exception as exc:
            log.exception("Export failed: %s", exc)
            self.errored.emit(f"Export failed: {exc}")


# ═══════════════════════════════════════════════════════════════════════════
#  Reports Page Widget
# ═══════════════════════════════════════════════════════════════════════════


class ReportsPage(QWidget):
    """Full-featured Reports page with scan selection, export, and history."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ReportsPanelContainer")
        self.setStyleSheet(REPORTS_STYLESHEET)

        self._scan_data: list[dict[str, Any]] = []
        self._worker: _ExportWorker | None = None

        self._build_ui()

    # ── UI Construction ───────────────────────────────────────────────

    def _build_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        container = QWidget()
        container.setStyleSheet(f"background-color: {_T.bg_dark};")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(20)

        # ── 1. Page Header ───────────────────────────────────────────
        header_row = QHBoxLayout()
        header_row.setSpacing(12)

        title = QLabel("📄  Report Generation & Export Center")
        title.setObjectName("ReportsSectionTitle")
        header_row.addWidget(title)

        header_row.addItem(
            QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        )

        refresh_btn = QPushButton("🔄  Refresh")
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.setStyleSheet(
            f"background-color: {_T.bg_input}; color: {_T.text_primary}; "
            f"border: 1px solid {_T.border}; border-radius: 8px; "
            f"padding: 8px 14px; font-weight: 600;"
        )
        refresh_btn.clicked.connect(self.refresh_data)
        header_row.addWidget(refresh_btn)

        layout.addLayout(header_row)

        # ── 2. Generate Report Card ──────────────────────────────────
        gen_card = QFrame()
        gen_card.setObjectName("ReportsGenerateCard")
        gen_layout = QVBoxLayout(gen_card)
        gen_layout.setContentsMargins(20, 18, 20, 18)
        gen_layout.setSpacing(16)

        gen_title = QLabel("🔐  Generate Security Report")
        gen_title.setObjectName("ReportsSectionTitle")
        gen_layout.addWidget(gen_title)

        gen_desc = QLabel(
            "Select a completed scan and choose an export format. "
            "PDF reports include forensic-grade analysis with embedded charts."
        )
        gen_desc.setObjectName("ReportsSubTitle")
        gen_desc.setWordWrap(True)
        gen_layout.addWidget(gen_desc)

        # Scan selector row
        selector_row = QHBoxLayout()
        selector_row.setSpacing(12)

        scan_label = QLabel("Select Scan:")
        scan_label.setStyleSheet(
            f"color: {_T.text_secondary}; font-size: 13px; font-weight: 600;"
        )
        selector_row.addWidget(scan_label)

        self.scan_combo = QComboBox()
        self.scan_combo.setObjectName("ScanSelectorComboReports")
        self.scan_combo.setMinimumWidth(400)
        self.scan_combo.currentIndexChanged.connect(self._on_scan_selected)
        selector_row.addWidget(self.scan_combo, stretch=1)

        gen_layout.addLayout(selector_row)

        # Export buttons row
        btn_row = QHBoxLayout()
        btn_row.setSpacing(14)

        self.pdf_btn = QPushButton("📕  Export PDF")
        self.pdf_btn.setObjectName("ExportPdfBtn")
        self.pdf_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pdf_btn.setEnabled(False)
        self.pdf_btn.clicked.connect(lambda: self._start_export("PDF"))
        btn_row.addWidget(self.pdf_btn)

        self.json_btn = QPushButton("📘  Export JSON")
        self.json_btn.setObjectName("ExportJsonBtn")
        self.json_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.json_btn.setEnabled(False)
        self.json_btn.clicked.connect(lambda: self._start_export("JSON"))
        btn_row.addWidget(self.json_btn)

        self.csv_btn = QPushButton("📗  Export CSV")
        self.csv_btn.setObjectName("ExportCsvBtn")
        self.csv_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.csv_btn.setEnabled(False)
        self.csv_btn.clicked.connect(lambda: self._start_export("CSV"))
        btn_row.addWidget(self.csv_btn)

        btn_row.addItem(
            QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        )

        gen_layout.addLayout(btn_row)

        # Status label
        self.status_label = QLabel("")
        self.status_label.setObjectName("ReportStatusLabel")
        gen_layout.addWidget(self.status_label)

        layout.addWidget(gen_card)

        # ── 3. Report History Card ───────────────────────────────────
        history_card = QFrame()
        history_card.setObjectName("ReportsHistoryCard")
        hist_layout = QVBoxLayout(history_card)
        hist_layout.setContentsMargins(20, 18, 20, 18)
        hist_layout.setSpacing(14)

        hist_header = QHBoxLayout()
        hist_title = QLabel("📂  Report History")
        hist_title.setObjectName("ReportsSectionTitle")
        hist_header.addWidget(hist_title)

        hist_header.addItem(
            QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        )

        self.report_count_label = QLabel("0 reports")
        self.report_count_label.setObjectName("ReportInfoLabel")
        hist_header.addWidget(self.report_count_label)

        hist_layout.addLayout(hist_header)

        # Report history table
        self.history_table = QTableWidget()
        self.history_table.setObjectName("ReportsHistoryTable")
        self.history_table.setColumnCount(7)
        self.history_table.setHorizontalHeaderLabels([
            "Generated At",
            "Model Name",
            "Scan Date",
            "Score",
            "Type",
            "Filename",
            "Actions",
        ])
        self.history_table.verticalHeader().setVisible(False)
        self.history_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.history_table.setShowGrid(False)
        self.history_table.setAlternatingRowColors(False)
        self.history_table.setMinimumHeight(250)

        header = self.history_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)

        hist_layout.addWidget(self.history_table)
        layout.addWidget(history_card)

        # Bottom spacer
        layout.addItem(
            QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)
        )

        scroll.setWidget(container)
        main_layout.addWidget(scroll)

    # ── Public API / Refresh ─────────────────────────────────────────

    def refresh_data(self) -> None:
        """Reload scan list and report history from the database."""
        self._load_scan_list()
        self._load_report_history()

    # ── Scan Selector ────────────────────────────────────────────────

    def _load_scan_list(self) -> None:
        """Populate the scan selector combo from the database."""
        try:
            from services.scan_history_service import ScanHistoryService

            service = ScanHistoryService()
            self._scan_data = service.get_all_scans()
        except Exception as exc:
            log.exception("Failed to load scans for report selector: %s", exc)
            self._scan_data = []

        self.scan_combo.blockSignals(True)
        self.scan_combo.clear()

        if not self._scan_data:
            self.scan_combo.addItem("No completed scans available")
            self._set_export_buttons_enabled(False)
        else:
            for scan in self._scan_data:
                model = scan.get("filename", "Unknown")
                date = str(scan.get("scan_date", ""))[:19]
                score = float(scan.get("security_score", 0))
                status = scan.get("overall_status", "")
                scan_id = scan.get("id", 0)
                self.scan_combo.addItem(
                    f"Scan #{scan_id}  •  {model}  •  {date}  •  {score:.0f}/100  ({status})"
                )
            self._set_export_buttons_enabled(True)

        self.scan_combo.blockSignals(False)

    def _on_scan_selected(self, index: int) -> None:
        """Enable/disable export buttons based on selection validity."""
        has_valid = 0 <= index < len(self._scan_data)
        self._set_export_buttons_enabled(has_valid)

    def _set_export_buttons_enabled(self, enabled: bool) -> None:
        self.pdf_btn.setEnabled(enabled)
        self.json_btn.setEnabled(enabled)
        self.csv_btn.setEnabled(enabled)

    def _get_selected_scan_id(self) -> int | None:
        idx = self.scan_combo.currentIndex()
        if 0 <= idx < len(self._scan_data):
            return int(self._scan_data[idx].get("id", 0))
        return None

    # ── Export Operations ────────────────────────────────────────────

    def _start_export(self, export_type: str) -> None:
        """Launch a background export worker."""
        scan_id = self._get_selected_scan_id()
        if scan_id is None:
            QMessageBox.warning(
                self,
                "No Scan Selected",
                "Please select a completed scan before generating a report.",
            )
            return

        # Prevent concurrent exports
        if self._worker is not None and self._worker.isRunning():
            QMessageBox.information(
                self,
                "Export In Progress",
                "An export is already running. Please wait for it to complete.",
            )
            return

        self._set_export_buttons_enabled(False)
        self.status_label.setText(f"⏳  Generating {export_type} report…")
        self.status_label.setStyleSheet(f"color: {_T.accent_light};")

        self._worker = _ExportWorker(export_type, scan_id)
        self._worker.finished.connect(self._on_export_success)
        self._worker.errored.connect(self._on_export_error)
        self._worker.start()

    def _on_export_success(self, filepath: str) -> None:
        """Handle successful export completion."""
        self._set_export_buttons_enabled(True)
        filename = Path(filepath).name
        self.status_label.setText(f"✔  Report generated: {filename}")
        self.status_label.setStyleSheet(f"color: {_T.success};")

        self._load_report_history()

        # Offer to open the file
        reply = QMessageBox.question(
            self,
            "Report Generated",
            f"Report saved successfully:\n\n{filepath}\n\nWould you like to open it?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._open_file(filepath)

    def _on_export_error(self, error_msg: str) -> None:
        """Handle export failure with a professional dialog."""
        self._set_export_buttons_enabled(True)
        self.status_label.setText(f"✖  Export failed")
        self.status_label.setStyleSheet(f"color: {_T.danger};")

        QMessageBox.critical(
            self,
            "Report Generation Failed",
            f"An error occurred during report generation:\n\n{error_msg}\n\n"
            "Please check that the scan data is valid and the reports "
            "directory is writable.",
        )

    # ── Report History ───────────────────────────────────────────────

    def _load_report_history(self) -> None:
        """Load and display report history from the database."""
        try:
            from services.export_service import ExportService

            service = ExportService()
            reports = service.get_report_history()
        except Exception as exc:
            log.exception("Failed to load report history: %s", exc)
            reports = []

        self.report_count_label.setText(
            f"{len(reports)} report{'s' if len(reports) != 1 else ''}"
        )

        self.history_table.setRowCount(0)
        self.history_table.setRowCount(len(reports))

        type_colors = {
            "PDF": _T.danger,
            "JSON": _T.accent,
            "CSV": _T.success,
        }

        for row_idx, report in enumerate(reports):
            report_id = report.get("id", 0)

            # Col 0: Generated At
            gen_item = QTableWidgetItem(str(report.get("generated_at", "—")))
            gen_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self.history_table.setItem(row_idx, 0, gen_item)

            # Col 1: Model Name
            model_item = QTableWidgetItem(str(report.get("model_name", "Unknown")))
            model_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self.history_table.setItem(row_idx, 1, model_item)

            # Col 2: Scan Date
            scan_date = str(report.get("scan_date", "—"))[:19]
            sd_item = QTableWidgetItem(scan_date)
            sd_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self.history_table.setItem(row_idx, 2, sd_item)

            # Col 3: Score
            score = report.get("security_score")
            if score is not None:
                score_val = float(score)
                score_item = QTableWidgetItem(f"{score_val:.1f}")
                score_color = (
                    _T.success if score_val >= 80
                    else _T.warning if score_val >= 60
                    else _T.danger
                )
                score_item.setForeground(QColor(score_color))
            else:
                score_item = QTableWidgetItem("—")
            score_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self.history_table.setItem(row_idx, 3, score_item)

            # Col 4: Type badge
            rtype = str(report.get("report_type", "—"))
            type_item = QTableWidgetItem(rtype)
            type_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            type_color = type_colors.get(rtype, _T.text_primary)
            type_item.setForeground(QColor(type_color))
            self.history_table.setItem(row_idx, 4, type_item)

            # Col 5: Filename
            fname = str(report.get("filename", "—"))
            fname_display = fname[:35] + "…" if len(fname) > 35 else fname
            fn_item = QTableWidgetItem(fname_display)
            fn_item.setToolTip(fname)
            fn_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self.history_table.setItem(row_idx, 5, fn_item)

            # Col 6: Actions (Open / Delete)
            action_widget = QWidget()
            action_layout = QHBoxLayout(action_widget)
            action_layout.setContentsMargins(2, 2, 2, 2)
            action_layout.setSpacing(6)

            open_btn = QPushButton("📂 Open")
            open_btn.setObjectName("ReportActionBtn")
            open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            open_btn.setFixedHeight(26)
            filepath = str(report.get("filepath", ""))
            open_btn.clicked.connect(
                lambda _chk, fp=filepath: self._open_file(fp)
            )
            action_layout.addWidget(open_btn)

            del_btn = QPushButton("🗑️")
            del_btn.setObjectName("ReportActionBtn")
            del_btn.setToolTip("Delete Report")
            del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            del_btn.setFixedWidth(32)
            del_btn.setFixedHeight(26)
            del_btn.clicked.connect(
                lambda _chk, rid=report_id: self._on_delete_report(rid)
            )
            action_layout.addWidget(del_btn)

            re_export_btn = QPushButton("🔄")
            re_export_btn.setObjectName("ReportActionBtn")
            re_export_btn.setToolTip("Re-export")
            re_export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            re_export_btn.setFixedWidth(32)
            re_export_btn.setFixedHeight(26)
            scan_id_for_re = report.get("scan_id", 0)
            rtype_for_re = rtype
            re_export_btn.clicked.connect(
                lambda _chk, sid=scan_id_for_re, rt=rtype_for_re: self._on_re_export(sid, rt)
            )
            action_layout.addWidget(re_export_btn)

            self.history_table.setCellWidget(row_idx, 6, action_widget)

    # ── Action Handlers ──────────────────────────────────────────────

    def _on_delete_report(self, report_id: int) -> None:
        """Delete a report after user confirmation."""
        reply = QMessageBox.question(
            self,
            "Delete Report",
            f"Are you sure you want to delete report #{report_id}?\n\n"
            "The report file will also be removed from disk.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        try:
            from services.export_service import ExportService

            service = ExportService()
            success = service.delete_report(report_id, delete_file=True)
            if success:
                self.status_label.setText("✔  Report deleted successfully")
                self.status_label.setStyleSheet(f"color: {_T.success};")
            else:
                self.status_label.setText("⚠  Report record not found")
                self.status_label.setStyleSheet(f"color: {_T.warning};")
        except Exception as exc:
            log.exception("Failed to delete report: %s", exc)
            QMessageBox.warning(
                self, "Deletion Failed",
                f"Could not delete report:\n\n{exc}",
            )

        self._load_report_history()

    def _on_re_export(self, scan_id: int, report_type: str) -> None:
        """Re-export a report for the same scan and type."""
        if scan_id:
            self._set_export_buttons_enabled(False)
            self.status_label.setText(f"⏳  Re-exporting {report_type} report…")
            self.status_label.setStyleSheet(f"color: {_T.accent_light};")

            self._worker = _ExportWorker(report_type, scan_id)
            self._worker.finished.connect(self._on_export_success)
            self._worker.errored.connect(self._on_export_error)
            self._worker.start()

    @staticmethod
    def _open_file(filepath: str) -> None:
        """Open a file using the system's default application."""
        if not filepath or not Path(filepath).exists():
            QMessageBox.warning(
                None,
                "File Not Found",
                f"The report file was not found:\n\n{filepath}\n\n"
                "It may have been moved or deleted.",
            )
            return

        try:
            system = platform.system()
            if system == "Darwin":
                subprocess.Popen(["open", filepath])
            elif system == "Windows":
                os.startfile(filepath)
            else:
                subprocess.Popen(["xdg-open", filepath])
        except Exception as exc:
            log.exception("Failed to open file: %s", exc)
            QMessageBox.warning(
                None, "Open Failed",
                f"Could not open the file:\n\n{exc}",
            )
