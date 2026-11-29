# Storage and integrity

Google Sheets is the live business database. Each tab has `id`, `revision`, `payload` columns, where payload is canonical JSON containing the fields below. JSON preserves types, Unicode, lists, optional amounts and original messages without interpreting imported text as formulas. All cells use RAW/string writes. IDs are UUIDs, or deterministic source hashes; row indices are never identities. This representation is intentionally application-managed; use UI or export for editing rather than editing payload cells.

Tabs and payloads:

|Tab|Fields / relationships|
|---|---|
|Buyers|telegram_user_id (permanent), username, display_name, aliases, review_status, notes, last_synced_at|
|Buyer_Aliases|buyer_id, username_alias (UI stores aliases on buyer too)|
|Master_Bills|bill_name, source_type, spreadsheet_id/url, batch_identifier, hashtags, aliases, source_references|
|Buyer_Bills|buyer_id, master_bill_id, source_message_id, billing_date, stated_total, currency, review_status|
|Products|master_bill_id, product_name, variation|
|Items|buyer_id, buyer_bill_id, master_bill_id, product_id, item_name, variation, ordered_quantity, unit_price, line_total, allocations (status→quantity), source_message_id, source_spreadsheet_id/sheet_name/row_reference, verified, notes|
|Quantity_Allocations|Canonical current allocations are embedded in Items for atomicity; reserved projection tab|
|Packing_Notifications|buyer_id, source_message_id, original_message, message_date, packing_status|
|Packing_Links|packing_notification_id, original_reference, candidate_bill_ids, master_bill_id, match_status|
|Collection_Events|event_name, event_date, event_type, active|
|Status_History|item_id, before, after, quantity, from_status, to_status, collection_event_id, notes, changed_at, undo_of|
|Discrepancies|buyer_id, item_id, missing_quantity, description, investigation_notes, status, resolution|
|Refunds|buyer_id, item_id or master_bill_id, refund_quantity, proposed_amount, confirmed_amount, refund_status, notes, refunded_at|
|Mailing|buyer_id, tracking_number, mailing_status, notes, item_ids|
|Mailing_Items|mailing_id, item_id, quantity|
|Images|cloudinary_asset_id, cloudinary_public_id, file_hash, image_description, format, bytes|
|Image_Links|image_id, entity_type, entity_id|
|Source_Messages|buyer_id, telegram_chat_id, telegram_message_id, original_message, extracted_links, message_date, fingerprint, message_type|
|Spreadsheet_Sources|spreadsheet_id/url, mapping_configuration, access_status, error_message, last_synced_at|
|Import_Logs|source/job audit; durable operational job state is SQLite|
|Settings|setting_key, setting_value|
|Review_Queue|reason, kind, source_id, proposed, original, status|
|Buyer_Import_History|job_id, buyer_id, job_type, trigger_type=manual, status, previous/new checkpoint, counts, duration, timestamps, error_summary|

Every row also carries an ID and optimistic revision. Business writes are serialized under a cross-process file lock; one atomic Google `spreadsheets.batchUpdate` updates all affected tabs in one request. A local WAL journal stores each planned operation before remote submission. Recovery replays an identical full-tab snapshot under the lock if acknowledgement was interrupted; the journal is marked complete only afterward. Startup recovery precedes subsequent writes. Deploy exactly one backend replica, with persistent data volume, one shared lock and one Uvicorn worker. Multi-host active writers are unsupported. Do not manually write to the database spreadsheet while the service is running.

Sheets reads are cached for 30 seconds; writes invalidate the cache. Exponential retry handles 429/5xx. Backend uses batched reads; frontend loads a versioned snapshot and filters locally for this scale (pagination in buyer directory). This avoids per-item remote requests, but is not a paginated server API for very large datasets.

Fulfilment allocations always sum to the original ordered quantity, use nonnegative integers and known states. A transfer appends immutable evidence. Undo is a compensating event, only allowed if that item's current state equals the prior event's after-state. Quick Receive excludes missing, refund, cancelled and already received quantities. Historical receipts and packing notifications remain after reopening an item. Financial refunds are separate records and never imply payment based on a bill.

Telegram source identity is chat ID + message ID; fingerprint detects edits. Repeated source IDs never overwrite business records. Changed source data enters review, including source spreadsheet revisions. Spreadsheet master grouping uses spreadsheet ID + explicit batch identity; direct bills have separate master IDs until manually merged. Exact normalized handles and explicit aliases only; no fuzzy assignment. Source spreadsheet contents have a short-lived shared read cache. Blank buyer cells carry forward only with an explicit mapping setting.

Dependencies and credentials: see requirements.txt, package.json, .env.example and README. Secrets stay on the backend; Telegram login is an interactive local CLI. Demo authentication uses a documented fixture password and is explicitly disabled in live mode.

## Manual import migration and checkpoint ownership

Operational SQLite `buyer_sync` owns each buyer’s contiguous `last_scanned_message_id`, history-import status and sync attempt/result metadata. `contacts` stores only discovered private-dialog metadata, approvals and exclusions. `import_preferences` stores manual selection criteria and chunk/window preferences. These are additive tables; existing jobs and business records remain intact. No scheduler or live listener is installed.

Google Buyers payloads mirror import metadata for UI/export; they are projections, never a second checkpoint authority. Buyer_Import_History stores business-facing results. A message chunk (up to 100 scanned messages) and its deterministic Import_Logs result commit through the existing Sheets journal before SQLite advances. If SQLite acknowledgement is interrupted, the same chunk is replayed by ID without duplicate business rows. Every scanned ID counts, including discarded incoming/casual messages. Custom ranges and recent edit scans own job-local cursors only and never move the normal incremental checkpoint.

Google source row numbers remain provenance, not new permanent item identities. Unchanged rows match as a multiset across reordering, including repeated identical purchases. Unique name/variation changes produce item proposals using existing IDs; ambiguous identity changes and removals require review. Existing IDs are preserved during this upgrade. Original source values remain separate from manual item corrections.
