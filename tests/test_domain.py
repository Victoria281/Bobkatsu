import copy
import pytest
from backend.domain import transition, undo, validate
from backend.fixtures import seed


def pending(db):
    return next(i for i in db['Items'] if i['allocations'].get('pending', 0) >= 2)


def test_receive_empty_collection_keeps_visible():
    db = seed()
    item = pending(db)
    history = transition(db, item, 'received')
    assert history['collection_event_id'] is None
    assert item in db['Items']
    assert item['allocations']['received'] == item['ordered_quantity']


def test_partial_receipt_and_reopen_preserve_history():
    db = seed()
    item = pending(db)
    qty = item['allocations']['pending']
    original = transition(db, item, 'received', qty, 'pending', 'e1')
    transition(db, item, 'missing', 1, 'received', notes='Missing after collection')
    assert original['quantity'] == qty
    assert original['after']['received'] == qty
    assert item['allocations']['received'] == qty - 1
    assert item['allocations']['missing'] == 1
    assert db['Discrepancies'][-1]['description'] == 'Missing after collection'
    validate(item)


def test_quick_receive_never_resolves_protected_states():
    db = seed()
    item = pending(db)
    transition(db, item, 'pending_refund', 1, 'pending')
    transition(db, item, 'received')
    assert item['allocations']['pending_refund'] == 1
    assert item['allocations']['received'] == item['ordered_quantity'] - 1


@pytest.mark.parametrize('qty', [0, -1, 1.5, True, 10000])
def test_invalid_transfer_rejected(qty):
    db = seed()
    with pytest.raises(ValueError):
        transition(db, pending(db), 'received', qty)


def test_undo_compensates_and_rejects_stale_event():
    db = seed()
    item = pending(db)
    before = copy.deepcopy(item['allocations'])
    event = transition(db, item, 'received', 1, 'pending')
    reverse = undo(db, event['id'])
    assert item['allocations'] == before
    assert reverse['undo_of'] == event['id']
    assert event in db['Status_History']
    with pytest.raises(ValueError):
        undo(db, event['id'])


def test_optimistic_revision_and_archived_event():
    db = seed()
    item = pending(db)
    with pytest.raises(ValueError, match='changed'):
        transition(db, item, 'received', revision=0)
    db['Collection_Events'][0]['active'] = False
    with pytest.raises(ValueError, match='archived'):
        transition(db, item, 'received', event_id='e1')


def test_all_fixtures_obey_conservation():
    for item in seed()['Items']:
        validate(item)
