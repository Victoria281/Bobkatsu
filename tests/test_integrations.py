import copy
import time
from unittest.mock import MagicMock

from backend.domain import add, stable
from backend.fixtures import seed
from backend.importer import SpreadsheetReader, TelegramImporter, ingest
from backend.store import Repository


def test_google_batch_write_uses_literal_strings_and_no_source_write(tmp_path):
    repo = Repository(tmp_path, demo=False)
    repo.sheet_id = 'business-db'
    service = MagicMock()
    from backend.store import TABLES
    service.get.return_value.execute.return_value = {'sheets': [{'properties': {'title': t, 'sheetId': n, 'gridProperties': {'rowCount': 1000}}} for n,t in enumerate(TABLES)]}
    repo._service = service
    db = seed()
    db['Buyers'][0]['notes'] = '=HYPERLINK("https://evil.invalid")'
    repo._write(db)
    assert service.batchUpdate.call_count == 1
    call = service.batchUpdate.call_args.kwargs
    assert call['spreadsheetId'] == 'business-db'
    requests = call['body']['requests']
    cells = [cell for req in requests if 'updateCells' in req for row in req['updateCells']['rows'] for cell in row['values']]
    assert all('stringValue' in c['userEnteredValue'] for c in cells)
    assert all('formulaValue' not in c['userEnteredValue'] for c in cells)


def test_source_read_fetches_all_tabs_once_and_reuses_cache(tmp_path):
    repo = Repository(tmp_path, demo=False)
    service = MagicMock()
    service.get.return_value.execute.return_value = {'sheets': [{'properties': {'title': "Buyer's BREAKDOWN"}}]}
    service.values.return_value.batchGet.return_value.execute.return_value = {'valueRanges': [{'values': [['Username', 'Item'], ['@alice', 'Stand']]}]}
    repo._service = service
    reader = SpreadsheetReader(repo)
    reader._service = service
    first = reader.read('read-only-source')
    assert first["Buyer's BREAKDOWN"][1][1] == 'Stand'
    assert reader.read('read-only-source') == first
    assert service.get.call_count == 1
    assert service.values.return_value.batchGet.call_count == 1
    assert not service.batchUpdate.called


def test_shared_image_is_one_asset_for_multiple_buyers():
    db = seed()
    image = db['Images'][0]
    link = next(l for l in db['Image_Links'] if l['image_id'] == image['id'])
    product_items = [i for i in db['Items'] if i['product_id'] == link['entity_id']]
    assert len({i['buyer_id'] for i in product_items}) > 1
    assert len(db['Images']) == 1


def test_demo_bulk_job_restarts_idempotently(tmp_path):
    repo = Repository(tmp_path, demo=True)
    importer = TelegramImporter(repo, SpreadsheetReader(repo))
    ids = [b['id'] for b in repo.snapshot()['Buyers']]
    job = importer.start(ids)
    importer.threads[job['id']].join(10)
    finished = repo.job(job['id'])
    assert finished['job_status'] == 'completed'
    assert len(finished['completed_buyers']) == len(ids)
    before = copy.deepcopy(repo.snapshot()['Items'])
    job2 = importer.start(ids, incremental=True)
    importer.threads[job2['id']].join(10)
    assert repo.snapshot()['Items'] == before


def test_mapping_batches_keep_separate_master_identity(tmp_path):
    repo = Repository(tmp_path, demo=True)
    repo.mutate(lambda db: ingest(db, '101', 4321, 'Please access the bills', ['https://docs.google.com/spreadsheets/d/batched/edit']))
    source = next(s for s in repo.snapshot()['Spreadsheet_Sources'] if s['spreadsheet_id'] == 'batched')
    mapping = {'tab': 'BREAKDOWN', 'header_row': 1, 'username': 0, 'item': 1, 'quantity': 3, 'unit_price': 4, 'total': 5, 'batch_identifier': 'november', 'batch_name': 'November batch'}
    SpreadsheetReader(repo).import_source(source['id'], mapping)
    masters = [m for m in repo.snapshot()['Master_Bills'] if m.get('spreadsheet_id') == 'batched']
    assert {m['batch_identifier'] for m in masters} == {'default','november'}
    imported = [i for i in repo.snapshot()['Items'] if i.get('source_spreadsheet_id') == 'batched']
    assert imported and all(i['master_bill_id'] == stable('sheet','batched','november') for i in imported)
