# Kulakan — AI-Driven Retail Operations & Consignment Management Platform

Kulakan is an AI-enabled retail administration and consignment management platform designed for MSME souvenir shops and their local supplier ecosystems (originally scoped for Yogyakarta, Indonesia). The platform reduces daily manual administrative overhead by integrating **Voice-based Point of Sale + Dynamic QRIS**, **QR-based Supplier & Consignment Management**, **Vision OCR Receipt Digitization**, **Batch/FEFO Inventory Tracking**, and **Automated Financial Reporting with Human-in-the-Loop verification**.

> **Source of Truth:** All functional requirements, business rules, data entities, and system constraints are governed by [`docs/PRODUCT REQUIREMENT DOCUMENT.pdf`](docs/PRODUCT%20REQUIREMENT%20DOCUMENT.pdf).

---

## Core Functional Pillars & Design Principles

1. **Voice-to-Transaction & Dynamic QRIS** — Captures informal Indonesian voice orders, extracts products and quantities via ASR/NLU, matches against the active catalog, computes totals deterministically from database prices, and generates Dynamic QRIS via payment gateway with server-verified webhook confirmation and idempotency.
2. **QR-Based Supplier & Consignment Management** — Assigns unique QR identity tokens to suppliers (separate from customer QRIS payment codes), records incoming consignment batches with expiration dates, generates digital consignment receipts, and tracks profit-sharing obligations transparently.
3. **Vision OCR & Receipt Digitization** — Preprocesses physical receipts (OpenCV), extracts structured line items and confidence scores, flags low-confidence fields and potential duplicates, and enforces human verification before posting to financial or inventory records.
4. **Batch & FEFO Inventory Management** — Tracks perishable stock by batch and receipt/expiry dates using First Expired, First Out (FEFO) allocation while preventing expired stock from entering normal sales.
5. **Automated Reporting & Human-in-the-Loop** — Compiles daily sales, payment composition, expenses, gross/net profit estimates, and supplier settlements requiring explicit owner approval before finalization.

---

## Architectural Separation

This repository enforces complete separation between `frontend/` and `backend/`, while keeping `backend/` as a clean **modular monolith** for MVP maintainability:

- **`frontend/` (Next.js App Router + TypeScript)**
  - `src/app/` handles routing and page shells (`(auth)`, `(dashboard)`, `supplier-portal`).
  - `src/features/` isolates domain components, state, and feature logic across the 12 frontend domains.
  - Only public `NEXT_PUBLIC_*` environment variables are permitted on the client.
- **`backend/` (Python + FastAPI Modular Monolith)**
  - `app/api/` handles versioned HTTP endpoints and request/response schemas.
  - `app/core/` manages configuration, security/RBAC, and logging.
  - `app/db/` manages database models and repository foundations.
  - `app/modules/` owns deterministic business rules, pricing, stock FEFO, and financial calculations.
  - `app/ai/` isolates non-deterministic AI processing (speech, NLU, product matching, OCR, document structuring, confidence evaluation) so AI never fabricates prices, totals, or expiry dates.
  - `app/integrations/` encapsulates external providers (Midtrans, speech provider, OCR engine, S3-compatible object storage, notification provider) behind swappable adapters.

---

## Candidate Technology Stack (PRD Section 14.3)

| Component | Candidate Technology | Purpose |
| :--- | :--- | :--- |
| Frontend | React / Next.js (TypeScript, App Router) | Web & mobile-responsive user interface |
| Backend | Python / FastAPI (Modular Monolith) | REST API, deterministic business logic, orchestration |
| Database | Supabase (PostgreSQL) | Structured operational, batch, and financial records |
| Object Storage | S3-compatible storage | Receipt images and document storage |
| Speech Recognition | Whisper-based ASR or evaluated alternative | Indonesian & informal speech-to-text |
| NLP / NLU | LLM or dedicated NLP model | Product & quantity entity extraction |
| Image Processing | OpenCV | Receipt image quality checks & preprocessing |
| OCR | PaddleOCR / Tesseract or evaluated alternative | Text extraction from physical receipts |
| Payment Gateway | Midtrans QRIS | Dynamic QRIS generation & webhook verification |
| Deployment | Vercel (frontend); backend evaluated separately | Application hosting |

---

## Repository Structure

