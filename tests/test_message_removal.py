import copy
import pytest
from fastapi.testclient import TestClient
import backend.app as module
from backend.domain import get
from backend.importer import SpreadsheetReader, TelegramImporter, ingest
from backend.message_removal import dismiss_detection, visible_tables
from backend.parsing import parse_message
from backend.store import Repository


@pytest.mark.parametrize('text',['but packing!','bill you later',"I'll bill you later",'Are you packing?','Payment done thanks','I will pack later'])
def test_casual_keywords_are_ignored(text):
    assert parse_message(text)['kind']=='ignore'


@pytest.mark.parametrize('text',[
    'This is a packing message from Oshikatsu World!\n#vinth\n#stocks',
    'We will be packing your items tomorrow!\nThai Book Fair',
    'Packing list:\n#vinth\n#stocks',
    'We have packed your items\n#vinth',
])
def test_structured_packing_notices_still_detected(text):
    assert parse_message(text)['kind']=='packing'


def test_dismissed_billing_does_not_reappear_or_extract(tmp_path):
    repo=Repository(tmp_path,demo=True)
    url='https://docs.google.com/spreadsheets/d/false-source/edit'
    repo.mutate(lambda db:ingest(db,'101',701,'Please access the bills HERE!',[url]))
    db=repo.snapshot()
    bill=next(b for b in db['Master_Bills'] if b.get('spreadsheet_id')=='false-source')
    bb=next(b for b in db['Buyer_Bills'] if b['master_bill_id']==bill['id'])
    repo.mutate(lambda db:dismiss_detection(db,'Buyer_Bills',bb['id']))
    visible=visible_tables(repo.snapshot())
    assert not any(b['id']==bill['id'] for b in visible['Master_Bills'])
    assert not any(b['id']==bb['id'] for b in visible['Buyer_Bills'])
    assert repo.mutate(lambda db:ingest(db,'101',701,'Please access the bills HERE!',[url]))=='ignored'
    assert repo.mutate(lambda db:ingest(db,'101',701,'Edited billing message',[url]))=='ignored'
    reader=SpreadsheetReader(repo)
    source=next(s for s in db['Spreadsheet_Sources'] if s['spreadsheet_id']=='false-source')
    before=repo.snapshot()['Items']
    assert reader.extract_source(source['id'])==[]
    assert repo.snapshot()['Items']==before
    # A genuinely new billing message may establish the order again.
    repo.mutate(lambda db:ingest(db,'101',702,'Please access the bills HERE!',[url]))
    assert any(b['id']==bb['id'] for b in visible_tables(repo.snapshot())['Buyer_Bills'])


def test_shared_bill_removal_keeps_other_buyer(tmp_path):
    repo=Repository(tmp_path,demo=True)
    url='https://docs.google.com/spreadsheets/d/shared-detection/edit'
    for buyer in ['101','102']:
        repo.mutate(lambda db:ingest(db,buyer,704,'Please access the bills HERE!',[url]))
    db=repo.snapshot()
    bill=next(b for b in db['Master_Bills'] if b.get('spreadsheet_id')=='shared-detection')
    bb=next(b for b in db['Buyer_Bills'] if b['master_bill_id']==bill['id'] and b['buyer_id']=='101')
    repo.mutate(lambda db:dismiss_detection(db,'Buyer_Bills',bb['id']))
    visible=visible_tables(repo.snapshot())
    assert get(visible,'Master_Bills',bill['id'])
    assert any(b['master_bill_id']==bill['id'] and b['buyer_id']=='102' for b in visible['Buyer_Bills'])


def test_billing_with_items_cannot_be_silently_removed(tmp_path):
    repo=Repository(tmp_path,demo=True)
    before=repo.snapshot()
    bb=next(b for b in before['Buyer_Bills'] if any(i['buyer_bill_id']==b['id'] for i in before['Items']))
    with pytest.raises(ValueError,match='purchased items'):
        repo.mutate(lambda db:dismiss_detection(db,'Buyer_Bills',bb['id']))
    assert repo.snapshot()==before


def test_packing_removal_hides_message_preserves_receipts_and_survives_reimport(tmp_path):
    repo=Repository(tmp_path,demo=True)
    text='This is a packing message!\n#vinth'
    repo.mutate(lambda db:ingest(db,'101',703,text))
    db=repo.snapshot()
    packing=next(p for p in db['Packing_Notifications'] if p['original_message']==text)
    before=copy.deepcopy(db['Items'])
    repo.mutate(lambda db:dismiss_detection(db,'Packing_Notifications',packing['id']))
    visible=visible_tables(repo.snapshot())
    assert not any(p['id']==packing['id'] for p in visible['Packing_Notifications'])
    assert not any(l['packing_notification_id']==packing['id'] for l in visible['Packing_Links'])
    assert repo.snapshot()['Items']==before
    assert repo.mutate(lambda db:ingest(db,'101',703,text))=='ignored'


def test_delete_api_auth_and_visible_reads(tmp_path,monkeypatch):
    repo=Repository(tmp_path,demo=True)
    reader=SpreadsheetReader(repo)
    monkeypatch.setattr(module,'repo',repo)
    monkeypatch.setattr(module,'reader',reader)
    monkeypatch.setattr(module,'importer',TelegramImporter(repo,reader))
    packing=repo.snapshot()['Packing_Notifications'][0]
    with TestClient(module.app) as client:
        endpoint=f"/api/packing/{packing['id']}"
        assert client.delete(endpoint).status_code==401
        csrf=client.post('/api/auth/login',json={'password':'demo-admin'}).json()['csrf']
        assert client.delete(endpoint).status_code==403
        assert client.delete(endpoint,headers={'X-CSRF-Token':csrf}).status_code==200
        assert not client.get('/api/packing').json()['records']
        assert not client.get('/api/data').json()['tables']['Packing_Notifications']
        assert client.get(endpoint).status_code==409
        repo.mutate(lambda db:ingest(db,'101',888,'Please access the bills HERE!', ['https://docs.google.com/spreadsheets/d/remove-api/edit']))
        db=repo.snapshot()
        bill=next(b for b in db['Master_Bills'] if b.get('spreadsheet_id')=='remove-api')
        bb=next(b for b in db['Buyer_Bills'] if b['master_bill_id']==bill['id'])
        assert client.delete(f"/api/buyer-bills/{bb['id']}",headers={'X-CSRF-Token':csrf}).status_code==200
        assert not any(b['id']==bill['id'] for b in client.get('/api/data').json()['tables']['Master_Bills'])
