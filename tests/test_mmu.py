import copy
import pytest
from fastapi.testclient import TestClient
import backend.app as module
from backend.domain import add,get
from backend.importer import SpreadsheetReader,TelegramImporter
from backend.mmu import INTRO
from backend.store import Repository

@pytest.fixture
def system(tmp_path,monkeypatch):
    repo=Repository(tmp_path,demo=True);reader=SpreadsheetReader(repo)
    monkeypatch.setattr(module,'repo',repo);monkeypatch.setattr(module,'reader',reader);monkeypatch.setattr(module,'importer',TelegramImporter(repo,reader))
    with TestClient(module.app) as client:
        csrf=client.post('/api/auth/login',json={'password':'demo-admin'}).json()['csrf']
        yield repo,client,{'X-CSRF-Token':csrf}

def batch(system,text='@qye1dhds\nJasmine Lim'):
    repo,client,headers=system
    result=client.post('/api/mmu/batches',headers=headers,json={'name':'December MMU','buyers_text':text})
    assert result.status_code==200
    return [e for e in repo.snapshot()['MMU_Buyers'] if e['batch_id']==result.json()['id']]

def test_roster_exact_matching_alias_dedup_and_ambiguity(system):
    repo,client,headers=system
    rows=batch(system,'@oldalyssa\nAlyssa Tan\n@moonlit.j\nDoes not exist')
    assert [e['buyer_id'] for e in rows]==['101','102',None]
    assert rows[-1]['status']=='unmatched'
    assert client.post('/api/mmu/entries/'+rows[-1]['id']+'/match',headers=headers,json={'buyer_id':'101'}).status_code==409
    assert client.post('/api/mmu/entries/'+rows[-1]['id']+'/match',headers=headers,json={'buyer_id':'103'}).status_code==200
    repo.mutate(lambda db:get(db,'Buyers','104').update(display_name='Alyssa Tan'))
    ambiguous=batch(system,'Alyssa Tan')[0]
    assert ambiguous['status']=='unmatched' and set(ambiguous['candidate_buyer_ids'])=={'101','104'}

def payload(entry,items):
    return {'revision':entry['revision'],'selections':[{'item_id':i['id'],'quantity':q,'revision':i['revision']} for i,q in items],'report_ids':[],'unitemized_bill_ids':[]}

def test_partial_message_draft_and_pack_persist_without_receiving(system):
    repo,client,headers=system;entry=batch(system)[0]
    before=repo.snapshot();item=next(i for i in before['Items'] if i['buyer_id']=='101' and i['master_bill_id']=='b1' and i['allocations'].get('pending',0))
    body=payload(entry,[(item,1)])
    preview=client.post('/api/mmu/entries/'+entry['id']+'/preview',headers=headers,json=body)
    assert preview.status_code==200
    message=preview.json()['message']
    assert message.startswith(INTRO) and '#thaibookfair (partial)' in message and item['item_name']+' / ' in message and '× 1' in message
    assert repo.snapshot()==before
    saved=client.post('/api/mmu/entries/'+entry['id']+'/draft',headers=headers,json=body)
    assert saved.status_code==200 and saved.json()['status']=='ready'
    body['revision']=saved.json()['revision']
    result=client.post('/api/mmu/entries/'+entry['id']+'/pack',headers=headers,json=body)
    assert result.status_code==200 and result.json()['status']=='packed'
    after=repo.snapshot();actual=get(after,'Items',item['id'])
    assert actual['allocations'].get('received',0)==item['allocations'].get('received',0)
    assert actual['allocations']['packed']==item['allocations'].get('packed',0)+1
    other=next(e for e in after['MMU_Buyers'] if e['buyer_id']=='102')
    assert other['status']=='ready'
    assert result.json()['message']==message
    repeated=client.post('/api/mmu/entries/'+entry['id']+'/pack',headers=headers,json=body)
    assert repeated.status_code==200 and repo.snapshot()==after
    assert client.post('/api/mmu/entries/'+entry['id']+'/pack',headers=headers,json={**body,'selections':[]}).status_code==409
    # Packed quantities are reserved in another MMU, while remaining pending units may be selected.
    second=batch(system,'@qye1dhds')[0]
    current=get(repo.snapshot(),'Items',item['id'])
    unavailable=payload(second,[(current,2)])
    assert client.post('/api/mmu/entries/'+second['id']+'/pack',headers=headers,json=unavailable).status_code==409

def test_full_order_message_is_a_single_heading(system):
    repo,client,headers=system;entry=batch(system)[0]
    repo.mutate(lambda db:[i.update(allocations={'pending':i['ordered_quantity']}) for i in db['Items'] if i['buyer_id']=='101' and i['master_bill_id']=='b1'])
    items=[i for i in repo.snapshot()['Items'] if i['buyer_id']=='101' and i['master_bill_id']=='b1']
    body=payload(entry,[(i,sum(i['allocations'].get(s,0) for s in ['pending','packing_announced','packed','waiting_for_mailing'])) for i in items])
    message=client.post('/api/mmu/entries/'+entry['id']+'/preview',headers=headers,json=body).json()['message']
    assert message==INTRO+'\n\n#thaibookfair'

