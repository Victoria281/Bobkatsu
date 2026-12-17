# Oshikatsu World · Order studio

A private React/TypeScript/Vite + FastAPI workspace for reconciling Telegram merchandise orders. It includes buyer and master bill views, outgoing-only imports, explicit spreadsheet mappings, audited partial fulfilment, collection events, discrepancies, financial refunds, mailing batches, a review queue and Cloudinary asset management.

**Start in demo mode.** The local fixture adapter contains six fictional buyers, four bills, partial receipts, a missing-after-collection report, a pending refund and unresolved packing references. Demo actions persist in `data/demo.json`. Demo data is not your business database and is never automatically copied to Google Sheets. No real accounts have been accessed or tested.

## Local installation

Requires Python 3.11+ and Node 22+. From this directory, on Windows PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd ci
Copy-Item .env.example .env
```

Run the backend and frontend in separate terminals:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

```powershell
npm.cmd run dev
```

Open **http://localhost:5173**. Sign in with **`demo-admin`**. The sample workspace banner stays visible. On macOS/Linux use `python3`, `.venv/bin/python` and `npm` instead. Use one backend process/worker; restart it after environment changes.

`requirements.lock.txt` records the exact tested Python environment (including a Windows-only marker for pywin32). Use it with Python 3.13 for a reproducible installation. The broader `requirements.txt` supports dependency updates. See [verification results and limits](docs/VERIFICATION.md).

FastAPI OpenAPI docs: http://localhost:8000/docs. `/api/health` reports mode; all business and media endpoints require authentication. Development requests go through Vite’s `/api` proxy.

## Admin and production configuration

1. Generate a password hash: `.\.venv\Scripts\python.exe scripts/admin_password.py`. Copy the Argon2 hash into `ADMIN_PASSWORD_HASH` in `.env`. Quote values with special dotenv syntax characters.
2. Generate a random secret: `.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"`. Set it as `JWT_SECRET`.
3. Set `APP_MODE=live`. Live startup refuses missing password hashes or short session secrets. The demo password has no effect in live mode.
4. Set `FRONTEND_URL`, `BACKEND_URL`, and `COOKIE_SECURE=true` behind HTTPS. Locally keep `COOKIE_SECURE=false`.

Sessions are signed, expire after eight hours, and are carried in an HttpOnly, SameSite Strict cookie. Mutating API requests require the session’s CSRF token and a matching browser origin. Login is rate limited by client address in the single backend process. Configure proxy headers only for your trusted reverse proxy; do not expose the Uvicorn port publicly. Do not commit `.env`, session files, service account JSON or local data.

## Google service account and business database

1. In your own Google Cloud project enable Google Sheets API and create a dedicated service account. Download its JSON key into `secrets/google-service-account.json` and set `GOOGLE_SERVICE_ACCOUNT_JSON_PATH` to that path.
2. Create a **new blank** master database spreadsheet. Share it with the service account email as **Editor**. Set its ID as `GOOGLE_SHEET_ID`.
3. Initialize the application tabs from the project root:

```powershell
.\.venv\Scripts\python.exe -m scripts.init_sheets
```

The app also initializes missing tabs on live startup. Existing unrelated tabs remain intact. Application-owned tabs use `id`, `revision`, `payload` columns; payload is JSON rather than a flattened editable table. See [schema and invariants](docs/SCHEMA.md). Imported strings are written as literal strings, preventing spreadsheet formulas from running. Avoid editing these tabs manually during operation.

Share private **source billing spreadsheets** with the service account as **Viewer**. The account needs Editor only on the master database. Source spreadsheets are read only. If the API cannot access an already public source, the app can read its public BREAKDOWN CSV instead. Do not make private buyer records public to enable import. Inaccessible sources remain visible with retry and manual-entry options.

## Telegram API credentials and first authentication

