"""Provider registry: "vendor:model" -> Provider instance (lazy imports)."""

from __future__ import annotations

import importlib
import inspect
from typing import Any

from ..config import Config, ConfigError, split_spec
from .base import Frame, Message, Provider, ProviderError, StreamTiming, ToolSpec

__all__ = ["get_provider", "VENDORS", "Provider", "Message", "Frame", "ToolSpec", "StreamTiming", "ProviderError"]

# vendor alias -> module name inside freefall.providers
VENDORS: dict[str, str] = {
    "openai": "openai_responses",
    "openai-responses": "openai_responses",
    "openai-realtime": "openai_realtime",
    "realtime": "openai_realtime",
    "anthropic": "anthropic",
    "claude": "anthropic",
    "gemini": "gemini",
    "google": "gemini",
    "gemini-live": "gemini_live",
    "gemini-computer-use": "gemini_computer_use",
    "openrouter": "openrouter",
    "deepseek": "deepseek",
    "vercel": "vercel",
    "openai-compatible": "openai_compatible",
    "ollama": "openai_compatible",
    "lmstudio": "openai_compatible",
    "vllm": "openai_compatible",
    "chatgpt": "chatgpt",
    "claude-terra": "claude_code",
    "claude-code": "claude_code",
    "claude-plan": "claude_code",
    "codex": "chatgpt",
    "fake": "fake",
}


def instantiate(module: Any, suffix: str, rest: str, config: Config, **extra: Any) -> Any:
    """Call module.create(rest, config) or fall back to a `*<suffix>` class."""
    create = getattr(module, "create", None)
    if callable(create):
        return create(rest, config, **extra) if extra else create(rest, config)
    for _, cls in inspect.getmembers(module, inspect.isclass):
        if cls.__module__ == module.__name__ and cls.__name__.endswith(suffix):
            params = inspect.signature(cls).parameters
            kwargs: dict[str, Any] = {}
            if "model" in params:
                kwargs["model"] = rest
            if "config" in params:
                kwargs["config"] = config
            kwargs.update({k: v for k, v in extra.items() if k in params})
            return cls(**kwargs)
    raise ValueError(f"{module.__name__} has no create() or *{suffix} class")


# Where a task may go when a plan runs out. Only after the user says yes to
# that destination (Brain.ask_provider), and nothing is sent there before.
TERRA_FALLBACK = "chatgpt:gpt-6.1-terra"
LOCAL_FALLBACK = "ollama:qwen3-vl:4b-instruct"  # free, on this Mac: the last step


def _terra_then_local(config: Config | None) -> Provider:
    """The Terra fallback (Codex), which falls back to local Ollama when its
    own allowance is used up. No API key or paid model is used."""
    terra = get_provider(TERRA_FALLBACK, config)
    terra.plan_limit_fallback = lambda: get_provider(LOCAL_FALLBACK, config)
    terra.plan_limit_next = LOCAL_FALLBACK
    return terra


def get_provider(spec: str, config: Config | None = None) -> Provider:
    config = config or Config()
    vendor, model = split_spec(spec)
    if vendor == "claude-terra":
        from .claude_code import ClaudeCodeProvider

        primary = ClaudeCodeProvider(model or "sonnet")
        primary.plan_limit_fallback = lambda: _terra_then_local(config)
        primary.plan_limit_next = TERRA_FALLBACK
        return primary
    mod_name = VENDORS.get(vendor)
    if mod_name is None:
        raise ConfigError(f"unknown provider vendor {vendor!r}; known: {', '.join(sorted(VENDORS))}")
    if not model and vendor not in ("fake", "chatgpt", "codex", "claude-code", "claude-plan"):  # chatgpt: = Codex's default model
        raise ConfigError(f"provider spec {spec!r} needs a model, e.g. {vendor}:<model>")
    try:
        module = importlib.import_module(f"{__name__}.{mod_name}")
    except ModuleNotFoundError as exc:
        raise ConfigError(f"provider {vendor!r} is not available in this build ({exc.name})") from exc
    extra = {"vendor": vendor} if mod_name == "openai_compatible" else {}
    return instantiate(module, "Provider", model, config, **extra)
