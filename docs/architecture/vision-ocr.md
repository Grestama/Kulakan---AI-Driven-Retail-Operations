# Kulakan Phase 10 — Vision OCR & Document Processing Architecture

This document specifies the implemented backend architecture for **Phase 10 — Vision OCR & Document Processing**, covering PRD requirements **FR-019 (Receipt Image Upload [P0])**, **FR-020 (OCR Text Extraction [P0])**, **FR-021 (Structured Data Extraction [P0])**, **FR-022 (OCR Data Verification [P0])**, and **FR-023 (Duplicate Document Detection [P1])** alongside PRD §§9.3, 12.3–12.6, 15, 16.6, 18, and 20.2.

---

## 1. End-to-End Processing Pipeline

```
Physical Receipt Photo (JPEG / PNG / WEBP)
  │
  ▼  1. Binary Validation (ReceiptImageValidator)
  │     - Magic-byte check, MIME spoof rejection, PDF rejection, size & decompression-bomb guard
  ▼  2. Image Quality Assessment (ImageQualityAssessor)
  │     - Laplacian blur, brightness/contrast lighting, EXIF/skew orientation, edge clipping
  │     - Blocking UNREADABLE rejected (HTTP 422 + Indonesian actionable guidance); WARNING continues
  ▼  3. Private Object Storage (ObjectStorageProvider — S3 SigV4 / Local Private Dev)
  │     - Original bytes stored privately under tenant-scoped key (stores/{store_id}/YYYY/MM/{uuid}.{ext})
  │     - Original bytes are NEVER mutated by preprocessing
  ▼  4. Adaptive OpenCV Preprocessing (ImagePreprocessingEngine — no YOLO)
  │     - EXIF orientation fix, bounded downscale, 4-point perspective warp (conditional),
  │       grayscale, deskew (conditional), CLAHE contrast (conditional), bilateral denoise (conditional),
  │       adaptive threshold ONLY under uneven lighting shadows
  ▼  5. OCR Provider Adapter (OCRProvider — PaddleOCR HTTP / Tesseract CLI / Dev Mock)
  │     - Preserves raw text, line regions, bounding boxes & provider confidences (None if omitted)
  ▼  6. Indonesian Receipt Structuring & Arithmetic Checks (IndonesianReceiptParser)
  │     - Parses doc number, Indonesian dates (flags DD/MM vs MM/DD ambiguity), supplier, multi-item lines,
  │       IDR decimals, grand total; checks qty*unit_price and sum(items) == grand_total without mutating OCR
  ▼  7. Store-Scoped Master Data Matching (ReceiptMasterDataMatcher)
  │     - Reuses Phase 7 ProductMatcher (catalog + aliases) + active SupplierEntityMatcher
  │     - Preserves MATCHED / AMBIGUOUS / NOT_FOUND — NEVER auto-creates Products or Suppliers
  ▼  8. Duplicate Document Detection (DuplicateDocumentDetector — FR-023 P1)
  │     - Exact SHA-256 checksum + invoice number + supplier/date/total/item overlap heuristics
  │     - Supplier + date alone never triggers false positives; never auto-deletes documents
  ▼  9. Mandatory Human Verification & Approval (OCRVerificationService — FR-022 P0)
  │     - Every extracted document enters `needs_review` (NEVER auto-approved!)
  │     - Edits write ONLY to `corrected_*` columns + append-only `ocr_revision_histories`
  ▼ 10. Explicit Post-Approval Downstream Handoff (DownstreamDocumentPoster)
        - PURCHASE_RECEIPT / SUPPLIER_DOCUMENT -> Phase 6 InventoryReceivingService (store-owned batch,
          defaulting to `unknown_needs_inspection` without fabricating expiry dates)
        - CONSIGNMENT_HANDOVER -> Phase 5 ConsignmentReceiptService (DRAFT receipt requiring Phase 5 confirm)
        - EXPENSE_RECEIPT -> Marks `ready_for_expense_phase11` via ExpenseDocumentHandoffPort (Phase 11 boundary)
```

---

## 2. Strict 6-Layer Data Separation

| Layer | Storage Location | Mutability | Purpose |
| :--- | :--- | :--- | :--- |
| **1. Original Document** | Private Object Storage (`ocr_documents.storage_key`) | Immutable | Original binary receipt photo (never overwritten, never public URL) |
| **2. Raw OCR Output** | `ocr_extractions.raw_extracted_text`, `raw_regions_json` | Immutable | Exact text, regions, bounding boxes & provider scores per attempt |
| **3. Structured Machine Extraction** | `ocr_extractions.structured_extraction_json`, `extracted_*` columns | Immutable | Initial parser + matcher output before human intervention |
| **4. User-Corrected Data** | `ocr_extraction_fields.corrected_value`, `ocr_extraction_line_items.corrected_*` | Audited (`ocr_revision_histories`) | Human edits with before/after diff & actor timestamp |
| **5. Approved Data** | `ocr_extractions.verified_data_json` + `ocr_documents.approved_at/by` | Frozen on Approval | Verified business snapshot ready for downstream recording |
| **6. Official Business Record** | Phase 5 `consignment_receipts` / Phase 6 `inventory_batches` / Phase 11 `expenses` | Downstream Service Owned | Created ONLY via existing Phase 5/6 services inside an ACID TX after explicit approval |

