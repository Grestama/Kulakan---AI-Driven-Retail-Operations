"""Swappable OCR provider adapters (PaddleOCR HTTP, Tesseract CLI, Mock)."""

from app.integrations.ocr_provider.base import OCRProvider, OCRProviderResult, OCRTextRegion
from app.integrations.ocr_provider.factory import create_ocr_provider
from app.integrations.ocr_provider.mock import MockOCRProvider
from app.integrations.ocr_provider.paddle_http import PaddleOCRHTTPProvider
from app.integrations.ocr_provider.tesseract import TesseractCLIProvider

__all__ = [
    "MockOCRProvider",
    "OCRProvider",
    "OCRProviderResult",
    "OCRTextRegion",
    "PaddleOCRHTTPProvider",
    "TesseractCLIProvider",
    "create_ocr_provider",
]
