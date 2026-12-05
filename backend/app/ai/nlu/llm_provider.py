"""Optional OpenAI-compatible LLM NLU provider with strict structured-output validation."""

import json
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.ai.exceptions import NLUInvalidOutputError, NLUProviderError
from app.ai.nlu.base import NLUProvider
from app.ai.nlu.indonesian_parser import MAX_REASONABLE_QUANTITY
from app.ai.nlu.schemas import (
    ExtractedVoiceItem,
    NLUResult,
    QuantityValidationStatus,
    VoiceIntent,
)
from app.core.logging.logger import get_logger

logger = get_logger("app.ai.nlu.llm_provider")

_SYSTEM_PROMPT = (
    "You extract Indonesian retail POS voice orders into strict JSON.\n"
    'Return ONLY JSON: {"intent": "ADD_TO_CART" | "UNKNOWN", "items": '
    '[{"product_mention": string, "quantity": integer|null, "unit_mention": string|null, '
    '"original_phrase": string}]}.\n'
    "Rules:\n"
    "- NEVER invent product_id, price, subtotal, or total.\n"
    "- NEVER guess a quantity if the cashier did not speak one (use null).\n"
    "- If quantity is 0, negative, fractional, or ambiguous, return the raw numeric/text "
    "value or null."
)


class _RawLLMItem(BaseModel):
    """Strict schema validating raw LLM item payloads (forbids product_id/price injection)."""

    model_config = ConfigDict(extra="forbid")

    product_mention: str = Field(max_length=200)
    quantity: int | float | None = None
    quantity_raw: str | None = Field(default=None, max_length=64)
    unit_mention: str | None = Field(default=None, max_length=50)
    original_phrase: str | None = Field(default=None, max_length=300)


class _RawLLMResponse(BaseModel):
    """Strict schema validating raw LLM JSON output (forbids arbitrary extra fields)."""

    model_config = ConfigDict(extra="forbid")

    intent: VoiceIntent
    items: list[_RawLLMItem] = Field(default_factory=list, max_length=50)