Use your own API ID/hash from Telegram’s application management page (`my.telegram.org`, API development tools). Set `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, and `TELEGRAM_SESSION_PATH=./secrets/telegram` in `.env`.

Authenticate once **locally**, interactively:

```powershell
.\.venv\Scripts\python.exe scripts/telegram_login.py
```

Telethon prompts for your phone, login code and 2FA password as required. These inputs never go through the website. The resulting `.session` file grants account access: store it on an encrypted disk outside public/static directories, restrict filesystem permissions and never upload it to a source repository. Stop the backend while performing the initial login. Tests never authenticate to Telegram.

### Manual historical batches and incremental sync

**Sync is manual and billing-only. Historical packing messages/links and reconciliation evidence are retained; new packing is managed in Pack for MMU. Billing messages mentioning packing/mailing fees still import as billing. There is no hourly schedule, automatic startup catch-up, live message listener or automatic next historical batch.** The backend continues an explicitly started job if you close the browser; restarting the backend leaves interrupted work stopped until you resume it.

1. Open **Telegram Import → Historical Import → Discover conversations**. All discovered private chats appear directly in the import table. Discovery fetches metadata only and automatically selects the first **10 eligible chats** (or the configured batch size) for review. It never starts extraction or creates buyer accounts for everyone. There is no separate approval step.
2. Untick anyone you do not want in this batch, then click **Import selected N chats**. Only checked conversations become buyer accounts and receive imports. Use the row’s **Exclude** action to keep a personal contact out of all future batches; merely unticking skips the current batch. **Select next 10 unimported chats** prepares another selection when you choose. Batch sizes 5/20/50/custom, search and select-all are supported. Ordering is stable by Telegram ID; imported/partial/failed/excluded chats are skipped by Next Batch. Saved deselections are restored and are not automatically refilled by background polling. Excluded contacts can be inspected under **Discovered Chats**.
3. Each historical job stops after its selected buyers. Click Select next batch and Import again when you want another batch. Importing 30 buyers leaves the others unimported.
4. Open **Incremental Sync** and click **Sync all N imported buyers**, select imported buyers, or use **Sync Now** in a buyer profile or directory. The eligible count appears before starting. Sync only scans IDs after each buyer’s durable all-message checkpoint. Unimported/unapproved/excluded buyers are refused; it never silently starts their full history.
5. Open **Import History** for progress, per-buyer checkpoints/counters, pause/resume/cancel/retry. One buyer failure allows other buyers to continue where safe. Retry skips completed buyers. A backend restart marks active jobs interrupted; you must manually resume. No Telegram authentication is performed in automated tests.
6. A buyer profile now includes **Settings** and **Import History**. Inspect first-import time, last successful sync, last actual new message, last billing/packing dates and the read-only checkpoint. A successful no-change sync updates last successful sync while leaving last new-message time unchanged. Times display in Singapore time.
7. Use **Rescan recent messages for edits**, an explicit **custom date range**, or **Full Reimport → Confirm** to recover older data/edits. Date ranges are inclusive UTC message dates. Range/recent scans do not advance the normal incremental cursor or mark an incomplete history imported. Full reimport preserves manually verified items and receipt history.
8. Use **Refresh linked spreadsheets now** on a buyer, or **Refresh all source spreadsheets now** in Import Settings to check changed source data without a Telegram message. These actions are manual. Changed/removed/ambiguous rows generate review records; removed rows never delete purchased items.

Settings configure the default history batch, incremental processing chunk and the recent edit-rescan window. There are no frequency or automatic-sync controls. Only one Telegram scanning job runs at a time, protected by a worker/file lease. An active job can finish without the browser; no job can run while the backend is offline. The next manual sync catches up from the last committed checkpoint.

For existing installations, live startup adds `Remote_Operations`, `Write_Receipts` and `Buyer_Import_History` tabs without resetting data. Live jobs and checkpoints are stored in Google Sheets; SQLite is retained only for local demo state. Optionally run `.\.venv\Scripts\python.exe -m scripts.migrate_manual_sync` to initialize metadata eagerly. Legacy completed full-scan jobs can supply trusted all-message checkpoints; the importer never invents a checkpoint from only the highest stored relevant message. Without a completed full scan, perform an idempotent historical import first. See [manual extension plan](docs/MANUAL_SYNC_PLAN.md).

Configure unresolved spreadsheet mappings and review uncertain extraction records separately. Message scanning can complete while a spreadsheet still needs mapping or access; source errors are displayed and jobs report completed with errors. Real 200-buyer throughput and live integrations remain unverified.

## Spreadsheet mappings and verification

The main navigation contains **Dashboard, Buyers, MMU, Refunds, Telegram Import, Spreadsheet Sources and Settings**. Each buyer has **Order handling** (the existing import, orders and collection workflow) and **Pack for MMU**.

### Report a missing item before import

Open **Buyers → Add missing item**. First enter a username without `@` and choose **Continue to report**; matching ignores case and checks saved aliases. The next screen contains an optional hashtag/order name, description and optional photo. **Change username** returns to the first step without saving anything. Existing buyers are reused, and unknown usernames become temporary **Not imported** buyers only when the report is submitted. Quantity and urgency are available under the expandable details. After **Added**, choose **Go back to buyers**, **Visit buyer · Order handling**, or add another report. The flow is suitable for mobile.

When that buyer has purchased item records, expand **Select if you can identify the item**. Orders are grouped by their hashtags and names, with individual checkboxes inside. An exact hashtag/order reference (with or without `#`) automatically opens the matching group. Search also finds items. Already collected items are included because they can still be reported missing. Select one or several items, including across different orders, and submit once. Description can be left blank when items are identified; each report then uses the item's name. Each selected item keeps its own real order/hashtag, even if the optional typed reference was different. A shared photo and description are attached to each selected report; quantity applies per selected item. Submission is atomic and rejects foreign-buyer items without partial reports. Description-only claims still work without item selection or import.

Under **Buyer → Order handling**, the missing-report panel has **Reports** and **Add missing item** tabs and the same grouped, multi-item picker. The hashtag/name input suggests that buyer's saved references and orders but can be left blank. Reports and photo links persist independently of Telegram import.

Temporary buyers have no fabricated Telegram ID and cannot be scanned directly. Discover private chats in Telegram Import, then explicitly import the selected chat. An exact, unambiguous username match attaches that chat's real Telegram identity to the same buyer record; earlier reports and photos stay attached as messages/orders are imported. Duplicate/ambiguous matches require correction rather than guessing.

If the reported username was wrong, open **Not imported · correct or link this temporary buyer** on the buyer page. Search/select the correct **imported** buyer and choose **Move reports to this buyer**. Reports, photo associations and follow-up records move together; the original typed username remains in the merge audit and is not added as a false alias to the target. Only temporary records without Telegram identities or purchased orders can be linked this way. Imported identities and their checkpoints remain intact.

