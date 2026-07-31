"""Progress Tracker Service for NeuroFence AI Security scanning pipeline.

Tracks pipeline stage definitions, current step, completed steps, total steps,
percentage complete, elapsed time, and estimated remaining time.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import NamedTuple

log = logging.getLogger(__name__)


class StageInfo(NamedTuple):
    step_number: int
    id: str
    name: str
    target_pct: int


# Defined stages in sequential execution order
PIPELINE_STAGES: tuple[StageInfo, ...] = (
    StageInfo(1, "PREPARE", "Preparing Scan...", 5),
    StageInfo(2, "VALIDATE", "Validating Model...", 15),
    StageInfo(3, "METADATA", "Extracting Metadata...", 25),
    StageInfo(4, "SHA256", "SHA256 Verification...", 35),
    StageInfo(5, "LOAD", "Loading Model...", 50),
    StageInfo(6, "PROMPT", "Executing Prompts...", 65),
    StageInfo(7, "ACTIVATION", "Capturing Activations...", 78),
    StageInfo(8, "BEHAVIOR", "Analyzing Behaviour...", 88),
    StageInfo(9, "FINDINGS", "Generating Findings...", 95),
    StageInfo(10, "SAVE", "Saving Results...", 98),
    StageInfo(11, "COMPLETE", "Scan Completed.", 100),
)

# Backwards compatibility alias for SCAN_STAGES
SCAN_STAGES = PIPELINE_STAGES


@dataclass
class ProgressState:
    current_step: int
    completed_steps: int
    total_steps: int
    percentage_complete: int
    stage_id: str
    stage_name: str
    elapsed_seconds: float
    estimated_remaining_seconds: float
    is_completed: bool = False
    is_cancelled: bool = False
    is_failed: bool = False
    error_message: str | None = None


class ProgressTrackerService:
    """Tracks scan pipeline execution progress, step counts, and time estimates."""

    def __init__(self) -> None:
        self._start_time: float | None = None
        self._current_stage_idx: int = 0
        self._cancelled: bool = False
        self._failed: bool = False
        self._error_msg: str | None = None

    def start(self) -> ProgressState:
        """Start tracking a new scan pipeline run."""
        self._start_time = time.time()
        self._current_stage_idx = 0
        self._cancelled = False
        self._failed = False
        self._error_msg = None
        log.info("ProgressTrackerService pipeline started.")
        return self.get_state()

    def advance_to_stage(self, stage_id: str, custom_message: str | None = None) -> ProgressState:
        """Advance tracking to a specific stage ID."""
        for idx, stage in enumerate(PIPELINE_STAGES):
            if stage.id == stage_id:
                self._current_stage_idx = idx
                break
        return self.get_state(custom_message)

    def cancel(self) -> None:
        """Mark scan as cancelled."""
        self._cancelled = True
        log.info("ProgressTrackerService marked as cancelled.")

    def fail(self, error_message: str) -> None:
        """Mark scan as failed with an error message."""
        self._failed = True
        self._error_msg = error_message
        log.error("ProgressTrackerService marked as failed: %s", error_message)

    @property
    def is_cancelled(self) -> bool:
        return self._cancelled

    @property
    def is_failed(self) -> bool:
        return self._failed

    def get_state(self, custom_message: str | None = None) -> ProgressState:
        """Calculate and return the current ProgressState."""
        if self._start_time is None:
            self._start_time = time.time()

        elapsed = time.time() - self._start_time
        stage = PIPELINE_STAGES[self._current_stage_idx]
        total_steps = len(PIPELINE_STAGES)
        current_step = stage.step_number
        completed_steps = current_step - 1 if current_step <= total_steps else total_steps
        pct = stage.target_pct

        if self._failed:
            display_name = f"Scan Failed: {stage.name}"
        elif self._cancelled:
            display_name = "Scan Cancelled"
        else:
            display_name = custom_message or stage.name

        # Estimate remaining time based on progress percentage
        if pct <= 0 or pct >= 100 or elapsed <= 0:
            est_remaining = 0.0
        else:
            total_est = (elapsed / (pct / 100.0))
            est_remaining = max(0.0, total_est - elapsed)

        is_completed = (stage.id == "COMPLETE") and not self._failed and not self._cancelled

        return ProgressState(
            current_step=current_step,
            completed_steps=completed_steps,
            total_steps=total_steps,
            percentage_complete=pct,
            stage_id=stage.id,
            stage_name=display_name,
            elapsed_seconds=round(elapsed, 1),
            estimated_remaining_seconds=round(est_remaining, 1),
            is_completed=is_completed,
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


# Backwards compatibility alias
ProgressTracker = ProgressTrackerService
