import pytest
from fastapi.testclient import TestClient
import backend.app as module
from backend.domain import get
from backend.importer import SpreadsheetReader,TelegramImporter
from backend.store import Repository

@pytest.fixture
def system(tmp_path,monkeypatch):
    repo=Repository(tmp_path,demo=True);reader=SpreadsheetReader(repo)
    monkeypatch.setattr(module,'repo',repo);monkeypatch.setattr(module,'reader',reader);monkeypatch.setattr(module,'importer',TelegramImporter(repo,reader))
    with TestClient(module.app) as client:
        csrf=client.post('/api/auth/login',json={'password':'demo-admin'}).json()['csrf']
        yield repo,client,{'X-CSRF-Token':csrf}

def test_relink_preserves_original_text_photo_and_missing_received_claim(system):
    repo,client,h=system;db=repo.snapshot();item=next(i for i in db['Items'] if i['buyer_id']=='101');image=db['Images'][0]
    created=client.post('/api/missing-inbox',headers=h,json={'buyer_id':'101','username':'qye1dhds','description':'Original buyer-only claim','quantity':1,'image_ids':[image['id']]}).json()['report']
    result=client.patch('/api/missing-reports/'+created['id'],headers=h,json={'item_id':item['id'],'quantity':1,'reference':'#CF23'});assert result.status_code==200,result.text
    r=result.json();assert r['original_report']['description']=='Original buyer-only claim' and r['description']=='Original buyer-only claim'
    assert r['item_id']==item['id'] and r['link_history'][0]['changed_by']=='admin'
    assert len([l for l in repo.snapshot()['Image_Links'] if l['entity_id']==r['id']])==1
    assert get(repo.snapshot(),'Items',item['id'])==item
    clear=client.patch('/api/missing-reports/'+r['id'],headers=h,json={'item_id':None,'master_bill_id':None,'reference':'Buyer-only claim'})
    assert clear.status_code==200 and clear.json()['item_id'] is None and clear.json()['master_bill_id'] is None

def test_planned_mail_order_quantity_and_dispatch_are_separate_from_fulfilment(system):
    repo,client,h=system;item=next(i for i in repo.snapshot()['Items'] if i['buyer_id']=='101')
    result=client.post('/api/buyer-followups',headers=h,json={'buyer_id':'101','kind':'mail_order','item_ids':[item['id']],'item_quantities':[{'item_id':item['id'],'quantity':1}],'description':'Unsecured CF23 replacement','reference':'#CF23'})
    assert result.status_code==200,result.text
    f=result.json();assert f['dispatch_status']=='planned'
    changed=client.patch('/api/buyer-followups/'+f['id'],headers=h,json={'revision':f['revision'],'status':'in_progress','notes':'Tracking provided','tracking_number':'TEST-TRACKING','dispatch_status':'dispatched'})
    assert changed.status_code==200 and changed.json()['dispatched_at']
    assert get(repo.snapshot(),'Items',item['id'])==item
    assert client.post('/api/buyer-followups',headers=h,json={'buyer_id':'101','kind':'refund','item_ids':[item['id']],'item_quantities':[{'item_id':item['id'],'quantity':'one'}],'description':'Invalid'}).status_code==422

def test_revision_checks_and_assumption_api_do_not_reapply_committed_quantities(system):
    repo,client,h=system;i=next(i for i in repo.snapshot()['Items'] if i['buyer_id']=='101' and i['allocations'].get('pending',0)>=2)
    entries=[{'buyer_id':'101','reason':'Fixture explicit unconfirmed C','source_ids':[],'selections':[{'item_id':i['id'],'quantity':1}]}]
    before=repo.snapshot();p=client.post('/api/receipt-assumptions/preview',headers=h,json={'entries':entries}).json();assert repo.snapshot()==before
    staged=client.post('/api/receipt-assumptions/import',headers=h,json={'entries':entries,'token':p['token'],'selected_ids':[p['rows'][0]['id']]});assert staged.status_code==200
    a=staged.json()[0]
    assert client.post('/api/items/allocate',headers=h,json={'item_ids':[i['id']],'from_status':'assumed_received','to_status':'received'}).status_code==409
    decision=client.post('/api/receipt-assumptions/'+a['id']+'/decide',headers=h,json={'revision':a['revision'],'confirm':True,'selections':[{'item_id':i['id'],'quantity':1}]});assert decision.status_code==200
    assert decision.json()['decisions'][0]['confirmed_by']=='admin'
    current=repo.snapshot();again=client.post('/api/receipt-assumptions/preview',headers=h,json={'entries':entries}).json();assert again['rows'][0]['status']=='duplicate'
    assert client.post('/api/receipt-assumptions/import',headers=h,json={'entries':entries,'token':again['token'],'selected_ids':[a['id']]}).json()==[]
    assert repo.snapshot()==current
    assert client.patch('/api/items/'+i['id']+'/availability',headers=h,json={'revision':0,'arrived_quantity':0,'secured_quantity':0}).status_code==409
