import copy
from backend.domain import add
from backend.fixtures import seed
from backend.importer import ingest, packing_candidates, SpreadsheetReader
from backend.parsing import extract_rows, normalize, parse_message
from backend.store import Repository

BILL = 'Hi! Thank you for purchasing from Oshikatsu World!\n#vinvinstocks\nRed Unsleep PC\nQty: 8 × $3.00 = $24.00\nTotal payable: $24.00'


def test_hashtag_bill_unit_and_total():
    parsed = parse_message(BILL)
    assert parsed['items'] == [{'item_name': 'Red Unsleep PC', 'ordered_quantity': 8, 'unit_price': 3.0, 'line_total': 24.0}]
    assert parsed['stated_total'] == 24
    assert not parsed['warnings']


def test_direct_without_hashtag_and_unicode():
    parsed = parse_message('Thank you for your order!\nAcrylic stand × 2 — $24\nPhotocard × 3 — $15\nTotal: $39')
    assert len(parsed['items']) == 2
    assert parsed['items'][0]['unit_price'] is None
    assert parsed['bill_name'] == 'Acrylic stand & more'


def test_incomplete_bill_retained_for_review():
    db = seed()
    ingest(db, '101', 888, 'Your bill\nAcrylic stand\nTotal: $24')
    assert any(s['telegram_message_id'] == 888 for s in db['Source_Messages'])
    assert any(r['reason'] == 'No complete item lines identified' for r in db['Review_Queue'])


def test_incoming_and_casual_ignored():
    db = seed()
    original = copy.deepcopy(db)
    assert ingest(db, '101', 777, BILL, outgoing=False) == 'ignored'
    assert ingest(db, '101', 778, 'See you tomorrow!') == 'ignored'
    assert db == original


def test_dedup_and_edits_preserve_corrections():
    db = seed()
    assert ingest(db, '101', 888, BILL) == 'imported'
    count = len(db['Items'])
    db['Items'][-1]['ordered_quantity'] = 99
    db['Items'][-1]['verified'] = True
    assert ingest(db, '101', 888, BILL) == 'duplicate'
    assert ingest(db, '101', 888, BILL.replace('8 ×', '9 ×')) == 'changed'
    assert len(db['Items']) == count
    assert db['Items'][-1]['ordered_quantity'] == 99
    assert db['Review_Queue'][-1]['kind'] == 'changed_source'


def test_embedded_link_shared_master_bill():
    db = seed()
    link = 'https://docs.google.com/spreadsheets/d/shared-source/edit'
    for buyer, message in [('101', 1001), ('102', 1002), ('101', 1003)]:
        ingest(db, buyer, message, 'Please access the bills HERE!', [link])
    masters = [m for m in db['Master_Bills'] if m.get('spreadsheet_id') == 'shared-source']
    assert len(masters) == 1
    assert len([bb for bb in db['Buyer_Bills'] if bb['master_bill_id'] == masters[0]['id']]) == 2


def test_hashtag_is_not_automatic_grouping():
    db = seed()
    ingest(db, '101', 901, BILL)
    ingest(db, '102', 902, BILL)
    direct = [b for b in db['Master_Bills'] if b.get('source_references')]
    assert len(direct) == 2


def test_packing_ambiguity_never_advances_allocations():
    db = seed()
    add(db, 'Master_Bills', id='duplicate', bill_name='Another batch', hashtags=['#vinvinstocks'], aliases=[])
    add(db, 'Buyer_Bills', master_bill_id='duplicate', buyer_id='101')
    before = copy.deepcopy(db['Items'])
    assert len(packing_candidates(db, '101', '#vinvinstocks')) == 2
    ingest(db, '101', 999, 'We will be packing the following items for you tomorrow!\n#vinvinstocks')
    assert db['Packing_Links'][-1]['match_status'] == 'unresolved'
    assert db['Items'] == before


def test_alias_matching_explicit_carry_and_invalid_quantities():
    rows = [['U/N', 'Item', 'Qty'], [' @OldName ', 'Acrylic stand', '2'], ['', 'Photocard', '3'], ['other', 'Badge', '4'], ['oldname', 'Tote', '??']]
    mapping = {'header_row': 1, 'username': 0, 'item': 1, 'quantity': 2}
    items, issues = extract_rows(rows, mapping, ['oldname'])
    assert len(items) == 1 and len(issues) == 1
    items, _ = extract_rows(rows, {**mapping, 'carry_username': True}, ['OLDNAME'])
    assert len(items) == 2
    assert normalize(' @OldName ') == 'oldname'


def test_spreadsheet_actual_items_cached_and_idempotent(tmp_path):
    repository = Repository(tmp_path, demo=True)
    repository.mutate(lambda db: ingest(db, '101', 1, 'Please access the bills', ['https://docs.google.com/spreadsheets/d/test-sheet/edit']))
    source = next(s for s in repository.snapshot()['Spreadsheet_Sources'] if s['spreadsheet_id'] == 'test-sheet')
    reader = SpreadsheetReader(repository)
    mapping = {'tab': 'BREAKDOWN', 'header_row': 1, 'username': 0, 'item': 1, 'variation': 2, 'quantity': 3, 'unit_price': 4, 'total': 5}
    report = reader.import_source(source['id'], mapping, preview=True)
    assert report[0]['items'][0]['ordered_quantity'] == 2
    reader.import_source(source['id'], mapping)
    count = len(repository.snapshot()['Items'])
    reader.import_source(source['id'], mapping)
    assert len(repository.snapshot()['Items']) == count
    item = next(i for i in repository.snapshot()['Items'] if i.get('source_spreadsheet_id') == 'test-sheet')
    assert item['source_row_reference'] == 2


def test_journal_recovery_and_atomic_failed_mutation(tmp_path):
    repository = Repository(tmp_path, demo=True)
    expected = repository.snapshot()
    def failed(db):
        db['Items'].clear()
        raise ValueError('rollback')
    try:
        repository.mutate(failed)
    except ValueError:
        pass
    assert repository.snapshot() == expected
    with repository.connection() as conn:
        expected['Settings'].append({'id': 'recover', 'revision': 1, 'setting_key': 'test'})
        import json
        conn.execute('INSERT INTO journal(snapshot) VALUES (?)', (json.dumps(expected),))
    assert repository.snapshot() == expected


def test_two_hundred_selected_buyer_sources_replay_without_duplicates():
    db = seed()
    selected = []
    for n in range(200):
        buyer = add(db, 'Buyers', telegram_user_id=10000+n, username=f'buyer{n}', display_name=f'Buyer {n}', aliases=[])
        selected.append(buyer['id'])
    initial = len(db['Items'])
    for buyer in selected:
        ingest(db, buyer, 1, BILL)
        ingest(db, buyer, 2, 'Thank you! Payment received.', outgoing=False)
    assert len(db['Items']) == initial+200
    count = len(db['Source_Messages'])
    for buyer in selected:
        assert ingest(db, buyer, 1, BILL) == 'duplicate'
    assert len(db['Items']) == initial+200
    assert len(db['Source_Messages']) == count


def test_packing_item_name_match_preserves_explicit_quantity():
    db = seed()
    ingest(db, '101', 5678, 'We will be packing your items tomorrow!\nRed Unsleep PC x2')
    link = db['Packing_Links'][-1]
    assert link['matched_quantity'] == 2
    assert link['match_status'] == 'matched'
    assert len(link['item_ids']) == 1
