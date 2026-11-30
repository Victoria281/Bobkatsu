import asyncio
import hashlib
import json
from unittest.mock import AsyncMock
import pytest
from fastapi.testclient import TestClient
import backend.app as module
from backend.domain import add,get,stable
from backend.importer import SpreadsheetReader,TelegramImporter,ingest
from backend.parsing import parse_message
from backend.store import Repository

BILL='Hi! Thank you so much for your order from Oshikatsu World - Old GO ♡(˶ᵔ ᵕ ᵔ˶)♡\nPlease access the bills HERE!\nPayNow within 24 hours. A packing message will follow later. We will be packing your items after payment.'

@pytest.mark.parametrize('message',[BILL,'Billing message:\nWe will be packing your items after payment.\nTotal payable: $20','Your billing update will follow. We will be packing your items soon.'])
def test_billing_context_never_becomes_a_packing_notification(message):
    assert parse_message(message)['kind']!='packing'

def test_real_packing_notice_may_mention_billing():
    parsed=parse_message('This is a packing message from Oshikatsu World! We will be packing the following items for you tomorrow.\n#vinth\nPlease refer to your billing for item details.')
    assert parsed['kind']=='packing'

@pytest.fixture
def system(tmp_path,monkeypatch):
    repo=Repository(tmp_path,demo=True);reader=SpreadsheetReader(repo);importer=TelegramImporter(repo,reader)
    monkeypatch.setattr(module,'repo',repo);monkeypatch.setattr(module,'reader',reader);monkeypatch.setattr(module,'importer',importer)
    with TestClient(module.app) as client:
        csrf=client.post('/api/auth/login',json={'password':'demo-admin'}).json()['csrf']
        yield repo,client,{'X-CSRF-Token':csrf},importer

def stage(row,kind='delete_packing',**kwargs):
    return {'kind':kind,'id':row['id'],'revision':row['revision'],**kwargs}

def test_multi_buyer_batch_is_atomic_and_idempotent(system):
    repo,client,headers,_=system
    other=repo.mutate(lambda db:add(db,'Packing_Notifications',buyer_id='102',original_message='False detection'))
    mine=next(r for r in repo.snapshot()['Packing_Notifications'] if r['buyer_id']=='101')
    entries=[{'buyer_id':'101','request_id':'first','actions':[stage(mine)]},
             {'buyer_id':'102','request_id':'second','actions':[{**stage(other),'revision':0}]}]
    before=repo.snapshot()
    assert client.post('/api/buyer-record-edits/batch',headers=headers,json={'entries':entries}).status_code==409
    assert repo.snapshot()==before
    entries[1]['actions']=[stage(other)]
    response=client.post('/api/buyer-record-edits/batch',headers=headers,json={'entries':entries})
    assert response.status_code==200,response.text
    assert all(row.get('dismissed') for row in repo.snapshot()['Packing_Notifications'])
    saved=repo.snapshot()
    assert all(r['replayed'] for r in client.post('/api/buyer-record-edits/batch',headers=headers,json={'entries':entries}).json())
    assert repo.snapshot()==saved

