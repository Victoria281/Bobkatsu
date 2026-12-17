from backend.domain import add
from backend.packing_workspace import mmu_checklist, mmu_packing_references
from backend.store import empty


def fixture():
    db = empty()
    add(db, 'Buyers', id='buyer')
    add(db, 'Buyers', id='other')
    for key, tags in [('first', ['#one', '#two']), ('second', ['#TWO', '#three']),
                      ('named', []), ('pending', ['#not_selected']), ('packed', ['#already_packed'])]:
        add(db, 'Master_Bills', id=key, bill_name='Named order' if key == 'named' else key, hashtags=tags)
        add(db, 'Items', id=key, buyer_id='buyer', master_bill_id=key, item_name=key,
            ordered_quantity=2, allocations={'pending': 2},
            packing_work_quantities={'packed': 2} if key == 'packed' else {} if key == 'pending' else {'to_pack': 2})
    add(db, 'Items', id='other', buyer_id='other', master_bill_id='pending', item_name='Other',
        ordered_quantity=1, allocations={'pending': 1}, packing_work_quantities={'to_pack': 1})
    return db


def test_mmu_summary_includes_every_selected_hashtag_and_named_order_once():
    db = fixture()
    result = mmu_packing_references(db, {'buyer'})
    assert result == {'buyer': ['#one', '#two', '#three', 'Named order']}
    first = next(row for row in mmu_checklist(db, 'buyer') if row['id'] == 'first')
    assert first['references'] == ['#one', '#two']
    assert first['label'] == '#one · #two'


def test_hidden_removed_and_refund_reserved_items_do_not_add_packing_references():
    db = fixture()
    db['Buyers'][0]['packing_hidden_orders'] = ['first']
    db['Items'][1]['dismissed'] = True
    add(db, 'Buyer_Followups', buyer_id='buyer', packing_refund_item='named',
        refund_quantity=2, status='pending')
    assert mmu_packing_references(db, {'buyer', None}) == {'buyer': []}


def test_roster_returns_packing_references_before_expanding_a_buyer(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.packing_actions import append_roster, saturday
    from backend.packing_workspace import create_router
    from backend.store import Repository

    repo = Repository(tmp_path, demo=True)
    def setup(db):
        db.update(fixture())
        db['Buyers'][0].update(username='buyer', display_name='Test buyer')
        append_roster(db, saturday(), ['@buyer'])
    repo.mutate(setup)
    app = FastAPI()
    app.include_router(create_router(repo, lambda: {}))
    response = TestClient(app).get('/api/packing-workspace/mmu')
    assert response.status_code == 200
    entry, = response.json()['entries']
    assert entry['packing_references'] == ['#one', '#two', '#three', 'Named order']
