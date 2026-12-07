from backend.domain import add
from backend.packing_actions import OrderEdit, active_rows, append_roster, edit_order, set_stage
from backend.store import empty


def test_hashtag_edit_updates_all_matching_bills_without_merging_their_orders():
    db = empty()
    first = add(db, 'Master_Bills', bill_name='Alpha', hashtags=['#CF23'])
    second = add(db, 'Master_Bills', bill_name='Beta', hashtags=['#cf23', '#separate'])
    untouched = add(db, 'Master_Bills', bill_name='Gamma', hashtags=['#CF230'])
    result = edit_order(db, first['id'], OrderEdit(hashtag='#CF24', original_hashtag='#CF23',
                        spreadsheet_url='https://docs.google.com/spreadsheets/d/example/edit'))
    assert result['updated'] == 2
    assert first['hashtags'] == ['#CF24']
    assert second['hashtags'] == ['#CF24', '#separate']
    assert first['spreadsheet_id'] == second['spreadsheet_id'] == 'example'
    assert untouched['hashtags'] == ['#CF230']
    assert len(db['Master_Bills']) == 3


def test_mmu_keeps_paste_order_and_removes_buyer_without_erasing_history():
    db = empty()
    buyer = add(db, 'Buyers', username='first')
    add(db, 'Buyers', username='second')
    day = '2026-12-12'
    assert append_roster(db, day, ['@second', '@first', '@FIRST']) == 2
    assert [entry['input_name'] for entry in active_rows(db, day)] == ['@second', '@first']
    entry = active_rows(db, day)[1]
    set_stage(db, buyer['id'], 'packed', day)
    set_stage(db, buyer['id'], 'not_packing', day)
    assert [row['input_name'] for row in active_rows(db, day)] == ['@second']
    assert entry['packing_stage'] == 'packed'
    set_stage(db, buyer['id'], 'not_started', day)
    assert active_rows(db, day)[1]['id'] == entry['id']


def test_workspace_finishes_partial_order_and_report_once():
    from backend.packing_workspace import Finalize, ReportEdit, finalize_packing, save_report

    item = {'id': 'item', 'revision': 1, 'buyer_id': 'buyer', 'master_bill_id': 'order',
            'item_name': 'Photocard', 'ordered_quantity': 3, 'allocations': {'pending': 3},
            'packing_work_quantities': {'packed': 1, 'find_vinny': 1}}
    db = {'Buyers': [{'id': 'buyer', 'revision': 1}], 'Items': [item],
          'Master_Bills': [{'id': 'order', 'bill_name': 'CF23', 'hashtags': ['#CF23']}],
          'Discrepancies': [], 'Status_History': [], 'MMU_Buyers': []}
    save_report(db, 'buyer', ReportEdit(id='report', lines=[
        {'id': 'a', 'name': 'Sticker', 'quantity': 1, 'status': 'packed'},
        {'id': 'b', 'name': 'Badge', 'quantity': 1},
    ]))
    receipt = Finalize(order_ids=['order'], message_id=17, text='Packed one photocard and one sticker')
    finalize_packing(db, 'buyer', receipt)
    finalize_packing(db, 'buyer', receipt)
    assert item['allocations'] == {'pending': 1, 'received': 1, 'missing': 1}
    assert item['packing_work_quantities'] == {}
    original, generated = db['Discrepancies']
    assert original['status'] == 'open'
    assert [line['status'] for line in original['packing_lines']] == ['passed', 'pending']
    assert generated['reference'] == '#CF23'
    assert 'find vinny' in generated['description']
    assert len(db['Status_History']) == 2


def test_refund_lines_preserve_legacy_payments_and_links(tmp_path):
    from uuid import uuid4

    from fastapi import HTTPException
    import pytest

    from backend.packing_actions import RefundEdits, save_refund_lines
    from backend.packing_workspace import refund_rows
    from backend.store import Repository

    repo = Repository(tmp_path, demo=True)
    db = repo.snapshot()
    original = db['Refunds'][0]
    buyer = original['buyer_id']

    def seed_payment(db):
        db['Refunds'][0].update(refund_status='partial', proposed_amount=20, confirmed_amount=5, currency='USD')

    repo.mutate(seed_payment)
    saved = repo.snapshot()['Refunds'][0]
    linked = next(item for item in db['Items'] if item['id'] == saved['item_id'])
    new_id = str(uuid4())
    batch = RefundEdits(request_id=uuid4(), lines=[
        {'id': saved['id'], 'revision': saved['revision'], 'workflow': 'vinny_to_check', 'urgent': True},
        {'id': new_id, 'revision': 0, 'item_id': linked['id'], 'quantity': 1,
         'cost': {'amount': '10.25', 'currency': 'USD', 'rate': '1.31'}, 'workflow': 'done', 'notes': 'Buyer requested a refund'},
    ])
    for _ in range(2):
        repo.mutate(lambda db: save_refund_lines(db, buyer, batch))
    reloaded = repo.snapshot()
    payment = reloaded['Refunds'][0]
    assert payment == {**saved, 'revision': saved['revision'] + 1,
                       'refund_workflow': 'vinny_to_check', 'refund_urgent': True,
                       'updated_at': payment['updated_at'], 'refund_edit_request': str(batch.request_id)}
    line, added = refund_rows(reloaded, buyer)
    assert line['item_ids'] == [linked['id']]
    assert line['workflow'] == 'vinny_to_check'
    assert added['status'] == 'pending'
    assert added['workflow'] == 'done'
    assert added['amount'] == 13.43
    assert added['original_amount'] == '10.25'
    assert reloaded['Buyer_Followups'][0]['item_quantities'] == [{'item_id': linked['id'], 'quantity': 1}]
    assert reloaded['Items'] == db['Items']
    stale = RefundEdits(request_id=uuid4(), lines=[
        {'id': new_id, 'revision': added['revision'], 'notes': 'This edit must roll back'},
        {'id': saved['id'], 'revision': saved['revision'], 'urgent': False},
    ])
    with pytest.raises(HTTPException) as error:
        repo.mutate(lambda db: save_refund_lines(db, buyer, stale))
    assert error.value.status_code == 409
    assert repo.snapshot() == reloaded