The buyer directory keeps all buyers together. Sort by **Last changed**, filter by a saved **MMU roster**, **Order or hashtag**, or **Tag**, and combine those filters as needed. Missing reports and open follow-ups can add tags automatically. Use **Edit tags** to set manual tags. Confirm that matching items have arrived before packing.

### Follow up: refund requests and missing-item reports

Open **Follow up** and choose **Refund requests** or **Missing-item reports**. Refund requests let you select or add a buyer, type a description or select purchased items, and optionally enter a reference, amount and notes. Use **Flag the whole referenced order** for an unambiguous whole-order case. Missing-item reports provide the existing username lookup, optional reference/photo and purchased-item picker, plus a combined list of open reports across buyers. Mail-order requests are not offered on this page.

Buyers display **Pending refund** / **Mail order** flags while the follow-up is pending or in progress. Selected items, or an explicitly flagged whole order, are held out of MMU packing while the follow-up is open; related missing-item reports cannot bypass the hold. Other buyer orders remain selectable. Typed notes without selected items or a whole-order flag do not guess which quantities to exclude.

Use **Update follow-up** to change Pending / In progress / Refunded / Cancelled and save notes. Refunded/cancelled cases move into collapsed history; existing financial refund records remain separately editable. Missing reports can be marked informed/urgent, resolved or reopened; a report with an outstanding missing allocation must be reconciled before resolution. Records remain in the existing `Buyer_Followups` and `Discrepancies` Google tabs and survive free Render restarts.

### MMU packing

**Settings → Global hashtag / order arrivals** sets or releases an Incoming hold across matching buyers. Incoming reopens received quantities to pending and excludes those orders from packing. Releasing the hold does not infer arrival or securing: correct each item’s separate quantities from evidence. Historical counts without evidence remain Unknown. See [the MMU workflow and rollback guide](docs/mmu-workflow.md).

1. Open **MMU → Create MMU buyer list**, name the meetup and paste one buyer name, username or Telegram ID per line. Exact names, usernames and saved aliases match existing buyers. Duplicate matches appear once. Unknown or ambiguous names remain unmatched; assign an existing buyer from their table row.
2. Open a buyer's **Pack for MMU** action. All uncollected candidate items start unchecked. Select a whole order/hashtag or individual items and quantities. Leave PO items that have not arrived unchecked. Old orders with no item records can be selected as order-only entries, provided they have not been collected or reserved in another MMU.
3. The packing message starts with the supplied Oshikatsu World sentence. Full orders show their hashtag or order name. Partial orders show `(partial)` plus selected items and quantities. **Save draft** persists the selection; **Copy packing message** copies the generated text. The app never sends Telegram messages automatically.
4. **Mark message sent** records the exact saved text and timestamp without sending on Telegram or changing fulfilment. Copying alone never marks it sent. **Mark packed** updates the buyer's row to Packed in that MMU and moves selected eligible quantities to packed. It does not mark them collected. Other buyers and unchecked PO quantities remain unchanged. Packed quantities are reserved against duplicate selection in other MMUs. Use the separate collection / partial-handover action when items are passed over. Sent message history survives later draft changes.

Both buyer tabs provide an **Add missing item** tab. Search/select a known item, or enter a hashtag (with or without `#`), an order name, or a description when no record exists. Enter quantity and choose **Urgent to pack next MMU** or **Informed / follow up**. Optionally upload a JPG/PNG/WebP reference image, or reuse an existing photo. Live uploads use the existing private Cloudinary integration; demo uploads require live credentials. Reports do not invent purchased items or silently change received quantities.

Open reports appear prominently above the next packing selection, with their reference photos. Select the reports being fulfilled in this MMU; marking packed records their completion and removes them from the open queue. Reports tied to an existing missing allocation move that quantity to packed; reports about an already received item stay separate replacement evidence. Other reports remain urgent/informed for next time. Reports can be resolved or reopened; existing allocated missing quantities must be reconciled before resolution.

MMU rosters, drafts, generated messages and packed statuses are stored in the `MMU_Batches` and `MMU_Buyers` Google Sheets tabs, initialized automatically on live startup. They survive free Render restarts. Existing buyer missing reports and photo links use `Discrepancies` and `Image_Links`.

Manual Telegram import/sync and spreadsheet refresh automatically recognize a clear **BREAKDOWN** table with **Username / Item / Qty / Price / Total** headers (common header aliases are supported). Only rows matching the selected buyer's exact username or saved aliases are imported. Blank usernames are not automatically carried down. Unclear layouts still require a mapping.

For an existing bill with an empty item list, open **Buyers → buyer → Purchased items → bill → Extract spreadsheet items**. If the original hyperlink was missing, use **Import spreadsheet link** and paste its Google Sheets URL. Repeat extraction preserves manual corrections, allocations and receipt history. No hourly job is created.

Purchased items is collapsible as a whole; each bill starts collapsed. Compact rows and a single totals strip reduce scrolling. **Jump to packing** collapses Purchased items and scrolls to Packing history. Buyer import settings remain available under **Buyer settings & import history**.

