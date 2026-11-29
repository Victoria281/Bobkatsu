# Verification record

Local verification on 30 November 2026:

- Pytest: **101 passed**. Includes billing greeting names, recovery of old names, preservation of custom names/aliases, atomic buyer-scoped packing collection, stale-selection checks, idempotency, protected allocations and later missing-item reports. Also covers automatic BREAKDOWN extraction, source provenance, preserved corrections, public CSV limits, discovery selection, manual sync and free-host recovery.
- Vitest: **4 passed** for reconciliation selectors and alias matching.
- Playwright in installed Microsoft Edge: **6 passed**. Covers selecting a whole order from a packing message, receiving its items in Purchased items, collapsing it as handled, renaming the order and persisting handled state after reload. Also covers bill expansion, Jump to packing, reconciliation and manual import/selection. Each suite uses its own demo data directory. Layout inspected in `data/qa-packing-handled.png`.
- TypeScript and Vite production build: passed.
- npm audit: **0 reported vulnerabilities** at verification.

Pytest emits one dependency deprecation warning: Starlette plans to replace its httpx TestClient integration. No failing assertion is suppressed.

The user-provided public source spreadsheet was read without credentials through its BREAKDOWN CSV endpoint. The production parser matched only the confirmed test handle @Vic12424123: rows 53–55, three item rows, 35 units, SGD 70, no extraction issues. No live business database was changed. No live Telegram account, Google service account or Cloudinary account was accessed. The sample SVG is a labelled illustration. No load/quota benchmark was performed; deployment files were not deployed or container-tested.

Free Render uses remote operational state in Google Sheets and a private session seed in Render secrets. Free-host suspension can interrupt a job; reopening the site marks it interrupted and requires manual Resume. API quotas, free compute limits and real Render deployment behavior still need live validation. No keep-alive service or automatic scan has been added.

The backend serializes business operations and uses one atomic Sheets batch per mutation. This is a single-writer deployment, not a distributed transaction system. Credentials and a representative set of real billing formats are still needed for live acceptance testing.
