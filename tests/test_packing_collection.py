import pytest
from fastapi.testclient import TestClient

import backend.app as module
from backend.domain import get
from backend.importer import SpreadsheetReader, TelegramImporter, ingest, packing_candidates
from backend.parsing import billing_name, parse_message
from backend.bill_names import recover_bill_names
from backend.store import Repository


GREETING='Hi! Thank you so much for your order from Oshikatsu World - Caihong GO ♡(˶ᵔ ᵕ ᵔ˶)♡\nPlease access the bills HERE!'


@pytest.mark.parametrize('name',['Caihong GO','Thai Book Fair','#vinstocks286'])
def test_billing_greeting_name(name):
    message=GREETING.replace('Caihong GO',name)+'\n#otherhashtag'
    assert billing_name(message)==name
    assert parse_message(message,['https://docs.google.com/spreadsheets/d/source/edit'])['bill_name']==name


def test_greeting_name_precedes_direct_item_name():
    message=GREETING+'\nStand × 2 — $6\nTotal: $6'
    assert parse_message(message)['bill_name']=='Caihong GO'
    assert billing_name('Hi! Caihong GO - no explicit shop greeting') is None


def test_recover_old_names_keeps_hashtag_alias_and_custom_names(tmp_path):
    repo=Repository(tmp_path,demo=True)
    def prepare(db):
        ingest(db,'101',501,GREETING+'\n#caihong',['https://docs.google.com/spreadsheets/d/name-test/edit'])
        bill=next(b for b in db['Master_Bills'] if b.get('spreadsheet_id')=='name-test')
        bill['bill_name']='#caihong'
        assert recover_bill_names(db,'101')==[bill['id']]
        assert bill['bill_name']=='Caihong GO' and '#caihong' in bill['aliases']
        assert bill['id'] in packing_candidates(db,'101','#caihong')
        bill.update(bill_name='My custom order name',name_manually_edited=True)
        assert recover_bill_names(db,'101')==[]
        ingest(db,'101',501,GREETING+'\n#caihong',['https://docs.google.com/spreadsheets/d/name-test/edit'])
        assert bill['bill_name']=='My custom order name'
    repo.mutate(prepare)


@pytest.fixture
def system(tmp_path,monkeypatch):
    repo=Repository(tmp_path,demo=True)
    reader=SpreadsheetReader(repo)
    monkeypatch.setattr(module,'repo',repo)
    monkeypatch.setattr(module,'reader',reader)
    monkeypatch.setattr(module,'importer',TelegramImporter(repo,reader))
    with TestClient(module.app) as client:
        csrf=client.post('/api/auth/login',json={'password':'demo-admin'}).json()['csrf']
        yield repo,client,{'X-CSRF-Token':csrf}


def selection(repo):
    db=repo.snapshot()
    packing=next(p for p in db['Packing_Notifications'] if p['buyer_id']=='101')
    items=[i for i in db['Items'] if i['buyer_id']=='101' and i['master_bill_id']=='b1']
    return packing,items,{'item_ids':[i['id'] for i in items],'revisions':{i['id']:i['revision'] for i in items}}


def test_selected_order_received_audited_handled_idempotent_and_later_missing(system):
    repo,client,headers=system
    packing,items,body=selection(repo)
    before=repo.snapshot()
    response=client.post(f"/api/packing/{packing['id']}/receive",headers=headers,json=body)
    assert response.status_code==200
    result=response.json()
    assert result['packing']['handling_status']=='handled'
    assert result['packing']['handled_bill_ids']==['b1']
    db=repo.snapshot()
    for item in items:
        actual=get(db,'Items',item['id'])
        assert actual['allocations'].get('received')==item['ordered_quantity']
    untouched=[i for i in db['Items'] if i['id'] not in body['item_ids']]
    assert untouched==[i for i in before['Items'] if i['id'] not in body['item_ids']]
    histories=[h for h in db['Status_History'] if h.get('packing_notification_id')==packing['id']]
    assert len(histories)==len(items)
    assert all(h['collection_date']==packing['message_date'] for h in histories)
    assert not any(r['status']=='open' and r.get('source_id')==packing['id'] for r in db['Review_Queue'])
    repeated=client.post(f"/api/packing/{packing['id']}/receive",headers=headers,json=body)
    assert repeated.json()['replayed'] and repeated.json()['received_quantity']==0
    assert repo.snapshot()['Status_History']==db['Status_History']
    item=get(db,'Items',items[0]['id'])
    missing=client.post('/api/items/allocate',headers=headers,json={'item_ids':[item['id']],
        'to_status':'missing','from_status':'received','quantity':1,'notes':'Buyer reports not received',
        'revisions':{item['id']:item['revision']}})
    assert missing.status_code==200
    assert get(repo.snapshot(),'Items',item['id'])['allocations']['missing']==1
    assert any(d['item_id']==item['id'] and d['status']=='open' for d in repo.snapshot()['Discrepancies'])
    client.post(f"/api/packing/{packing['id']}/receive",headers=headers,json=body)
    assert get(repo.snapshot(),'Items',item['id'])['allocations']['missing']==1


def test_stale_or_other_buyer_selection_is_atomic(system):
    repo,client,headers=system
    packing,items,body=selection(repo)
    before=repo.snapshot()
    body['revisions'][items[-1]['id']]-=1
    assert client.post(f"/api/packing/{packing['id']}/receive",headers=headers,json=body).status_code==409
    assert repo.snapshot()==before
    other=next(i for i in before['Items'] if i['buyer_id']!='101')
    body['item_ids'].append(other['id'])
    body['revisions']={i['id']:i['revision'] for i in [*items,other]}
    assert client.post(f"/api/packing/{packing['id']}/receive",headers=headers,json=body).status_code==409
    assert repo.snapshot()==before
    assert client.post(f"/api/packing/{packing['id']}/receive",json=body).status_code==403


def test_protected_quantities_preserved_and_already_received_not_duplicated(system):
    repo,client,headers=system
    packing,items,body=selection(repo)
    def prepare(db):
        first=get(db,'Items',items[0]['id'])
        first['allocations']={'received':1,'missing':1}
    repo.mutate(prepare)
    result=client.post(f"/api/packing/{packing['id']}/receive",headers=headers,json=body).json()
    assert result['protected_quantity']==1
    assert result['received_quantity']==items[1]['ordered_quantity']
    assert get(repo.snapshot(),'Items',items[0]['id'])['allocations']=={'received':1,'missing':1}


def test_individual_item_selection_does_not_collect_other_items(system):
    repo,client,headers=system
    packing,items,body=selection(repo)
    body['item_ids']=body['item_ids'][:1]
    before=repo.snapshot()
    assert client.post(f"/api/packing/{packing['id']}/receive",headers=headers,json=body).status_code==200
    assert get(repo.snapshot(),'Items',items[1]['id'])==get(before,'Items',items[1]['id'])


def test_renaming_keeps_old_name_as_alias(system):
    repo,client,headers=system
    bill=get(repo.snapshot(),'Master_Bills','b1')
    result=client.patch('/api/bills/b1',headers=headers,json={
        'bill_name':'Thai Book Fair renamed','aliases':bill.get('aliases',[]),'hashtags':bill.get('hashtags',[]),'notes':''})
    assert result.status_code==200
    assert result.json()['name_manually_edited']
    assert bill['bill_name'] in result.json()['aliases']
    assert 'b1' in packing_candidates(repo.snapshot(),'101',bill['bill_name'])
