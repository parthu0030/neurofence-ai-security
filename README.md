# NeuroFence AI Security

An offline desktop tool for checking a local Hugging Face language model before you use it. It fingerprints and inspects the model, runs test prompts (including jailbreak-style ones), captures per-layer activations, and turns heuristic findings into a risk score and a PDF report.

![Python](https://img.shields.io/badge/Python-3776AB?style=flat&logo=python&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-EE4C2C?style=flat&logo=pytorch&logoColor=white)
![Hugging Face Transformers](https://img.shields.io/badge/Hugging%20Face%20Transformers-FFD21E?style=flat&logo=huggingface&logoColor=black)
![PyQt6](https://img.shields.io/badge/PyQt6-41CD52?style=flat&logo=qt&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?style=flat&logo=sqlite&logoColor=white)
![Status](https://img.shields.io/badge/status-prototype-orange?style=flat)

## Overview

NeuroFence is a PyQt6 desktop application. It loads a causal language model with Hugging Face Transformers, runs it on CPU, CUDA or Apple Silicon (MPS), and audits it through a staged scan pipeline. Each scan is stored in a local SQLite database, so you can browse, compare and export results later. Nothing is sent over the network.

**Problem it solves:** Teams often download open-weight models and run them without checking what they loaded or how the model behaves. NeuroFence gives a single offline workflow for that check. It records the file hash and architecture, sees how the model responds to normal, edge-case and jailbreak prompts, and looks for unusual activation patterns. The result is a report you can keep or share.

The application code lives in [`NeuroFence/`](NeuroFence/).

## Features

**Model intake**
- Upload a `.safetensors`, `.bin` or `.pt` file through a file dialog or drag-and-drop. The file is copied into `NeuroFence/uploads/` and recorded in SQLite.
- SHA-256 fingerprint and file metadata (size, extension, timestamps).
- Architecture inspection through `AutoConfig` / `AutoModelForCausalLM`: layer count, hidden size, vocabulary size, context length, attention heads, parameter count, dtype and device.
- Automatic device selection: CUDA, then Apple Silicon MPS, then CPU.

**Scan pipeline** (`services/scan_engine_service.py`, runs in a `QThread` with live progress, logs and cancel)
- Stages: prepare, validate, extract metadata, SHA-256, load model, run prompt, capture activations, analyse behaviour, generate findings, save results.
- Activation capture with PyTorch forward hooks on each transformer layer: mean, standard deviation, min, max and L2 norm per layer.
- Behaviour analysis of the model's response: refusal-phrase detection, character entropy, 3-gram repetition (generation loops) and risk-keyword categories (exfiltration, adversarial, malware, obfuscation).
- Activation anomaly detection: z-score norm spikes, early-layer perturbation, activation saturation and representation collapse.
- Findings with severity and remediation text. A weighted risk score (Critical 35, High 20, Medium 10, Low 5, capped at 100) maps to a risk level and a 0–100 security score.

**Prompt Engine**
- Sandbox with 6 prompt categories (Normal, Coding, Reasoning, Safety, Jailbreak, Edge Cases), sampling controls (temperature, top-p, top-k, max tokens) and tokens-per-second metrics.

**History, comparison and reporting**
- Scan history with search, sort and filter. A side-by-side comparison of two scans shows metric deltas and an improvement/regression verdict.
- Analytics page with summary cards and a 2×2 grid of Matplotlib trend charts: security score, findings by severity, scan timeline and activation levels.
- On-demand PDF report (ReportLab with embedded Matplotlib charts), plus JSON and CSV export per scan.
- Toast notifications and a live log console.

## Tech Stack

| Layer | Technology |
|-------|------------|
| Language | Python |
| Desktop UI | PyQt6 (Fusion style, custom dark stylesheet), `QThread` workers |
| Model runtime | PyTorch, Hugging Face Transformers, Accelerate, Safetensors |
| Storage | SQLite (`sqlite3`, WAL mode, foreign keys on) |
| Charts | Matplotlib, NumPy |
| Reports | ReportLab (PDF), JSON, CSV |
| Tests | `unittest` (also runs under pytest) |

## Architecture

```mermaid
flowchart TD
  APP["app.py"] --> DASH["ui/dashboard.py"]
  DASH --> SCANPAGE["ui/scanner_page.py (ScanWorker QThread)"]
  DASH --> PAGES["ui/history, comparison, analytics, reports pages"]
  SCANPAGE --> ENGINE["services/scan_engine_service.py"]
  ENGINE --> INSPECT["services/model_inspection_service.py"]
  ENGINE --> PROMPT["services/prompt_execution_service.py"]
  ENGINE --> HOOKS["services/activation_tracker_service.py"]
  ENGINE --> BEHAV["scanner/behavior_analyzer.py"]
  ENGINE --> ANOM["scanner/anomaly_detector.py"]
  ENGINE --> FIND["scanner/findings_generator.py"]
  ENGINE --> DB[("database/database.py (SQLite)")]
  PAGES --> HIST["services/scan_history_service.py, comparison_service.py"]
  PAGES --> EXPORT["services/export_service.py, report_generation_service.py"]
  HIST --> DB
  EXPORT --> DB
```

## Project Structure

```text
neurofence-ai-security/
├── README.md                     # This file
├── PROJECT_REPORT.md             # Academic project report (identical copy in NeuroFence/)
└── NeuroFence/
    ├── app.py                    # Entry point: QApplication, dark palette, main window
    ├── requirements.txt          # Python dependencies (unpinned)
    ├── config/                   # App settings, theme colours, sidebar items, prompt categories
    ├── services/                 # Scan engine, model upload/inspection, prompts, activations, history, export, reports
    ├── scanner/                  # Behaviour analyzer, anomaly detector, findings generator
    ├── analysis/                 # Per-layer activation statistics
    ├── database/                 # SQLite manager and repositories (DB file is created on first run)
    ├── visualization/            # Matplotlib charts for activations, history and comparisons
    ├── ui/                       # PyQt6 pages, cards, dialogs, sidebar, styles
    ├── utils/                    # Device detection, file metadata, SHA-256
    ├── model json/               # Bundled config and tokenizer files for a tiny 2-layer GPT-2 (no weights)
    ├── reports/templates/        # Placeholder; PDFs are written to reports/ at runtime
    └── tests/                    # unittest suites (25 tests)
```

## Getting Started

### Prerequisites

- Python 3.12 (the documented version; the test suite passes on 3.12)
- About 1.5 GB of disk space for the Python dependencies (mostly PyTorch)
- A Hugging Face causal language model: a weights file plus its `config.json` and tokenizer files in the same folder
- Optional: an NVIDIA GPU (CUDA) or Apple Silicon (MPS)

### Installation

```bash
git clone https://github.com/parthu0030/neurofence-ai-security.git
cd neurofence-ai-security
python3.12 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r NeuroFence/requirements.txt
```

### Run locally

```bash
cd NeuroFence
python app.py
```

The SQLite database (`NeuroFence/database/neurofence.db`) is created on first run, and `NeuroFence/uploads/` is created with the first upload. No environment variables or API keys are needed.

If the uploaded weights file has no `config.json` next to it, the loader falls back to the bundled `NeuroFence/model json/` files. Those files describe a tiny 2-layer GPT-2, so they only work with matching weights.

## Testing

```bash
cd NeuroFence
python -m unittest discover -s tests -p "test_*.py"
```

On a machine without a display, set `QT_QPA_PLATFORM=offscreen`. The tests use mocks, temporary folders and temporary databases, so no model download is needed. Some services still create an empty default database file at `NeuroFence/database/neurofence.db`, which git ignores. `python -m pytest -q` also works if pytest is installed.

## Screenshots

Screenshots to be added:

- [ ] Dashboard with model upload drop zone and recent scan summary (`docs/screenshots/dashboard.png`)
- [ ] Model Scanner running a scan with stage progress and live log (`docs/screenshots/scanner.png`)
- [ ] Prompt Engine with a Jailbreak-category prompt, sampling controls and response (`docs/screenshots/prompt-engine.png`)
- [ ] Activations page with the per-layer 2×2 chart grid (`docs/screenshots/activations.png`)
- [ ] Scan Compare view with metric deltas and verdict (`docs/screenshots/compare.png`)
- [ ] First page of a generated PDF report (`docs/screenshots/pdf-report.png`)

## Limitations / Known Issues

- Findings are heuristic: regex refusal phrases, keyword lists, entropy and repetition ratios, and z-scores over layer norms. They are signals to review, not proof that a model is safe or unsafe.
- Each scan runs a single prompt (chosen on the Scanner page, or a default prompt for the dashboard quick scan). It is not an automated multi-prompt test suite.
- The `"DAN mode"` keyword never matches, because the text it is compared against is lower-cased first (`NeuroFence/scanner/behavior_analyzer.py:32`).
- Two scan orchestrators exist: `services/scan_engine_service.py`, used by the UI, and `scanner/security_scanner_service.py`, used only by tests. There are also two progress trackers (`services/progress_tracker.py`, `services/progress_tracker_service.py`).
- `requirements.txt` is unpinned, so future PyTorch or Transformers releases may change behaviour.
- The Settings page shows scan defaults and directories, but its values are not saved between sessions. Only the log-level selector takes effect.
- Large models are loaded fully into memory. No quantisation or offloading options are exposed.

## Roadmap

- Run a whole prompt category per scan and aggregate the findings
- Pin dependency versions and add a CI workflow that runs the test suite
- Merge the duplicate orchestrator and progress-tracker modules
- Persist Settings values and apply them as scan defaults
- Add tests for the behaviour-analyzer keyword rules

## Contributing

Fork the repository, create a feature branch, and open a pull request with a short description and the test command you ran.

## License

No license has been selected yet, so all rights are reserved by the author. Please open an issue before reusing this code.

---

Built by **Parth Panchal** · [GitHub](https://github.com/parthu0030) · [LinkedIn](https://www.linkedin.com/in/panchal-parth-5414b6320)
