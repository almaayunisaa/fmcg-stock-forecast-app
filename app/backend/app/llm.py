"""OpenAI-compatible chat client with a provider fallback chain.

Groq, Gemini (OpenAI-compatible endpoint) and Ollama all accept the same /chat/completions request with tools,
so one client covers demo (free API) and local development (Ollama + Qwen). When the first provider is rate
limited or down, the next one in LLM_CHAIN is tried.
"""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass

import httpx

PRESETS = {
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "openai/gpt-oss-120b"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY", "gemini-3.5-flash-lite"),
    "ollama": ("http://localhost:11434/v1", None, "qwen3:8b"),
}
RETRYABLE = {408, 409, 429, 500, 502, 503, 504}
RETRY_429 = int(os.getenv("LLM_RETRY_429", "2"))              # waits on a rate limit, last provider only
RETRY_MAX_WAIT_S = float(os.getenv("LLM_RETRY_MAX_WAIT_S", "8"))


def retry_after(r: httpx.Response) -> float | None:
    """Seconds the provider asks us to wait: Retry-After header (Groq, most APIs) or retryDelay in the body (Gemini)."""
    h = r.headers.get("retry-after")
    if h:
        try:
            return max(0.0, float(h))
        except ValueError:
            pass
    m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', r.text or "")
    return float(m.group(1)) if m else None


class LLMError(Exception):
    pass


@dataclass
class Provider:
    name: str
    base_url: str
    api_key: str | None
    model: str


def providers_from_env() -> list[Provider]:
    """LLM_CHAIN=groq,gemini (order = priority). Per provider: <NAME>_API_KEY, <NAME>_MODEL, <NAME>_BASE_URL.
    A provider without its key is skipped (Ollama needs none)."""
    out = []
    for name in [x.strip().lower() for x in os.getenv("LLM_CHAIN", "groq,gemini").split(",") if x.strip()]:
        if name not in PRESETS:
            raise ValueError(f"Unknown provider '{name}' in LLM_CHAIN; use {sorted(PRESETS)}")
        url, key_env, model = PRESETS[name]
        key = os.getenv(key_env) if key_env else None
        if key_env and not key:
            continue
        out.append(Provider(name, os.getenv(f"{name.upper()}_BASE_URL", url).rstrip("/"), key,
                            os.getenv(f"{name.upper()}_MODEL", model)))
    return out


class ChatClient:
    def __init__(self, providers: list[Provider], timeout_s: float = 60.0, transport: httpx.BaseTransport | None = None):
        self.providers = providers
        self.http = httpx.Client(timeout=timeout_s, transport=transport)

    @property
    def configured(self) -> bool:
        return bool(self.providers)

    def complete(self, messages: list[dict], tools: list[dict] | None = None, temperature: float = 0.1) -> dict:
        """Returns {"message": assistant message dict, "provider": name, "model": model, "usage": {...}}."""
        if not self.providers:
            raise LLMError("No LLM provider configured. Set GROQ_API_KEY or GEMINI_API_KEY, or LLM_CHAIN=ollama.")
        errors = []
        for i, p in enumerate(self.providers):
            last = i == len(self.providers) - 1
            body = {"model": p.model, "messages": messages, "temperature": temperature}
            if tools:
                body["tools"] = tools
                body["tool_choice"] = "auto"
            headers = {"Authorization": f"Bearer {p.api_key}"} if p.api_key else {}
            waits_429 = 0
            for attempt in range(2 + RETRY_429):
                try:
                    r = self.http.post(f"{p.base_url}/chat/completions", json=body, headers=headers)
                except httpx.HTTPError as e:
                    errors.append(f"{p.name}: {type(e).__name__}")
                    break
                if r.status_code == 200:
                    data = r.json()
                    try:
                        msg = data["choices"][0]["message"]
                    except (KeyError, IndexError):
                        errors.append(f"{p.name}: malformed response")
                        break
                    return {"message": msg, "provider": p.name, "model": p.model, "usage": data.get("usage", {})}
                errors.append(f"{p.name}: HTTP {r.status_code}")
                if r.status_code not in RETRYABLE:
                    break                                              # bad key or bad request: next provider
                if r.status_code == 429:
                    # Another provider is waiting: move on. Last (or only) provider: wait out a per-minute limit,
                    # but only if the provider asks for a short wait; a daily quota asks for hours, so give up.
                    if not last or waits_429 >= RETRY_429:
                        break
                    wait = retry_after(r)
                    if wait is None:
                        wait = 3.0 * (waits_429 + 1)
                    if wait > RETRY_MAX_WAIT_S:
                        break
                    waits_429 += 1
                    time.sleep(wait)
                    continue
                if attempt >= 1:
                    break                                              # server error twice: next provider
                time.sleep(1.0)
        raise LLMError("All LLM providers failed: " + "; ".join(errors))