def test_excluded_cf_review_stays_open_without_undoing_other_receipts(system):
    repo,client,headers,_=system
    def prepare(db):
        p=next(p for p in db['Packing_Notifications'] if p['buyer_id']=='101')
        p.update(original_message='Will be packing: CF23 and old stock',handling_status='handled',handled_item_ids=['item'],received_quantity=2,receipt_history_ids=['history'])
        add(db,'Packing_Links',id='cf-link',packing_notification_id=p['id'],original_reference='#CF23')
        add(db,'Packing_Links',id='stock-link',packing_notification_id=p['id'],original_reference='#old')
        for source in ['cf-link','stock-link']:
            add(db,'Review_Queue',source_id=source,kind='packing',status='resolved',resolution='Orders explicitly selected and collection confirmed',resolved_at='today')
        return p
    p=repo.mutate(prepare);before=repo.snapshot()
    response=client.post('/api/buyer-record-edits/batch',headers=headers,json={'entries':[{'buyer_id':'101','request_id':'keep-cf','actions':[stage(p,'keep_cf_open')]}]})
    assert response.status_code==200,response.text
    after=repo.snapshot()
    assert after['Items']==before['Items'] and after['Status_History']==before['Status_History']
    updated=get(after,'Packing_Notifications',p['id'])
    assert updated['handling_status'] is None and updated['received_quantity']==2 and updated['receipt_history_ids']==['history']
    assert next(r for r in after['Review_Queue'] if r.get('source_id')=='cf-link')['status']=='open'
    assert next(r for r in after['Review_Queue'] if r.get('source_id')=='stock-link')['status']=='resolved'

def test_bulk_deletion_one_mutation_and_replay_is_safe(system):
    repo,client,headers,_=system
    repo.mutate(lambda db:[add(db,'Packing_Notifications',buyer_id='101',original_message='False detected message '+str(i),message_date='2026-01-01') for i in range(4)])
    db=repo.snapshot();rows=[r for r in db['Packing_Notifications'] if r['buyer_id']=='101']
    body={'request_id':'bulk-test','actions':[stage(r) for r in rows]}
    response=client.post('/api/buyers/101/record-edits',headers=headers,json=body)
    assert response.status_code==200,response.text
    assert response.json()['applied']==len(rows)
    assert not client.get('/api/data').json()['tables']['Packing_Notifications']
    assert repo.snapshot()['Items']==db['Items']
    after=repo.snapshot()
    assert client.post('/api/buyers/101/record-edits',headers=headers,json=body).json()['replayed']
    assert repo.snapshot()==after

def test_stale_or_foreign_batch_rolls_back_every_action(system):
    repo,client,headers,_=system
    other=repo.mutate(lambda db:add(db,'Packing_Notifications',buyer_id='102',original_message='Other buyer'))
    db=repo.snapshot();mine=next(r for r in db['Packing_Notifications'] if r['buyer_id']=='101')
    for action in [stage(other),{**stage(mine),'revision':0}]:
        body={'request_id':str(action),'actions':[stage(mine),action]}
        assert client.post('/api/buyers/101/record-edits',headers=headers,json=body).status_code==409
        assert repo.snapshot()==db
    assert client.post('/api/buyers/101/record-edits',json={'request_id':'auth','actions':[stage(mine)]}).status_code==403

def test_collection_and_review_saved_together_do_not_change_sync_cursor(system):
    repo,client,headers,importer=system
    repo.mutate(lambda db:get(db,'Buyers','101').update(last_scanned_message_id=88))
    before=repo.snapshot();p=before['Packing_Notifications'][0]
    item=next(i for i in before['Items'] if i['buyer_id']=='101' and i['allocations'].get('pending',0))
    body={'request_id':'collect-review','actions':[stage(p,'collect',item_ids=[item['id']],item_revisions={item['id']:item['revision']})],
        'mark_reviewed':True,'expected_checkpoint':88}
    response=client.post('/api/buyers/101/record-edits',headers=headers,json=body)
    assert response.status_code==200,response.text
    db=repo.snapshot();buyer=get(db,'Buyers','101')
    assert buyer['read_through_at'] and buyer['reviewed_through_message_id']==88 and not buyer['needs_review']
    assert buyer['last_scanned_message_id']==88
    assert get(db,'Packing_Notifications',p['id'])['handling_status']=='handled'
    assert get(db,'Items',item['id'])['allocations'].get('received',0)>0
    repo.mutate(lambda db:ingest(db,'101',89,'Your bill\nNew badge × 1 — $3\nTotal: $3'))
    assert get(repo.snapshot(),'Buyers','101')['needs_review']
    assert get(repo.snapshot(),'Buyers','101')['read_through_at']==buyer['read_through_at']

