"""Swappable OCR provider adapters (PaddleOCR HTTP, Gemini/OpenAI Vision, Tesseract, Mock)."""

from app.integrations.ocr_provider.base import OCRProvider, OCRProviderResult, OCRTextRegion
from app.integrations.ocr_provider.factory import create_ocr_provider
from app.integrations.ocr_provider.mock import MockOCRProvider
from app.integrations.ocr_provider.paddle_http import PaddleOCRHTTPProvider
from app.integrations.ocr_provider.tesseract import TesseractCLIProvider
from app.integrations.ocr_provider.vision_llm import (
    GeminiVisionOCRProvider,
    OpenAIVisionOCRProvider,
)

__all__ = [
    "GeminiVisionOCRProvider",
    "MockOCRProvider",
    "OCRProvider",
    "OCRProviderResult",
    "OCRTextRegion",
    "OpenAIVisionOCRProvider",
    "PaddleOCRHTTPProvider",
    "TesseractCLIProvider",
    "create_ocr_provider",
]
