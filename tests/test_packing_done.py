from copy import deepcopy

import pytest

from backend.domain import add
from backend.packing_workspace import (
    MarkPackingDone, ReopenPacking, mark_packing_done, order_summary, reopen_packing,
)
from backend.store import Repository, empty


def workspace(tmp_path):
    repo = Repository(tmp_path, demo=True)
    def setup(db):
        db.update(empty())
        add(db, 'Buyers', id='buyer')
        add(db, 'Buyers', id='other')
        add(db, 'Master_Bills', id='order', bill_name='Order', hashtags=['#test'])
        for buyer in ('buyer', 'other'):
            add(db, 'Buyer_Bills', id='bill-'+buyer, buyer_id=buyer, master_bill_id='order')
            add(db, 'Items', id=buyer, buyer_id=buyer, buyer_bill_id='bill-'+buyer,
                master_bill_id='order', item_name='Badge', ordered_quantity=2,
                allocations={'pending': 2})
    repo.mutate(setup)
    return repo


def packed_body():
    return MarkPackingDone(order_id='order', changes=[{
        'id': 'buyer', 'revision': 1, 'status': 'pending', 'quantities': {'packed': 2},
    }])


def test_mark_done_saves_packing_without_collection_and_survives_reload(tmp_path):
    repo = workspace(tmp_path)
    original = deepcopy(repo.snapshot())
    for _ in range(2):
        repo.mutate(lambda db: mark_packing_done(db, 'buyer', packed_body()))
    saved = Repository(tmp_path, demo=True).snapshot()
    assert order_summary(saved, 'buyer')[0]['done']
    assert not order_summary(saved, 'other')[0]['done']
    assert saved['Items'][0]['allocations'] == {'pending': 2}
    assert saved['Items'][1] == original['Items'][1]
    assert saved['Status_History'] == original['Status_History']
    assert saved['Buyers'][0]['packing_done_orders'] == ['order']
    assert 'packing_finalized_messages' not in saved['Buyers'][0]


@pytest.mark.parametrize('blocked', ['pending', 'missing_report', 'wrong_buyer'])
def test_mark_done_rejects_unfinished_or_unowned_orders_atomically(tmp_path, blocked):
    repo = workspace(tmp_path)
    if blocked == 'missing_report':
        repo.mutate(lambda db: add(db, 'Discrepancies', buyer_id='buyer',
                                  master_bill_id='order', status='open'))
    before = repo.snapshot()
    body = MarkPackingDone(order_id='order') if blocked == 'pending' else packed_body()
    with pytest.raises(ValueError):
        repo.mutate(lambda db: mark_packing_done(db, 'other' if blocked == 'wrong_buyer' else 'buyer', body))
    assert repo.snapshot() == before


def test_new_pending_items_and_reopening_restore_ongoing(tmp_path):
    repo = workspace(tmp_path)
    repo.mutate(lambda db: mark_packing_done(db, 'buyer', packed_body()))
    repo.mutate(lambda db: add(db, 'Items', id='new', buyer_id='buyer', master_bill_id='order',
                              item_name='New badge', ordered_quantity=1, allocations={'pending': 1}))
    assert not order_summary(repo.snapshot(), 'buyer')[0]['done']
    repo.mutate(lambda db: reopen_packing(db, 'buyer', ReopenPacking(order_id='order')))
    saved = repo.snapshot()
    assert saved['Buyers'][0]['packing_done_orders'] == []
    assert not any(saved['Items'][0]['packing_work_quantities'].values())
    assert not order_summary(saved, 'buyer')[0]['done']
