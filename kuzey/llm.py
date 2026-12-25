"""Claude API istemcisi: tek çağrı, token/maliyet kaydı ve hata çevirisi."""
from dataclasses import dataclass, field

import anthropic

from . import config


class LLMError(Exception):
    """Bu soruya özgü model hatası; toplu çalıştırma devam eder."""


class LLMSetupError(Exception):
    """Anahtar, yetki ya da model adı hatası; bütün sorular başarısız olacağı için durulur."""


@dataclass
class Usage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read: int = 0
    cache_write: int = 0

    def add(self, usage) -> None:
        self.calls += 1
        self.input_tokens += usage.input_tokens
        self.output_tokens += usage.output_tokens
        self.cache_read += usage.cache_read_input_tokens or 0
        self.cache_write += usage.cache_creation_input_tokens or 0

    def cost_usd(self, model: str) -> float | None:
        if model not in config.PRICES:
            return None
        inp, out, read = config.PRICES[model]
        return (self.input_tokens * inp + self.cache_write * inp * 1.25
                + self.cache_read * read + self.output_tokens * out) / 1_000_000


@dataclass
class ClaudeLLM:
    model: str = config.MODEL
    client: anthropic.Anthropic = field(default_factory=lambda: anthropic.Anthropic(timeout=120, max_retries=4))

    def complete(self, system: str, messages: list, usage: Usage, effort: str, schema: dict | None = None):
        """(metin, assistant içeriği) döndürür. İçerik, düzeltme turunda aynen geri gönderilir."""
        output_config = {"effort": effort}
        if schema:
            output_config["format"] = {"type": "json_schema", "schema": schema}
        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=16000,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=messages,
                output_config=output_config,
            )
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError, anthropic.NotFoundError) as exc:
            raise LLMSetupError(f"Claude API erişim hatası ({exc.status_code}). ANTHROPIC_API_KEY ve "
                                f"KUZEY_MODEL değerlerini kontrol edin.") from exc
        except anthropic.APIError as exc:
            raise LLMError(f"Claude API hatası: {type(exc).__name__}") from exc
        except (TypeError, anthropic.AnthropicError) as exc:  # SDK kimlik bilgisi bulamadı
            raise LLMSetupError("Claude API kimlik bilgisi bulunamadı. ANTHROPIC_API_KEY tanımlayın.") from exc
        usage.add(response.usage)
        if response.stop_reason != "end_turn":
            raise LLMError(f"Model cevabı tamamlanmadı ({response.stop_reason}).")
        return "".join(b.text for b in response.content if b.type == "text"), response.content