Database-level `CHECK` constraints enforce `downstream_posting_status IN ('not_posted', 'pending_downstream_action') OR processing_status = 'approved'`, `approved_requires_approved_at`, and `rejected_requires_rejected_at`.

---

## 3. Security, Privacy & RBAC Controls

- **RBAC (`Permission.OCR_PROCESS`):** Strictly restricted to `store_owner` and `store_admin`. `cashier`, `supplier`, and `system_admin` are denied (`403 Forbidden`).
- **Tenant Isolation:** Every read, file download, edit, verification, approval, rejection, and duplicate review enforces `require_store_scope` + `assert_same_store(actor, document.store_id)`.
- **Private Document Retrieval:** Original images are served exclusively through `GET /api/v1/ocr/documents/{document_id}/file` with `Cache-Control: private, no-store` and `X-Content-Type-Options: nosniff`. S3 objects are uploaded strictly private (zero public ACLs).
- **Production Guardrails:** `APP_ENV=production` rejects `OCR_PROVIDER=mock` and `STORAGE_PROVIDER=local`. Missing S3 or PaddleOCR credentials fail closed with `503 Service Unavailable` (never silently falling back to mock or local disk).
- **Rate Limiting:** Upload (`POST /api/v1/ocr/documents`) and processing (`POST /api/v1/ocr/documents/{id}/process`) are protected by `rate_limit_ocr` (`OCR_RATE_LIMIT_PER_MINUTE`).

---

## 4. API Surface (`/api/v1/ocr`)

| Method & Path | Purpose |
| :--- | :--- |
| `POST /api/v1/ocr/documents` | Upload receipt image (multipart + optional `Idempotency-Key`), validate, quality-check, store privately & run SHA-256 duplicate check |
| `GET /api/v1/ocr/documents` | List store-scoped OCR documents with status, type & duplicate filters |
| `GET /api/v1/ocr/documents/{id}` | Retrieve document metadata and lifecycle state |
| `GET /api/v1/ocr/documents/{id}/status` | Retrieve compact processing, quality, verification, duplicate & downstream status |
| `POST /api/v1/ocr/documents/{id}/process` | Run OpenCV preprocessing, OCR provider, structuring, matching & duplicate scan |
| `GET /api/v1/ocr/documents/{id}/raw` | Retrieve immutable raw OCR text, regions, bounding boxes & provider confidences |
| `GET /api/v1/ocr/documents/{id}/extraction` | Retrieve structured extraction, fields, line items, master-data matches & user corrections |
| `GET /api/v1/ocr/documents/{id}/file` | Authenticated private binary image retrieval |
| `PATCH /api/v1/ocr/documents/{id}/fields` | Edit extracted header/line fields, add/delete lines, bind master product/supplier & optional expiry |
| `POST /api/v1/ocr/documents/{id}/verify` | Submit human verification checkpoint (does not write official business records) |
| `POST /api/v1/ocr/documents/{id}/approve` | Explicitly approve document and optionally post downstream atomically (`post_to_downstream`) |
| `POST /api/v1/ocr/documents/{id}/reject` | Explicitly reject document with reason (zero downstream writes) |
| `GET /api/v1/ocr/documents/{id}/duplicates` | List suspected/resolved duplicate warnings with similarity score & evidence |
| `POST /api/v1/ocr/documents/{id}/duplicates/{match_id}/review` | Resolve suspected duplicate (`confirmed_duplicate` or `confirmed_distinct`) |
| `GET /api/v1/ocr/documents/{id}/history` | Retrieve full extraction attempt history & append-only revision audit log |

---

## 5. Why YOLO Was Not Added & Known Limitations

- **No YOLO Dependency:** Per PRD §12.3c, Kulakan Phase 10 processes physical receipts via OpenCV preprocessing + OCR text detection/recognition (PaddleOCR PP-OCRv4 HTTP service or Tesseract CLI). Shelf-counting object detection is out of scope for Phase 10 and would add unnecessary GPU/RAM overhead without improving Indonesian receipt OCR.
- **Handwriting & Real-World Field Dataset:** Automated verification in this repository runs on controlled synthetic receipts and deterministic mocked OCR outputs (`live_field_dataset_verified=False`). Achieving and validating PRD's 95% field accuracy KPI on real Yogyakarta souvenir-store thermal and handwritten receipts requires deploying a live PaddleOCR/VLM OCR service, collecting a labeled real receipt evaluation corpus, and calibrating per-document-type thresholds (`thresholds_calibrated=False`).
- **Phase 11 Boundary:** Approved `EXPENSE_RECEIPT` documents freeze verified data and mark `ready_for_expense_phase11` through `ExpenseDocumentHandoffPort`. Full expense ledger tables and financial reporting remain strictly in Phase 11.
