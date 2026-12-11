"""Deterministic MockOCRProvider for local development & testing (blocked in production)."""

from app.integrations.ocr_provider.base import OCRProvider, OCRProviderResult, OCRTextRegion
from app.modules.ocr.exceptions import OCRProviderError, OCRProviderTimeoutError

_DEFAULT_MOCK_LINES: tuple[tuple[str, float], ...] = (
    ("TOKO PEMASOK BAKPIA JOGJA", 0.94),
    ("No Nota: NOTA-2026-001", 0.96),
    ("Tanggal: 29 November 2026", 0.97),
    ("Bakpia Kacang Hijau  10  25.000  250.000", 0.96),
    ("Bakpia Cokelat       5   28.000  140.000", 0.95),
    ("Grand Total: Rp 390.000", 0.98),
)


class MockOCRProvider(OCRProvider):
    """Deterministic in-memory OCR provider strictly disallowed in production."""

    provider_name = "mock"
    model_version = "mock-ocr-v1"

    def __init__(
        self,
        *,
        default_result: OCRProviderResult | None = None,
    ) -> None:
        self._default_result = default_result
        self._queued_results: list[OCRProviderResult | Exception] = []

    def enqueue_result(self, item: OCRProviderResult | Exception) -> None:
        """Queue a specific OCRProviderResult or exception for the next extract_text call."""
        self._queued_results.append(item)

    def extract_text(
        self,
        image_bytes: bytes,
        *,
        mime_type: str = "image/png",
        language: str = "id",
    ) -> OCRProviderResult:
        _ = (image_bytes, mime_type)
        if self._queued_results:
            nxt = self._queued_results.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            return nxt

        if self._default_result is not None:
            return self._default_result

        regions = [
            OCRTextRegion(
                text=line,
                confidence=conf,
                bounding_box=[40, 40 + (idx * 50), 700, 36],
                line_index=idx,
                confidence_granularity="line",
            )
            for idx, (line, conf) in enumerate(_DEFAULT_MOCK_LINES)
        ]
        confs = [r.confidence for r in regions if r.confidence is not None]
        return OCRProviderResult(
            provider_name=self.provider_name,
            model_version=self.model_version,
            raw_text="\n".join(r.text for r in regions),
            regions=regions,
            overall_confidence=round(sum(confs) / len(confs), 4) if confs else None,
            confidence_granularity="line" if confs else "none",
            confidence_available=bool(confs),
            language=language,
            processing_duration_ms=12,
            provider_status="ok",
            metadata={"simulated": True},
        )


def make_mock_timeout_error() -> OCRProviderTimeoutError:
    return OCRProviderTimeoutError("Simulated OCR timeout.")


def make_mock_provider_error() -> OCRProviderError:
    return OCRProviderError("Simulated OCR engine failure.")
