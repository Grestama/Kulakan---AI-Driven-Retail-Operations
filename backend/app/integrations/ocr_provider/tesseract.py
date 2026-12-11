"""Local Tesseract CLI OCRProvider adapter via subprocess TSV parsing (Subphase 10.4)."""

import csv
import io
import os
import shutil
import subprocess
import tempfile
import time
from collections import defaultdict

from app.integrations.ocr_provider.base import (
    OCRProvider,
    OCRProviderResult,
    OCRTextRegion,
    OCRWordToken,
)
from app.modules.ocr.exceptions import (
    OCRProviderError,
    OCRProviderNotConfiguredError,
    OCRProviderTimeoutError,
)


class TesseractCLIProvider(OCRProvider):
    """Local Tesseract adapter reading real TSV word bounding boxes & confidences."""

    provider_name = "tesseract"

    def __init__(
        self,
        *,
        tesseract_cmd: str | None = None,
        timeout_seconds: float = 20.0,
    ) -> None:
        resolved = tesseract_cmd or shutil.which("tesseract")
        if not resolved:
            raise OCRProviderNotConfiguredError(
                "Binary 'tesseract' tidak ditemukan pada sistem. "
                "Pasang Tesseract OCR atau gunakan OCR_PROVIDER=paddleocr_http."
            )
        self._cmd = resolved
        self._timeout = timeout_seconds
        self.model_version = "tesseract-cli"

    def extract_text(
        self,
        image_bytes: bytes,
        *,
        mime_type: str = "image/png",
        language: str = "id",
    ) -> OCRProviderResult:
        _ = mime_type
        started = time.perf_counter()
        tess_lang = "ind+eng" if language.lower().startswith("id") else "eng"

        fd, tmp_path = tempfile.mkstemp(prefix="kulakan-ocr-", suffix=".png")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(image_bytes)

            try:
                proc = subprocess.run(
                    [
                        self._cmd,
                        tmp_path,
                        "stdout",
                        "-l",
                        tess_lang,
                        "--oem",
                        "3",
                        "--psm",
                        "6",
                        "tsv",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=self._timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise OCRProviderTimeoutError("Proses Tesseract OCR melebihi batas waktu.") from exc
            except OSError as exc:
                raise OCRProviderError("Gagal menjalankan proses Tesseract OCR.") from exc
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)

        if proc.returncode != 0:
            raise OCRProviderError("Tesseract OCR gagal mengekstrak teks dari gambar nota.")

        # Group TSV words into logical lines preserving bounding box union & mean confidence
        lines_map: dict[tuple[str, str, str], list[dict[str, str]]] = defaultdict(list)
        reader = csv.DictReader(io.StringIO(proc.stdout), delimiter="\t")
        for row in reader:
            txt = (row.get("text") or "").strip()
            if not txt:
                continue
            key = (row.get("block_num", "0"), row.get("par_num", "0"), row.get("line_num", "0"))
            lines_map[key].append(row)

        regions: list[OCRTextRegion] = []
        for idx, (_key, words) in enumerate(lines_map.items()):
            line_text = " ".join((w.get("text") or "").strip() for w in words).strip()
            if not line_text:
                continue
            xs = [int(w["left"]) for w in words if (w.get("left") or "").isdigit()]
            ys = [int(w["top"]) for w in words if (w.get("top") or "").isdigit()]
            x2s = [
                int(w["left"]) + int(w["width"])
                for w in words
                if (w.get("left") or "").isdigit() and (w.get("width") or "").isdigit()
            ]
            y2s = [
                int(w["top"]) + int(w["height"])
                for w in words
                if (w.get("top") or "").isdigit() and (w.get("height") or "").isdigit()
            ]
            bbox = (
                [min(xs), min(ys), max(0, max(x2s) - min(xs)), max(0, max(y2s) - min(ys))]
                if xs and ys and x2s and y2s
                else None
            )
            confs: list[float] = []
            word_tokens: list[OCRWordToken] = []
            for w in words:
                w_text = (w.get("text") or "").strip()
                w_conf: float | None = None
                try:
                    c = float(w.get("conf", "-1"))
                    if 0.0 <= c <= 100.0:
                        w_conf = round(c / 100.0, 4)
                        confs.append(w_conf)
                except ValueError:
                    w_conf = None
                w_bbox: list[int] | None = None
                if (
                    (w.get("left") or "").isdigit()
                    and (w.get("top") or "").isdigit()
                    and (w.get("width") or "").isdigit()
                    and (w.get("height") or "").isdigit()
                ):
                    w_bbox = [
                        int(w["left"]),
                        int(w["top"]),
                        max(0, int(w["width"])),
                        max(0, int(w["height"])),
                    ]
                if w_text:
                    word_tokens.append(
                        OCRWordToken(
                            text=w_text,
                            confidence=w_conf,
                            bounding_box=w_bbox,
                        )
                    )
            line_conf = round(sum(confs) / len(confs), 4) if confs else None
            regions.append(
                OCRTextRegion(
                    text=line_text,
                    confidence=line_conf,
                    bounding_box=bbox,
                    line_index=idx,
                    words=word_tokens,
                    confidence_granularity="word" if confs else "none",
                )
            )

        raw_text = "\n".join(r.text for r in regions).strip()
        all_confs = [r.confidence for r in regions if r.confidence is not None]
        overall = round(sum(all_confs) / len(all_confs), 4) if all_confs else None
        duration_ms = max(1, int((time.perf_counter() - started) * 1000))
        has_conf = bool(all_confs)
        return OCRProviderResult(
            provider_name=self.provider_name,
            model_version=self.model_version,
            raw_text=raw_text,
            regions=regions,
            overall_confidence=overall,
            confidence_granularity="word" if has_conf else "none",
            confidence_available=has_conf,
            language=language,
            processing_duration_ms=duration_ms,
            provider_status="empty" if not raw_text else "ok",
            metadata={"region_count": len(regions)},
        )
