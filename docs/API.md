# API workflow reference

All business endpoints require the signed session cookie. Obtain `csrf` from `/api/auth/login` or `/api/auth/session` and send `X-CSRF-Token` on mutations. The browser sends cookies with same-origin requests. Swagger schemas at `/docs` describe bodies; do not paste production credentials into public clients.

The initial UI uses `/api/data`, a cached complete snapshot. All records are shared between buyer and bill projections; there are no separate copies of an item per view.

Paginated GET lists and GET detail endpoints are also available for `/api/buyers`, `/api/bills`, `/api/items`, `/api/packing`, `/api/events`, `/api/discrepancies`, `/api/refunds`, `/api/mailing`, `/api/review`, `/api/sources` and `/api/media`. Lists accept `page`, `limit`, `search` and optional `status`. Buyer, bill, item, packing and collection detail responses include their associated records. GET `/api/imports` and `/api/imports/{id}` expose durable job progress and buyer statuses.

|Action|Endpoint|
|---|---|
|Login/session/logout|POST `/api/auth/login`, GET `/api/auth/session`, POST `/api/auth/logout`|
|Read business snapshot, operational jobs|GET `/api/data`|
|Export all business tabs|GET `/api/export`|
|Update buyer/aliases/verification|PATCH `/api/buyers/{id}`|
|Create/update master bill|POST `/api/bills`, PATCH `/api/bills/{id}`|
|Merge, split or move buyer orders|POST `/api/bills/regroup` (destination + buyer_bill_ids)|
|Create/correct item|POST `/api/items`, PATCH `/api/items/{id}` (optimistic revision)|
|Receive, pack, reopen or reallocate items|POST `/api/items/allocate` (atomic bulk)|
|Undo a compatible allocation|POST `/api/history/{id}/undo`|
|Undo a compatible bulk update atomically|POST `/api/history/undo` (`history_ids`)|
|Create/edit/archive collection event|POST `/api/events`, PATCH `/api/events/{id}`|
|Resolve packing reference|POST `/api/packing/{link_id}/resolve`|
|Create/edit financial refund|POST `/api/refunds`, PATCH `/api/refunds/{id}`|
|Investigate/resolve missing report|PATCH `/api/discrepancies/{id}`|
|Create mailed batch from waiting quantities|POST `/api/mailing`|
|Confirm/reject review or accept changed item proposal|POST `/api/review/{id}`|
|Discover private Telegram dialogs|GET `/api/telegram/dialogs`|
|Explicitly register buyer dialogs|POST `/api/telegram/buyers`|
|Start extraction|POST `/api/imports`|
|Pause/resume/retry|POST `/api/imports/{id}/{action}`|
|Fetch spreadsheet tabs|GET `/api/sources/{id}/tabs`|
|Preview/import mapped source|POST `/api/sources/{id}/preview`, POST `/api/sources/{id}/import`|
|Save reusable mapping template|POST `/api/mapping-templates`|
|Sign authenticated media upload|POST `/api/media/sign`|
|Verify/register uploaded asset|POST `/api/media/register`|
|Associate/unlink asset|POST `/api/media/link`, DELETE `/api/media/links/{id}`|
|Get expiring private download|GET `/api/media/{id}/url`|
|Delete unused asset|DELETE `/api/media/{id}`|

Allocation body example:

```json
{
  "item_ids": ["stable-item-id"],
  "to_status": "missing",
  "from_status": "received",
  "quantity": 1,
  "collection_event_id": null,
  "notes": "Buyer reported one photocard missing after collection",
  "revisions": {"stable-item-id": 3}
}
```

Omit `from_status` and `quantity` to receive all eligible remaining quantity. Supplying an explicit source state is required to reopen protected quantities. The UI sends revisions for concurrency protection.

## Manual Telegram workflows

There is no scheduling or live-listener endpoint. `/api/sync/config` always reports `manual_only`, automatic sync disabled and no next scheduled run. Attempting to set an automatic-sync flag is rejected by the input schema.

