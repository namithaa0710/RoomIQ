# AGENTS.md — Guidelines for RoomIQ Development Agents

## Mandatory Rules
1. **One phase at a time:** Do not implement future phases without explicit user approval.
2. **Zero-cost enforcement:** Never attach payment methods, provision billable AWS resources, or enable `ROOMIQ_ALLOW_AWS_CREDIT_AI=true` without explicit user approval.
3. **Mock before live:** Always write unit and integration tests using mocked HTTP responses (`respx` / `pytest`) and cached fixtures before making minimal live API calls.
4. **Never fabricate:** Never invent Amazon ASINs, prices, product dimensions, API responses, or test metrics.
5. **Quota & Cache first:** Every external AI call must check `QuotaLedger.check_quota(...)`, check `LocalArtifactCache.get(...)` by SHA-256, and record consumption via `QuotaLedger.record_usage(...)`.
6. **Scale honesty:** Never claim centimetre accuracy from a single uncalibrated RGB photo; preserve `scale_status` (`estimated | reference_calibrated | AR_measured`).
7. **Secret hygiene:** Never log or commit `.env` or raw API keys. Use `app.core.logging.redact_secrets`.
8. **Update docs:** After each phase, update `PROGRESS.md`, `TEST_REPORT.md`, and `API_USAGE.md`.

## Local Development Commands
- **Run backend tests:** `.\.venv\Scripts\python.exe -m pytest`
- **Run backend server:** `.\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --reload`
- **Build frontend:** `cd frontend; npm run build`
- **Run frontend dev server:** `cd frontend; npm run dev`
