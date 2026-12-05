# Kulakan Phase 7 — Voice AI Processing Architecture

**Status:** Implemented (Backend Phase 7)  
**PRD References:** `FR-004` (Product Alias Management), `FR-005` (Voice Input Capture), `FR-006` (Speech-to-Text Processing), `FR-007` (Product & Quantity Extraction), Section 11.2, Section 12.1–12.6, Section 14, Section 15.5, Section 17.2/17.5, Section 18.2/18.4, Section 20.2–20.3.

---

## 1. Architectural Boundaries & Non-Negotiable Rules

Voice AI operates strictly inside the **AI Processing Layer (`app/ai/`)** and **Integration Layer (`app/integrations/speech_provider/`)** with hard separation from deterministic business state:

- **AI understands speech and extracts structured candidates only.**
- **Catalog determines product identity and price.** `Product ID` is resolved solely by backend database queries against the authenticated store's `active` catalog (`products` + `product_aliases`). Output from any LLM/NLU model is never trusted for `product_id`, prices, subtotals, or totals.
- **Zero Transaction or Inventory Side Effects in Phase 7.** Voice endpoints never create `Sale`/`SaleItem` records, never calculate transaction totals, never mutate `InventoryBatch`/`StockMovement`, never invoke Midtrans, and never auto-create new products or aliases.
- **Human-in-the-Loop Mandatory (`PRD §18.4`).** Every voice response returns `requires_human_confirmation: true` ready for cashier review in Phase 8 (POS Engine) and Phase 14 (Frontend).

---

## 2. Pipeline Architecture

```text
Audio Upload (multipart/form-data, Auth + POS_ACCESS + Rate Limit)
   │
   ▼
1. Audio Processing & Validation (app/ai/speech/audio_validator.py)
   - Streamed byte-limit check (413), empty check (422)
   - Magic-byte & container structure inspection (never trusts client MIME)
   - Duration check where container exposes duration; zero permanent audio storage
   │
   ▼
2. Speech-to-Text / ASR (app/integrations/speech_provider/ + app/ai/speech/service.py)
   - Vendor-agnostic ASRProvider interface
   - WhisperASRProvider (OpenAI-compatible HTTP API via httpx, strict timeout)
   - MockASRProvider (deterministic test-only adapter; blocked in production)
   │
   ▼
3. Natural Language Understanding (app/ai/nlu/)
   - IndonesianRuleBasedNLUProvider (default: formal/informal ID, word & digit numbers)
   - Optional OpenAICompatibleLLMProvider with strict Pydantic validation
   - Strict quantity validation (never guesses missing, zero, negative, or fractional qty)
   │
   ▼
4. Product Entity Matching (app/ai/product_matching/)
   - Read-only active catalog snapshot scoped strictly to AuthContext.store_id
   - Staged matching: Exact Name -> Exact Alias -> Normalized/Orthographic -> Controlled Token/Fuzzy
   - Preserves AMBIGUOUS candidates with distinguishing metadata; never forces wrong match
   │
   ▼
5. Confidence Evaluation & Confirmation Result (app/ai/confidence/)
   - Separates ASR confidence (nullable), extraction confidence, uncalibrated matching score, status
   - Produces PROCESSING | COMPLETED | NEEDS_CONFIRMATION | FAILED
```

---

## 3. Technology Evaluation Summary (`PRD §14.3 & §17.2`)

| Layer | Candidate Evaluated | Decision for Phase 7 | Rationale |
| :--- | :--- | :--- | :--- |
| **ASR** | OpenAI-compatible Whisper REST API (OpenAI / Groq `whisper-large-v3` / self-hosted Faster-Whisper) vs. local Python Whisper | **Provider abstraction (`ASRProvider`) with `WhisperASRProvider` (HTTP) + `MockASRProvider` (tests)** | Strong Indonesian & local product pronunciation support (`whisper-large-v3`), zero heavy GPU/PyTorch dependency inside FastAPI process, natively accepts browser `webm`/`mp4`/`ogg`/`wav`/`mp3` without requiring local `ffmpeg`, and allows zero-refactor provider swap via `SPEECH_API_BASE_URL`. Live production integration remains explicitly unconfigured until API credentials are provided in `.env`. |
| **NLU** | Deterministic Indonesian rule-based parser vs. external LLM API | **Deterministic Indonesian parser as default (`NLU_PROVIDER=rule_based`) + optional `NLU_PROVIDER=llm` adapter** | Zero latency (< 5ms, preserves the 5s total voice budget in PRD §11.2), zero per-call LLM cost, deterministic & offline-testable for Indonesian cashier utterances, while keeping an interchangeable `NLUProvider` interface if free-form LLM fallback is enabled later. |
| **Product Matching** | Catalog + Alias + normalization + controlled token/fuzzy matching vs. vector embeddings | **Staged deterministic + controlled token/fuzzy matching (`difflib` + token-differentiation)** | Typical souvenir store catalogs contain tens to hundreds of SKUs; exact/alias + token-aware fuzzy matching avoids embedding infra overhead and critically prevents conflating sibling flavors (e.g., *Bakpia Original* vs. *Bakpia Cokelat*). |

---

## 4. Privacy, Audio Retention & Uncalibrated Threshold Policy

- **Zero Permanent Raw Audio Storage (`PRD §15.5, §18.2`):** `VOICE_RETAIN_RAW_AUDIO` defaults to `false`. Audio is processed in memory or ephemeral temporary files that are deterministically deleted in `try/finally` blocks even on timeouts or exceptions. Raw audio bytes and secrets are never logged.
- **Uncalibrated Threshold Governance (`PRD §12.5`):** Because labeled real-store Yogyakarta audio has not yet been collected and calibrated, Phase 7 does **not** declare final calibrated confidence thresholds (`0.8`/`0.9`). Provisional fuzzy candidate bounds live centrally in `app/ai/confidence/policy.py` with `matching_score_calibrated: false`, and any non-exact/ambiguous/unmatched/invalid-quantity item automatically yields `NEEDS_CONFIRMATION`.

---

## 5. Configuration Environment Variables

Defined and validated in [`backend/app/core/config/settings.py`](../../backend/app/core/config/settings.py):

- `SPEECH_PROVIDER` (`whisper` | `mock`; `mock` rejected in `production`)
- `SPEECH_API_BASE_URL`, `SPEECH_API_KEY` (`SecretStr`), `SPEECH_MODEL_NAME`, `SPEECH_LANGUAGE`, `SPEECH_TIMEOUT_SECONDS`
- `NLU_PROVIDER` (`rule_based` | `llm`), `NLU_API_BASE_URL`, `NLU_API_KEY` (`SecretStr`), `NLU_MODEL_NAME`, `NLU_TIMEOUT_SECONDS`
- `VOICE_MAX_AUDIO_BYTES`, `VOICE_MIN_AUDIO_DURATION_SECONDS`, `VOICE_MAX_AUDIO_DURATION_SECONDS`, `VOICE_SUPPORTED_FORMATS`
- `VOICE_RATE_LIMIT_PER_MINUTE`, `VOICE_RETAIN_RAW_AUDIO` (`false` default)