|Action|Endpoint|
|---|---|
|Read/save manual batch/chunk/reconciliation settings|GET/POST `/api/sync/config`|
|Read buyer import state|GET `/api/sync/buyers`, GET `/api/sync/buyers/{id}`|
|Persist approval/exclusion|PATCH `/api/sync/buyers/{id}`|
|Preview stable next history batch|GET `/api/sync/next-batch?size=10&search=`|
|List existing buyers and discovered chats together|GET `/api/sync/import-queue`|
|Register and import only checked conversations|POST `/api/sync/import-selected` (`selection_ids`, optional `start`/`end`)|
|Permanently exclude checked conversations|POST `/api/sync/exclude-selected` (`buyer_ids` containing queue IDs)|
|Restore/save selection criteria|GET/POST `/api/sync/selection`|
|Start historical/range/reimport|POST `/api/imports` with `job_type`; reimport requires `confirmed:true`|
|Manual incremental selected/all imported|POST `/api/sync` with `buyer_ids` or `all_imported:true`|
|Manual per-buyer incremental sync|POST `/api/sync/buyers/{id}`|
|Explicit recent edit reconciliation|POST `/api/sync/buyers/{id}/recent`|
|Buyer import history|GET `/api/sync/buyers/{id}/history`|
|Discover private dialog metadata|POST `/api/telegram/discover`|
|Read staged contact classifications|GET `/api/telegram/contacts`|
|Approve/exclude/potential/unreviewed|POST `/api/telegram/contacts/{telegram_id}` with `action`|
|Explicit Telegram session status check|POST `/api/telegram/connection`|
|Refresh all/source/buyer spreadsheets|POST `/api/sync/sources/refresh`, `/api/sync/sources/{id}/refresh`, `/api/sync/buyers/{id}/sources`|
|Extract an existing buyer bill|POST `/api/sync/bills/{id}/extract` with `buyer_id` and optional original `spreadsheet_url`; reuses saved mappings or detects a clear BREAKDOWN layout|
|Recover generic order names|POST `/api/bills/recover-names?buyer_id={id}`; uses unambiguous billing greetings and preserves custom names and old aliases|
|Confirm selected packing collection|POST `/api/packing/{notification_id}/receive` with `item_ids` and `revisions`; atomically receives eligible quantities and marks the notification handled. Repeating the same handled selection is a no-op. Flagged/refunded/cancelled quantities stay unchanged.|
|Remove false packing detection|DELETE `/api/packing/{notification_id}`; preserves receipt history and Telegram content, excludes the message on reimport|
|Remove false billing detection|DELETE `/api/buyer-bills/{buyer_bill_id}`; excludes the source and its empty orders, preserves other buyers sharing a bill, rejects removal when purchased items exist|
|Preview/import pasted rows|POST `/api/bills/{id}/paste-items` with `buyer_id`, `text`, optional `commit` (default false). Preview is read-only; commit requires valid quantities and a bill belonging to the buyer. Returns `items`, `issues`, `units`, `skipped_other_buyers`, `created`, `existing`.|
|Collect old orders without item details|POST `/api/packing/{notification_id}/receive` also accepts `unitemized_bill_ids`; `item_ids` and `revisions` may be empty. Only active orders belonging to the notification buyer and containing no items are accepted. Saves buyer-order collection metadata and an audit record with unknown quantity; creates no items.|
|Create MMU roster|POST `/api/mmu/batches` with `name`, `buyers_text` (one buyer per line); persists exact matches and unresolved rows|
|Match unresolved MMU buyer|POST `/api/mmu/entries/{id}/match` with `buyer_id`; rejects duplicates in the same roster|
|Preview/save/pack MMU selection|POST `/api/mmu/entries/{id}/preview`, `/draft`, `/pack` with entry `revision`, `selections` (item_id, quantity, revision), `report_ids`, `unitemized_bill_ids`. Preview is read-only; draft persists choices; pack reserves items, updates report status and stores the generated message.|
|Add missing report|POST `/api/buyers/{id}/missing-reports` with optional `item_id`, `reference`, `description`, `quantity` (default 1), `priority` (urgent/informed), `image_ids`. Photos upload through existing media APIs.|
|Follow up missing report|PATCH `/api/missing-reports/{id}` with `priority` and/or `status` (open/resolved); reopening packed reports makes them visible for the next MMU|
|Add report by username before import|POST `/api/missing-inbox` with `username`, optional disambiguating `buyer_id`, and the missing-report fields. Optional `item_ids` creates one report per identified item atomically, preserving canonical order references and shared photo links. Returns `buyer`, first `report`, all `reports`, `created`. Rejects mixed item_id/item_ids or foreign-buyer items.|
|Report several known items for one buyer|POST `/api/buyers/{id}/missing-reports` accepts `item_ids`; returns `reports` and `count` for a multi-item request. Legacy item_id/text-only requests retain the single-report response. Quantity applies to each item.|
|Correct temporary buyer identity|POST `/api/buyers/{id}/merge-temporary` with `target_buyer_id` of an imported buyer; moves reports/follow-ups and preserves photo references, archives the temporary source and records the merge. Rejects imported sources and temporary sources with purchased orders.|
|Add refund/mailing follow-up|POST `/api/buyer-followups` with existing `buyer_id` or `username`, `kind` (refund/mail_order), `item_ids` and/or `description`, optional `reference`, `whole_order`, `amount`, `notes`. Whole-order references must match one of that buyer's orders. No financial or physical quantity mutation occurs.|
|Update buyer follow-up|PATCH `/api/buyer-followups/{id}` with `revision`, `status` (pending/in_progress/completed/cancelled), `notes`, `tracking_number`. Open selected-item/whole-order flags exclude those items and related reports from MMU packing.|

Job controls additionally accept `cancel`. Resume/retry require an explicit action; startup marks interrupted work but starts nothing. The live per-buyer all-message checkpoint is authoritative in Google Sheets Remote_Operations; date-range/recent jobs use independent cursors. Existing business records, images and fulfilment events are never reset by these endpoints.