def test_refund_lines_retry_failed_google_batch(tmp_path):
    import json
    import time
    from unittest.mock import MagicMock
    from uuid import uuid4

    import pytest

    from backend.packing_actions import RefundEdits, save_refund_lines
    from backend.store import Repository, TABLES

    repo = Repository(tmp_path, demo=False)
    repo.sheet_id = 'test-sheet'
    baseline = empty()
    buyer = add(baseline, 'Buyers', id='buyer')
    repo.cache, repo.cached_at = baseline, time.monotonic()
    service = repo._service = MagicMock()
    service.get.return_value.execute.return_value = {
        'sheets': [{'properties': {'title': table, 'sheetId': index, 'gridProperties': {'rowCount': 1000}}}
                   for index, table in enumerate(TABLES)],
    }
    # The test workbook starts with an empty grid for all updated tables.
    service.values.return_value.batchGet.side_effect = lambda **kwargs: MagicMock(
        execute=lambda: {'valueRanges': [
            {'values': [[buyer['id'], buyer['revision'], json.dumps(buyer)]]} if name.startswith("'Buyers'!A2:") else {}
            for name in kwargs['ranges']
        ]},
    )
    service.batchUpdate.return_value.execute.side_effect = [RuntimeError('test Sheets rejection'), {}]
    line_id = str(uuid4())
    batch = RefundEdits(request_id=uuid4(), lines=[
        {'id': line_id, 'revision': 0, 'name': 'Old pin', 'quantity': 2, 'cost': {'currency': 'SGD', 'amount': '12.50'}},
    ])
    with pytest.raises(RuntimeError, match='test Sheets rejection'):
        repo.mutate(lambda db: save_refund_lines(db, buyer['id'], batch))
    for _ in range(2):
        repo.mutate(lambda db: save_refund_lines(db, buyer['id'], batch))
    assert service.batchUpdate.call_count == 2
    write = service.batchUpdate.call_args.kwargs
    assert write['spreadsheetId'] == 'test-sheet'
    followups = [request['updateCells'] for request in write['body']['requests'] if 'updateCells' in request
                 and request['updateCells']['range']['sheetId'] == TABLES.index('Buyer_Followups')]
    assert len(followups) == 1
    rows = followups[0]['rows']
    assert len(rows) == 2  # Header and one item.
    data = json.loads(rows[1]['values'][2]['userEnteredValue']['stringValue'])
    assert (data['id'], data['refund_quantity'], data['amount']) == (line_id, 2, 12.50)


def test_packing_refund_is_linked_retryable_and_has_no_unverified_cost():
    import copy
    import pytest

    from backend.fixtures import seed
    from backend.packing_actions import PackingRefund, queue_packing_refund, transition_refund

    db = seed()
    item = db['Items'][1]
    buyer_id = item['buyer_id']
    before = copy.deepcopy(item)
    request = PackingRefund(quantity=2)
    assert queue_packing_refund(db, buyer_id, item['id'], request) == {'created': True}
    assert queue_packing_refund(db, buyer_id, item['id'], request) == {'created': False}
    line, = db['Buyer_Followups']
    assert line['item_ids'] == [item['id']]
    assert line['reference'] == '#thaibookfair'
    assert line['refund_quantity'] == 2
    assert line['amount'] is None
    assert item['allocations']['pending_refund'] == 2
    assert sum(item['allocations'].values()) == sum(before['allocations'].values())
    with pytest.raises(ValueError, match='total refund cost'):
        transition_refund(db, buyer_id, line['id'], 'settled')
    with pytest.raises(ValueError, match='Choose an item'):
        queue_packing_refund(db, '102', item['id'], request)


def test_saturday_roster_switches_at_2350_singapore_time():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from backend.packing_actions import saturday

    sg = ZoneInfo('Asia/Singapore')
    assert saturday(datetime(2026, 12, 12, 23, 49, tzinfo=sg)) == '2026-12-12'
    assert saturday(datetime(2026, 12, 12, 23, 50, tzinfo=sg)) == '2026-12-19'
