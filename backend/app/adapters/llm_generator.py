"""Lazy singleton local LLM adapter using Hugging Face Transformers.

Hardware-safe design for Windows (8 GB RAM / GTX 1650 Ti 4 GB VRAM):
- Single instance loaded lazily on first grounded generation call.
- Thread-locked inference so concurrent requests never OOM 4 GB VRAM.
- Supports `auto`, `4bit` (NF4 with float16 compute for Turing 7.5), `fp16`, and `cpu`.
- Automatic CPU fallback when CUDA or bitsandbytes is unavailable.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from backend.app.core.exceptions import ModelMemoryError, ModelUnavailableError

logger = logging.getLogger(__name__)


class TransformersLLMGenerator:
    """Local causal LM text generator using Hugging Face Transformers."""

    def __init__(
        self,
        model_name: str,
        *,
        device_mode: str = "4bit",
        max_new_tokens: int = 256,
        max_input_tokens: int = 1536,
        temperature: float = 0.1,
    ) -> None:
        self._model_name = model_name
        self._requested_mode = device_mode
        self._active_mode: str | None = None
        self._max_new_tokens = max_new_tokens
        self._max_input_tokens = max_input_tokens
        self._temperature = temperature

        self._lock = threading.RLock()
        self._model: Any = None
        self._tokenizer: Any = None
        self._load_seconds: float | None = None
        self._last_error: str | None = None

    @property
    def is_loaded(self) -> bool:
        return self._model is not None and self._tokenizer is not None

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def status_info(self) -> dict[str, Any]:
        info: dict[str, Any] = {
            "model_name": self._model_name,
            "requested_mode": self._requested_mode,
            "active_mode": self._active_mode,
            "loaded": self.is_loaded,
            "load_seconds": self._load_seconds,
            "last_error": self._last_error,
        }
        try:
            import torch

            info["cuda_available"] = bool(torch.cuda.is_available())
            if torch.cuda.is_available():
                info["gpu_name"] = torch.cuda.get_device_name(0)
                if self.is_loaded:
                    info["vram_allocated_mb"] = round(
                        torch.cuda.memory_allocated() / (1024**2), 1
                    )
        except Exception:
            info["cuda_available"] = False
        return info

    def _resolve_mode(self, torch: Any) -> str:
        if self._requested_mode == "cpu":
            return "cpu"
        if not torch.cuda.is_available():
            logger.warning("CUDA unavailable; falling back from '%s' to 'cpu'.", self._requested_mode)
            return "cpu"
        if self._requested_mode in ("auto", "4bit"):
            try:
                import bitsandbytes  # noqa: F401

                return "4bit"
            except Exception as exc:
                logger.warning("bitsandbytes unavailable (%s); falling back to 'fp16'.", exc)
                return "fp16"
        return self._requested_mode

    def _ensure_loaded(self) -> tuple[Any, Any]:
        if self._model is not None and self._tokenizer is not None:
            return self._model, self._tokenizer

        with self._lock:
            if self._model is not None and self._tokenizer is not None:
                return self._model, self._tokenizer

            t0 = time.perf_counter()
            try:
                import torch
                from transformers import AutoModelForCausalLM, AutoTokenizer

                mode = self._resolve_mode(torch)
                logger.info("Loading local LLM '%s' in mode='%s'...", self._model_name, mode)
                try:
                    tokenizer = AutoTokenizer.from_pretrained(
                        self._model_name, local_files_only=True
                    )
                    use_local_only = True
                except Exception:
                    tokenizer = AutoTokenizer.from_pretrained(self._model_name)
                    use_local_only = False

                load_kwargs: dict[str, Any] = {
                    "low_cpu_mem_usage": True,
                    # Avoid transformers v5 auto-kernelizing with liger-kernels (requires triton).
                    "use_kernels": False,
                }
                if use_local_only:
                    load_kwargs["local_files_only"] = True
                if mode == "4bit":
                    from transformers import BitsAndBytesConfig

                    load_kwargs["quantization_config"] = BitsAndBytesConfig(
                        load_in_4bit=True,
                        bnb_4bit_quant_type="nf4",
                        bnb_4bit_use_double_quant=True,
                        # Turing GPUs (GTX 1650 Ti, cc 7.5) run float16 natively, not bfloat16.
                        bnb_4bit_compute_dtype=torch.float16,
                    )
                    load_kwargs["device_map"] = {"": 0}
                elif mode == "fp16":
                    load_kwargs["torch_dtype"] = torch.float16
                    load_kwargs["device_map"] = {"": 0}
                else:
                    load_kwargs["torch_dtype"] = torch.float32
                    load_kwargs["device_map"] = {"": "cpu"}

                try:
                    model = AutoModelForCausalLM.from_pretrained(self._model_name, **load_kwargs)
                except Exception:
                    if not use_local_only:
                        raise
                    load_kwargs.pop("local_files_only", None)
                    model = AutoModelForCausalLM.from_pretrained(self._model_name, **load_kwargs)
                model.eval()

                self._model = model
                self._tokenizer = tokenizer
                self._active_mode = mode
                self._load_seconds = round(time.perf_counter() - t0, 2)
                self._last_error = None
                logger.info(
                    "Local LLM '%s' ready (mode=%s, load=%.2fs).",
                    self._model_name,
                    mode,
                    self._load_seconds,
                )
                return self._model, self._tokenizer
            except Exception as exc:
                self._last_error = str(exc)
                msg = str(exc).lower()
                if "out of memory" in msg or "cuda error" in msg:
                    raise ModelMemoryError(
                        f"Insufficient memory to load '{self._model_name}': {exc}"
                    ) from exc
                raise ModelUnavailableError(
                    f"Failed to load local LLM '{self._model_name}': {exc}"
                ) from exc

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        import torch

        model, tokenizer = self._ensure_loaded()
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        prompt_text = tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
        )

        with self._lock:
            try:
                encoded = tokenizer(
                    prompt_text,
                    return_tensors="pt",
                    truncation=True,
                    max_length=self._max_input_tokens,
                )
                target_device = next(model.parameters()).device
                encoded = {k: v.to(target_device) for k, v in encoded.items()}
                input_len = int(encoded["input_ids"].shape[1])

                gen_kwargs: dict[str, Any] = {
                    "max_new_tokens": self._max_new_tokens,
                    "pad_token_id": tokenizer.eos_token_id,
                    "do_sample": self._temperature > 0.0,
                }
                if self._temperature > 0.0:
                    gen_kwargs["temperature"] = self._temperature
                    gen_kwargs["top_p"] = 0.9

                with torch.inference_mode():
                    output_ids = model.generate(**encoded, **gen_kwargs)

                new_tokens = output_ids[0][input_len:]
                text = tokenizer.decode(new_tokens, skip_special_tokens=True).strip()
                return text
            except torch.OutOfMemoryError as exc:
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
                self._last_error = str(exc)
                raise ModelMemoryError(
                    "GPU ran out of memory during answer generation. "
                    "Close GPU-heavy apps or lower LLM_MAX_INPUT_TOKENS."
                ) from exc
            except Exception as exc:
                self._last_error = str(exc)
                raise ModelUnavailableError(f"LLM generation failed: {exc}") from exc
