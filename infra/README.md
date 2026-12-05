# Kulakan Infrastructure & Deployment Assets

This directory contains deployment manifests, environment templates, database security baselines, local orchestration, backup/recovery scripts, and non-AI operational monitoring probes prepared in **Phase 16 — Deployment & Pilot Readiness**:

- `deployment/`
  - `render.yaml` — Candidate backend hosting blueprint (FastAPI Docker Web Service + non-AI daily alert Cron Job)
  - `env-templates/` — Separated placeholder-only environment templates for `staging` and `production` (frontend & backend)
  - `supabase-rls-baseline.sql` — Supabase PostgreSQL security hardening SQL (revoking direct PostgREST `anon`/`authenticated` grants and enabling default-deny RLS on all 34 backend-managed tables)
  - `backup-postgres.ps1` — Encrypted/checksummed `pg_dump` custom-format backup script
  - `restore-postgres.ps1` — Guarded isolated-target `pg_restore` verification & recovery script
- `local/`
  - `docker-compose.yml` — Optional local container stack (PostgreSQL dev DB + Backend + Frontend; **zero AI containers**, `AI_INFERENCE_ENABLED=false` by default)
- `monitoring/`
  - `health-probe.ps1` — Non-AI deployment smoke & health check script (`/`, `/health`, `/ready`, `/api/v1/health/live`, `/api/v1/health/ready`, CORS, headers, frontend `/login`)

> **Cost & AI Safety Rule:** None of the configurations in `infra/` automatically download AI model weights, start AI inference containers, or execute paid AI APIs. Real AI inference requires explicit manual opt-in (`AI_INFERENCE_ENABLED=true`) and operator-supplied provider credentials.
