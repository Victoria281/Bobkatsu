# Manual import extension

User override: all discovery, history imports, incremental syncs, edit rescans and spreadsheet refreshes are initiated by an explicit admin action. No hourly schedule, scheduler, live listener, startup catch-up or automatic next historical batch.

1. Reuse Telethon connection/discovery, `ingest`, spreadsheet mappings and the existing repository/journal.
2. Add non-destructive operational SQLite tables for per-buyer contiguous scan checkpoints, persisted discovery classifications and manual selection preferences. Existing business records and legacy jobs remain intact. Add a business-facing Buyer_Import_History tab; buyer payload fields are additive projections.
3. Default history batches to 10 in stable Telegram ID order; keep imported, failed, partial and excluded buyers out of Next Batch. Manual sync only accepts approved, fully imported buyers.
4. Persist one job per manual action. Serialize scanning with a process/file lock. Batch related message writes; advance checkpoints only after durable writes; isolate custom-range scans from the incremental checkpoint. Continue other buyers after a buyer failure.
5. Add on-demand connection/discovery, pause/resume/cancel/retry, buyer timestamps/history and independent spreadsheet refresh. Detect edits only during explicitly requested rescans. Starting/restarting the backend or opening a page never starts a scan.
6. Replace the import screen with historical/sync/discovery/history/settings tabs and add buyer settings/history panels. Test mocked messages, recovery, manual-only behavior and existing reconciliation invariants.