If automatic extraction finds no items, open the bill and expand **Paste spreadsheet rows**. Copy cells directly from the source spreadsheet, paste into the text area and click **Preview items**, then **Import these items**. Supports tab-separated cells, CSV, Markdown tables, item/quantity pairs and explicit lines such as `Acrylic stand × 2 — $6`. Column headings (`Item`, `Qty`, `Price`, `Total`, optional `Username` and `Variation`) help identify layouts. Unknown prices remain unknown; quantities must be explicit. When usernames are included, only this buyer's username and aliases match. Rows without usernames belong to the currently selected buyer. Invalid or ambiguous rows must be corrected in the text before import. Preview makes no database changes; importing adds pending items with the original pasted text as evidence. Repeating the same item rows does not duplicate them or overwrite edits/receipts. To correct quantities on an existing imported item, edit that item rather than paste a new quantity as another order.

Billing names such as **Caihong GO** and **Thai Book Fair** are read from the greeting between `Oshikatsu World -` and the heart decoration. Hashtags remain available for matching. For older generic/hashtag names, click **Use billing names** in Purchased items; unclear or conflicting greetings remain unchanged. **Edit order name** inside a bill (or **Rename** in the packing picker) saves a custom name and keeps the previous name as an alias. Future imports preserve custom names.

Packing history shows a compact date row, the expandable original message, and **Resolve items**. Select whole buyer orders, or expand an order to select individual items, then click **Mark selected as received**. Eligible quantities become received in Purchased items; the message is recorded as handled and collapses. Imported packing text alone never receives items. Existing receipts and flagged/refunded/cancelled quantities remain intact. The receipt audit links to the packing message and its date. If a buyer later reports a missing item, open its details and move the affected received quantity to **Missing**; the discrepancy and earlier receipt remain traceable. Repeating a handled request never receives those quantities again.

For very old orders with no item details, select the order row marked **No item records · mark order collected** and click **Mark selected as collected**. No spreadsheet extraction is required. Purchased items shows **Collected (order record)** and the packing date; quantities stay unknown, no item rows are created, and the original bill remains available. You can select old orders alongside ordinary item selections. This confirmation is scoped to that buyer and saved in the audit log. If items are extracted while the selection is open, refresh and select those items instead.

Use **Delete message** beside a packing message, or **Delete detected billing message** under a bill's original message, to remove a false detection from the app. The original Telegram message stays untouched. An exclusion record prevents the same message from returning on reimport, including edited versions. Empty billing orders disappear; shared bills belonging to other buyers stay visible. Billing messages with purchased items require reconciliation first. Removing a handled packing message preserves its received quantities and receipt history.

The packing picker uses compact aligned checkboxes, names and quantity columns. **Items** expands individual rows, and search includes item names as well as order names, hashtags and aliases. Partially selected orders show a mixed checkbox; **Clear** resets the selection. Casual phrases such as “but packing!” and “bill you later” are ignored by new imports; structured notices and billing evidence are still detected.

Open **Spreadsheet Sources → Configure / retry**. Inspect the actual fetched tabs. Choose a tab and header row, then map zero-based columns for username, item, variation, quantity, unit price and total. Leave optional price columns blank when absent. Quantities must be explicit positive integers; amounts remain unknown when absent. Use **Preview extraction** before **Save mapping & import**.

Username matching strips `@`, ignores case and trims whitespace. Add historical aliases in **Buyer profile → Edit buyer & aliases**. Matching is exact; display-name similarity is never enough. Blank username cells carry down only when the mapping’s explicit merged-cell option is enabled. A missing username match or invalid quantity creates review records, not guessed orders.

Mappings are saved on their source and reused on later Telegram syncs. Use **Save as template** to keep a named reusable mapping, then load it on another source. Set **Batch identity** and **Batch name** to create explicitly separate batches in the same spreadsheet; do not switch batch identity for a previously imported batch without reviewing its existing orders. Multiple batch mappings are retained and replayed. Current UI maps one tab at a time; arbitrary non-tabular layouts require manual mapping/reconciliation rather than automatic guesses.

Source spreadsheet reads are cached for five minutes across buyers. Configure/retry fetches fresh content. Spreadsheet ID plus batch identifies a master bill, so 100 buyers do not create 100 masters. Direct bills remain separate unless you explicitly merge them; identical hashtags are not proof of a common batch.

Review the original message and spreadsheet row provenance before verifying an order. Reimported source identities do not duplicate item rows or overwrite manual corrections. Changed item proposals go into review. Spreadsheet row position is part of provenance: if a source is reordered, review changes carefully before accepting. Removing a source row never deletes your historical item. Bills with no parsed items remain visible so you can enter missing items manually.

## Reconciliation workflow

