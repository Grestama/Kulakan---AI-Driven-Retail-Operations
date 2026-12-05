# CI/CD Pipeline Configuration — Kulakan

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Berkas Workflow:** `.github/workflows/ci.yml`

---

## 1. Prinsip Desain CI/CD Phase 16

1. **Zero Automatic AI Execution:** Seluruh job CI berjalan dengan `AI_INFERENCE_ENABLED="false"` dan `RUN_DB_INTEGRATION_TESTS="false"`. CI **tidak pernah** mengunduh bobot model AI, menjalankan Whisper/OCR/LLM inference, menjalankan benchmark AI, atau memanggil API pihak ketiga berbayar.
2. **Least Privilege:** Workflow menggunakan `permissions: contents: read`.
3. **Pemisahan Job Frontend & Backend:** Menjaga independensi build dan verifikasi.
4. **No Auto-Deploy to Production:** Promosi ke production wajib melalui persetujuan manual operator (`autoDeploy: false` pada `infra/deployment/render.yaml`) setelah verifikasi staging dan backup database.

---

## 2. Tahapan Pipeline (`.github/workflows/ci.yml`)

### Job 1 — `backend-ci`
1. Checkout & setup Python `3.13` dengan pip cache.
2. Install dependency `pip install -e ".[dev]"`.
3. Lint check: `ruff check .`.
4. Format check: `ruff format --check .`.
5. Validasi skema Alembic offline: `alembic heads` dan `alembic upgrade head --sql > /dev/null` (tanpa menyentuh database live).
6. Menjalankan seluruh suite pengujian otomatis non-AI: `pytest -q` (memverifikasi logika bisnis, RBAC, integrasi mock/stub, serta AI Execution Guard).

### Job 2 — `frontend-ci`
1. Checkout & setup Node.js `22` dengan npm cache.
2. Install deterministik: `npm ci`.
3. Strict typecheck: `npm run typecheck` (`tsc --noEmit`).
4. Linting: `npm run lint` (`eslint .`).
5. Unit & UI tests: `npm test` (`vitest run`).
6. Production build verification: `npm run build` (`next build`).

---

## 3. Strategi Promosi Lingkungan

```text
Feature Branch ──(PR + CI Green)──► develop ──(Manual Deploy)──► Staging ──(Smoke Test + Pilot Sign-Off)──► main ──(Manual Backup + Approval)──► Production
```

- **Staging:** Diperbarui setelah CI lulus; dilanjutkan menjalankan `alembic upgrade head` pada staging DB dan `infra/monitoring/health-probe.ps1`.
- **Production:** Memerlukan backup pre-deploy terverifikasi, review perubahan migrasi (`alembic upgrade head --sql`), persetujuan tertulis pemilik sistem, dan verifikasi pasca-deploy tanpa menjalankan AI otomatis.
