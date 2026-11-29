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
|Import_Logs|source/job audit; durable live operational state is Remote_Operations in Google Sheets|
|Settings|setting_key, setting_value|
|Review_Queue|reason, kind, source_id, proposed, original, status|
|Remote_Operations|namespace, key, part, count, checksum, data; chunked live jobs, buyer_sync, contacts and import_preferences|
|Write_Receipts|last 100 atomic mutation receipt IDs and commit timestamps|
|Buyer_Import_History|job_id, buyer_id, job_type, trigger_type=manual, status, previous/new checkpoint, counts, duration, timestamps, error_summary|
|MMU_Batches|name, created_on; one saved meetup roster|
|MMU_Buyers|batch_id, input_name, buyer_id or null, candidate_buyer_ids, status=unmatched/ready/packed, selections (item_id, quantity, revision), report_ids, unitemized_bill_ids, message, packed_at|
|Buyer_Followups|buyer_id, kind=refund/mail_order, item_ids, description, reference, optional master_bill_id, whole_order, amount, notes, status=pending/in_progress/completed/cancelled, tracking_number, created_on, updated_at|

Manual pre-import Buyers use `telegram_user_id=null`, `temporary=true`, `registration_source=manual_followup`. They remain not imported and cannot start scanning until an explicitly selected discovered chat attaches its verified Telegram ID. The stable buyer ID is retained, preserving reports and photos. Merged temporary buyers are archived with dismissed, merged_into and merged_at; moved reports retain original_buyer_id and an Import_Logs merge record preserves the incorrect username without adding it as an alias.

Buyer-reported `Discrepancies` can omit item_id. They also store reference, optional master_bill_id, priority=informed/urgent, report_source, reported_at and packed_mmu_entry_id. Reports use Image_Links with entity_type=Discrepancies for private photos. A report alone does not rewrite purchased quantity allocations. MMU packing is distinct from receiving; an MMU status never implies collection.

Every row also carries an ID and revision. Live writes serialize under a process/file lock; one atomic Google `spreadsheets.batchUpdate` commits the changed business tables, operational records and a write receipt together. Only changed tabs are written. A transport error is checked against the same-batch receipt before reporting failure. Live mode never relies on or replays the local SQLite journal; losing local storage does not discard committed work. Demo mode retains its local JSON/SQLite adapter.

Deploy exactly one backend replica and one Uvicorn worker. Pause imports before deployment; overlapping hosts/writers are unsupported. The file lock is local and does not provide a distributed Sheets compare-and-swap. Do not manually edit application-managed tabs while the service is running.

Sheets reads are cached for 30 seconds; writes invalidate the cache. Exponential retry handles 429/5xx. Backend uses batched reads; frontend loads a versioned snapshot and filters locally for this scale (pagination in buyer directory). This avoids per-item remote requests, but is not a paginated server API for very large datasets.

Fulfilment allocations always sum to the original ordered quantity, use nonnegative integers and known states. A transfer appends immutable evidence. Undo is a compensating event, only allowed if that item's current state equals the prior event's after-state. Quick Receive excludes missing, refund, cancelled and already received quantities. Historical receipts and packing notifications remain after reopening an item. Financial refunds are separate records and never imply payment based on a bill.

Telegram source identity is chat ID + message ID; fingerprint detects edits. Repeated source IDs never overwrite business records. Changed source data enters review, including source spreadsheet revisions. Spreadsheet master grouping uses spreadsheet ID + explicit batch identity; direct bills have separate master IDs until manually merged. Exact normalized handles and explicit aliases only; no fuzzy assignment. Source spreadsheet contents have a short-lived shared read cache. Blank buyer cells carry forward only with an explicit mapping setting.

Dependencies and credentials: see requirements.txt, package.json, .env.example and README. Secrets stay on the backend; Telegram login is an interactive local CLI. Demo authentication uses a documented fixture password and is explicitly disabled in live mode.

## Manual import migration and checkpoint ownership

Live `Remote_Operations` records own each buyer's contiguous all-message checkpoint, job progress, history-import status, discovery approvals/exclusions and preferences. JSON records are split into 5,000-character parts with a whole-record checksum; missing or corrupt parts stop recovery rather than resetting progress. Large 200-buyer jobs are not constrained to one Sheets cell.

Google Buyers payloads mirror import metadata for UI/export. Buyer_Import_History stores business-facing results. Each message chunk, its deterministic Import_Logs result, buyer checkpoint and job cursor commit in the same Sheets transaction. A restart therefore sees either the entire chunk or none of it. Every scanned ID counts, including discarded incoming/casual messages. Custom ranges and recent edit scans use job-local cursors and never move the normal incremental checkpoint.

Render's filesystem can be disposable. The Telegram SQLite session is restored from a private Render secret after a cold reset; its local entity cache can be repopulated from dialog metadata when needed. No Telegram credentials or session bytes are written into the business spreadsheet. An optional explicit migration script imports older LIVE SQLite operational data; demo data is never promoted automatically. Startup marks previously active remote jobs interrupted in one batch and never resumes a scan automatically.

Google source row numbers remain provenance, not new permanent item identities. Unchanged rows match as a multiset across reordering, including repeated identical purchases. Unique name/variation changes produce item proposals using existing IDs; ambiguous identity changes and removals require review. Existing IDs are preserved during this upgrade. Original source values remain separate from manual item corrections.
