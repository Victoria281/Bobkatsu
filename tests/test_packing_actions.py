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
    item.update(unit_price=None, line_total=None)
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


def test_refund_overview_includes_completed_legacy_workflow_flagged_for_review(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.packing_workspace import create_router
    from backend.store import Repository

    repo = Repository(tmp_path, demo=True)

    def setup(db):
        add(db, 'Buyer_Followups', buyer_id='106', kind='refund', description='Personal Orders',
            status='completed', refund_workflow='vinny_to_check', refund_urgent=True, amount=217.80)
        add(db, 'Buyer_Followups', buyer_id='106', kind='refund', description='Personal Order',
            status='pending', amount=None)

    repo.mutate(setup)
    app = FastAPI()
    app.include_router(create_router(repo, lambda: None))
    client = TestClient(app)
    url = '/api/packing-workspace/buyers'
    buyers = client.get(url, params={'view': 'refunds', 'group_refunds': 'true', 'search': 'Sarah'}).json()['buyers']
    assert [(row['refund_group'], row['refund_total'], row['refund_amounts_pending']) for row in buyers] == [
        ('urgent', 217.80, 0), ('other', None, 1),
    ]
    details = client.get(url+'/106/refunds').json()['refunds']
    assert all(row['in_overview'] and row['deletable'] for row in details)
    assert not details[0]['editable']


def test_delete_queued_refund_releases_reserved_quantity_and_keeps_payment_records(tmp_path):
    from uuid import uuid4

    import pytest

    from backend.packing_actions import PackingRefund, RefundEdits, queue_packing_refund, save_refund_lines
    from backend.store import Repository

    repo = Repository(tmp_path, demo=True)
    item = repo.snapshot()['Items'][1]
    buyer_id = item['buyer_id']
    repo.mutate(lambda db: queue_packing_refund(db, buyer_id, item['id'], PackingRefund(quantity=1)))
    row, = repo.snapshot()['Buyer_Followups']
    edits = RefundEdits(request_id=uuid4(), lines=[{'id': row['id'], 'revision': row['revision'], 'delete': True}])
    for _ in range(2):
        repo.mutate(lambda db: save_refund_lines(db, buyer_id, edits))
    saved = repo.snapshot()
    assert saved['Buyer_Followups'][0]['dismissed']
    assert saved['Items'][1]['allocations']['pending_refund'] == 0
    assert saved['Items'][1]['allocations']['pending'] == 1

    def record_payment(db):
        return add(db, 'Refunds', buyer_id=buyer_id, refund_status='partial', confirmed_amount=3)

    paid = repo.mutate(record_payment)
    edits = RefundEdits(request_id=uuid4(), lines=[{'id': paid['id'], 'revision': paid['revision'], 'delete': True}])
    with pytest.raises(ValueError, match='recorded payment'):
        repo.mutate(lambda db: save_refund_lines(db, buyer_id, edits))


def test_deleting_legacy_linked_refund_releases_only_its_pending_quantity():
    from backend.fixtures import seed
    from backend.packing_actions import delete_refund

    db = seed()
    refund, = db['Refunds']
    item = next(item for item in db['Items'] if item['id'] == refund['item_id'])
    another = add(db, 'Refunds', buyer_id=refund['buyer_id'], item_id=item['id'],
                  refund_status='pending', refund_quantity=1)
    assert item['allocations']['pending_refund'] == 1
    delete_refund(db, refund)
    assert item['allocations']['pending_refund'] == 1
    assert refund['dismissed']
    delete_refund(db, another)
    assert item['allocations']['pending_refund'] == 0
    assert another['dismissed']


def test_hashtag_refund_batch_rolls_back_if_an_item_is_outside_the_hashtag(tmp_path):
    import pytest

    from backend.packing_workspace import HashtagRefundBatch, queue_hashtag_refunds
    from backend.store import Repository

    repo = Repository(tmp_path, demo=True)
    db = repo.snapshot()
    matching = next(item for item in db['Items'] if item['master_bill_id'] == 'b1')
    unrelated = next(item for item in db['Items'] if item['master_bill_id'] != 'b1')
    batch = HashtagRefundBatch(lines=[
        {'item_id': matching['id'], 'quantity': 1}, {'item_id': unrelated['id'], 'quantity': 1},
    ])
    with pytest.raises(ValueError, match='no longer belongs'):
        repo.mutate(lambda data: queue_hashtag_refunds(data, '#ThaiBookFair', batch))
    assert repo.snapshot() == db


def test_reopen_packing_by_item_and_hashtag_preserves_protected_units():
    from backend.packing_workspace import ReopenPacking, reopen_packing

    db = empty()
    add(db, 'Buyers', id='buyer')
    add(db, 'Buyers', id='other')
    for order_id in ('first', 'second'):
        add(db, 'Master_Bills', id=order_id, hashtags=['#CF23'])
    a = add(db, 'Items', id='a', buyer_id='buyer', master_bill_id='first',
            ordered_quantity=4, allocations={'received': 2, 'refunded': 1, 'pending_refund': 1})
    b = add(db, 'Items', buyer_id='buyer', master_bill_id='second',
            ordered_quantity=1, allocations={'packed': 1})
    c = add(db, 'Items', buyer_id='other', master_bill_id='first',
            ordered_quantity=1, allocations={'received': 1})
    reopen_packing(db, 'buyer', ReopenPacking(order_id='first', item_id='a'))
    assert a['allocations'] == {'received': 0, 'pending': 2, 'refunded': 1, 'pending_refund': 1}
    assert b['allocations'] == {'packed': 1}
    reopen_packing(db, 'buyer', ReopenPacking(order_id='first', hashtag='CF23'))
    assert b['allocations'] == {'packed': 0, 'pending': 1}
    assert c['allocations'] == {'received': 1}


def test_reopen_legacy_collected_items_and_reports_noop_for_protected_units():
    from backend.packing_workspace import ReopenPacking, reopen_packing

    db = empty()
    add(db, 'Buyers', id='buyer')
    add(db, 'Master_Bills', id='order', hashtags=['#CF23'])
    item = add(db, 'Items', buyer_id='buyer', master_bill_id='order',
               ordered_quantity=3, allocations={'collected': 1, 'refunded': 2})
    body = ReopenPacking(order_id='order', hashtag='CF23')
    result = reopen_packing(db, 'buyer', body)
    assert result['reopened_units'] == 1
    assert item['allocations'] == {'received': 0, 'refunded': 2, 'pending': 1}
    assert reopen_packing(db, 'buyer', body) == {'items': {}, 'reopened_units': 0, 'reopened_orders': 0}


def test_complete_refunds_applies_selected_lines_as_one_operation(tmp_path):
    import pytest

    from backend.packing_actions import RefundCompletion, complete_refunds
    from backend.store import Repository

    repo = Repository(tmp_path, demo=True)

    def setup(db):
        for key, amount in [('one', 10), ('two', None), ('untouched', 8)]:
            add(db, 'Buyer_Followups', id=key, buyer_id='101', kind='refund',
                status='pending', amount=amount, refund_workflow='vinny_to_check')

    repo.mutate(setup)
    selected = RefundCompletion(lines=[{'id': 'one', 'revision': 1}, {'id': 'two', 'revision': 1}])
    with pytest.raises(ValueError, match='total refund cost'):
        repo.mutate(lambda db: complete_refunds(db, '101', selected))
    assert [row['status'] for row in repo.snapshot()['Buyer_Followups']] == ['pending'] * 3
    repo.mutate(lambda db: db['Buyer_Followups'][1].update(amount=12))
    for _ in range(2):
        repo.mutate(lambda db: complete_refunds(db, '101', selected))
    rows = repo.snapshot()['Buyer_Followups']
    assert [(row['status'], row['refund_workflow']) for row in rows] == [
        ('completed', 'done'), ('completed', 'done'), ('pending', 'vinny_to_check'),
    ]


def test_packing_refunds_copy_price_and_offer_recovery_for_older_requests():
    from backend.fixtures import seed
    from backend.packing_actions import PackingRefund, queue_packing_refund
    from backend.packing_workspace import refund_rows

    db = seed()
    item = db['Items'][1]
    item.update(line_total=10.85, unit_price=5)
    queue_packing_refund(db, item['buyer_id'], item['id'], PackingRefund(quantity=1))
    row, = db['Buyer_Followups']
    assert row['amount'] == 5.43
    assert row['original_amount'] == '5.43'
    row.update(amount=None, original_amount=None)
    projected, = refund_rows(db, item['buyer_id'])
    assert projected['amount'] is None
    assert projected['order_cost'] == {'amount': '5.43', 'currency': 'SGD', 'rate': None}
    row.update(amount=9, original_amount='9')
    projected, = refund_rows(db, item['buyer_id'])
    assert projected['amount'] == 9 and projected['order_cost'] is None


def test_bulk_vinny_review_only_moves_unreviewed_other_refunds():
    from backend.packing_workspace import BulkRefundReview, move_refunds_to_review

    db = empty()
    for key in ('a', 'b', 'c'):
        add(db, 'Buyers', id=key)
    first = add(db, 'Refunds', buyer_id='a', refund_status='pending', proposed_amount=25)
    second = add(db, 'Buyer_Followups', buyer_id='b', kind='refund', status='pending', amount=12)
    urgent = add(db, 'Buyer_Followups', buyer_id='a', kind='refund', status='pending', refund_urgent=True)
    done = add(db, 'Buyer_Followups', buyer_id='b', kind='refund', status='pending', refund_workflow='done')
    other = add(db, 'Buyer_Followups', buyer_id='c', kind='refund', status='pending')
    body = BulkRefundReview(buyer_ids=['a', 'b'])
    assert move_refunds_to_review(db, body) == {'buyers': 2, 'lines': 2}
    assert first['refund_workflow'] == second['refund_workflow'] == 'vinny_to_check'
    assert first['proposed_amount'] == 25 and second['amount'] == 12
    assert first['refund_status'] == second['status'] == 'pending'
    assert 'refund_workflow' not in urgent and 'refund_workflow' not in other
    assert done['refund_workflow'] == 'done'
    assert move_refunds_to_review(db, body) == {'buyers': 0, 'lines': 0}


def test_edit_only_one_order_can_move_it_to_an_existing_hashtag():
    db = empty()
    moving = add(db, 'Master_Bills', bill_name='#CF23', hashtags=['#CF23', '#keep'])
    staying = add(db, 'Master_Bills', bill_name='#CF23', hashtags=['#CF23'])
    destination = add(db, 'Master_Bills', bill_name='#New', hashtags=['#New'])
    item = add(db, 'Items', master_bill_id=moving['id'])
    result = edit_order(db, moving['id'], OrderEdit(
        hashtag='#New', original_hashtag='#CF23', scope='order',
        spreadsheet_url='https://docs.google.com/spreadsheets/d/new_link/edit',
    ))
    assert result == {'updated': 1}
    assert moving['hashtags'] == ['#New', '#keep']
    assert moving['spreadsheet_id'] == 'new_link'
    assert staying['hashtags'] == ['#CF23'] and 'spreadsheet_id' not in staying
    assert destination['hashtags'] == ['#New'] and 'spreadsheet_id' not in destination
    assert item['master_bill_id'] == moving['id']


def test_mmu_ticking_and_retry_preserve_remaining_packing_work():
    from backend.packing_actions import saturday
    from backend.packing_workspace import Finalize, MmuChecklistSave, finalize_packing, save_mmu_ticks

    db = empty()
    buyer = add(db, 'Buyers', username='buyer')
    order = add(db, 'Master_Bills', bill_name='Order')
    pending = add(db, 'Items', buyer_id=buyer['id'], master_bill_id=order['id'], item_name='Pending charm',
                  ordered_quantity=3, allocations={'pending': 3},
                  packing_work_quantities={'packed': 1, 'to_pack': 2})
    item = add(db, 'Items', buyer_id=buyer['id'], master_bill_id=order['id'], item_name='Pin',
               ordered_quantity=3, allocations={'pending': 3},
               packing_work_quantities={'to_pack': 2, 'unable_to_find': 1})
    day = saturday()
    append_roster(db, day, ['@buyer'])
    batch = MmuChecklistSave(date=day, ticks=[{'buyer_id': buyer['id'], 'id': item['id'],
        'revision': item['revision'], 'quantity': 2, 'packed': True}])
    result = save_mmu_ticks(db, batch)
    assert save_mmu_ticks(db, batch) == result
    assert item['allocations'] == {'pending': 3}
    assert item['packing_work_quantities'] == {'packed': 2, 'to_pack': 0, 'unable_to_find': 1}
    finalize_packing(db, buyer['id'], Finalize(order_ids=[order['id']], message_id=1, text='Packed'))
    assert item['allocations']['received'] == 2
    assert pending['packing_work_quantities'] == {'to_pack': 2}
