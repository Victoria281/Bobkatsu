import pytest
from fastapi.testclient import TestClient
import backend.app as module
from backend.domain import add,get
from backend.importer import SpreadsheetReader,TelegramImporter,ingest
from backend.store import Repository


@pytest.fixture
def system(tmp_path,monkeypatch):
    repo=Repository(tmp_path,demo=True)
    def prepare(db):
        for buyer in ['101','102']:
            ingest(db,buyer,920,'Please access the bills HERE!', ['https://docs.google.com/spreadsheets/d/old-empty/edit'])
        bill=next(b for b in db['Master_Bills'] if b.get('spreadsheet_id')=='old-empty')
        bill['bill_name']='Old order without details'
    repo.mutate(prepare)
    reader=SpreadsheetReader(repo)
    monkeypatch.setattr(module,'repo',repo)
    monkeypatch.setattr(module,'reader',reader)
    monkeypatch.setattr(module,'importer',TelegramImporter(repo,reader))
    with TestClient(module.app) as client:
        csrf=client.post('/api/auth/login',json={'password':'demo-admin'}).json()['csrf']
        db=repo.snapshot()
        packing=next(p for p in db['Packing_Notifications'] if p['buyer_id']=='101')
        bill=next(b for b in db['Master_Bills'] if b.get('spreadsheet_id')=='old-empty')
        yield repo,client,{'X-CSRF-Token':csrf},packing,bill


def test_force_collected_without_items_is_scoped_audited_and_idempotent(system):
    repo,client,headers,packing,bill=system
    before=repo.snapshot()
    body={'unitemized_bill_ids':[bill['id']]}
    response=client.post(f"/api/packing/{packing['id']}/receive",headers=headers,json=body)
    assert response.status_code==200
    result=response.json()
    assert result['packing']['handling_status']=='handled'
    assert result['packing']['unitemized_bill_ids']==[bill['id']]
    assert result['received_quantity']==0
    db=repo.snapshot()
    assert db['Items']==before['Items'] and db['Status_History']==before['Status_History']
    mine=next(b for b in db['Buyer_Bills'] if b['master_bill_id']==bill['id'] and b['buyer_id']=='101')
    other=next(b for b in db['Buyer_Bills'] if b['master_bill_id']==bill['id'] and b['buyer_id']=='102')
    assert mine['collection_status']=='collected' and mine['collected_on']==packing['message_date']
    assert not other.get('collection_status')
    assert db['Import_Logs'][-1]['job_type']=='manual_order_collection'
    assert db['Import_Logs'][-1]['quantity'] is None
    assert client.post(f"/api/packing/{packing['id']}/receive",headers=headers,json=body).json()['replayed']
    assert repo.snapshot()==db
    stored=client.get('/api/data').json()['tables']
    assert get(stored,'Buyer_Bills',mine['id'])['collection_status']=='collected'


def test_cannot_force_unknown_other_buyer_or_itemized_orders(system):
    repo,client,headers,packing,bill=system
    before=repo.snapshot()
    for selected in ['missing','b1']:
        result=client.post(f"/api/packing/{packing['id']}/receive",headers=headers,json={'unitemized_bill_ids':[selected]})
        assert result.status_code==409
        assert repo.snapshot()==before
    def other_order(db):
        add(db,'Master_Bills',id='other-only',bill_name='Other buyer')
        add(db,'Buyer_Bills',master_bill_id='other-only',buyer_id='102')
    repo.mutate(other_order)
    before=repo.snapshot()
    assert client.post(f"/api/packing/{packing['id']}/receive",headers=headers,json={'unitemized_bill_ids':['other-only']}).status_code==409
    assert repo.snapshot()==before


def test_mixed_item_and_old_order_collection(system):
    repo,client,headers,packing,bill=system
    db=repo.snapshot()
    item=next(i for i in db['Items'] if i['buyer_id']=='101' and i['allocations'].get('pending',0))
    body={'item_ids':[item['id']],'revisions':{item['id']:item['revision']},'unitemized_bill_ids':[bill['id']]}
    result=client.post(f"/api/packing/{packing['id']}/receive",headers=headers,json=body)
    assert result.status_code==200
    assert result.json()['received_quantity']>0
    assert set(result.json()['packing']['handled_bill_ids'])=={bill['id'],item['master_bill_id']}
    assert len(repo.snapshot()['Items'])==len(db['Items'])


def test_new_items_after_selection_requires_refresh(system):
    repo,client,headers,packing,bill=system
    repo.mutate(lambda db:add(db,'Items',buyer_id='101',master_bill_id=bill['id'],buyer_bill_id='legacy',item_name='Now extracted',ordered_quantity=1,allocations={'pending':1}))
    before=repo.snapshot()
    result=client.post(f"/api/packing/{packing['id']}/receive",headers=headers,json={'unitemized_bill_ids':[bill['id']]})
    assert result.status_code==409 and 'now has items' in result.json()['detail']
    assert repo.snapshot()==before
