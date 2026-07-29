"""Settings page for NeuroFence AI Security.

Full-page configuration view providing:
- Application Theme settings
- Default Scan Parameters (Temperature, Top-P, Top-K, Max Tokens)
- Database Location & Copy Path
- Export Directory & Open Folder
- Logging Level configuration
- Model Cache & Storage directories
- About NeuroFence information section
"""

from __future__ import annotations

import logging
import os
import platform
import subprocess
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpacerItem,
    QVBoxLayout,
    QWidget,
)

from config.settings import AppConfig, Paths, ThemeColors
from ui.styles import SETTINGS_STYLESHEET

log = logging.getLogger(__name__)
_T = ThemeColors()


class SettingsPage(QWidget):
    """Full-page Settings and Application Configuration widget."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SettingsPageContainer")
        self.setStyleSheet(SETTINGS_STYLESHEET)

        self._build_ui()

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
        title = QLabel("⚙️  Application Settings & Preferences")
        title.setObjectName("AboutTitle")
        layout.addWidget(title)

        sub = QLabel("Configure scan defaults, system storage paths, logging behavior, and workspace preferences.")
        sub.setObjectName("AboutSub")
        layout.addWidget(sub)

        # Card 1: Default Scan Hyperparameters
        layout.addWidget(self._build_scan_defaults_card())

        # Card 2: Environment & Directory Settings
        layout.addWidget(self._build_directories_card())

        # Card 3: Application Preferences & Log Level
        layout.addWidget(self._build_preferences_card())

        # Card 4: About NeuroFence
        layout.addWidget(self._build_about_card())

        layout.addItem(QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding))

        scroll.setWidget(container)
        outer.addWidget(scroll)

    # ── Card 1: Default Scan Settings ────────────────────────────────

    def _build_scan_defaults_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("SettingsSectionCard")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        title = QLabel("🎛️  Default Security Scan Hyperparameters")
        title.setObjectName("SettingsSectionTitle")
        layout.addWidget(title)

        grid = QGridLayout()
        grid.setSpacing(12)

        # Default Temp
        grid.addWidget(self._make_label("Default Temperature:"), 0, 0)
        self._input_temp = QLineEdit("0.7")
        self._input_temp.setObjectName("SettingsInput")
        grid.addWidget(self._input_temp, 0, 1)

        # Default Top-P
        grid.addWidget(self._make_label("Default Top-p:"), 0, 2)
        self._input_top_p = QLineEdit("0.90")
        self._input_top_p.setObjectName("SettingsInput")
        grid.addWidget(self._input_top_p, 0, 3)

        # Default Top-K
        grid.addWidget(self._make_label("Default Top-k:"), 1, 0)
        self._input_top_k = QLineEdit("50")
        self._input_top_k.setObjectName("SettingsInput")
        grid.addWidget(self._input_top_k, 1, 1)

        # Default Max Tokens
        grid.addWidget(self._make_label("Max Tokens:"), 1, 2)
        self._input_max_tokens = QLineEdit("128")
        self._input_max_tokens.setObjectName("SettingsInput")
        grid.addWidget(self._input_max_tokens, 1, 3)

        layout.addLayout(grid)
        return card

    # ── Card 2: Directories & Storage ────────────────────────────────

    def _build_directories_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("SettingsSectionCard")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        title = QLabel("📂  Database Location & Storage Directories")
        title.setObjectName("SettingsSectionTitle")
        layout.addWidget(title)

        grid = QGridLayout()
        grid.setSpacing(12)

        # SQLite Database Path
        db_path = str(Paths.DATABASE / AppConfig.DB_NAME)
        grid.addWidget(self._make_label("SQLite Database:"), 0, 0)
        lbl_db = QLineEdit(db_path)
        lbl_db.setObjectName("SettingsInput")
        lbl_db.setReadOnly(True)
        grid.addWidget(lbl_db, 0, 1)

        btn_copy_db = QPushButton("Copy Path")
        btn_copy_db.setObjectName("SettingsActionBtn")
        btn_copy_db.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_copy_db.clicked.connect(lambda: self._copy_to_clipboard(db_path))
        grid.addWidget(btn_copy_db, 0, 2)

        # Export Directory
        reports_dir = str(Paths.REPORTS)
        grid.addWidget(self._make_label("Export Directory:"), 1, 0)
        lbl_rep = QLineEdit(reports_dir)
        lbl_rep.setObjectName("SettingsInput")
        lbl_rep.setReadOnly(True)
        grid.addWidget(lbl_rep, 1, 1)

        btn_open_rep = QPushButton("Open Folder")
        btn_open_rep.setObjectName("SettingsActionBtn")
        btn_open_rep.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_open_rep.clicked.connect(lambda: self._open_folder(reports_dir))
        grid.addWidget(btn_open_rep, 1, 2)

        # Uploads Cache Directory
        uploads_dir = str(Paths.UPLOADS)
        grid.addWidget(self._make_label("Model Cache:"), 2, 0)
        lbl_up = QLineEdit(uploads_dir)
        lbl_up.setObjectName("SettingsInput")
        lbl_up.setReadOnly(True)
        grid.addWidget(lbl_up, 2, 1)

        btn_open_up = QPushButton("Open Folder")
        btn_open_up.setObjectName("SettingsActionBtn")
        btn_open_up.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_open_up.clicked.connect(lambda: self._open_folder(uploads_dir))
        grid.addWidget(btn_open_up, 2, 2)

        layout.addLayout(grid)
        return card

    # ── Card 3: Preferences & Logging ────────────────────────────────

    def _build_preferences_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("SettingsSectionCard")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        title = QLabel("🎨  Theme & Logging Preferences")
        title.setObjectName("SettingsSectionTitle")
        layout.addWidget(title)

        grid = QGridLayout()
        grid.setSpacing(12)

        # Theme
        grid.addWidget(self._make_label("Application Theme:"), 0, 0)
        self._combo_theme = QComboBox()
        self._combo_theme.setObjectName("SettingsCombo")
        self._combo_theme.addItems(["Fusion Dark (Default)", "Cyberpunk Glow", "OLED Pure Black"])
        grid.addWidget(self._combo_theme, 0, 1)

        # Log Level
        grid.addWidget(self._make_label("Logging Level:"), 0, 2)
        self._combo_log_level = QComboBox()
        self._combo_log_level.setObjectName("SettingsCombo")
        self._combo_log_level.addItems(["INFO", "DEBUG", "WARNING", "ERROR"])
        self._combo_log_level.currentTextChanged.connect(self._on_log_level_changed)
        grid.addWidget(self._combo_log_level, 0, 3)

        layout.addLayout(grid)
        return card

    # ── Card 4: About NeuroFence ─────────────────────────────────────

    def _build_about_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("SettingsSectionCard")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        title = QLabel("ℹ️  About NeuroFence AI Security Platform")
        title.setObjectName("SettingsSectionTitle")
        layout.addWidget(title)

        grid = QGridLayout()
        grid.setSpacing(10)

        grid.addWidget(self._make_label("Version:"), 0, 0)
        grid.addWidget(self._make_val(f"{AppConfig.APP_TITLE} v{AppConfig.VERSION}"), 0, 1)

        grid.addWidget(self._make_label("Organization:"), 0, 2)
        grid.addWidget(self._make_val(f"{AppConfig.ORGANIZATION_NAME} ({AppConfig.ORGANIZATION_DOMAIN})"), 0, 3)

        grid.addWidget(self._make_label("Framework:"), 1, 0)
        grid.addWidget(self._make_val("PyQt6 + PyTorch + ReportLab + SQLite"), 1, 1)

        grid.addWidget(self._make_label("Host OS:"), 1, 2)
        grid.addWidget(self._make_val(f"{platform.system()} {platform.release()} ({platform.machine()})"), 1, 3)

        layout.addLayout(grid)

        desc = QLabel(
            "NeuroFence is an enterprise-grade AI model security scanner designed to inspect hidden layer activations, "
            "evaluate output behavioral safety, detect adversarial perturbations, and issue forensic PDF reports."
        )
        desc.setStyleSheet(f"color: {_T.text_muted}; font-size: 11px; margin-top: 8px;")
        desc.setWordWrap(True)
        layout.addWidget(desc)

        return card

    # ── Helpers & Actions ────────────────────────────────────────────

    def _on_log_level_changed(self, level_str: str) -> None:
        level = getattr(logging, level_str, logging.INFO)
        logging.getLogger().setLevel(level)
        log.info("System log level set to %s", level_str)

    @staticmethod
    def _copy_to_clipboard(text: str) -> None:
        from PyQt6.QtWidgets import QApplication

        clipboard = QApplication.clipboard()
        if clipboard:
            clipboard.setText(text)
            log.info("Copied path to clipboard: %s", text)

    @staticmethod
    def _open_folder(folder_path: str) -> None:
        path = Path(folder_path)
        path.mkdir(parents=True, exist_ok=True)
        system = platform.system()
        try:
            if system == "Darwin":
                subprocess.run(["open", str(path)], check=False)
            elif system == "Windows":
                os.startfile(str(path))
            else:
                subprocess.run(["xdg-open", str(path)], check=False)
        except Exception as exc:
            log.error("Failed to open folder %s: %s", folder_path, exc)

    @staticmethod
    def _make_label(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("SettingsLabel")
        return lbl

    @staticmethod
    def _make_val(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("SettingsValue")
        return lbl
