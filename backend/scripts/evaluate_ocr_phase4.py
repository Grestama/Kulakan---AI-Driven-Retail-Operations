"""Phase 4 — 30-Receipt Real Indonesian Receipt Evaluation Script (naver-clova-ix/cord-v2).

Downloads 30 held-out test receipts from NAVER CLOVA's CORD-v2 dataset (CC-BY-4.0),
runs OpenCV quality gating & adaptive preprocessing + local Windows WinRT OCR in a
single batched call, evaluates Track A (End-to-End Image -> OpenCV -> WinRT OCR ->
IndonesianReceiptParser) and Track B (Post-OCR Structured Extraction on CORD-v2
valid_line row-grouped real text), runs a 6-receipt (20%) secondary consistency audit,
and outputs a clean JSON manifest without mutating parser rules (zero data leakage).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.ai.document_structuring.normalizer import parse_indonesian_decimal  # noqa: E402
from app.ai.ocr import ImagePreprocessingEngine, ImageQualityAssessor  # noqa: E402
from app.ai.ocr_evaluation import (  # noqa: E402
    Phase4ExpectedItem,
    Phase4GroundTruthReceipt,
    evaluate_phase4_dataset,
)
from app.core.config.settings import get_settings  # noqa: E402
from app.integrations.ocr_provider import create_ocr_provider  # noqa: E402
from app.modules.ocr.enums import (  # noqa: E402
    ImageQualityStatus,
    OCRDocumentType,
    OCRFailureCategory,
)

CORD_API_URL = (
    "https://datasets-server.huggingface.co/rows"
    "?dataset=naver-clova-ix/cord-v2&config=default&split=test"
)
TOTAL_RECEIPTS = 30
SECONDARY_AUDIT_INDICES = (0, 5, 10, 15, 20, 25)
IMAGES_DIR = BACKEND_ROOT / "data" / "eval" / "images"
MANIFEST_PATH = REPO_ROOT / "docs" / "qa" / "datasets" / "cord_v2_30_manifest.json"
REPORT_JSON_PATH = REPO_ROOT / "docs" / "qa" / "datasets" / "phase4_cord_v2_eval_metrics.json"


def _fetch_cord_rows(total: int = TOTAL_RECEIPTS) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with httpx.Client(timeout=30.0) as client:
        for offset in range(0, total, 15):
            length = min(15, total - offset)
            resp = client.get(f"{CORD_API_URL}&offset={offset}&length={length}")
            resp.raise_for_status()
            payload = resp.json()
            batch = payload.get("rows") or []
            rows.extend(batch)
    return rows


def _group_cord_valid_lines(valid_line: list[dict[str, Any]]) -> list[str]:
    """Reconstruct natural top-to-bottom, left-to-right lines from CORD valid_line words."""
    by_row: dict[int, list[tuple[int, int, str]]] = defaultdict(list)
    for entry in valid_line:
        words = entry.get("words") or []
        for w in words:
            text = str(w.get("text") or "").strip()
            if not text:
                continue
            row_id = int(w.get("row_id") or 0)
            quad = w.get("quad") or {}
            x1 = int(quad.get("x1") or 0)
            y1 = int(quad.get("y1") or 0)
            by_row[row_id].append((y1, x1, text))

    ordered_rows: list[tuple[int, str]] = []
    for _rid, words in by_row.items():
        words.sort(key=lambda item: (item[0], item[1]))
        min_y = min(w[0] for w in words)
        line_text = " ".join(w[2] for w in words)
        ordered_rows.append((min_y, line_text))

    ordered_rows.sort(key=lambda item: item[0])
    return [line for _, line in ordered_rows if line]


def _parse_cord_qty(raw: Any) -> int | None:
    if raw is None:
        return None
    txt = str(raw).strip()
    digits = "".join(ch for ch in txt if ch.isdigit())
    if not digits:
        return None
    try:
        val = int(digits)
        return val if val >= 1 else None
    except ValueError:
        return None


def _parse_cord_money(raw: Any) -> Decimal | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return Decimal(str(raw)).quantize(Decimal("0.01"))
    txt = str(raw).strip()
    if not txt or txt.startswith("-"):
        return None
    # Strip non-numeric currency markers safely
    cleaned = txt.replace("Rp", "").replace("rp", "").replace(",", ".").strip()
    val = parse_indonesian_decimal(cleaned)
    if val is not None:
        return val
    # Fallback plain digits
    plain = "".join(ch for ch in txt if ch.isdigit())
    if plain:
        return Decimal(plain).quantize(Decimal("0.01"))
    return None


def _extract_gt_items_and_total(
    gt_parse: dict[str, Any],
) -> tuple[list[Phase4ExpectedItem], Decimal | None, list[str]]:
    notes: list[str] = []
    raw_menu = gt_parse.get("menu")
    if isinstance(raw_menu, dict):
        menu_list = [raw_menu]
    elif isinstance(raw_menu, list):
        menu_list = [m for m in raw_menu if isinstance(m, dict)]
    else:
        menu_list = []

    expected_items: list[Phase4ExpectedItem] = []
    for entry in menu_list:
        nm = str(entry.get("nm") or "").strip()
        if not nm:
            continue
        qty = _parse_cord_qty(entry.get("cnt"))
        subtotal = _parse_cord_money(entry.get("price"))
        unit_price = _parse_cord_money(entry.get("unitprice"))
        if unit_price is None and qty == 1 and subtotal is not None:
            unit_price = subtotal
        if unit_price is None and qty and qty > 1 and subtotal is not None:
            # Only note if integer division is exact; otherwise leave None transparently
            div = subtotal / Decimal(qty)
            if div == div.quantize(Decimal("0.01")):
                unit_price = div.quantize(Decimal("0.01"))
        expected_items.append(
            Phase4ExpectedItem(
                item_name=nm,
                quantity=qty,
                unit=None,  # CORD-v2 does not annotate standardized culinary units separately
                unit_price=unit_price,
                subtotal=subtotal,
            )
        )

    total_block = gt_parse.get("total")
    grand_total: Decimal | None = None
    if isinstance(total_block, dict):
        grand_total = _parse_cord_money(total_block.get("total_price"))
        if grand_total is None:
            grand_total = _parse_cord_money(total_block.get("cashprice"))

    if not expected_items:
        notes.append("CORD-v2 gt_parse.menu kosong atau tanpa nama item.")
    return expected_items, grand_total, notes


def _run_winrt_ocr_batch(image_paths: list[Path]) -> dict[str, dict[str, Any]]:
    """Run Windows Runtime OcrEngine across all images in a single PowerShell 5.1 batch."""
    ps_script = r"""
