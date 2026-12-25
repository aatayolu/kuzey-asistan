"""Gemini API istemcisi: tek çağrı, yeniden deneme, yedek model, token/maliyet kaydı."""
import os
import random
import re
import time
from dataclasses import dataclass, field

import httpx2
from google import genai
from google.genai import errors, types

from . import config

RETRYABLE = {429, 500, 502, 503, 504}


class LLMError(Exception):
    """Bu soruya özgü model hatası; toplu çalıştırma devam eder."""


class LLMSetupError(Exception):
    """Anahtar, yetki ya da model adı hatası; bütün sorular başarısız olacağı için durulur."""


@dataclass
class Usage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0      # düşünme tokenları dahil
    cache_read: int = 0
    models: list = field(default_factory=list)
    cost_usd: float = 0.0       # ücretli katman fiyatıyla tahmin

    def add(self, model: str, meta) -> None:
        cached = meta.cached_content_token_count or 0
        fresh = (meta.prompt_token_count or 0) - cached
        output = (meta.candidates_token_count or 0) + (meta.thoughts_token_count or 0)
        self.calls += 1
        self.input_tokens += fresh
        self.cache_read += cached
        self.output_tokens += output
        if model not in self.models:
            self.models.append(model)
        inp, out, read = config.PRICES.get(model, (0.0, 0.0, 0.0))
        self.cost_usd += (fresh * inp + cached * read + output * out) / 1_000_000


class GeminiLLM:
    def __init__(self, models: list[str] | None = None, api_key: str | None = None):
        api_key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            raise LLMSetupError("GEMINI_API_KEY ortam değişkeni tanımlı değil.")
        self.models = models or config.MODELS
        self.exhausted: set[str] = set()  # günlük kotası biten modeller
        self.client = genai.Client(api_key=api_key,
                                   http_options=types.HttpOptions(timeout=config.LLM_TIMEOUT_S * 1000))

    def complete(self, system: str, messages: list[dict], usage: Usage, thinking: str,
                 schema: dict | None = None) -> str:
        """messages: [{'role': 'user' | 'model', 'text': ...}]. Modelin metnini döndürür."""
        contents = [types.Content(role=m["role"], parts=[types.Part(text=m["text"])]) for m in messages]
        settings = types.GenerateContentConfig(
            system_instruction=system,
            thinking_config=types.ThinkingConfig(thinking_level=thinking),
            response_mime_type="application/json" if schema else None,
            response_json_schema=schema,
        )
        last_error = "günlük kota doldu"
        for model in self.models:
            for attempt in range(config.LLM_RETRIES):
                if model in self.exhausted:
                    break
                try:
                    response = self.client.models.generate_content(model=model, contents=contents, config=settings)
                except errors.APIError as exc:
                    last_error = f"{model}: HTTP {exc.code}"
                    self._raise_if_fatal(exc, model)
                    if exc.code == 429 and "per day" in str(exc).lower():
                        self.exhausted.add(model)
                        break
                    if attempt + 1 < config.LLM_RETRIES:
                        time.sleep(_retry_delay(str(exc), attempt))
                except httpx2.HTTPError as exc:
                    last_error = f"{model}: {type(exc).__name__}"
                else:
                    if response.usage_metadata:
                        usage.add(model, response.usage_metadata)
                    reason = response.candidates[0].finish_reason if response.candidates else None
                    if reason == types.FinishReason.STOP and response.text:
                        return response.text
                    raise LLMError(f"Model cevabı tamamlanmadı ({reason}).")
        raise LLMError(f"Gemini API cevap vermedi ({last_error}).")

    @staticmethod
    def _raise_if_fatal(exc: errors.APIError, model: str) -> None:
        if exc.code in (401, 403, 404) or (exc.code == 400 and "api key" in str(exc).lower()):
            raise LLMSetupError(f"Gemini API erişim hatası ({exc.code}, {model}). GEMINI_API_KEY ve "
                                "KUZEY_MODELS değerlerini kontrol edin.") from exc
        if exc.code not in RETRYABLE:
            raise LLMError(f"Gemini API hatası: {exc.code}") from exc


def _retry_delay(message: str, attempt: int) -> float:
    """API 'retry in 12.3s' dediyse o kadar, demediyse üstel artan bekleme."""
    hint = re.search(r"retry in ([\d.]+)s", message)
    return min(float(hint.group(1)) + 1 if hint else 2.0 ** (attempt + 1) + random.random(), 60.0)
