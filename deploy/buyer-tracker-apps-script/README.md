# Buyer dashboard, private photos and topic-2 intake

Bobkatsu remains the staff source of truth. The dedicated **Bobby Follow Up** spreadsheet is identified by `TRACKER_SHEET_ID`. Keep that workbook, the raw **Buyer submissions** tab, and the master workbook private. Hiding a tab does not secure it.

## Existing Apps Script deployment: keep its URL

1. Open the dedicated tracker spreadsheet → **Extensions → Apps Script**. Use the existing bound project, not a new project.
2. Replace `Code.gs` with this directory's raw [Code.gs](Code.gs). Replace the HTML file named **Index** with [Index.html](Index.html). Save both. These are complete files, not diffs.
3. Create a Drive folder owned by the account that executes the web app. Leave **General access: Restricted**. Share the folder with the backend service-account email as **Editor**, plus staff who need to open originals. Never share it with Anyone or an entire domain. Enable **Google Drive API** in the Cloud project used by the backend service account; Sheets API must remain enabled.
4. In Apps Script **Project Settings → Script properties**, set `TRACKER_DRIVE_FOLDER_ID` to that folder's ID (the part after `/folders/` in its URL). Existing `BUYER_TRACKER_SHEET_ID` is preserved/set by setup.
5. In **Render → Bobkatsu → Environment**, add the same `TRACKER_DRIVE_FOLDER_ID`. Keep the existing `TRACKER_SHEET_ID`, Google service-account credential file, Cloudinary settings and master-sheet ID. Set the folder ID locally too if running a local live backend. No API keys belong in the HTML or Script properties.
6. As the spreadsheet owner, select and run `setupBuyerDashboard_` in the Apps Script editor and authorize its Sheets and Drive permissions. It verifies the private folder, creates/protects the inbox, and appends **Report name** and **Drive photo ID** after the original six columns. Existing rows/descriptions/IDs remain unchanged. It refuses unexpected nonblank headers. Bobkatsu and lookup also support the older six-column rows; their pending title is **Report received**.
7. Choose **Deploy → Manage deployments**. Select the existing web-app deployment → pencil **Edit** → **Version: New version** → enter a description → **Deploy**. Retain **Execute as: Me** and the existing allowed audience (usually **Anyone**). Reauthorize if requested. Do not create/delete a deployment: editing the existing one keeps the `/exec` URL unchanged. See [Google's deployment instructions](https://developers.google.com/apps-script/concepts/deployments).
8. Open the existing `/exec` URL in a private browser. Confirm the form has **Public-safe report name**, **Private description**, and an optional JPG/PNG input. Submit only a fictional test username, search it, and check the name and **Awaiting review** appear while private description and Drive links do not. Sync that test in Bobkatsu, publish a safe update, export, then verify it replaces only the matching pending submission. Check an unrelated test submission stays visible.

This repository's tests mock Apps Script services. Passing those tests does **not** mean the Google-hosted `/exec` deployment was updated. Owner Google OAuth is needed to update that deployment; a Sheets service account alone does not provide it.

## Submission and photo handling

Buyers enter a public-safe name and private description and may attach one JPG/PNG up to 2 MB. The server checks actual file signatures and size. The original is created in the restricted Drive folder; no Drive URL or description is returned by username lookup. The form warns that anyone knowing the username can see its name and status. Anonymous lookup is not authentication.

**Buyer submissions → Sync buyer submissions** imports unique usernames into unverified reports, creates temporary **Not imported** buyers when no match exists, and keeps ambiguous identities in an approval queue. Retries are keyed by source spreadsheet and submission ID. An explicit buyer choice resolves an ambiguity. All original private evidence is retained.

In the report's **Publish to tracker** section, staff choose a safe label, status and handling note. To include a photo, first open the private original, explicitly **Create approved public photo copy**, verify it opens, then tick **Include this photo** and publish. For Telegram albums, select the approved original photo. Anyone with a published Cloudinary URL can open it. Copying alone does not add the photo to the tracker.

The protected **Buyer tracker export** tab contains only username, report type, approved name, public status, date, submission ID, approved handling note and optional approved Cloudinary URL. It never contains the private description, amount or original Drive link. Successful exports acknowledge the exact copied URL. **Discard Drive original** is disabled until copy verification and successful export; the backend rechecks both. This action moves the original to Drive trash. Failed copies/exports retain it. Telegram originals are retained in authenticated Cloudinary/local capture and are never discarded by this Drive action.

If Drive does not permit the service account to trash an owner-created file, it retains the original and asks its owner to remove it manually after verifying the exported copy. Sharing a folder as Editor does not transfer file ownership.

## Second-account Telegram setup and capture

All commands run from the repository root. Copy `deploy/topic-import.env.example` to ignored `secrets/topic-import.env` and fill it locally with the second account's API ID/hash, its numeric Telegram user ID, and a separate session path. Do not paste phone codes, passwords, session files or API hashes into chat. The script rejects the main billing session path and a duplicate authorization key and verifies the expected account ID.

```powershell
.\.venv\Scripts\python.exe scripts/topic_intake.py login
.\.venv\Scripts\python.exe scripts/topic_intake.py live
```

Enter phone, Telegram code and any 2FA password only in your own terminal. Live prerequisites: the second account must be authorized, belong to the private group, and its own session must resolve that group's access hash. The retrieval requests only replies in **chat -1006026396650, topic 2**, rechecks topic IDs, reads batches of at most 100 messages, downloads photos to disk, and commits a SQLite checkpoint per message. It never sends messages, acknowledges read history, marks messages read, or changes Telegram content. Forwarded origin usernames are captured only when supported by forward metadata. Hidden names, conflicting origins, missing captions/photos and text-only mentions remain review cases. Nearby captions are never silently merged into albums.

If the connection/session is unavailable, export the single chat/topic with Telegram Desktop → **Export chat history → JSON**, including photos, and keep its photo directory beside `result.json`:

```powershell
.\.venv\Scripts\python.exe scripts/topic_intake.py export 'C:\path\to\result.json'
```

If Desktop omitted topic metadata, export **only this topic**, verify the export contains no other topics, then add `--topic-only-export`. This flag is an explicit scope attestation; do not use it for an entire group's unscoped export. The parser rejects another chat ID, streams the JSON, and rejects escaping photo paths. Verified same-album captions/photos stay together; unrelated nearby messages remain separate.

Outputs under ignored **data/topic-2-intake/**:

- `capture.sqlite`: message/media identities, topic provenance and durable checkpoint.
- `photos/`: private originals downloaded to disk.
- `reports.jsonl`: reviewable staged records with original text, candidate usernames, message/media IDs and uncertainty.
- `progress.json`: captured count, review count, latest checkpoint and applied count (capture applies zero).
- `review.html`: local-only evidence viewer with photos and escaped original text; keep it private.

Rerunning capture skips saved messages, preserves album associations across batch boundaries and writes a fresh manifest atomically. Do not edit the generated manifest in place and then rerun expecting edits to survive; staff decisions belong in Bobkatsu's intake queue.

## Stage for staff approval, then apply through one writer

Review the capture first. To stage its private evidence in the deployed Bobkatsu intake queue:

```powershell
.\.venv\Scripts\python.exe scripts/topic_intake.py stage data/topic-2-intake/reports.jsonl --api https://bobkatsu.onrender.com
```

Enter the Bobkatsu admin password only in the terminal. This uses normal authenticated API/media routes: private Cloudinary upload and a staged **Report_Intake** row. It does not create buyer reports, mark items missing/received, or publish updates. Retries reuse file hashes and stable chat/topic/album/message IDs. No local Sheets repository is constructed. Keep a single live backend writer: use production's API and leave the local live app stopped; alternatively stop production work and use only the local live backend.

Open **Buyer submissions**, inspect each staged text/photo, confirm the username and an explicit buyer if ambiguous, then **Approve and create staff report**. That approval uses the same matching/report creation path as Apps Script submissions, preserves original evidence, and records the actor/time. Publish a buyer-safe update separately. Linked submission IDs replace the matching pending entry; other reports stay visible.

## Validation and rollback

Run `python -m pytest tests -q`, `node --test tests/apps-script.test.cjs`, `npm.cmd test`, the Playwright workflows, and `npm.cmd run build`. Tests use fixtures and mocked Google/Cloudinary calls. A real Telegram read/capture is separate from those tests and never implies approval or application of the batch.

For Bobkatsu rollback, redeploy the preceding Render commit or revert the code commit and push; retain the workbook and additive columns/tab. For Apps Script, **Manage deployments → Edit → Version**, select the previous working version and deploy to preserve `/exec`. Original six columns and old export fields remain compatible. Older dashboard versions will not offer report-name/photo upload. Do not restore an old workbook over current reports or delete private capture evidence.

The current exporter marks B2 with its format version. The new dashboard ignores handling-note/photo columns if an older exporter has cleared that marker, preventing stale extra cells from attaching to another row after rollback.
