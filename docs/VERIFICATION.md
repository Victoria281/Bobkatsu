# Verification record

Local verification on 30 November 2026:

- Pytest: **160 passed**. Adds atomic multi-item missing reports, per-item canonical hashtags, shared photo associations, duplicate item-ID handling and rejection of foreign items without partial writes. Also covers pre-import reports, stable identity attachment/merging, refund/mailing follow-ups, MMU, reconciliation and free-host recovery.
- Vitest: **9 passed** for reconciliation, completed-buyer visibility, revival by open reports, order-only collection, temporary buyers and follow-up flags.
- Playwright in installed Microsoft Edge: **14 passed**. Adds the username-first mobile flow, matching-hashtag auto-expansion, selection of several previously collected items across orders, a single submit with shared photo, and canonical references in the resulting reports. Also covers temporary buyers/merging, collected lists, refund/mailing follow-ups, MMU and earlier workflows. Collected-buyer receipts and the old-order case use intercepted fixtures; reporting/follow-up/merge flows use the real local API and demo storage. Mobile picker inspected in `data/qa-mobile-report-item-picker.png`.
- TypeScript and Vite production build: passed.
- npm audit: **0 reported vulnerabilities** at verification.

Pytest emits one dependency deprecation warning: Starlette plans to replace its httpx TestClient integration. No failing assertion is suppressed.

The user-provided public source spreadsheet was read without credentials through its BREAKDOWN CSV endpoint. The production parser matched only the confirmed test handle @Vic12424123: rows 53–55, three item rows, 35 units, SGD 70, no extraction issues. No live business database was changed. No live Telegram account, Google service account or Cloudinary account was accessed. The MMU photo test reuses a labelled demo illustration; live photo upload uses the existing Cloudinary integration and was not exercised against a real account. No load/quota benchmark was performed; deployment files were not deployed or container-tested.

Free Render uses remote operational state in Google Sheets and a private session seed in Render secrets. Free-host suspension can interrupt a job; reopening the site marks it interrupted and requires manual Resume. API quotas, free compute limits and real Render deployment behavior still need live validation. No keep-alive service or automatic scan has been added.

The backend serializes business operations and uses one atomic Sheets batch per mutation. This is a single-writer deployment, not a distributed transaction system. Credentials and a representative set of real billing formats are still needed for live acceptance testing.
