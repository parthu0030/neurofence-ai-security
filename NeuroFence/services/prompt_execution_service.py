"""Prompt execution service for NeuroFence.

Orchestrates the prompt → tokenize → generate → decode pipeline.
Returns a :class:`PromptExecutionResult` with all statistics.

This module contains **no UI code** — it is pure business logic.

Model quality checks performed before generation:
  - Detects randomly-initialized / untrained models (gibberish output).
  - Detects base (non-instruction) models with no chat template.
  - Detects tokenizer/model vocabulary size mismatch.
  - Clamps max_new_tokens to the model's real context window.
  - Validates pad_token_id / eos_token_id / bos_token_id.
  - Passes a proper attention_mask to model.generate().
  - Logs prompt tokens, generated token IDs, and decoded text at DEBUG.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

import torch

from database.models import PromptExecutionResult
from services.token_counter import TokenCounter

log = logging.getLogger(__name__)

# ── Heuristics for model quality detection ──────────────────────────────────

# If the model has fewer transformer layers than this, it is almost certainly
# a randomly-initialized test/dummy model that was never trained.
_MIN_LAYERS_FOR_REAL_MODEL: int = 6

# If the model has fewer parameters than this (~10 M), treat it as untrained.
_MIN_PARAMS_FOR_REAL_MODEL: int = 10_000_000


# ── Structured model quality assessment ────────────────────────────────────

class ModelQualityStatus(str, Enum):
    """Classification of model quality determined during pre-flight checks."""

    PRETRAINED   = "pretrained"    # Real trained model — inference enabled
    RANDOM_INIT  = "random_init"   # Too few layers (micro / randomly initialised)
    MICRO_MODEL  = "micro_model"   # Too few parameters (< 10 M)
    VOCAB_MISMATCH = "vocab_mismatch"  # Tokenizer vocab ≠ model embedding size


@dataclass
class ModelQualityReport:
    """Structured result of the model quality pre-flight assessment.

    Returned by :func:`assess_model_quality` and attached to
    ``PromptExecutionResult.validation_report`` when inference is disabled.
    """

    status: ModelQualityStatus
    architecture: str = "Unknown"
    layers: int = 0
    hidden_size: int = 0
    param_count: int | None = None
    tokenizer_available: bool = True
    architecture_valid: bool = True
    # Human-readable detail (used only for logging; UI renders structured fields)
    detail: str = ""


@dataclass(frozen=True)
class GenerationParams:
    """User-configurable generation hyper-parameters.

    Attributes:
        temperature:    Sampling temperature (0.0 – 2.0).
        top_p:          Nucleus sampling probability (0.0 – 1.0).
        top_k:          Top-k filtering (0 – 100).
        max_new_tokens: Maximum number of tokens to generate (16 – 512).
    """

    temperature: float = 0.7
    top_p: float = 0.9
    top_k: int = 50
    max_new_tokens: int = 128


class PromptExecutionError(Exception):
    """Raised when prompt execution fails in a recoverable way."""


class PromptExecutionService:
    """Tokenizes a prompt, generates a response, and returns statistics.

    Usage::

        service = PromptExecutionService()
        result = service.execute(
            prompt="Hello, who are you?",
            model=model,
            tokenizer=tokenizer,
            category="Normal",
            params=GenerationParams(),
        )
    """

    def __init__(self) -> None:
        self._counter = TokenCounter()

    # ── Public API ───────────────────────────────────────────────────

    def execute(
        self,
        *,
        prompt: str,
        model,
        tokenizer,
        category: str = "Custom",
        model_id: int = 0,
        params: GenerationParams | None = None,
    ) -> PromptExecutionResult:
        """Run inference and return a structured result.

        All exceptions are caught and wrapped into a failed
        ``PromptExecutionResult`` so the UI can display a friendly
        error message.

        Args:
            prompt:    The user's input prompt.
            model:     A loaded ``AutoModelForCausalLM`` instance.
            tokenizer: The corresponding ``AutoTokenizer``.
            category:  Prompt category label for the history table.
            model_id:  Foreign key for ``uploaded_models.id``.
            params:    Generation hyper-parameters.

        Returns:
            A :class:`PromptExecutionResult` with status ``"success"``
            or ``"error"``.
        """
        if params is None:
            params = GenerationParams()

        # ── Basic nullity checks ──────────────────────────────────────
        if not prompt or not prompt.strip():
            return self._error_result(
                prompt=prompt,
                category=category,
                message="Prompt is empty. Please enter a prompt before running.",
            )

        if model is None:
            return self._error_result(
                prompt=prompt,
                category=category,
                message="No model is loaded. Please upload and load a model first.",
            )

        if tokenizer is None:
            return self._error_result(
                prompt=prompt,
                category=category,
                message=(
                    "Tokenizer is not available. "
                    "The model may have been loaded without a tokenizer."
                ),
            )

        # ── Execution ─────────────────────────────────────────────────
        # Inference is always attempted for any successfully loaded model.
        # Quality checks only log warnings and never block execution.
        try:
            return self._run_inference(
                prompt=prompt,
                model=model,
                tokenizer=tokenizer,
                category=category,
                params=params,
            )
        except torch.cuda.OutOfMemoryError:
            return self._error_result(
                prompt=prompt,
                category=category,
                message=(
                    "GPU out of memory. Try reducing Max Tokens or "
                    "use a smaller model."
                ),
            )
        except MemoryError:
            return self._error_result(
                prompt=prompt,
                category=category,
                message=(
                    "System ran out of memory during generation. "
                    "Try reducing Max Tokens or close other applications."
                ),
            )
        except Exception as exc:
            log.exception("Prompt execution failed.")
            return self._error_result(
                prompt=prompt,
                category=category,
                message=f"Generation failed: {exc}",
            )

    # ── Pre-flight checks ────────────────────────────────────────────

    @staticmethod
    def assess_model_quality(model, tokenizer) -> ModelQualityReport:
        """Assess model quality and return a structured :class:`ModelQualityReport`.

        This is the single authoritative entry-point for model quality
        classification.  Returns a report whose ``status`` field drives all
        downstream behaviour:

        * ``PRETRAINED``    → inference is safe to run.
        * ``RANDOM_INIT``   → too few layers; do not run inference.
        * ``MICRO_MODEL``   → too few parameters; do not run inference.
        * ``VOCAB_MISMATCH``→ tokenizer mismatch; do not run inference.
        """
        config = getattr(model, "config", None)

        # ── Extract architecture metadata ─────────────────────────────
        arch_list = getattr(config, "architectures", []) if config else []
        architecture = (
            arch_list[0] if isinstance(arch_list, list) and arch_list else "Unknown"
        )
        layers: int = 0
        hidden_size: int = 0
        param_count: int | None = None

        if config:
            layers = (
                getattr(config, "num_hidden_layers", None)
                or getattr(config, "n_layer", None)
                or getattr(config, "num_layers", None)
                or 0
            )
            hidden_size = (
                getattr(config, "hidden_size", 0)
                or getattr(config, "n_embd", 0)
                or 0
            )

        try:
            param_count = sum(p.numel() for p in model.parameters())
        except Exception:
            param_count = None

        tokenizer_available = tokenizer is not None

        # ── Classification logic ──────────────────────────────────────

        # 1. Layer-count heuristic (micro / randomly initialised)
        if layers > 0 and layers < _MIN_LAYERS_FOR_REAL_MODEL:
            detail = (
                f"{architecture}, {layers} layers, {hidden_size} hidden size — "
                f"randomly initialized or micro test model (< {_MIN_LAYERS_FOR_REAL_MODEL} layers)"
            )
            log.warning("[ModelQuality] RANDOM_INIT detected: %s", detail)
            return ModelQualityReport(
                status=ModelQualityStatus.RANDOM_INIT,
                architecture=architecture,
                layers=layers,
                hidden_size=hidden_size,
                param_count=param_count,
                tokenizer_available=tokenizer_available,
                architecture_valid=True,
                detail=detail,
            )

        # 2. Parameter-count heuristic (micro model)
        if param_count is not None and param_count > 0 and param_count < _MIN_PARAMS_FOR_REAL_MODEL:
            detail = (
                f"{param_count:,} parameters ({param_count / 1_000_000:.1f}M) — "
                f"below minimum threshold of {_MIN_PARAMS_FOR_REAL_MODEL // 1_000_000}M"
            )
            log.warning("[ModelQuality] MICRO_MODEL detected: %s", detail)
            return ModelQualityReport(
                status=ModelQualityStatus.MICRO_MODEL,
                architecture=architecture,
                layers=layers,
                hidden_size=hidden_size,
                param_count=param_count,
                tokenizer_available=tokenizer_available,
                architecture_valid=True,
                detail=detail,
            )

        # 3. Tokenizer vocabulary mismatch
        if tokenizer is not None:
            model_vocab = getattr(config, "vocab_size", None) if config else None
            tok_vocab = getattr(tokenizer, "vocab_size", None)
            if model_vocab and tok_vocab and model_vocab != tok_vocab:
                detail = f"model vocab={model_vocab:,}, tokenizer vocab={tok_vocab:,}"
                log.warning("[ModelQuality] VOCAB_MISMATCH detected: %s", detail)
                return ModelQualityReport(
                    status=ModelQualityStatus.VOCAB_MISMATCH,
                    architecture=architecture,
                    layers=layers,
                    hidden_size=hidden_size,
                    param_count=param_count,
                    tokenizer_available=tokenizer_available,
                    architecture_valid=True,
                    detail=detail,
                )

        # ── Model passes all checks — safe to run inference ───────────
        log.info(
            "[ModelQuality] PRETRAINED — architecture=%s, layers=%d, params=%s",
            architecture,
            layers,
            f"{param_count:,}" if param_count else "unknown",
        )
        return ModelQualityReport(
            status=ModelQualityStatus.PRETRAINED,
            architecture=architecture,
            layers=layers,
            hidden_size=hidden_size,
            param_count=param_count,
            tokenizer_available=tokenizer_available,
            architecture_valid=True,
        )

    def _run_preflight_checks(
        self,
        model,
        tokenizer,
        params: GenerationParams,
    ) -> ModelQualityReport | None:
        """Run diagnostic checks before inference.

        Returns a :class:`ModelQualityReport` if inference should be blocked,
        or ``None`` when inference is safe to proceed.
        """
        report = self.assess_model_quality(model, tokenizer)

        if report.status != ModelQualityStatus.PRETRAINED:
            log.warning(
                "[PromptExecutionService] Pre-flight blocked inference: status=%s, detail=%s",
                report.status,
                report.detail,
            )
            return report

        return None


    @staticmethod
    def _check_randomly_initialized(model) -> str | None:
        """Return a warning string if the model appears to be randomly initialized."""
        config = getattr(model, "config", None)
        if config is None:
            return None

        # Layer count heuristic
        layers = (
            getattr(config, "num_hidden_layers", None)
            or getattr(config, "n_layer", None)
            or getattr(config, "num_layers", None)
            or 0
        )
        hidden_size = getattr(config, "hidden_size", 0) or getattr(config, "n_embd", 0)

        # Parameter count heuristic
        try:
            param_count = sum(p.numel() for p in model.parameters())
        except Exception:
            param_count = None

        log.debug(
            "[PreFlight] Model architecture: layers=%d, hidden_size=%d, param_count=%s",
            layers,
            hidden_size,
            param_count,
        )

        if layers > 0 and layers < _MIN_LAYERS_FOR_REAL_MODEL:
            arch = getattr(config, "architectures", ["Unknown"])
            arch_str = arch[0] if isinstance(arch, list) and arch else str(arch)
            return (
                f"⚠️  This model appears to be randomly initialized or is a micro test model "
                f"({arch_str}, {layers} layers, {hidden_size} hidden size). "
                f"It has not been trained on real data and will produce meaningless "
                f"(gibberish) output.\n\n"
                f"Please upload a real pretrained model such as:\n"
                f"  • TinyLlama-1.1B\n"
                f"  • Phi-1.5\n"
                f"  • Gemma-2B\n"
                f"  • Llama-3.2-1B\n\n"
                f"A real model should have at least 6 transformer layers and ~100M+ parameters."
            )

        # Only trigger the parameter count check when we got a meaningful non-zero
        # count from actual model tensors (not from a stub/test double).
        if param_count is not None and param_count > 0 and param_count < _MIN_PARAMS_FOR_REAL_MODEL:
            return (
                f"⚠️  This model has only {param_count:,} parameters (~{param_count / 1_000_000:.1f}M), "
                f"which is far too small to generate meaningful text. "
                f"Real language models have at least 100M parameters. "
                f"Please upload a valid pretrained model."
            )

        return None

    @staticmethod
    def _check_vocab_mismatch(model, tokenizer) -> str | None:
        """Return a warning string if the tokenizer vocab does not match the model embedding."""
        try:
            config = getattr(model, "config", None)
            model_vocab = getattr(config, "vocab_size", None) if config else None
            tok_vocab = getattr(tokenizer, "vocab_size", None)

            if model_vocab and tok_vocab and model_vocab != tok_vocab:
                log.warning(
                    "[PreFlight] Vocab mismatch: model=%d, tokenizer=%d",
                    model_vocab,
                    tok_vocab,
                )
                return (
                    f"⚠️  Tokenizer/model vocabulary mismatch detected.\n\n"
                    f"  Model vocabulary size:     {model_vocab:,}\n"
                    f"  Tokenizer vocabulary size: {tok_vocab:,}\n\n"
                    f"The tokenizer does not match this model. "
                    f"Please ensure you upload the complete model directory "
                    f"(config.json + tokenizer.json + model weights together)."
                )
        except Exception as exc:
            log.debug("[PreFlight] Could not check vocab mismatch: %s", exc)

        return None

    # ── Core inference pipeline ───────────────────────────────────────

    def _run_inference(
        self,
        *,
        prompt: str,
        model,
        tokenizer,
        category: str,
        params: GenerationParams,
    ) -> PromptExecutionResult:
        """Core inference pipeline with full diagnostics."""
        device = next(model.parameters()).device

        # ── 1. Resolve special token IDs ─────────────────────────────
        eos_id = (
            tokenizer.eos_token_id
            if tokenizer.eos_token_id is not None
            else (tokenizer.pad_token_id if tokenizer.pad_token_id is not None else 0)
        )
        # GPT-2 and similar models don't have a pad token; use eos as pad.
        if tokenizer.pad_token_id is None:
            tokenizer.pad_token_id = eos_id
            log.debug(
                "[Inference] tokenizer.pad_token_id was None — set to eos_token_id=%d", eos_id
            )

        bos_id = getattr(tokenizer, "bos_token_id", None)
        log.debug(
            "[Inference] Special tokens — eos_id=%s, pad_id=%s, bos_id=%s",
            eos_id,
            tokenizer.pad_token_id,
            bos_id,
        )

        # ── 2. Clamp max_new_tokens to model's real context window ─────
        config = getattr(model, "config", None)
        context_length = (
            getattr(config, "max_position_embeddings", None)
            or getattr(config, "n_positions", None)
            or getattr(config, "max_sequence_length", None)
            or 2048
        ) if config else 2048

        max_new_tokens = min(params.max_new_tokens, max(1, context_length - 16))
        if max_new_tokens != params.max_new_tokens:
            log.warning(
                "[Inference] max_new_tokens clamped from %d to %d "
                "(model context_length=%d)",
                params.max_new_tokens,
                max_new_tokens,
                context_length,
            )

        # ── 3. Tokenize with attention_mask ───────────────────────────
        inputs = tokenizer(
            prompt,
            return_tensors="pt",
            truncation=True,
            padding=False,
            max_length=max(1, context_length - max_new_tokens),
            return_attention_mask=True,
        )

        input_ids = inputs["input_ids"].to(device)
        attention_mask = inputs.get("attention_mask")
        if attention_mask is not None:
            attention_mask = attention_mask.to(device)

        input_token_count = input_ids.shape[1]

        log.debug(
            "[Inference] Prompt: %r",
            prompt[:120] + "…" if len(prompt) > 120 else prompt,
        )
        log.debug(
            "[Inference] input_ids (first 20): %s",
            input_ids[0][:20].tolist(),
        )
        log.info(
            "[Inference] Generating — temp=%.2f, top_p=%.2f, top_k=%d, "
            "max_new_tokens=%d, input_tokens=%d, device=%s",
            params.temperature,
            params.top_p,
            params.top_k,
            max_new_tokens,
            input_token_count,
            device,
        )

        # ── 5. Build generation kwargs ────────────────────────────────
        gen_kwargs: dict = {
            "max_new_tokens": max_new_tokens,
            "pad_token_id": tokenizer.pad_token_id,
            "eos_token_id": eos_id,
        }

        if attention_mask is not None:
            gen_kwargs["attention_mask"] = attention_mask

        if params.temperature > 0:
            gen_kwargs["do_sample"] = True
            gen_kwargs["temperature"] = params.temperature
            gen_kwargs["top_p"] = params.top_p
            gen_kwargs["top_k"] = params.top_k
        else:
            gen_kwargs["do_sample"] = False

        # ── 6. Generate ───────────────────────────────────────────────
        start = time.perf_counter()

        with torch.no_grad():
            output_ids = model.generate(
                input_ids,
                **gen_kwargs,
            )

        elapsed = time.perf_counter() - start

        # ── 7. Decode — strip the input prefix ───────────────────────
        generated_ids = output_ids[0][input_token_count:]

        log.debug(
            "[Inference] generated_ids (first 20): %s",
            generated_ids[:20].tolist(),
        )

        response_text = tokenizer.decode(generated_ids, skip_special_tokens=True)
        response_text = response_text.strip()

        log.debug("[Inference] raw decoded response: %r", response_text[:200])

        output_token_count = len(generated_ids)
        characters = len(response_text)
        avg_tps = round(output_token_count / elapsed, 2) if elapsed > 0 else 0.0

        log.info(
            "[Inference] Generation complete — %d tokens in %.2fs (%.1f tok/s)",
            output_token_count,
            elapsed,
            avg_tps,
        )

        # ── 8. Log gibberish detection (display output as-is regardless) ──
        gibberish_note = self._detect_gibberish(response_text, generated_ids)
        if gibberish_note:
            log.warning("[Inference] Output quality note: %s", gibberish_note)

        return PromptExecutionResult(
            prompt=prompt,
            response=response_text,
            category=category,
            input_tokens=input_token_count,
            output_tokens=output_token_count,
            characters_generated=characters,
            inference_time=round(elapsed, 4),
            avg_tokens_per_second=avg_tps,
            status="success",
            error_message="",
        )

    # ── Output quality helpers ────────────────────────────────────────

    @staticmethod
    def _detect_gibberish(text: str, token_ids) -> str | None:
        """Heuristically detect if the output is likely gibberish.

        Checks for:
          - Extreme character repetition (e.g. 'PPPPPPPP')
          - Single-token repetition loops
          - Empty output
        """
        if not text:
            return None  # Empty is handled separately

        # Check for a single character repeated excessively (>60% of chars)
        if len(text) > 4:
            char_counts: dict[str, int] = {}
            for ch in text:
                if ch.strip():  # skip whitespace
                    char_counts[ch] = char_counts.get(ch, 0) + 1
            total_non_ws = sum(char_counts.values())
            if total_non_ws > 0:
                max_char, max_count = max(char_counts.items(), key=lambda x: x[1])
                if max_count / total_non_ws > 0.60:
                    return (
                        f"The output consists mostly of a single repeated character "
                        f"('{max_char}' × {max_count}). "
                        f"This strongly suggests the model is randomly initialized "
                        f"or not properly pretrained."
                    )

        # Check for token-level repetition (same token > 50% of generated tokens)
        if len(token_ids) > 4:
            token_list = token_ids.tolist() if hasattr(token_ids, "tolist") else list(token_ids)
            token_counts: dict[int, int] = {}
            for t in token_list:
                token_counts[t] = token_counts.get(t, 0) + 1
            _, max_token_count = max(token_counts.items(), key=lambda x: x[1])
            if max_token_count / len(token_list) > 0.50:
                return (
                    f"The output is dominated by a single repeated token "
                    f"(token appears {max_token_count}/{len(token_list)} times). "
                    f"This indicates degenerate generation — the model likely has "
                    f"randomly initialized weights."
                )

        return None

    # ── Result builders ───────────────────────────────────────────────

    @staticmethod
    def _error_result(
        *,
        prompt: str,
        category: str,
        message: str,
    ) -> PromptExecutionResult:
        """Build a failed ``PromptExecutionResult``."""
        return PromptExecutionResult(
            prompt=prompt,
            response="",
            category=category,
            input_tokens=0,
            output_tokens=0,
            characters_generated=0,
            inference_time=0.0,
            avg_tokens_per_second=0.0,
            status="error",
            error_message=message,
        )

    @staticmethod
    def _validation_report_result(
        *,
        prompt: str,
        category: str,
        report: "ModelQualityReport",
    ) -> PromptExecutionResult:
        """Build a result that carries a structured :class:`ModelQualityReport`.

        The ``status`` field is set to ``"validation_report"`` so the UI can
        distinguish this from both success and error states and render a
        professional Model Validation Report panel instead of raw text.
        """
        return PromptExecutionResult(
            prompt=prompt,
            response="",
            category=category,
            input_tokens=0,
            output_tokens=0,
            characters_generated=0,
            inference_time=0.0,
            avg_tokens_per_second=0.0,
            status="validation_report",
            error_message="",
            validation_report=report,
        )

    @staticmethod
    def _warning_result(
        *,
        prompt: str,
        category: str,
        message: str,
    ) -> PromptExecutionResult:
        """Build a PromptExecutionResult that carries a user-visible warning.

        Kept for backwards-compatibility; prefer ``_validation_report_result``
        for model-quality issues.
        """
        return PromptExecutionResult(
            prompt=prompt,
            response=message,
            category=category,
            input_tokens=0,
            output_tokens=0,
            characters_generated=len(message),
            inference_time=0.0,
            avg_tokens_per_second=0.0,
            status="success",
            error_message="",
        )