def test_review_rejects_new_unseen_records_and_retains_all_changes(system):
    repo,client,headers,_=system
    repo.mutate(lambda db:ingest(db,'101',90,'Your bill\nBadge × 1 — $3\nTotal: $3'))
    before=repo.snapshot();p=before['Packing_Notifications'][0]
    body={'request_id':'stale-review','actions':[stage(p)],'mark_reviewed':True,'expected_checkpoint':0,'expected_review_generation':0}
    assert client.post('/api/buyers/101/record-edits',headers=headers,json=body).status_code==409
    assert repo.snapshot()==before

def test_reclassifies_old_false_packing_as_bill_without_ignoring_its_source(system):
    repo,client,headers,_=system
    def old_detection(db):
        source_id=stable(101,901)
        source=add(db,'Source_Messages',id=source_id,buyer_id='101',telegram_chat_id=101,telegram_message_id=901,
            original_message=BILL,extracted_links=[],message_type='packing',message_date='2026-01-01',fingerprint=hashlib.sha256(json.dumps([BILL,[]],ensure_ascii=False).encode()).hexdigest())
        return add(db,'Packing_Notifications',buyer_id='101',source_message_id=source['id'],original_message=BILL,message_date='2026-01-01')
    p=repo.mutate(old_detection)
    result=client.post('/api/buyers/101/record-edits',headers=headers,json={'request_id':'move','actions':[stage(p,'reclassify_billing')]})
    assert result.status_code==200,result.text
    db=repo.snapshot();source=get(db,'Source_Messages',p['source_message_id'])
    assert source['message_type']=='billing' and not source.get('ignored')
    assert any(b['source_message_id']==source['id'] for b in db['Buyer_Bills'])
    assert get(db,'Packing_Notifications',p['id'])['reclassified_to']=='billing'
    assert repo.mutate(lambda db:ingest(db,'101',901,BILL))=='duplicate'

def test_normal_telegram_page_reads_only_ids_after_checkpoint(system):
    repo,_,_,importer=system
    client=type('Client',(),{})();client.get_messages=AsyncMock(return_value=[])
    buyer=get(repo.snapshot(),'Buyers','101')
    repo.demo=False
    try:
        asyncio.run(importer.fetch_page(client,buyer,321,boundary=400))
    finally:
        repo.demo=True
    assert client.get_messages.call_args.kwargs=={'min_id':321,'max_id':401,'limit':100,'reverse':True}


def test_bulk_billing_deletion_protects_purchased_items(system):
    repo, client, headers, _ = system
    repo.mutate(lambda db: [ingest(db, '101', message_id, BILL.replace('Old GO', name))
                            for message_id, name in [(901, 'First GO'), (902, 'Second GO')]])
    before = repo.snapshot()
    source_ids = {stable(101, message_id) for message_id in (901, 902)}
    removable = [bill for bill in before['Buyer_Bills'] if bill['source_message_id'] in source_ids]
    assert len(removable) == 2
    protected = get(before, 'Buyer_Bills', before['Items'][0]['buyer_bill_id'])
    actions = [stage(bill, 'delete_billing') for bill in removable]
    endpoint = '/api/buyers/101/record-edits'
    response = client.post(endpoint, headers=headers, json={
        'request_id': 'blocked-billing', 'actions': [*actions, stage(protected, 'delete_billing')],
    })
    assert response.status_code == 409
    assert repo.snapshot() == before
    response = client.post(endpoint, headers=headers, json={'request_id': 'bulk-billing', 'actions': actions})
    assert response.status_code == 200, response.text
    after = repo.snapshot()
    assert after['Items'] == before['Items']
    assert all(get(after, 'Buyer_Bills', bill['id'])['dismissed'] for bill in removable)
    assert all(get(after, 'Source_Messages', source_id)['ignored'] for source_id in source_ids)