- **Buyers** searches current usernames, display names and aliases, filters outstanding/missing/refund/unreviewed records, sorts by name and paginates the directory. Open a profile to see every bill and its original message.
- **All Bills** groups the same item records by buyer or product. Buyer and bill pages refresh from the same backend snapshot after mutations. Rename, add aliases or use **Merge / split** to move selected buyer-order IDs into another master bill. Create a destination bill first for a split. Source references remain on the destination and old master; empty masters are retained for traceability.
- Each **Receive** control starts with an empty collection choice. Receive moves all eligible quantity (pending, announced, packed, waiting for mailing or mailed). It never consumes missing, pending refund, refunded or cancelled allocations. Received items stay visible forever. Select checkboxes for bulk Receive/Pack, optionally choosing a collection event.
- Click an item name for **Allocate / reopen quantity**, partial quantities, manual correction, notes and immutable status history. Reopen received quantity to missing when a buyer reports a discrepancy. The original receipt date, quantity and event remain. Quantity sums must equal the order quantity. Reduce ordered quantity only after reopening enough allocated quantity to pending.
- **Undo** is available after individual or bulk eligible actions, records compensating events atomically, and is refused after conflicting changes. Missing quantities are resolved explicitly through the investigation workflow.
- **Packing History** retains announcements separately from completed packing and receipt. Confirm or change associations, review associated items, then explicitly mark items packed. Ambiguous hashtags do not mark multiple bills packed. Unresolved references never invent purchased items.
- **Collection Events** supports create/edit/archive. Archived events remain in receipt history and cannot be used for new receipts. Its item list shows historical participants; future event planning comes from explicit association when receiving.
- **Missing Items** stores the claim, notes and resolution. Move the current missing allocation to its correct state before closing the investigation.
- **Refunds** stores proposed and confirmed amounts, partial/full financial status, cancellation, date and notes. Select either an item or an entire buyer bill. Amounts are not inferred from item prices. Financial confirmation is independent of the quantity allocation: update both after reconciliation.
- **Mailing** lists waiting and mailed quantities. Select waiting items for one buyer and create a batch with optional tracking/notes. Creating the batch moves waiting quantity to mailed, never to received. Receive it separately when confirmed.

## Cloudinary

Create a Cloudinary account and configure `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET` on the backend. No Cloudinary secret goes to React. Uploads are disabled in demo mode.

**Media Library** supports drag/drop, file selection, clipboard paste, multiple images, upload state and full-size preview. Files are JPEG/PNG/WebP, up to 10 MB. The backend signs unique authenticated uploads; registration verifies the actual Cloudinary format and size. SHA-256 hashes allow existing files to be reused. Private delivery uses a signed, expiring download URL generated only after admin authentication.

Associate a photo with a shared **Products** ID to reuse it across buyers, or an **Items** ID for an individual record. IDs appear in the item drawer. Bills, packing notifications, discrepancies, refunds and mailing records also support associations. One asset can have many links. Replace an image by uploading a replacement, linking it, then unlinking the old asset. Referenced assets cannot be deleted; remove all links first. Deletion requires an explicit confirmation dialog. No image expiry policy is applied to stored assets.

Client-side hashes are deduplication hints, not independent proof of uploaded bytes. This is a trusted single-admin workflow. Orphan uploads from interrupted registration must be reconciled manually in Cloudinary; never bulk-delete referenced assets.

## Tests and verification

```powershell
.\.venv\Scripts\python.exe -m pytest -q
npm.cmd test
npm.cmd run build
npm.cmd audit
```

Tests use fictional data and temporary repositories: billing with/without hashtags, embedded links, duplicate messages, changed sources, shared masters, ambiguous packing, exact aliases, explicit merged-cell carry, partial receipt, missing-after-receipt, refunds, CSRF, optimistic revisions, atomic failed bulk writes and journal replay. Frontend selector tests cover quantity conservation and alias search. Live Telegram/Google/Cloudinary calls are not exercised without credentials.

Browser smoke tests use the locally installed Edge on Windows, or Playwright Chromium elsewhere:

```powershell
npx.cmd playwright test
```

The browser suite starts isolated demo servers on ports 8001/5174. On a machine without a browser installed, run `npx playwright install chromium` first and set `PLAYWRIGHT_BROWSER_PATH` if using a custom browser. Backend tests may emit a deprecation warning from Starlette’s httpx-based TestClient.

## Secure local / AWS deployment

Deploy the requested Python backend on EC2 or a single ECS task with a persistent encrypted volume. This application is not a Cloudflare Worker: Telethon and the Python process need their own runtime. See [deployment files](deploy/) for a Docker image, local compose configuration and reverse proxy example.

1. Build frontend assets with `npm ci && npm run build`. Serve `dist/` behind Nginx/ALB HTTPS, with SPA fallback; proxy `/api` to FastAPI on the same origin. Do not deploy an unauthenticated backend with real records.
2. Run **one backend replica, one Uvicorn worker**. The current file-lock and cached Sheets strategy requires one active writer process. Pause import jobs before deploying a new version, and never run local and hosted writers against the same live database simultaneously. No autoscaling or multi-host active writers. Keep the master spreadsheet exclusively application-managed during runtime.
3. Put credentials in AWS Secrets Manager / SSM and inject them at runtime; mount the Google key and Telegram session under a private encrypted `secrets` path. Use a dedicated IAM role, least privilege security groups and no public access to data volumes. Set secure cookies and a long random session secret; allow only your configured frontend origin. Restrict access further with a VPN or private network if desired.
4. In live mode, Google Sheets stores business records, jobs, checkpoints, discovery classifications and preferences. `DATA_DIR` is disposable local state for locks and the restored Telegram session. Configure the session seed secret for hosts with ephemeral filesystems. Cloudinary stores images.
5. Back up the master spreadsheet regularly and retain exports. Use **Settings → Export database backup** for a full JSON snapshot. The export includes remote operational records. Only older live deployments or local demos need a separate SQLite backup; use SQLite’s backup mechanism or stop the process before copying it. Copy the Telegram session only to a secure encrypted backup.
6. To restore business data, stop the backend, restore the application tabs from a known-good spreadsheet copy, including the remote operational tabs and receipts, then restart. Live mode never replays a local journal onto Sheets. Retain a copy of the pre-restore spreadsheet for investigation. There is intentionally no one-click destructive restore endpoint.

