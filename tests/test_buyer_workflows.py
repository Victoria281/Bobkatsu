import pytest
from fastapi.testclient import TestClient
import backend.app as module
from backend.domain import add,get
from backend.importer import SpreadsheetReader,TelegramImporter,ingest
from backend.import_selection import queue,register_selected
from backend.mmu import available
from backend.store import Repository

@pytest.fixture
def system(tmp_path,monkeypatch):
    repo=Repository(tmp_path,demo=True);reader=SpreadsheetReader(repo);importer=TelegramImporter(repo,reader)
    monkeypatch.setattr(module,'repo',repo);monkeypatch.setattr(module,'reader',reader);monkeypatch.setattr(module,'importer',importer)
    with TestClient(module.app) as client:
        csrf=client.post('/api/auth/login',json={'password':'demo-admin'}).json()['csrf']
        yield repo,client,{'X-CSRF-Token':csrf},importer

def inbox(system,username='temporary_person',**values):
    _,client,headers,_=system
    response=client.post('/api/missing-inbox',headers=headers,json={'username':username,'description':'Missing badge',**values})
    assert response.status_code==200,response.text
    return response.json()

def test_refund_batch_is_atomic_replayable_and_can_split_mixed_case(system):
    repo,client,headers,_=system
    def prepare(db):
        return [add(db,'Buyer_Followups',buyer_id='101',kind='refund',status='pending',description=description,notes='Original source evidence',amount=None,item_ids=[]) for description in ['Old refund','CF23 plus older refund']]
    rows=repo.mutate(prepare)
    body={'request_id':'refund-test','entries':[{'id':rows[0]['id'],'revision':1,'status':'completed','notes':'Admin marked refunded'}, {'id':rows[1]['id'],'revision':0,'status':'pending','description':'CF23 portion still open','notes':'Old portion refunded'}]}
    before=repo.snapshot()
    assert client.post('/api/buyer-followups/batch',headers=headers,json=body).status_code==409
    assert repo.snapshot()==before
    body['entries'][1]['revision']=1
    response=client.post('/api/buyer-followups/batch',headers=headers,json=body)
    assert response.status_code==200,response.text
    assert get(repo.snapshot(),'Buyer_Followups',rows[0]['id'])['status']=='completed'
    assert get(repo.snapshot(),'Buyer_Followups',rows[1]['id'])['description']=='CF23 portion still open'
    assert get(repo.snapshot(),'Buyer_Followups',rows[0]['id'])['amount'] is None
    saved=repo.snapshot()
    assert client.post('/api/buyer-followups/batch',headers=headers,json=body).json()['replayed']
    assert repo.snapshot()==saved

def test_temp_report_photo_registration_and_existing_username_reuse(system):
    repo,client,headers,importer=system;image=repo.snapshot()['Images'][0]
    result=inbox(system,image_ids=[image['id']]);buyer=result['buyer'];report=result['report']
    assert result['created'] and buyer['temporary'] and buyer['telegram_user_id'] is None
    assert importer.state(buyer['id'])['historical_import_status']=='not_imported'
    assert any(l['entity_id']==report['id'] and l['image_id']==image['id'] for l in repo.snapshot()['Image_Links'])
    assert inbox(system,'@TEMPORARY_PERSON')['buyer']['id']==buyer['id']
    assert inbox(system,'@oldalyssa')['buyer']['id']=='101'
    assert len(repo.snapshot()['Buyers'])==7
    assert client.post('/api/imports',headers=headers,json={'buyer_ids':[buyer['id']]}).status_code in (409,422)
    assert not any(r['buyer_id']==buyer['id'] for r in queue(importer))
    with pytest.raises(ValueError,match='Discover'):
        importer.start([buyer['id']],job_type='historical')

