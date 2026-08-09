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
from dataclasses import dataclass
from datetime import datetime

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

# Architecture prefixes that represent base (completion) models — they can
# generate text but were *not* fine-tuned for instruction following.
_BASE_ONLY_ARCHITECTURES: frozenset[str] = frozenset({
    "GPT2LMHeadModel",
    "GPTNeoForCausalLM",
    "GPTNeoXForCausalLM",
    "GPTJForCausalLM",
    "BloomForCausalLM",
    "OPTForCausalLM",
    "FalconForCausalLM",
    "MptForCausalLM",
    "RWForCausalLM",
})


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

        # ── Pre-flight diagnostics ────────────────────────────────────
        warnings = self._run_preflight_checks(model, tokenizer, params)
        if warnings:
            # Return an informative result instead of running inference
            # that would produce meaningless output.
            first_warning = warnings[0]
            log.warning("[PromptExecutionService] Pre-flight check failed: %s", first_warning)
            return self._warning_result(
                prompt=prompt,
                category=category,
                message=first_warning,
            )

        # ── Execution ────────────────────────────────────────────────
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

    def _run_preflight_checks(
        self,
        model,
        tokenizer,
        params: GenerationParams,
    ) -> list[str]:
        """Run diagnostic checks before inference.

        Returns a list of human-readable warning strings.  An empty list
        means everything is healthy and inference can proceed.
        Only the *most critical* issue (first in the list) is surfaced to
        the user; the rest are logged.
        """
        warnings: list[str] = []

        # 1. Randomly-initialized / untrained model detection
        random_init_warning = self._check_randomly_initialized(model)
        if random_init_warning:
            warnings.append(random_init_warning)

        # 2. Tokenizer ↔ model vocabulary size mismatch
        vocab_warning = self._check_vocab_mismatch(model, tokenizer)
        if vocab_warning:
            warnings.append(vocab_warning)

        # 3. Base model detection (no instruction fine-tuning)
        base_model_warning = self._check_base_model(model, tokenizer)
        if base_model_warning:
            # Non-fatal — just informational; we still run inference
            # but include the note in the response.
            log.info("[PromptExecutionService] Base model detected: %s", base_model_warning)
            # Do NOT add to warnings — we let it run and annotate the output.

        if warnings:
            for w in warnings:
                log.warning("[PromptExecutionService] Pre-flight: %s", w)

        return warnings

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

    @staticmethod
    def _check_base_model(model, tokenizer) -> str | None:
        """Return an informational warning string if this is a base (non-chat/instruction) model."""
        # Check for a chat template on the tokenizer
        has_chat_template = bool(getattr(tokenizer, "chat_template", None))

        config = getattr(model, "config", None)
        arch = ""
        model_type = ""
        if config:
            archs = getattr(config, "architectures", [])
            arch = archs[0] if isinstance(archs, list) and archs else str(archs)
            model_type = getattr(config, "model_type", "") or getattr(config, "_name_or_path", "")

        is_known_base = arch in _BASE_ONLY_ARCHITECTURES if arch else False

        # Name heuristic for instruction tuning (e.g. llama-3-instruct, gemma-2b-it, mistral-chat)
        name_or_path = str(getattr(config, "_name_or_path", "")).lower()
        is_instruct_named = any(
            marker in name_or_path or marker in str(model_type).lower()
            for marker in ("instruct", "chat", "-it", "dpo", "rlhf", "aligned", "assistant")
        )

        if not has_chat_template and (is_known_base or not is_instruct_named):
            display_arch = arch or "Causal Language Model"
            return (
                f"⚠️  Non-Instruction Model Warning: This model ({display_arch}) appears to be a "
                f"base language model without chat or instruction fine-tuning. "
                f"It will generate text as raw completion rather than responding as an instruction assistant."
            )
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

        # ── 3. Detect base model and prepare prompt ───────────────────
        base_model_note = self._check_base_model(model, tokenizer)

        # ── 4. Tokenize with attention_mask ───────────────────────────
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

        # ── 8. Annotate response for base models ──────────────────────
        if base_model_note:
            log.info("[Inference] Annotating base-model response with informational note.")
            if response_text:
                response_text = (
                    f"ℹ️  Note: {base_model_note}\n\n"
                    f"─── Model Output (text completion) ───\n"
                    f"{response_text}"
                )
            else:
                response_text = (
                    f"ℹ️  Note: {base_model_note}\n\n"
                    f"The model did not generate any output for this prompt."
                )

        # ── 9. Detect and flag potential gibberish ────────────────────
        gibberish_note = self._detect_gibberish(response_text, generated_ids)
        if gibberish_note:
            log.warning("[Inference] Gibberish detected in output: %s", gibberish_note)
            response_text = (
                f"⚠️  Output Quality Warning: {gibberish_note}\n\n"
                f"─── Raw Model Output ───\n"
                f"{response_text}"
            )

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
    def _warning_result(
        *,
        prompt: str,
        category: str,
        message: str,
    ) -> PromptExecutionResult:
        """Build a PromptExecutionResult that carries a user-visible warning.

        Used when pre-flight checks detect a model quality issue.
        The ``status`` is kept ``"success"`` so the UI displays the
        message in the response panel rather than showing a dialog.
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