```text
Kulakan-ProductWeb/
├── docs/
│   ├── PRODUCT REQUIREMENT DOCUMENT.pdf          # Primary PRD (preserved untouched)
│   ├── Laporan Kritik dan Solusi Proposal Kulakan.pdf
│   └── architecture/                             # Supplementary technical docs (Phase 2+)
│
├── frontend/                                     # Next.js + TypeScript (Presentation Layer)
│   ├── public/
│   │   ├── images/
│   │   ├── icons/
│   │   └── assets/
│   ├── src/
│   │   ├── app/
│   │   │   ├── (auth)/login/
│   │   │   ├── (dashboard)/
│   │   │   │   ├── dashboard/
│   │   │   │   ├── pos/
│   │   │   │   ├── products/
│   │   │   │   ├── inventory/
│   │   │   │   ├── suppliers/
│   │   │   │   ├── consignment/
│   │   │   │   ├── ocr/
│   │   │   │   ├── reports/
│   │   │   │   └── settings/
│   │   │   ├── supplier-portal/
│   │   │   ├── layout.tsx
│   │   │   └── globals.css
│   │   ├── components/
│   │   │   ├── ui/
│   │   │   ├── layout/
│   │   │   └── shared/
│   │   ├── features/
│   │   │   ├── auth/
│   │   │   ├── dashboard/
│   │   │   ├── pos/
│   │   │   ├── products/
│   │   │   ├── inventory/
│   │   │   ├── suppliers/
│   │   │   ├── consignment/
│   │   │   ├── payments/
│   │   │   ├── ocr/
│   │   │   ├── expenses/
│   │   │   ├── reports/
│   │   │   └── notifications/
│   │   ├── hooks/
│   │   ├── lib/
│   │   │   ├── api/
│   │   │   ├── auth/
│   │   │   ├── config/
│   │   │   └── utils/
│   │   ├── types/
│   │   └── styles/
│   ├── tests/
│   │   ├── unit/
│   │   └── e2e/
│   ├── .env.example
│   ├── package.json
│   ├── tsconfig.json
│   └── README.md
│
├── backend/                                      # FastAPI + Python (Modular Monolith)
│   ├── app/
│   │   ├── api/v1/
│   │   │   ├── endpoints/
│   │   │   └── schemas/
│   │   ├── core/
│   │   │   ├── config/
│   │   │   ├── security/
│   │   │   └── logging/
│   │   ├── db/
│   │   │   ├── models/
│   │   │   └── repositories/
│   │   ├── modules/
│   │   │   ├── auth/
│   │   │   ├── users/
│   │   │   ├── stores/
│   │   │   ├── products/
│   │   │   ├── pos/
│   │   │   ├── payments/
│   │   │   ├── suppliers/
│   │   │   ├── consignment/
│   │   │   ├── inventory/
│   │   │   ├── ocr/
│   │   │   ├── expenses/
│   │   │   ├── reports/
│   │   │   ├── notifications/
│   │   │   └── audit/
│   │   ├── ai/
│   │   │   ├── speech/
│   │   │   ├── nlu/
│   │   │   ├── product_matching/
│   │   │   ├── ocr/
│   │   │   ├── document_structuring/
│   │   │   └── confidence/
│   │   ├── integrations/
│   │   │   ├── midtrans/
│   │   │   ├── speech_provider/
│   │   │   ├── ocr_provider/
│   │   │   ├── object_storage/
│   │   │   └── notification_provider/
│   │   ├── shared/
│   │   │   ├── exceptions/
│   │   │   ├── dependencies/
│   │   │   └── utils/
│   │   └── main.py
│   ├── migrations/
│   ├── tests/
│   │   ├── unit/
│   │   ├── integration/
│   │   └── fixtures/
│   ├── scripts/
│   ├── .env.example
│   ├── pyproject.toml
│   └── README.md
│
├── infra/
│   ├── local/
│   ├── deployment/
│   ├── monitoring/
│   └── README.md
│
├── .gitignore
└── README.md
```

---

## Environment Configuration

- **`frontend/.env.example`**: Reserves only public `NEXT_PUBLIC_*` configuration (`NEXT_PUBLIC_APP_NAME`, `NEXT_PUBLIC_APP_ENV`, `NEXT_PUBLIC_API_BASE_URL`). Backend secrets must never be placed in frontend environment variables.
- **`backend/.env.example`**: Reserves server-side configuration templates for application environment, CORS, PostgreSQL database connection, Supabase, S3-compatible object storage, Midtrans, speech recognition/NLU, and OCR provider. Real secrets must never be committed.

---

## Current Development Phase

- **Phase 1–14 (Complete):** Full backend modular monolith (`34` ORM tables, `10` Alembic migrations `20261205_0010`, `17` API routers) and decoupled Next.js 15 frontend (`17` App Router routes across all 11 operational modules and 5 RBAC roles).
- **Phase 15 — Integration & Quality Assurance (Complete):** End-to-end functional, integration, security, AI evaluation, performance, usability, and regression verification documented under [`docs/qa/`](docs/qa/final-qa-report.md).
- **Phase 16 — Deployment & Pilot Readiness (Complete — `Ready with limitations`):** Production/staging deployment manifests (`backend/Dockerfile`, `frontend/Dockerfile`, `frontend/vercel.json`, `infra/`), non-AI CI pipeline (`.github/workflows/ci.yml`), manual AI execution guard (`AI_INFERENCE_ENABLED=false` default), Supabase RLS baseline, backup/recovery scripts, pilot operations package ([`docs/pilot/`](docs/pilot/pilot-readiness-checklist.md)), deployment guides ([`docs/deployment/`](docs/deployment/infrastructure-overview.md)), and complete local runbook ([`docs/local-development/local-run-guide.md`](docs/local-development/local-run-guide.md)).

> **Quick Start (Local Development — Zero Automatic AI Execution):** Follow [`docs/local-development/local-run-guide.md`](docs/local-development/local-run-guide.md) to run backend and frontend locally with `AI_INFERENCE_ENABLED=false` by default.

---

## Initial Target Quality & Performance Metrics (PRD Sections 5.3 & 11.2)

These are initial prototype/pilot validation targets defined in the PRD (not yet measured implementation results):

| KPI / Technical Target | Initial Target |
| :--- | :--- |
| Administrative Time Reduction | Minimum 50% |
| Transaction Recording Rate | Minimum 95% |
| Voice Item Extraction Accuracy | Minimum 95% |
| OCR Critical Field Accuracy | Minimum 95% |
| Inventory Record Accuracy | Minimum 95% |
| Daily Closing Time Reduction | Minimum 50% |
| Consignment Reconciliation Time | Minimum 50% |
| Main Page Load Time | Max 3 seconds (controlled test conditions) |
| Voice Command Processing | Max 5 seconds after recording stops |
| Receipt OCR Processing | Max 10 seconds for simple documents |