def test_temp_attaches_to_selected_telegram_chat_and_keeps_reports(system):
    repo,client,headers,importer=system
    result=inbox(system,'futureusername');buyer=result['buyer']
    repo.operational('contacts','991',{'id':'991','telegram_user_id':991,'username':'futureusername','display_name':'Future Person','classification':'unreviewed'})
    rows=queue(importer);linked=next(r for r in rows if r['telegram_user_id']==991)
    assert linked['buyer_id']==buyer['id'] and linked['id']==buyer['id']
    assert register_selected(importer,[linked['id']])==[buyer['id']]
    actual=get(repo.snapshot(),'Buyers',buyer['id'])
    assert actual['telegram_user_id']==991 and not actual['temporary']
    assert get(repo.snapshot(),'Discrepancies',result['report']['id'])['buyer_id']==buyer['id']
    assert len([b for b in repo.snapshot()['Buyers'] if b.get('username')=='futureusername'])==1
    assert importer.state(buyer['id'])['historical_import_status']=='not_imported'
    repo.mutate(lambda db:ingest(db,buyer['id'],123,'Your bill\nNew badge × 2 — $6\nTotal: $6'))
    assert any(i['buyer_id']==buyer['id'] and i['item_name']=='New badge' for i in repo.snapshot()['Items'])
    assert get(repo.snapshot(),'Discrepancies',result['report']['id'])['buyer_id']==buyer['id']
    # A cold demo repository retains the stable identity and report after linking.
    cold=Repository(repo.directory,demo=True)
    assert get(cold.snapshot(),'Buyers',buyer['id'])['telegram_user_id']==991

def test_invalid_report_rolls_back_new_buyer_and_ambiguous_alias_requires_selection(system):
    repo,client,headers,_=system;before=repo.snapshot()
    assert client.post('/api/missing-inbox',headers=headers,json={'username':'invalid_person','description':'claim','image_ids':['missing']}).status_code==409
    assert repo.snapshot()==before
    repo.mutate(lambda db:get(db,'Buyers','102').update(aliases=['oldalyssa']))
    assert client.post('/api/missing-inbox',headers=headers,json={'username':'oldalyssa','description':'claim'}).status_code==409
    assert inbox(system,'oldalyssa',buyer_id='101')['buyer']['id']=='101'
    assert client.post('/api/missing-inbox',json={'username':'test','description':'claim'}).status_code==403

def test_merge_mistyped_temporary_buyer_preserves_photos_and_avoids_wrong_alias(system):
    repo,client,headers,importer=system;image=repo.snapshot()['Images'][0]
    result=inbox(system,'mistyped_person',image_ids=[image['id']]);source=result['buyer']['id'];report_id=result['report']['id']
    state=importer.state('101');state['historical_import_status']='imported';repo.operational('buyer_sync','101',state)
    response=client.post(f'/api/buyers/{source}/merge-temporary',headers=headers,json={'target_buyer_id':'101'})
    assert response.status_code==200,response.text
    db=repo.snapshot()
    assert get(db,'Discrepancies',report_id)['buyer_id']=='101'
    assert get(db,'Discrepancies',report_id)['original_buyer_id']==source
    assert any(l['entity_id']==report_id and l['image_id']==image['id'] for l in db['Image_Links'])
    assert 'mistyped_person' not in get(db,'Buyers','101')['aliases']
    assert get(db,'Buyers',source)['merged_into']=='101'
    assert not any(b['id']==source for b in client.get('/api/data').json()['tables']['Buyers'])
    assert not any(b['id']==source for b in importer.buyers())
    assert db['Import_Logs'][-1]['job_type']=='temporary_buyer_merge'

def test_merge_requires_imported_target_and_temporary_source(system):
    repo,client,headers,importer=system;source=inbox(system)['buyer']['id']
    assert client.post(f'/api/buyers/{source}/merge-temporary',headers=headers,json={'target_buyer_id':'101'}).status_code==409
    state=importer.state('101');state['historical_import_status']='imported';repo.operational('buyer_sync','101',state)
    assert client.post('/api/buyers/102/merge-temporary',headers=headers,json={'target_buyer_id':'101'}).status_code==409