def test_foreign_stale_or_excessive_selections_are_atomic(system):
    repo,client,headers=system;entry=batch(system)[0];before=repo.snapshot()
    mine=next(i for i in before['Items'] if i['buyer_id']=='101' and i['allocations'].get('pending',0))
    other=next(i for i in before['Items'] if i['buyer_id']=='102')
    for values in [[(other,1)],[(mine,999)]]:
        assert client.post('/api/mmu/entries/'+entry['id']+'/pack',headers=headers,json=payload(entry,values)).status_code==409
        assert repo.snapshot()==before
    stale=payload(entry,[(mine,1)]);stale['selections'][0]['revision']=0
    assert client.post('/api/mmu/entries/'+entry['id']+'/pack',headers=headers,json=stale).status_code==409
    assert repo.snapshot()==before
    assert client.post('/api/mmu/entries/'+entry['id']+'/pack',json=payload(entry,[(mine,1)])).status_code==403

@pytest.mark.parametrize('reference',['thaibookfair','#thaibookfair','Thai Book Fair'])
def test_missing_report_reference_photo_and_priority(system,reference):
    repo,client,headers=system;before=repo.snapshot()
    image=before['Images'][0]
    response=client.post('/api/buyers/101/missing-reports',headers=headers,json={'reference':reference,'description':'Badge never received','quantity':1,'priority':'urgent','image_ids':[image['id']]})
    assert response.status_code==200
    report=response.json();assert report['master_bill_id']=='b1' and report['status']=='open'
    assert repo.snapshot()['Items']==before['Items']
    assert any(l['entity_id']==report['id'] and l['image_id']==image['id'] for l in repo.snapshot()['Image_Links'])
    entry=batch(system)[0];body=payload(entry,[]);body['report_ids']=[report['id']]
    assert client.post('/api/mmu/entries/'+entry['id']+'/pack',headers=headers,json=body).status_code==409
    assert client.patch('/api/missing-reports/'+report['id'],headers=headers,json={'arrived_quantity':1,'secured_quantity':1}).status_code==200
    assert client.post('/api/mmu/entries/'+entry['id']+'/pack',headers=headers,json=body).status_code==200
    assert get(repo.snapshot(),'Discrepancies',report['id'])['status']=='packed'
    assert get(repo.snapshot(),'MMU_Buyers',entry['id'])['message'].endswith('#thaibookfair (missing item)\n  - Badge never received × 1')
    assert repo.snapshot()['Items']==before['Items']
    assert client.patch('/api/missing-reports/'+report['id'],headers=headers,json={'status':'open','priority':'informed'}).status_code==200

def test_free_text_and_existing_item_reports(system):
    repo,client,headers=system
    result=client.post('/api/buyers/101/missing-reports',headers=headers,json={'description':'Unknown old keychain','priority':'informed'})
    assert result.status_code==200 and result.json()['master_bill_id'] is None
    item=next(i for i in repo.snapshot()['Items'] if i['buyer_id']=='101')
    known=client.post('/api/buyers/101/missing-reports',headers=headers,json={'item_id':item['id']})
    assert known.status_code==200 and known.json()['master_bill_id']==item['master_bill_id']
    assert client.post('/api/buyers/102/missing-reports',headers=headers,json={'item_id':item['id']}).status_code==409
    before=repo.snapshot()
    assert client.post('/api/buyers/101/missing-reports',headers=headers,json={'reference':'old','image_ids':['bad-image']}).status_code==409
    assert repo.snapshot()==before

def test_old_order_packing_does_not_mark_collected(system):
    repo,client,headers=system
    def prepare(db):
        add(db,'Master_Bills',id='old-empty',bill_name='Old shipment',hashtags=[])
        add(db,'Buyer_Bills',id='old-bb',buyer_id='101',master_bill_id='old-empty',arrival_confirmed=True,secured_confirmed=True)
    repo.mutate(prepare)
    entry=batch(system)[0];body=payload(entry,[]);body['unitemized_bill_ids']=['old-empty']
    assert client.post('/api/mmu/entries/'+entry['id']+'/pack',headers=headers,json=body).status_code==200
    assert not get(repo.snapshot(),'Buyer_Bills','old-bb').get('collection_status')
    second=batch(system,'@qye1dhds')[0];body=payload(second,[]);body['unitemized_bill_ids']=['old-empty']
    assert client.post('/api/mmu/entries/'+second['id']+'/pack',headers=headers,json=body).status_code==409