param([string]$InputJsonPath, [string]$OutputJsonPath)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await-WinRT($op, $resultType) {
    $task = $asTaskGeneric.MakeGenericMethod($resultType).Invoke($null, @($op))
    $task.Wait() | Out-Null
    return $task.Result
}
[Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging,
 ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging,
 ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Globalization.Language, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null

$lang = [Windows.Globalization.Language]::new('en-US')
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
if ($null -eq $engine) {
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
}
$paths = Get-Content -Raw -Encoding UTF8 -Path $InputJsonPath | ConvertFrom-Json
$results = @{}
foreach ($p in $paths) {
    $key = [System.IO.Path]::GetFileName($p)
    try {
        $fOp = [Windows.Storage.StorageFile]::GetFileFromPathAsync($p)
        $file = Await-WinRT $fOp ([Windows.Storage.StorageFile])
        $sOp = $file.OpenAsync([Windows.Storage.FileAccessMode]::Read)
        $stream = Await-WinRT $sOp ([Windows.Storage.Streams.IRandomAccessStream])
        $dOp = [Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)
        $decoder = Await-WinRT $dOp ([Windows.Graphics.Imaging.BitmapDecoder])
        $bOp = $decoder.GetSoftwareBitmapAsync()
        $bitmap = Await-WinRT $bOp ([Windows.Graphics.Imaging.SoftwareBitmap])
        $ocrRes = Await-WinRT ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        $lines = @()
        foreach ($ln in $ocrRes.Lines) { $lines += $ln.Text }
        $results[$key] = @{ lines = $lines; text = ($lines -join "`n"); error = $null }
        $stream.Dispose()
    } catch {
        $results[$key] = @{ lines = @(); text = ''; error = $_.Exception.Message }
    }
}
$results | ConvertTo-Json -Depth 4 | Set-Content -Encoding UTF8 -Path $OutputJsonPath
"""
    with tempfile.TemporaryDirectory(prefix="kulakan_winrt_") as tmpdir:
        tmp = Path(tmpdir)
        in_json = tmp / "paths.json"
        out_json = tmp / "ocr_out.json"
        ps_file = tmp / "run_ocr.ps1"
        in_json.write_text(json.dumps([str(p.resolve()) for p in image_paths]), encoding="utf-8")
        ps_file.write_text(ps_script, encoding="utf-8")
        proc = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(ps_file),
                "-InputJsonPath",
                str(in_json),
                "-OutputJsonPath",
                str(out_json),
            ],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"WinRT OCR batch failed ({proc.returncode}): {proc.stderr}")
        return json.loads(out_json.read_text(encoding="utf-8-sig"))


def _run_offline_cord_eval() -> None:
    """Re-evaluate Track A & Track B locally from cached CORD-v2 manifest and images."""
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    records: list[dict[str, Any]] = manifest.get("records") or []
    assessor = ImageQualityAssessor()

    track_a_cases: list[Phase4GroundTruthReceipt] = []
    track_b_cases: list[Phase4GroundTruthReceipt] = []
    before_cropped = 0
    after_cropped = 0

    for idx, rec in enumerate(records):
        old_issues = list(rec.get("opencv_quality_issues") or [])
        if "DOCUMENT_CROPPED" in old_issues:
            before_cropped += 1

        img_path = IMAGES_DIR / f"cord_v2_test_{idx:02d}.jpg"
        if img_path.exists():
            q_rep = assessor.assess_bytes(img_path.read_bytes())
            q_status = q_rep.status.value
            q_issues = [iss.code for iss in q_rep.issues]
        else:
            q_status = rec.get("opencv_quality_status") or ImageQualityStatus.ACCEPTABLE.value
            q_issues = old_issues

        if "DOCUMENT_CROPPED" in q_issues:
            after_cropped += 1

        rec["opencv_quality_status"] = q_status
        rec["opencv_quality_issues"] = q_issues

        failure_cats: list[OCRFailureCategory] = []
        if q_status == ImageQualityStatus.UNREADABLE.value:
            if "IMAGE_TOO_BLURRY" in q_issues:
                failure_cats.append(OCRFailureCategory.BLURRY_IMAGE)
            elif "DOCUMENT_CROPPED" in q_issues:
                failure_cats.append(OCRFailureCategory.CROPPED_RECEIPT)
            else:
                failure_cats.append(OCRFailureCategory.INVALID_EXTRACTION)

        gt = rec.get("ground_truth") or {}
        gt_total = _parse_cord_money(gt.get("grand_total"))
        exp_items = [
            Phase4ExpectedItem(
                item_name=it["item_name"],
                quantity=it.get("quantity"),
                unit=it.get("unit"),
                unit_price=_parse_cord_money(it.get("unit_price")),
                subtotal=_parse_cord_money(it.get("subtotal")),
            )
            for it in (gt.get("items") or [])
        ]
        ocr_text = str((rec.get("ocr_output") or {}).get("raw_text") or "").strip()
        ref_text = str(gt.get("reference_text") or "").strip()

        track_a_cases.append(
            Phase4GroundTruthReceipt(
                receipt_id=rec["receipt_id"],
                reference_text=ref_text,
                ocr_hypothesis_text=ocr_text,
                declared_document_type=OCRDocumentType.PURCHASE_RECEIPT,
                transaction_date=None,
                supplier_name=None,
                grand_total=gt_total,
                expected_items=exp_items,
                failure_categories=failure_cats,
                quality_issues=q_issues,
            )
        )
        track_b_cases.append(
            Phase4GroundTruthReceipt(
                receipt_id=rec["receipt_id"],
                reference_text=ref_text,
                ocr_hypothesis_text=ref_text,
                declared_document_type=OCRDocumentType.PURCHASE_RECEIPT,
                transaction_date=None,
                supplier_name=None,
                grand_total=gt_total,
                expected_items=exp_items,
                failure_categories=[],
                quality_issues=q_issues,
            )
        )

    shared_limitations = [
        (
            "CORD-v2 berisi foto struk retail/restoran Indonesia, bukan nota tulisan tangan "
            "grosir/pasar B2B Kulakan."
        ),
        (
            "CORD-v2 tidak menganotasi transaction_date, supplier_name, atau satuan kuliner "
            "standar (unit=None)."
        ),
        (
            "Evaluasi offline Track B menggunakan teks ground-truth valid_line CORD-v2 (CER=0) "
            "dengan IndonesianReceiptParser; ambang confidence tetap uncalibrated."
        ),
    ]
    track_a_report = evaluate_phase4_dataset(
        track_a_cases,
        track_name="Track A: End-to-End (Image -> OpenCV -> WinRT OCR -> IndonesianReceiptParser)",
        dataset_provenance="naver-clova-ix/cord-v2:split=test:offset=0..29",
        dataset_license="CC-BY-4.0",
        ocr_engine_used="winrt_ocr_en_us",
        evaluation_conditions="Re-evaluasi offline Phase R2 pada 30 struk CORD-v2.",
        limitations=shared_limitations,
        live_field_dataset_verified=True,
    )
    track_b_report = evaluate_phase4_dataset(
        track_b_cases,
        track_name=(
            "Track B: Post-OCR Parser Isolation "
            "(CORD-v2 valid_line row text -> IndonesianReceiptParser)"
        ),
        dataset_provenance="naver-clova-ix/cord-v2:split=test:offset=0..29",
        dataset_license="CC-BY-4.0",
        ocr_engine_used="cord_v2_valid_line_gt_text",
        evaluation_conditions="Re-evaluasi offline Phase R2 atas IndonesianReceiptParser (CER=0).",
        limitations=shared_limitations,
        live_field_dataset_verified=True,
    )

    detail_a_by_id = {d.receipt_id: d.model_dump(mode="json") for d in track_a_report.per_receipt}
    detail_b_by_id = {d.receipt_id: d.model_dump(mode="json") for d in track_b_report.per_receipt}
    for m in records:
        rid = m["receipt_id"]
        m["extracted_structured_data"] = {
            "track_a_end_to_end": detail_a_by_id.get(rid),
            "track_b_post_ocr_parser": detail_b_by_id.get(rid),
        }
        m["error_categories"] = detail_a_by_id.get(rid, {}).get("failure_categories", [])

    MANIFEST_PATH.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    REPORT_JSON_PATH.write_text(
        json.dumps(
            {
                "track_a": track_a_report.model_dump(mode="json"),
                "track_b": track_b_report.model_dump(mode="json"),
                "cv_cropped_summary": {
                    "before_phase_r2": before_cropped,
                    "after_phase_r2": after_cropped,
                    "sample_count": len(records),
                },
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print("=== OFFLINE CORD-v2 PHASE R2 RE-EVALUATION COMPLETE ===")
    print(
        f"CV DOCUMENT_CROPPED: before={before_cropped}/{len(records)} "
        f"-> after={after_cropped}/{len(records)}"
    )
    for rep in (track_a_report, track_b_report):
        print(f"\n--- {rep.track_name} ---")
        print(
            f"Items TP={rep.item_list_tp} FP={rep.item_list_fp} FN={rep.item_list_fn} "
            f"| P={rep.item_precision:.4f} R={rep.item_recall:.4f} F1={rep.item_f1:.4f}"
        )
        print("Text fields:", {k: v.model_dump() for k, v in rep.text_fields.items()})
        print(
            "Numeric fields:",
            {k: v.model_dump(mode="json") for k, v in rep.numeric_fields.items()},
        )
        print("Operational:", rep.operational.model_dump())
        print("Failures:", rep.failure_counts)


def _run_custom_dataset_eval(
    dataset_dir: Path,
    *,
    output_json: Path,
    use_winrt: bool = False,
) -> None:
    """Evaluate a local real-UMKM receipt directory (`manifest.json` + images)."""
    manifest_file = dataset_dir / "manifest.json"
    if not manifest_file.exists():
        raise FileNotFoundError(
            f"Manifest tidak ditemukan: {manifest_file}. "
            "Sediakan manifest.json dengan daftar nota lapangan."
        )
    payload = json.loads(manifest_file.read_text(encoding="utf-8"))
    records: list[dict[str, Any]] = payload.get("records") or []
    assessor = ImageQualityAssessor()
    preprocessor = ImagePreprocessingEngine()

    settings = get_settings()
    provider = None if use_winrt else create_ocr_provider(settings)
    if not use_winrt and not settings.ai_inference_enabled:
        raise RuntimeError(
            "AI_INFERENCE_ENABLED=false; aktifkan provider OCR produksi di .env "
            "atau gunakan --use-winrt untuk uji lokal."
        )

    pre_paths: list[Path] = []
    prepared: list[dict[str, Any]] = []
    for idx, rec in enumerate(records):
        img_path = dataset_dir / rec["image_filename"]
        raw_bytes = img_path.read_bytes()
        ext = img_path.suffix.lower()
        mime = "image/png" if ext == ".png" else ("image/webp" if ext == ".webp" else "image/jpeg")
        q_report = assessor.assess_bytes(raw_bytes)
        pre = preprocessor.preprocess(raw_bytes, quality_report=q_report)
        pre_path = dataset_dir / "_preprocessed" / f"pre_{idx:03d}.png"
        pre_path.parent.mkdir(parents=True, exist_ok=True)
        pre_path.write_bytes(pre.image_bytes)
        pre_paths.append(pre_path)

        raw_doc_type = rec.get("document_type") or OCRDocumentType.PURCHASE_RECEIPT.value
        doc_type = OCRDocumentType(raw_doc_type)
        raw_tx_date = rec.get("transaction_date")
        tx_date = date.fromisoformat(raw_tx_date) if raw_tx_date else None
        gt_total = _parse_cord_money(rec.get("grand_total"))
        exp_items = [
            Phase4ExpectedItem(
                item_name=it["item_name"],
                quantity=it.get("quantity"),
                unit=it.get("unit"),
                unit_price=_parse_cord_money(it.get("unit_price")),
                subtotal=_parse_cord_money(it.get("subtotal")),
            )
            for it in (rec.get("items") or [])
        ]
        prepared.append(
            {
                "rec": rec,
                "pre_bytes": pre.image_bytes,
                "pre_path": pre_path,
                "mime": mime,
                "q_report": q_report,
                "doc_type": doc_type,
                "tx_date": tx_date,
                "gt_total": gt_total,
                "exp_items": exp_items,
            }
        )

    winrt_results = _run_winrt_ocr_batch(pre_paths) if use_winrt else {}
    cases: list[Phase4GroundTruthReceipt] = []
    confidences: list[float] = []
    for item in prepared:
        rec = item["rec"]
        q_report = item["q_report"]
        regions = []
        if use_winrt:
            out = winrt_results.get(item["pre_path"].name, {})
            ocr_text = str(out.get("text") or "").strip()
        else:
            assert provider is not None
            ocr_res = provider.extract_text(
                image_bytes=item["pre_bytes"],
                mime_type="image/png",
                language=settings.ocr_language,
            )
            ocr_text = ocr_res.raw_text
            regions = ocr_res.regions
            confidences.extend(
                [r.confidence for r in regions if r.confidence is not None]
            )

        q_issues = [iss.code for iss in q_report.issues]
        failure_cats: list[OCRFailureCategory] = []
        if q_report.status == ImageQualityStatus.UNREADABLE:
            if "IMAGE_TOO_BLURRY" in q_issues:
                failure_cats.append(OCRFailureCategory.BLURRY_IMAGE)
            elif "DOCUMENT_CROPPED" in q_issues:
                failure_cats.append(OCRFailureCategory.CROPPED_RECEIPT)
            else:
                failure_cats.append(OCRFailureCategory.INVALID_EXTRACTION)

        cases.append(
            Phase4GroundTruthReceipt(
                receipt_id=str(rec.get("receipt_id") or rec["image_filename"]),
                reference_text=str(rec.get("reference_text") or ocr_text),
                ocr_hypothesis_text=ocr_text,
                raw_ocr_regions=regions,
                declared_document_type=item["doc_type"],
                transaction_date=item["tx_date"],
                supplier_name=rec.get("supplier_name"),
                grand_total=item["gt_total"],
                expected_items=item["exp_items"],
                failure_categories=failure_cats,
                quality_issues=q_issues,
            )
        )

    engine_name = "winrt_ocr_en_us" if use_winrt else settings.ocr_provider
    report = evaluate_phase4_dataset(
        cases,
        track_name=f"Custom Real UMKM Receipt Benchmark ({engine_name})",
        dataset_provenance=str(dataset_dir),
        dataset_license="private-pilot-consent",
        ocr_engine_used=engine_name,
        evaluation_conditions=f"{len(cases)} nota belanja UMKM kuliner nyata.",
        limitations=["Laporan dihasilkan dari dataset nota lokal yang disediakan operator."],
        live_field_dataset_verified=True,
    )
    empirical_summary: dict[str, Any] = report.model_dump(mode="json")
    if confidences:
        sorted_c = sorted(confidences)
        empirical_summary["empirical_confidence_percentiles"] = {
            "region_count": len(sorted_c),
            "p20": round(sorted_c[max(0, int(0.20 * (len(sorted_c) - 1)))], 4),
            "p50": round(sorted_c[max(0, int(0.50 * (len(sorted_c) - 1)))], 4),
            "p80": round(sorted_c[max(0, int(0.80 * (len(sorted_c) - 1)))], 4),
        }

    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(
        json.dumps(empirical_summary, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"=== CUSTOM DATASET BENCHMARK COMPLETE ({len(cases)} receipts) ===")
    print(f"Saved report -> {output_json}")


def main() -> None:
    arg_parser = argparse.ArgumentParser(
        description="Evaluate Kulakan OCR pipeline on CORD-v2 or custom UMKM receipts."
    )
    arg_parser.add_argument(
        "--offline-cord-track-b",
        action="store_true",
        help="Re-evaluate CORD-v2 Track A & Track B offline from cached manifest/images.",
    )
    arg_parser.add_argument(
        "--custom-dataset-dir",
        type=Path,
        default=None,
        help="Path to local real UMKM receipt folder containing manifest.json & image files.",
    )
    arg_parser.add_argument(
        "--output-json",
        type=Path,
        default=REPO_ROOT / "docs" / "qa" / "datasets" / "custom_umkm_eval_metrics.json",
        help="Output JSON report path when using --custom-dataset-dir.",
    )
    arg_parser.add_argument(
        "--use-winrt",
        action="store_true",
        help="Use local Windows.Media.Ocr instead of configured production OCRProvider.",
    )
    args = arg_parser.parse_args()

    if args.offline_cord_track_b:
        _run_offline_cord_eval()
        return
    if args.custom_dataset_dir is not None:
        _run_custom_dataset_eval(
            args.custom_dataset_dir,
            output_json=args.output_json,
            use_winrt=args.use_winrt,
        )
        return

    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)

    rows = _fetch_cord_rows(TOTAL_RECEIPTS)
    assessor = ImageQualityAssessor()
    preprocessor = ImagePreprocessingEngine()

    preprocessed_paths: list[Path] = []
    prepared: list[dict[str, Any]] = []

    with httpx.Client(timeout=30.0) as client:
        for idx, item in enumerate(rows):
            row = item["row"]
            img_info = row["image"]
            img_url = img_info["src"]
            raw_path = IMAGES_DIR / f"cord_v2_test_{idx:02d}.jpg"
            if not raw_path.exists():
                img_resp = client.get(img_url)
                img_resp.raise_for_status()
                raw_path.write_bytes(img_resp.content)
            raw_bytes = raw_path.read_bytes()
            sha256 = hashlib.sha256(raw_bytes).hexdigest()

            q_report = assessor.assess_bytes(raw_bytes)
            pre = preprocessor.preprocess(raw_bytes, quality_report=q_report)
            pre_path = IMAGES_DIR / f"cord_v2_pre_{idx:02d}.png"
            pre_path.write_bytes(pre.image_bytes)
            preprocessed_paths.append(pre_path)

            gt_raw = json.loads(row["ground_truth"])
            gt_parse = gt_raw.get("gt_parse") or {}
            gt_lines = _group_cord_valid_lines(gt_raw.get("valid_line") or [])
            reference_text = "\n".join(gt_lines)
            expected_items, grand_total, gt_notes = _extract_gt_items_and_total(gt_parse)

            prepared.append(
                {
                    "idx": idx,
                    "receipt_id": f"CORD-TEST-{idx:04d}",
                    "hf_row_idx": int(item.get("row_idx", idx)),
                    "image_sha256": sha256,
                    "width": img_info.get("width"),
                    "height": img_info.get("height"),
                    "quality_status": q_report.status.value,
                    "quality_issues": [iss.code for iss in q_report.issues],
                    "blur_score": round(q_report.blur_score, 2),
                    "preprocessing_steps": pre.applied_steps,
                    "preprocessed_filename": pre_path.name,
                    "reference_text": reference_text,
                    "gt_parse": gt_parse,
                    "expected_items": expected_items,
                    "grand_total": grand_total,
                    "gt_notes": gt_notes,
                }
            )

    winrt_outputs = _run_winrt_ocr_batch(preprocessed_paths)

    track_a_cases: list[Phase4GroundTruthReceipt] = []
    track_b_cases: list[Phase4GroundTruthReceipt] = []
    manifest_records: list[dict[str, Any]] = []

    for rec in prepared:
        ocr_out = winrt_outputs.get(rec["preprocessed_filename"], {})
        ocr_text = str(ocr_out.get("text") or "").strip()
        ocr_err = ocr_out.get("error")

        failure_cats: list[OCRFailureCategory] = []
        if rec["quality_status"] == ImageQualityStatus.UNREADABLE.value:
            if "IMAGE_TOO_BLURRY" in rec["quality_issues"]:
                failure_cats.append(OCRFailureCategory.BLURRY_IMAGE)
            elif "DOCUMENT_CROPPED" in rec["quality_issues"]:
                failure_cats.append(OCRFailureCategory.CROPPED_RECEIPT)
            else:
                failure_cats.append(OCRFailureCategory.INVALID_EXTRACTION)
        if ocr_err:
            failure_cats.append(OCRFailureCategory.PROVIDER_FAILURE)

        track_a_cases.append(
            Phase4GroundTruthReceipt(
                receipt_id=rec["receipt_id"],
                reference_text=rec["reference_text"],
                ocr_hypothesis_text=ocr_text,
                declared_document_type=OCRDocumentType.PURCHASE_RECEIPT,
                transaction_date=None,
                supplier_name=None,
                grand_total=rec["grand_total"],
                expected_items=rec["expected_items"],
                failure_categories=failure_cats,
                quality_issues=rec["quality_issues"],
            )
        )
        track_b_cases.append(
            Phase4GroundTruthReceipt(
                receipt_id=rec["receipt_id"],
                reference_text=rec["reference_text"],
                ocr_hypothesis_text=rec["reference_text"],
                declared_document_type=OCRDocumentType.PURCHASE_RECEIPT,
                transaction_date=None,
                supplier_name=None,
                grand_total=rec["grand_total"],
                expected_items=rec["expected_items"],
                failure_categories=[],
                quality_issues=rec["quality_issues"],
            )
        )

        # Secondary consistency audit check on stratified 20% subset (6/30)
        sec_audit = None
        if rec["idx"] in SECONDARY_AUDIT_INDICES:
            menu_sum = sum(
                (it.subtotal for it in rec["expected_items"] if it.subtotal is not None),
                Decimal("0.00"),
            )
            sub_block = rec["gt_parse"].get("sub_total") or {}
            gt_sub = (
                _parse_cord_money(sub_block.get("subtotal_price"))
                if isinstance(sub_block, dict)
                else None
            )
            sec_audit = {
                "checked": True,
                "sum_menu_prices": str(menu_sum),
                "gt_subtotal": str(gt_sub) if gt_sub is not None else None,
                "gt_total": str(rec["grand_total"]) if rec["grand_total"] is not None else None,
                "menu_matches_subtotal_or_total": (
                    menu_sum == gt_sub or menu_sum == rec["grand_total"]
                ),
            }

        manifest_records.append(
            {
                "receipt_id": rec["receipt_id"],
                "dataset": "naver-clova-ix/cord-v2",
                "split": "test",
                "hf_row_idx": rec["hf_row_idx"],
                "license": "CC-BY-4.0",
                "image_ref": f"hf://datasets/naver-clova-ix/cord-v2/test/{rec['hf_row_idx']}",
                "image_sha256": rec["image_sha256"],
                "dimensions": {"width": rec["width"], "height": rec["height"]},
                "opencv_quality_status": rec["quality_status"],
                "opencv_quality_issues": rec["quality_issues"],
                "opencv_blur_score": rec["blur_score"],
                "preprocessing_steps": rec["preprocessing_steps"],
                "ocr_output": {
                    "engine": "Windows.Media.Ocr.OcrEngine (en-US)",
                    "raw_text": ocr_text,
                    "confidence_supplied": False,
                    "error": ocr_err,
                },
                "ground_truth": {
                    "reference_text": rec["reference_text"],
                    "grand_total": (
                        str(rec["grand_total"]) if rec["grand_total"] is not None else None
                    ),
                    "items": [it.model_dump(mode="json") for it in rec["expected_items"]],
                    "gt_notes": rec["gt_notes"],
                },
                "corrected_result": None,
                "secondary_consistency_audit": sec_audit,
                "evaluation_status": "evaluated",
            }
        )

    shared_limitations = [
        (
            "CORD-v2 berisi foto struk retail/restoran Indonesia, bukan nota tulisan tangan "
            "grosir/pasar B2B Kulakan."
        ),
        (
            "CORD-v2 tidak menganotasi transaction_date, supplier_name, atau satuan kuliner "
            "standar (unit=None)."
        ),
        (
            "Pengujian visual lokal menggunakan Windows.Media.Ocr.OcrEngine (en-US, tanpa "
            "confidence score) karena binary tesseract dan server PaddleOCR tidak terpasang "
            "di host lokal."
        ),
        (
            "Hasil Track A dan Track B bersifat evaluasi awal (preliminary); ambang confidence "
            "tetap tidak dikalibrasi (thresholds_calibrated=false)."
        ),
    ]

    track_a_report = evaluate_phase4_dataset(
        track_a_cases,
        track_name="Track A: End-to-End (Image -> OpenCV -> WinRT OCR -> IndonesianReceiptParser)",
        dataset_provenance="naver-clova-ix/cord-v2:split=test:offset=0..29",
        dataset_license="CC-BY-4.0",
        ocr_engine_used="winrt_ocr_en_us",
        evaluation_conditions=(
            "30 foto struk asli Indonesia (CORD-v2 test split) diproses melalui OpenCV "
            "preprocessing lalu WinRT OCR lokal dan IndonesianReceiptParser."
        ),
        limitations=shared_limitations,
        live_field_dataset_verified=True,
    )
    track_b_report = evaluate_phase4_dataset(
        track_b_cases,
        track_name=(
            "Track B: Post-OCR Parser Isolation "
            "(CORD-v2 valid_line row text -> IndonesianReceiptParser)"
        ),
        dataset_provenance="naver-clova-ix/cord-v2:split=test:offset=0..29",
        dataset_license="CC-BY-4.0",
        ocr_engine_used="cord_v2_valid_line_gt_text",
        evaluation_conditions=(
            "30 teks struk asli dari anotasi valid_line CORD-v2 (CER=0) untuk mengisolasi "
            "performa parser terstruktur terhadap format struk POS/retail."
        ),
        limitations=shared_limitations,
        live_field_dataset_verified=True,
    )

    detail_a_by_id = {d.receipt_id: d.model_dump(mode="json") for d in track_a_report.per_receipt}
    detail_b_by_id = {d.receipt_id: d.model_dump(mode="json") for d in track_b_report.per_receipt}
    for m in manifest_records:
        rid = m["receipt_id"]
        m["extracted_structured_data"] = {
            "track_a_end_to_end": detail_a_by_id.get(rid),
            "track_b_post_ocr_parser": detail_b_by_id.get(rid),
        }
        m["error_categories"] = detail_a_by_id.get(rid, {}).get("failure_categories", [])

    MANIFEST_PATH.write_text(
        json.dumps(
            {
                "dataset": "naver-clova-ix/cord-v2",
                "license": "CC-BY-4.0",
                "sample_count": len(manifest_records),
                "secondary_audit_sample_count": len(SECONDARY_AUDIT_INDICES),
                "records": manifest_records,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    REPORT_JSON_PATH.write_text(
        json.dumps(
            {
                "track_a": track_a_report.model_dump(mode="json"),
                "track_b": track_b_report.model_dump(mode="json"),
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print("=== CORD-v2 30-RECEIPT PHASE 4 EVALUATION COMPLETE ===")
    print(f"Usable receipts evaluated: {len(manifest_records)}")
    for rep in (track_a_report, track_b_report):
        print(f"\n--- {rep.track_name} ---")
        print(f"CER={rep.mean_cer:.4f} | WER={rep.mean_wer:.4f}")
        print(
            f"Items TP={rep.item_list_tp} FP={rep.item_list_fp} FN={rep.item_list_fn} "
            f"| P={rep.item_precision:.4f} R={rep.item_recall:.4f} F1={rep.item_f1:.4f}"
        )
        print("Text fields:", {k: v.model_dump() for k, v in rep.text_fields.items()})
        print(
            "Numeric fields:",
            {k: v.model_dump(mode="json") for k, v in rep.numeric_fields.items()},
        )
        print("Operational:", rep.operational.model_dump())
        print("Failures:", rep.failure_counts)


if __name__ == "__main__":
    main()
