# Verification record

Local verification on 29 November 2026:

- Pytest: **73 passed**. Includes the original reconciliation coverage, manual batch/checkpoint tests, Render frontend/session helpers and 16 free-host persistence tests. New cases simulate a completely replaced filesystem, atomic message/checkpoint commits, rejected writes, lost commit responses, oversized jobs, corrupt chunks, old-journal isolation, entity-cache recovery, explicit SQLite migration and one-batch interrupted-job recovery. A mocked Sheets row adapter verifies chunk encoding/decoding without real credentials.
- Vitest: **4 passed** for reconciliation selectors and alias matching.
- Playwright in installed Microsoft Edge: **5 passed**. Covers the existing reconciliation flows plus explicit historical batch start, imported-buyers-only incremental sync, manual-only settings and persistent contact exclusions. Each suite uses its own demo data directory.
- TypeScript and Vite production build: passed.
- npm audit: **0 reported vulnerabilities** at verification.

Pytest emits one dependency deprecation warning: Starlette plans to replace its httpx TestClient integration. No failing assertion is suppressed.

No live Telegram account, Google service account, source spreadsheet or Cloudinary account was accessed. The sample SVG is an explicitly labelled product illustration. No load/quota benchmark against Google Sheets or Telegram was performed. Docker/AWS deployment files were prepared but not deployed or container-tested.

Free Render uses remote operational state in Google Sheets and a private session seed in Render secrets. Free-host suspension can interrupt a job; reopening the site marks it interrupted and requires manual Resume. API quotas, free compute limits and real Render deployment behavior still need live validation. No keep-alive service or automatic scan has been added.

The backend serializes business operations and uses one atomic Sheets batch per mutation. This is a single-writer deployment, not a distributed transaction system. Credentials and a representative set of real billing formats are still needed for live acceptance testing.
