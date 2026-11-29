# Implementation plan

1. Establish React/TypeScript/Vite and FastAPI, authentication, storage boundaries and schema.
2. Build deterministic outgoing-message parsing, buyer matching, source provenance and repeat-import protection.
3. Add local Telethon login, selected-dialog background extraction, durable checkpoints and source spreadsheet mappings.
4. Implement buyer/bill views over shared item records, audited partial allocations and collection receipts.
5. Add packing resolution, discrepancies, refunds, mailing, review and manually managed media.
6. Test invariants and mocked integration flows; build frontend; document credentials and single-writer AWS deployment.

No live account access is necessary for tests. Demo storage is a local fixture adapter, never the production database. Live mode must be configured explicitly. Do not automatically migrate demo data to live Sheets.