## Render: credentials and deployment walkthrough

The Render recipe is **one Free Docker Web Service** serving React and FastAPI at the same HTTPS URL. **No persistent disk is required.** Use `deploy/Render.Dockerfile`, not the backend-only AWS Dockerfile. The image builds the frontend and serves `dist/` through FastAPI. No additional static site, CORS proxy, cron job, worker service, Postgres or Redis is required for the current single-admin design. Sync remains manual-only.

Live business and operational records are durable in Google Sheets. The private `telegram-session.txt` Render secret reconstructs the local Telegram session after a filesystem reset. [Free Render services](https://render.com/docs/free) can sleep or restart; interrupted jobs are marked interrupted at startup and wait for your manual Resume. No keep-alive pinger or hourly sync is added. Free-tier cold starts, capacity and API quotas still apply; this is not an always-on hosting guarantee.

### 1. Obtain Telegram credentials locally

- Open [Telegram application management](https://my.telegram.org) and sign in with your personal Telegram phone number. Choose **API development tools** and create an application, for example title `Oshikatsu World`, short name `oshikatsuworld`, platform Desktop. Keep the API ID and API hash. This uses the personal-account API, not BotFather. [Telegram’s instructions](https://core.telegram.org/api/obtaining_api_id).
- In the project’s PowerShell terminal, create `.env` only if it does not exist: `if (-not (Test-Path .env)) { Copy-Item .env.example .env }`.
- Edit `.env` locally and set `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` and `TELEGRAM_SESSION_PATH=./secrets/telegram`. Keep `APP_MODE=demo` during credential preparation.
- Stop any local backend using that session and run `.\.venv\Scripts\python.exe scripts/telegram_login.py`. Enter the phone number, Telegram code and 2FA password in that terminal only. Keep codes, passwords and session material out of chat, GitHub and screenshots.
- Copy a consistent session backup straight to your Windows clipboard:

```powershell
.\.venv\Scripts\python.exe scripts/export_telegram_session.py | Set-Clipboard
```

Paste this privately into Render’s `telegram-session.txt` secret file in step 5. It is base64 encoding, **not encryption**, and grants account access. Do not run the export unpiped in recorded terminals. Avoid using the same session simultaneously on the local machine and Render. The backend copies the seed to a disposable local session file only when no local file exists. After a free Render filesystem reset, it restores the file again from the same secret. Keep the secret configured. If that authorization is revoked, log in locally again and replace the secret. An existing local session file is never silently overwritten.

### 2. Configure Google Sheets

1. Open [Google Cloud Console](https://console.cloud.google.com/) and create a project such as `oshikatsu-world`.
2. In **APIs & Services → Library**, find and enable **Google Sheets API**. This app uses a service account, so you do not need a browser OAuth client ID or OAuth consent screen for its database connection. [Enable Workspace APIs](https://developers.google.com/workspace/guides/enable-apis).
3. Open **IAM & Admin → Service Accounts → Create service account**. Create `oshikatsu-sheets`. Project-wide Owner/Editor roles are unnecessary for access to individually shared spreadsheets. [Credential guidance](https://developers.google.com/workspace/guides/create-credentials).
4. Open the service account → **Keys → Add key → Create new key → JSON**. Save the downloaded file privately as `secrets/google-service-account.json`. If organization policy blocks key creation, ask the organization administrator; do not bypass that policy. [Google key instructions](https://docs.cloud.google.com/iam/docs/keys-create-delete).
5. Copy the service account’s email, ending in `iam.gserviceaccount.com`.
6. Create a **new blank** Google spreadsheet named `Oshikatsu World Database`. Share it directly with that email as **Editor**. Use an existing configured business database instead if you already have real application data; do not replace it with a blank sheet.
7. Copy the spreadsheet ID from `https://docs.google.com/spreadsheets/d/THIS_PART/edit` into `GOOGLE_SHEET_ID`.
8. Share each original billing spreadsheet with the same service account as **Viewer**. Do not make buyer records public. Cloud project roles do not replace this document sharing step.

### 3. Configure Cloudinary

Create/sign in to [Cloudinary](https://cloudinary.com/). In the product environment, open **Settings → API Keys**, then obtain the **Cloud name**, **API key** and **API secret**. Use these as `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY` and `CLOUDINARY_API_SECRET`. The app signs uploads on the backend; do not create an unsigned public upload preset. Cloudinary documents the location of these credentials [here](https://cloudinary.com/documentation/developer_onboarding_faq_find_credentials). Keep the secret private. Cloudinary can be configured later if you initially want only text/order reconciliation.

### 4. Prepare admin secrets and a private source repository

Generate your password hash locally, choosing the password you will use on the hosted site:

```powershell
.\.venv\Scripts\python.exe scripts/admin_password.py
```

Copy its complete Argon2 hash as `ADMIN_PASSWORD_HASH`. Generate a separate session-signing secret:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

Use that as `JWT_SECRET`. These are local commands for you to run; do not paste either value into chat. Put the source project in a **private GitHub repository** and push your code there. The workspace may not yet be a Git repository. In VS Code, use **Source Control → Initialize Repository → Publish to GitHub → Private repository**. Review the file list before publishing: `.env`, `secrets/`, `data/`, session files and credentials must be absent. If using Git commands, `git status --short` and `git diff --cached --name-only` let you inspect exactly what is staged.

### 5. Create the Render service

Open [Render Dashboard](https://dashboard.render.com/) → **New → Web Service** and connect your private repository. Configure:

|Setting|Value|
|---|---|
|Name|`oshikatsu-world` or an available name|
|Language/runtime|Docker|
|Region|Singapore, if appropriate for your account/users|
|Root directory|Leave blank (repository root)|
|Dockerfile path|`deploy/Render.Dockerfile`|
|Docker build context|Repository root / `.`|
|Docker command|Leave blank; use the image’s default|
|Health check path|`/api/health`|
|Instance type|Free|
|Instances|1; do not enable autoscaling|
|Persistent disk|None|
|Auto-deploy|Prefer manual deploys; pause running imports before deploying|

Render supplies `PORT`; the image uses it automatically. Do not enter an npm dev command as the production start command. See [Render Docker deployment](https://render.com/docs/docker).

Under **Environment → Secret Files**, create:

|Secret filename|Contents|
|---|---|
|`google-service-account.json`|The complete Google service-account JSON file|
|`telegram-session.txt`|The base64 text copied from the local session export|

Render makes secret files available under `/etc/secrets/`. They must not be committed to GitHub or copied into image layers. See [Render secrets](https://render.com/docs/configure-environment-variables).

Add environment variables using **plain values without surrounding dotenv quotes**:

|Variable|Value|
|---|---|
|`APP_MODE`|`live`|
|`ADMIN_PASSWORD_HASH`|Your full generated hash|
|`JWT_SECRET`|Your generated random secret|
|`COOKIE_SECURE`|`true`|
|`FRONTEND_URL`|The actual service URL, e.g. `https://oshikatsu-world.onrender.com`, no trailing slash|
|`BACKEND_URL`|The same actual service URL|
|`DATA_DIR`|`/app/data`|
|`TELEGRAM_SESSION_PATH`|`/app/data/telegram`|
|`TELEGRAM_SESSION_BASE64_FILE`|`/etc/secrets/telegram-session.txt`|
|`TELEGRAM_API_ID`|Your Telegram API ID|
|`TELEGRAM_API_HASH`|Your Telegram API hash|
|`GOOGLE_SHEET_ID`|Your application database spreadsheet ID|
|`GOOGLE_SERVICE_ACCOUNT_JSON_PATH`|`/etc/secrets/google-service-account.json`|
|`CLOUDINARY_CLOUD_NAME`|Your Cloudinary cloud name|
|`CLOUDINARY_API_KEY`|Your Cloudinary API key|
|`CLOUDINARY_API_SECRET`|Your Cloudinary API secret|

`STATIC_DIR` is already configured by the Docker image. Leave `TELEGRAM_SESSION_BASE64` blank when using the secret file. Cloudinary variables can be omitted until you configure photos. If the final Render hostname differs from the name you chose, update both URL variables to the actual address and redeploy before testing mutations. Never create an hourly cron service: all app syncs remain manual.

If the service-creation screen does not expose secret files before its first deploy, create the service in `APP_MODE=demo` with `COOKIE_SECURE=true` and the correct URL variables, then add secrets and switch to `live` before importing real data. This is a temporary sample-data deployment; do not treat demo storage as the live business database.

### 6. Verify a small live import

1. Wait for the deployment to report Live. The API initializes missing database tabs on live startup; no separate pre-deploy database command is required. Live import state is loaded from Google Sheets; no disk or pre-deploy migration command is needed.
2. Open `https://YOUR-ACTUAL-SERVICE.onrender.com/api/health` and check that it reports `status: ok`, `mode: live` and `operational_storage: google_sheets`.
3. Open the main URL and sign in with the password you selected, not `demo-admin`.
4. Open **Telegram Import → Settings → Check Telegram connection**. It should report connected. Under Historical Import, discover conversations, then untick all but **one known buyer** before your first small history import. No separate approval is needed.
5. Check their original message evidence, quantities and collection history. Configure a source mapping, then verify one source spreadsheet import before increasing batch size to 10.
6. Test one manual incremental sync. If no messages are new, last successful sync should update and last new-message time should remain unchanged.
7. When Cloudinary is configured, upload one small product photo and check its private preview.

Common problems: `403` from Google usually means the wrong service account email was shared or the API is disabled; failed login mutations/CSRF usually mean `FRONTEND_URL` does not exactly match the browser origin; missing old progress can mean you selected the wrong database spreadsheet or need to migrate an older live SQLite database. New live jobs survive an empty local filesystem. Reconnection-required means the session seed, Telegram API pair or Telegram authorization needs checking. If deliberately replacing an existing Telegram session, pause jobs and perform a controlled session-file replacement; changing the seed alone does not overwrite a currently running local session; restart/redeploy after changing the secret so the ephemeral instance can recreate it.

For an existing deployment with a genuine live `operations.sqlite`, stop the old writer and explicitly migrate it before discarding that file:

```powershell
.\.venv\Scripts\python.exe -m scripts.migrate_remote_operations PATH_TO_LIVE_OPERATIONS.sqlite --confirm-live-source
```

This inserts missing operational records only. Do not migrate a demo database into live Sheets. Existing business-facing buyer checkpoints from a completed historical import are also recognized during upgrade. If the old ephemeral SQLite file was already lost, its job details cannot be reconstructed; reimport idempotently to establish any missing history/checkpoints. Never reset or replace the main database spreadsheet just to upgrade hosting.

The Render configuration and session/static-serving helpers are locally tested. No Render account was connected, no service was provisioned, and no live API credentials were tested by the agent. The multi-stage image must still be built and deployed on your Render account.

## Current boundaries

This is an implemented initial version, not a claim that every acceptance scenario has been verified against real accounts. Live integration credentials, realistic spreadsheet layouts and an end-to-end historical import still need validation with your account. Source layouts that cannot be represented by an explicitly mapped table require manual entry or an additional parser. Optional CSV/XLSX fallback and a live quota benchmark are not implemented. The media UI uses record IDs for associations rather than a full visual relationship picker. To add custom quantity states, set comma-separated lowercase identifiers in `CUSTOM_STATUSES` and restart the backend; custom states are excluded from quick Receive unless explicitly reallocated.

For the current expected scale the frontend loads one cached business snapshot, then filters locally. The business repository atomically rewrites application tables in a batched Sheets request; this prioritizes a simple recoverable write boundary but may need more granular writes after benchmarking thousands of records. Live 200-buyer throughput and quota behavior are unverified. See [implementation plan](docs/PLAN.md) and [schema decisions](docs/SCHEMA.md).

## Buyer report tracker

Enter a **Public Google Sheets label** when submitting a report to publish it immediately. For an existing report or follow-up, choose **Publish to tracker** and enter a label safe for buyers to see. The export includes the Telegram username, label, report type, date and status. Internal notes, photos, refund amounts and other order details stay in the admin workspace.

Create a separate Google spreadsheet and share it with the workspace service account as Editor. Set `TRACKER_SHEET_ID` to the new spreadsheet's ID in the app's environment. In **Settings → Buyer report tracker**, choose **Export to Google Sheets**. The app creates a styled, protected tab and updates only that tab on subsequent exports. The app also syncs automatically after changes, including when unpublishing a report. Use the manual export to refresh on demand.

Share the dedicated spreadsheet with buyers as **Viewers** and keep the master spreadsheet restricted. Buyers can use Google Sheets' built-in Find to search a username without calling Bobkatsu. All exported rows are visible to viewers. A spreadsheet owner can use **Insert → Image → Insert image over cells** to add a graphic that stays in place across exports. The viewer workflow uses native Sheets, with no hosted tracker, embedded HTML or script to run.


New missing-item reports entered in Bobkatsu start with the public label **Missing item**. Clear the label to keep a report private. For older reports with an empty label, publish the report from its buyer profile to include it in the next export.

Use **Settings → Buyer report tracker → Sync buyer submissions** to import Apps Script submissions from the protected **Buyer submissions** tab. Missing-item submissions appear on the buyer's profile as unverified follow-up notes. Refund submissions appear under pending refund follow-ups. Review them in Bobkatsu before publishing. Bobkatsu records each submission ID so repeated syncs do not duplicate reports. The sync reads the inbox without editing its protected rows.

### Receipt assumptions and quantity-based packing

[MMU workflow, staged assumption JSON, storage and rollback](docs/mmu-workflow.md) describes explicit availability, separate packed/sent/handover actions, hashtag search, buyer report relinking and quantity-specific CF23 follow-ups. Existing committed receipts and refunds are never automatically reinterpreted.

### Buyer-first packing workspace

Open the app root for **Buyers**, **Hashtags**, **Missing items**, and **Refunds**. Search for a buyer, open their order summary, and select the orders to load their item rows. Old `/admin` bookmarks redirect to the packing workspace.

**Save locally** stores a draft in the current browser. **Save to Google Sheets** commits the item additions and packing work statuses to Bobkatsu's configured repository. In demo mode it writes to the demo repository. These packing work statuses are separate from historical receipt and refund quantities.

Use **Mark as done** on a loaded buyer hashtag to save its packing changes and move it into **Done** without sending a Telegram message. All remaining units must be packed and linked missing-item reports resolved. This does not record collection or a refund payment. **Mark not packed** reopens it; newly added pending items also bring it back into the ongoing list.

Existing Google Drive references are opened on demand. To send the editable packing message to your channel, configure `PACKING_TELEGRAM_BOT_TOKEN` and `PACKING_TELEGRAM_CHAT_ID` on the server and give that bot posting access to the channel. The app asks before sending. It never sends to a buyer automatically.

The Buyers tab includes a dated Saturday MMU queue in Singapore time. Paste one `@username` per line to preserve priority order. Headers are ignored and duplicate buyers are skipped. Unknown handles stay in the queue for review. Start packing from a buyer profile to join the queue. **Not packing** removes the buyer from the active queue while preserving saved records.

To upload item photos, configure `TRACKER_DRIVE_FOLDER_ID` with a private folder where the Google service account can create files. Use a Google Shared Drive folder if the service account cannot own files. The workspace supports JPG and PNG up to 2 MB. Existing Drive links can also be entered manually.