def validate_llm_structured_payload(
    raw_content: str,
    *,
    raw_transcript: str,
    provider_name: str = "llm",
) -> NLUResult:
    """Strictly parse and validate raw JSON string returned by an LLM NLU provider."""
    cleaned = raw_content.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`").removeprefix("json").strip()

    try:
        parsed_json: Any = json.loads(cleaned)
    except ValueError as exc:
        raise NLUInvalidOutputError(
            "Output model bahasa tidak berformat JSON yang valid.",
            details={"fallback": "manual_input"},
        ) from exc

    if not isinstance(parsed_json, dict):
        raise NLUInvalidOutputError("Output model bahasa harus berupa objek JSON.")

    try:
        validated = _RawLLMResponse.model_validate(parsed_json)
    except ValidationError as exc:
        raise NLUInvalidOutputError(
            "Output model bahasa melanggar skema ekstraksi pesanan yang diizinkan.",
            details={"validation_error_count": len(exc.errors())},
        ) from exc

    items: list[ExtractedVoiceItem] = []
    warnings: list[str] = []
    for raw_item in validated.items:
        mention = raw_item.product_mention.strip()
        qty_val = raw_item.quantity
        issues: list[str] = []
        final_qty: int | None = None

        if isinstance(qty_val, bool):
            raise NLUInvalidOutputError("Nilai kuantitas boolean dari model bahasa tidak valid.")
        if qty_val is None:
            q_status = QuantityValidationStatus.MISSING
            issues.append("Kuantitas tidak disebutkan; mohon konfirmasi jumlah secara manual.")
        elif isinstance(qty_val, float) and not qty_val.is_integer():
            q_status = QuantityValidationStatus.FRACTIONAL_UNSUPPORTED
            issues.append("Kuantitas pecahan belum didukung otomatis; mohon isi jumlah manual.")
        else:
            int_val = int(qty_val)
            if int_val == 0:
                q_status = QuantityValidationStatus.INVALID_ZERO
                issues.append("Kuantitas nol tidak valid untuk pesanan.")
            elif int_val < 0:
                q_status = QuantityValidationStatus.INVALID_NEGATIVE
                issues.append("Kuantitas negatif tidak valid untuk pesanan.")
            elif int_val > MAX_REASONABLE_QUANTITY:
                q_status = QuantityValidationStatus.INVALID_OUT_OF_RANGE
                issues.append("Kuantitas melebihi batas wajar transaksi.")
            else:
                q_status = QuantityValidationStatus.VALID
                final_qty = int_val

        if not mention:
            issues.append("Nama produk tidak terdeteksi pada frasa ini.")

        warnings.extend(issues)
        items.append(
            ExtractedVoiceItem(
                product_mention=mention,
                original_phrase=(raw_item.original_phrase or mention).strip(),
                quantity=final_qty,
                quantity_raw=raw_item.quantity_raw
                or (str(qty_val) if qty_val is not None else None),
                quantity_status=q_status,
                unit_mention=raw_item.unit_mention.strip().lower()
                if raw_item.unit_mention
                else None,
                extraction_confidence=None,
                validation_issues=issues,
            )
        )

    return NLUResult(
        raw_transcript=raw_transcript,
        normalized_transcript=raw_transcript.strip(),
        intent=validated.intent,
        items=items,
        provider_name=provider_name,
        extraction_confidence=None,
        warnings=list(dict.fromkeys(warnings)),
    )


class OpenAICompatibleLLMProvider(NLUProvider):
    """Optional LLM NLU adapter enforcing JSON structured output & strict schema checks."""

    def __init__(
        self,
        *,
        api_base_url: str | None,
        api_key: str | None,
        model_name: str | None,
        timeout_seconds: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._api_base_url = api_base_url.rstrip("/") if api_base_url else None
        self._api_key = api_key.strip() if api_key else None
        self._model_name = model_name.strip() if model_name else None
        self._timeout_seconds = timeout_seconds
        self._transport = transport

    @property
    def provider_name(self) -> str:
        return "llm"

    def parse_transcript(self, transcript: str, *, language: str = "id") -> NLUResult:
        if not self._api_base_url or not self._api_key or not self._model_name:
            raise NLUProviderError(
                "Layanan NLU LLM belum dikonfigurasi. "
                "Gunakan mode rule_based atau lengkapi konfigurasi."
            )

        endpoint = f"{self._api_base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self._api_key}"}
        payload = {
            "model": self._model_name,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": f"Language: {language}\nTranscript: {transcript}"},
            ],
        }
        timeout = httpx.Timeout(
            connect=min(5.0, self._timeout_seconds),
            read=self._timeout_seconds,
            write=self._timeout_seconds,
            pool=min(5.0, self._timeout_seconds),
        )
        try:
            with httpx.Client(timeout=timeout, transport=self._transport) as client:
                response = client.post(endpoint, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            logger.warning("LLM NLU request timed out")
            raise NLUProviderError(
                "Pemrosesan pemahaman bahasa melebihi batas waktu.",
                status_code=504,
            ) from exc
        except httpx.RequestError as exc:
            logger.warning("LLM NLU connection error", extra={"error_type": type(exc).__name__})
            raise NLUProviderError(
                "Layanan pemahaman bahasa tidak dapat dijangkau.",
                status_code=503,
            ) from exc

        if response.status_code >= 400:
            raise NLUProviderError("Layanan pemahaman bahasa gagal memproses transkripsi.")

        try:
            body = response.json()
            content = body["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise NLUInvalidOutputError("Struktur respons dari layanan LLM tidak valid.") from exc

        if not isinstance(content, str):
            raise NLUInvalidOutputError("Konten respons dari layanan LLM bukan teks JSON.")

        return validate_llm_structured_payload(
            content,
            raw_transcript=transcript,
            provider_name=self.provider_name,
        )
