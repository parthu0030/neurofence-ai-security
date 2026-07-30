"""Progress tracker service for NeuroFence AI Security scanning pipeline.

Manages pipeline stage definitions, percentage progress, elapsed time calculations,
and remaining time estimation.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import NamedTuple


class StageInfo(NamedTuple):
    id: str
    name: str
    target_pct: int


# Defined stages in execution order
SCAN_STAGES: tuple[StageInfo, ...] = (
    StageInfo("INIT", "Initializing Scan Engine...", 5),
    StageInfo("VALIDATE", "Validating Model File...", 12),
    StageInfo("METADATA", "Extracting Model Metadata...", 20),
    StageInfo("SHA256", "Generating SHA-256 Checksum...", 28),
    StageInfo("LOAD", "Loading Model into Memory...", 45),
    StageInfo("PROMPT", "Running Prompt Execution...", 62),
    StageInfo("ACTIVATION", "Capturing Layer Activations...", 75),
    StageInfo("BEHAVIOR", "Analyzing Model Behavior & Anomalies...", 85),
    StageInfo("FINDINGS", "Generating Security Findings...", 92),
    StageInfo("SAVE", "Persisting Results to Database...", 96),
    StageInfo("REPORT", "Generating Security Report...", 99),
    StageInfo("COMPLETE", "Scan Completed Successfully", 100),
)


@dataclass
class ProgressState:
    stage_id: str
    stage_name: str
    progress_pct: int
    elapsed_seconds: float
    estimated_remaining_seconds: float
    is_cancelled: bool = False
    is_failed: bool = False
    error_message: str | None = None


class ProgressTracker:
    """Tracks scan pipeline execution progress and time estimates."""

    def __init__(self) -> None:
        self._start_time: float | None = None
        self._current_stage_idx: int = 0
        self._cancelled: bool = False
        self._failed: bool = False
        self._error_msg: str | None = None

    def start(self) -> ProgressState:
        """Start tracking a new scan run."""
        self._start_time = time.time()
        self._current_stage_idx = 0
        self._cancelled = False
        self._failed = False
        self._error_msg = None
        return self.get_state()

    def advance_to_stage(self, stage_id: str, custom_message: str | None = None) -> ProgressState:
        """Advance tracking to a specific stage ID."""
        for idx, stage in enumerate(SCAN_STAGES):
            if stage.id == stage_id:
                self._current_stage_idx = idx
                break
        return self.get_state(custom_message)

    def cancel(self) -> None:
        """Mark scan as cancelled."""
        self._cancelled = True

    def fail(self, error_message: str) -> None:
        """Mark scan as failed with an error message."""
        self._failed = True
        self._error_msg = error_message

    @property
    def is_cancelled(self) -> bool:
        return self._cancelled

    def get_state(self, custom_message: str | None = None) -> ProgressState:
        """Calculate and return the current ProgressState."""
        if self._start_time is None:
            self._start_time = time.time()

        elapsed = time.time() - self._start_time
        stage = SCAN_STAGES[self._current_stage_idx]
        pct = stage.target_pct

        if self._failed:
            display_name = f"Failed at: {stage.name}"
        elif self._cancelled:
            display_name = "Scan Cancelled by User"
        else:
            display_name = custom_message or stage.name

        # Estimate remaining time based on current percentage
        if pct <= 0 or pct >= 100 or elapsed <= 0:
            est_remaining = 0.0
        else:
            total_est = (elapsed / (pct / 100.0))
            est_remaining = max(0.0, total_est - elapsed)

        return ProgressState(
            stage_id=stage.id,
            stage_name=display_name,
            progress_pct=pct,
            elapsed_seconds=round(elapsed, 1),
            estimated_remaining_seconds=round(est_remaining, 1),
            is_cancelled=self._cancelled,
            is_failed=self._failed,
            error_message=self._error_msg,
        )

    @staticmethod
    def format_time(seconds: float) -> str:
        """Format seconds into MM:SS string."""
        total_sec = int(seconds)
        mins = total_sec // 60
        secs = total_sec % 60
        return f"{mins:02d}:{secs:02d}"
