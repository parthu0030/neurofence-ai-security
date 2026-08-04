# NeuroFence — Offline AI Security Platform (v1.0 Release Candidate)

## Project Overview

**NeuroFence** is a local, offline desktop security application built for auditing large language models (LLMs) before deployment. It evaluates model file integrity, inspects neural layer architecture, extracts runtime activation statistics, identifies behavioral vulnerabilities via automated prompt evaluation, detects activation anomalies, computes security risk scores, and generates forensic PDF reports.

---

## Key Features (v1.0 Production Release)

- 🛡️ **Model Scanner**: 10-stage orchestrated security pipeline (validation, SHA256 fingerprinting, metadata extraction, layer inspection, activation capturing, behavioral fuzzing, anomaly detection, risk scoring, SQLite persistence, PDF generation).
- 💬 **Prompt Engine**: Interactive prompt execution sandbox with hyper-parameter controls (temperature, top-p, top-k, max tokens) and token throughput metrics.
- ⚡ **Activation Tracking**: Forward-hook dynamic tensor capture across layer activations (mean, std, max, min, L2 norm) with visual 2×2 grid charts.
- 📂 **Scan History**: Complete persistent database repository of historical scans with search, sorting, filtering, and metric summaries.
- ⚔️ **Multi-Scan Comparison**: Side-by-side comparison of any two model scans with metric delta calculations and automated improvement/regression verdicts.
- 📊 **Analytics**: Aggregate risk distribution, threat severity breakdown, and multi-scan history trends.
- 📄 **Reports**: Forensic PDF generation with embedded Matplotlib trend charts, executive summaries, finding remediation steps, and key-value metadata tables. Multi-format CSV and JSON exports supported.
- ⚙️ **Settings**: Application preferences, default scan hyperparameters, logging configuration, directory quick-access, and host information.
- 🔔 **Toast Notifications**: PyQt6 signal-driven asynchronous toast overlay system for live status notifications.

---

## Tech Stack & Architecture

- **Language**: Python 3.12+
- **GUI Shell**: PyQt6 (Fusion Dark Theme)
- **Deep Learning Framework**: PyTorch, Hugging Face Transformers, Accelerate, Safetensors
- **Database**: SQLite3 (WAL Mode, Foreign Key Enforcement)
- **Data Visualization**: Matplotlib (`QtAgg` backend)
- **Document Generation**: ReportLab
- **Concurrency**: `QThread` non-blocking worker architecture

---

## Folder Structure

```text
NeuroFence/
├── app.py                         # Application entry point & logging setup
├── requirements.txt               # Dependency manifest
├── README.md                      # Documentation
├── analysis/                      # Activation tensor math & statistics
├── config/                        # Settings, theme colors & prompt categories
├── database/                      # SQLite repositories (models, scans, findings, prompts, activations)
├── reports/                       # Generated PDF security reports
├── scanner/                       # Behavior analyzer, anomaly detector, findings generator & scanner
├── services/                      # Orchestration, upload, loader, tracker, comparison, export, reporting
├── ui/                            # PyQt6 views, cards, panels, navigation, dialogs, styles
├── utils/                         # Device detection, file metadata, SHA256 generator
├── visualization/                 # Matplotlib activation & history charts
└── tests/                         # Integration, unittest & E2E test suite
```

---

## Quick Start Instructions

1. **Activate Virtual Environment**:
   ```bash
   source ../.venv/bin/activate
   ```
2. **Install Dependencies**:
   ```bash
   pip install -r requirements.txt
   ```
3. **Launch NeuroFence Desktop Application**:
   ```bash
   python app.py
   ```
4. **Run Test Suite**:
   ```bash
   python -m unittest discover -s tests -p "test_*.py"
   ```
