# Verification record

Local verification on 29 November 2026:

- Pytest: **53 passed**. Includes the original reconciliation coverage plus stable historical batches, all-message incremental checkpoints, range isolation, no-change timestamps, failed-buyer continuation/retry, pause/resume, cancellation, interrupted startup without automatic scanning, manual-only API configuration, persistent exclusions, source row reordering/removal and additive migration.
- Vitest: **4 passed** for reconciliation selectors and alias matching.
- Playwright in installed Microsoft Edge: **5 passed**. Covers the existing reconciliation flows plus explicit historical batch start, imported-buyers-only incremental sync, manual-only settings and persistent contact exclusions. Each suite uses its own demo data directory.
- TypeScript and Vite production build: passed.
- npm audit: **0 reported vulnerabilities** at verification.

Pytest emits one dependency deprecation warning: Starlette plans to replace its httpx TestClient integration. No failing assertion is suppressed.

No live Telegram account, Google service account, source spreadsheet or Cloudinary account was accessed. The sample SVG is an explicitly labelled product illustration. No load/quota benchmark against Google Sheets or Telegram was performed. Docker/AWS deployment files were prepared but not deployed or container-tested.

The backend serializes business operations and uses one atomic Sheets batch per mutation. This is a single-writer deployment, not a distributed transaction system. Credentials and a representative set of real billing formats are still needed for live acceptance testing.