def test_mail_order_whole_reference_holds_items_and_reports_until_closed(system):
    repo,client,headers,_=system
    repo.mutate(lambda db:get(db,'Master_Bills','b1')['hashtags'].append('#CF23'))
    before=repo.snapshot();item=next(i for i in before['Items'] if i['buyer_id']=='101' and i['master_bill_id']=='b1')
    assert available(before,item)>0
    report=client.post('/api/buyers/101/missing-reports',headers=headers,json={'item_id':item['id']}).json()
    response=client.post('/api/buyer-followups',headers=headers,json={'buyer_id':'101','kind':'mail_order','reference':'CF23','description':'Change to mail order','whole_order':True})
    assert response.status_code==200,response.text
    followup=response.json()
    assert followup['master_bill_id']=='b1'
    assert available(repo.snapshot(),item)==0
    assert repo.snapshot()['Items']==before['Items']
    batch=client.post('/api/mmu/batches',headers=headers,json={'name':'Next MMU','buyers_text':'qye1dhds'}).json()
    entry=next(e for e in repo.snapshot()['MMU_Buyers'] if e['batch_id']==batch['id'])
    assert client.post('/api/mmu/entries/'+entry['id']+'/pack',headers=headers,json={'revision':entry['revision'],'report_ids':[report['id']]}).status_code==409
    edit={'revision':followup['revision'],'status':'completed','notes':'Mailing arranged','tracking_number':'TEST123'}
    assert client.patch('/api/buyer-followups/'+followup['id'],headers=headers,json=edit).status_code==200
    assert available(repo.snapshot(),item)>0
    assert client.patch('/api/buyer-followups/'+followup['id'],headers=headers,json=edit).status_code==409

def test_refund_typed_or_selected_item_scope_and_no_financial_or_quantity_mutation(system):
    repo,client,headers,_=system;before=repo.snapshot()
    typed=client.post('/api/buyer-followups',headers=headers,json={'username':'refund_unknown','kind':'refund','description':'Old CF23 badge','amount':4.5})
    assert typed.status_code==200 and typed.json()['status']=='pending'
    item=next(i for i in before['Items'] if i['buyer_id']=='101')
    selected=client.post('/api/buyer-followups',headers=headers,json={'buyer_id':'101','kind':'refund','item_ids':[item['id']]})
    assert selected.status_code==200
    assert available(repo.snapshot(),item)==0
    assert client.post('/api/buyer-followups',headers=headers,json={'buyer_id':'102','kind':'refund','item_ids':[item['id']]}).status_code==409
    assert repo.snapshot()['Items']==before['Items'] and repo.snapshot()['Refunds']==before['Refunds']


def test_identified_items_create_atomic_reports_with_each_items_own_hashtag(system):
    repo,client,headers,_=system;db=repo.snapshot()
    items=[next(i for i in db['Items'] if i['buyer_id']=='101' and i['master_bill_id']==bill) for bill in ['b1','b2']]
    image_id=db['Images'][0]['id']
    result=client.post('/api/missing-inbox',headers=headers,json={'username':'qye1dhds','item_ids':[i['id'] for i in items],
        'reference':'Uncertain reference','description':'Buyer says both are missing','image_ids':[image_id]} )
    assert result.status_code==200,result.text
    reports=result.json()['reports']
    assert len(reports)==2
    assert {r['reference'] for r in reports}=={'#thaibookfair','#vinvinstocks'}
    assert {r['item_id'] for r in reports}=={i['id'] for i in items}
    assert all(r['reported_reference']=='Uncertain reference' for r in reports)
    assert all(any(l['entity_id']==r['id'] and l['image_id']==image_id for l in repo.snapshot()['Image_Links']) for r in reports)
    assert repo.snapshot()['Items']==db['Items']


def test_multi_item_reports_reject_foreign_items_without_partial_writes(system):
    repo,client,headers,_=system;before=repo.snapshot()
    mine=next(i for i in before['Items'] if i['buyer_id']=='101')
    other=next(i for i in before['Items'] if i['buyer_id']=='102')
    response=client.post('/api/missing-inbox',headers=headers,json={'username':'qye1dhds','item_ids':[mine['id'],other['id']]})
    assert response.status_code==409 and repo.snapshot()==before
    response=client.post('/api/missing-inbox',headers=headers,json={'username':'another_temporary','item_ids':[mine['id']]})
    assert response.status_code==409 and repo.snapshot()==before


def test_buyer_specific_report_supports_multiple_and_deduplicates_item_ids(system):
    repo,client,headers,_=system;before=repo.snapshot()
    item=next(i for i in before['Items'] if i['buyer_id']=='101')
    response=client.post('/api/buyers/101/missing-reports',headers=headers,json={'item_ids':[item['id'],item['id']]})
    assert response.status_code==200 and response.json()['count']==1
    assert response.json()['reports'][0]['description']==item['item_name']
    assert client.post('/api/buyers/101/missing-reports',headers=headers,json={'item_id':item['id'],'item_ids':[item['id']]}).status_code==409
