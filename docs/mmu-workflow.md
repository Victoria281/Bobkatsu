# MMU packing and billing-only sync

Telegram sync remains manual and uses durable checkpoints. New runs, including historical re-imports, import billing only. Existing packing messages, links, source text, notes and reconciliation history are retained. A billing message mentioning packing/mailing fees remains billing. The separate topic-2 missing-report intake is unchanged.

Pack for MMU manages new packing. Arrival and buyer-secured counts are independent of fulfilment allocations. Existing items without those counts show Unknown, and cannot be selected until corrected. Correct item quantities with evidence, or explicitly confirm arrival/securing for order-only records whose item quantities remain unknown. Planned mail orders, pending refunds, incoming stock, received quantities and assumed receipts are excluded from packing. Partial mail-order holds reserve only their affected quantity. Replacement reports require explicit arrival and securing before packing.

Received and Refunded decisions already saved remain committed. Nothing automatically converts old notes into new assumptions or reapplies saved reconciliation decisions. Saved buyer notes and item histories remain accessible. The expandable Assumed received section accepts explicit item quantities, reason and optional source IDs. Preview is read-only; import requires selecting ready proposals, checks revisions and suppresses duplicates or already-received decisions. Confirmation/rejection records admin, time, source IDs and exact quantities; rejection restores outstanding quantities. An omission or age alone never changes a record.

Reviewable staged JSON has this shape (use actual existing buyer/item/source IDs):

```json
{"entries":[{"buyer_id":"BUYER_ID","reason":"Reviewable historical assumption, not confirmed handover","source_ids":["SOURCE_ID"],"selections":[{"item_id":"ITEM_ID","quantity":1}]}]}
```

Order groups remain expandable. All-received groups and credible explicit whole-hashtag historical packing may appear grey with their reason. Announcements, drafts, fee mentions, ambiguous references and partial notices are insufficient. Open matching reports, partial quantities and known unarrived/unsecured items override grey-out. This display never changes receipt allocations.

Copying a message only copies. Save draft persists the selection. Mark packed records packing. Mark message sent records the exact saved message, actor/time and selection, without sending on Telegram or changing packed/received quantities. Sent versions remain immutable after draft edits, and a changed draft is labelled. Collection/partial handover is separate. Start a new draft for further packing after handover.

Buyers accepts `CF23` or `#cf23`, matches billed orders even without extracted items, and shows unlinked matching reports. Combine with an MMU roster and Still to pack / Already packed / Message sent. All billed buyers is distinct from quantities eligible now. Opening Pack for MMU carries the reference.

The buyer-level Missing items & refunds tab supports free-text, hashtag and item/variant reports, optional photos, later linking with original evidence/history retained, refunds and quantity-specific planned CF23 mail-order follow-ups. Mail-order planned/ordered/dispatched status and optional tracking do not implicitly mark purchased items mailed or received. Missing reports on received purchases remain independently actionable.

## Storage and rollout

The existing Sheets JSON records are extended additively. The only new tab is `Receipt_Assumptions`; there is no destructive migration or automatic buyer reconciliation. Missing arrival/securing fields remain Unknown. Existing Sheets configuration, credentials, historical records, quantities and notes are retained. Google Apps Script deployment is unchanged.

Before cutover, verify every buyer import is complete and that no import or local Sheets writer is active. Stop the local live launcher, run fixture tests/build, then push the reviewed commit to main for Render auto-deploy. `/api/version` exposes the deployed commit and workflow mode; `/api/health` exposes storage/mode. Smoke-test the deployed frontend using intercepted fixture APIs, never real buyer mutations or Telegram sends.

## Rollback

Redeploy the previous Render commit, or revert the reviewed Git commit and push main. Do not restore an old workbook snapshot over current data. New optional fields and the extra tab can remain. If users have staged `assumed_received` quantities after rollout, confirm/reject them with this version before reverting to an older version that lacks that state, or deploy a compatibility fix instead. Keep backups/audit artifacts private under ignored `data/`. Existing received/refunded history is not undone by code rollback.
