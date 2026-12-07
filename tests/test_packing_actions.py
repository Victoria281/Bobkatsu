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
