import asyncio
import copy
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import backend.app as app_module
from backend.domain import add
from backend.importer import SpreadsheetReader, TelegramImporter
from backend.store import Repository


def message(key,text='Hello there',out=True):
    return SimpleNamespace(id=key,message=text,out=out,date=datetime(2026,11,29,tzinfo=timezone.utc),edit_date=None,entities=[])


BILL='Thank you for your order!\nStand × 2 — $24\nTotal: $24'


class FakeTelegram(TelegramImporter):
    def __init__(self,repository,reader):
        super().__init__(repository,reader)
        self.messages={}
        self.fail=set()
        self.calls=[]

    async def boundary(self,client,buyer):
        return max([m.id for m in self.messages.get(buyer['id'],[])],default=0)

    async def fetch_page(self,client,buyer,checkpoint,boundary=None):
        self.calls.append((buyer['id'],checkpoint,boundary))
        if buyer['id'] in self.fail:
            raise RuntimeError('Mock network failure')
        return [m for m in self.messages.get(buyer['id'],[]) if m.id>checkpoint and (boundary is None or m.id<=boundary)][:100]


@pytest.fixture
def system(tmp_path):
    repo=Repository(tmp_path,demo=True)
    reader=SpreadsheetReader(repo)
    return repo,reader,FakeTelegram(repo,reader)


def wait(importer,job):
    importer.threads[job['id']].join(10)
    assert not importer.threads[job['id']].is_alive()
    return importer.repository.job(job['id'])


def test_batch_defaults_stable_and_skips_imported_failed_excluded(system):
    repo,reader,importer=system
    def add_buyers(db):
        for n in range(200,225):
            add(db,'Buyers',id=str(n),telegram_user_id=n,username='user'+str(n),display_name='User '+str(n),aliases=[])
    repo.mutate(add_buyers)
    batch=importer.next_batch()
    assert len(batch)==10
    assert [b['telegram_user_id'] for b in batch]==sorted(b['telegram_user_id'] for b in batch)
    wait(importer,importer.start([b['id'] for b in batch]))
    assert not set(b['id'] for b in batch)&set(b['id'] for b in importer.next_batch())
    next_id=importer.next_batch()[0]['id']
    importer.set_buyer(next_id,excluded_from_import=True)
    assert next_id not in [b['id'] for b in importer.next_batch()]
    assert repo.operational('import_preferences','selection')['batch_size']==10


def test_all_scanned_ids_checkpointed_but_only_relevant_outgoing_saved(system):
    repo,reader,importer=system
    before=len(repo.snapshot()['Source_Messages'])
    importer.messages['101']=[message(1,BILL),message(2,'buyer photo caption',False),message(3,'See you tomorrow')]
    job=wait(importer,importer.start(['101']))
    assert job['job_status']=='completed'
    assert importer.state('101')['last_scanned_message_id']==3
    assert len(repo.snapshot()['Source_Messages'])==before+1
    assert importer.state('101')['historical_import_status']=='imported'
    assert repo.snapshot()['Buyer_Import_History'][-1]['messages_scanned']==3


def test_incremental_uses_checkpoint_and_no_change_preserves_last_new_timestamp(system):
    repo,reader,importer=system
    importer.messages['101']=[message(10,BILL),message(15,'casual')]
    wait(importer,importer.start(['101']))
    before=importer.state('101')
    initial=copy.deepcopy(repo.snapshot()['Items'])
    importer.calls.clear()
    wait(importer,importer.start(['101'],incremental=True))
    state=importer.state('101')
    assert importer.calls[0][1]==15
    assert state['last_sync_result']=='no_new_relevant_messages'
    assert state['last_new_message_imported_at']==before['last_new_message_imported_at']
    assert state['last_successful_sync_at']>=before['last_successful_sync_at']
    assert repo.snapshot()['Items']==initial
    importer.messages['101'].append(message(20,BILL))
    wait(importer,importer.start(['101'],job_type='incremental'))
    assert importer.state('101')['last_scanned_message_id']==20
    assert len(repo.snapshot()['Items'])==len(initial)+1


def test_incremental_never_imports_unapproved_or_unimported_buyers(system):
    repo,reader,importer=system
    with pytest.raises(ValueError,match='completed historical'):
        importer.start(['101'],incremental=True)
    importer.set_buyer('101',approval_status='potential')
    with pytest.raises(ValueError,match='approved'):
        importer.start(['101'])


def test_date_range_and_recent_rescan_cannot_advance_normal_cursor(system):
    repo,reader,importer=system
    importer.messages['101']=[message(4,BILL)]
    wait(importer,importer.start(['101']))
    importer.messages['101'].append(message(50,BILL))
    wait(importer,importer.start(['101'],job_type='range',start='2026-11-01',end='2026-11-30'))
    assert importer.state('101')['last_scanned_message_id']==4
    wait(importer,importer.start(['101'],incremental=True))
    assert importer.state('101')['last_scanned_message_id']==50


def test_failed_buyer_does_not_block_remaining_and_retry_only_incomplete(system):
    repo,reader,importer=system
    importer.messages={key:[message(2,BILL)] for key in ['101','102','103']}
    importer.fail={'102'}
    job=wait(importer,importer.start(['101','102','103']))
    assert job['job_status']=='completed_with_errors'
    assert job['completed_buyers']==['101','103']
    assert job['failed_buyers']==['102']
    importer.fail.clear()
    importer.calls.clear()
    retried=wait(importer,importer.control(job['id'],'retry'))
    assert retried['failed_buyers']==[]
    assert retried['job_status']=='completed'
    assert set(call[0] for call in importer.calls)=={'102'}


def test_restart_only_marks_interrupted_and_waits_for_manual_resume(system):
    repo,reader,importer=system
    repo.job('interrupted',{'id':'interrupted','job_status':'running','job_type':'historical','buyer_ids':['101'],'completed_buyers':[],'checkpoints':{'101':7}})
    fresh=FakeTelegram(repo,reader)
    fresh.recover()
    assert repo.job('interrupted')['job_status']=='interrupted'
    assert not fresh.calls and not fresh.threads
    assert fresh.state('101')['historical_import_status']=='partially_imported'


def test_reimport_preserves_manual_allocations_and_edited_sources(system):
    repo,reader,importer=system
    importer.messages['101']=[message(1,BILL)]
    wait(importer,importer.start(['101']))
    before=repo.snapshot()
    with pytest.raises(ValueError,match='Confirm'):
        importer.start(['101'],job_type='reimport')
    importer.messages['101'][0]=message(1,BILL.replace('$24','$30'))
    wait(importer,importer.start(['101'],job_type='reimport',confirmed=True))
    after=repo.snapshot()
    assert after['Items']==before['Items']
    assert after['Status_History']==before['Status_History']
    assert any(r['kind']=='changed_source' for r in after['Review_Queue'])


def test_manual_api_config_rejects_scheduling_and_discovery_never_scans(system,monkeypatch):
    repo,reader,importer=system
    monkeypatch.setattr(app_module,'repo',repo)
    monkeypatch.setattr(app_module,'reader',reader)
    monkeypatch.setattr(app_module,'importer',importer)
    with TestClient(app_module.app) as client:
        csrf=client.post('/api/auth/login',json={'password':'demo-admin'}).json()['csrf']
        headers={'X-CSRF-Token':csrf}
        config=client.get('/api/sync/config').json()
        assert config['sync_mode']=='manual_only'
        assert config['automatic_sync_enabled'] is False and config['next_scheduled_sync'] is None
        assert client.post('/api/sync/config',headers=headers,json={'automatic_sync_enabled':True}).status_code==422
        discovered=client.post('/api/telegram/discover',headers=headers).json()
        assert not importer.calls and not repo.jobs()
        key=discovered[0]['id']
        assert client.post('/api/telegram/contacts/'+key,headers=headers,json={'action':'exclude'}).status_code==200
        assert client.post('/api/telegram/discover',headers=headers).json()[0]['classification']=='excluded'
        assert client.post('/api/sync',headers=headers,json={'all_imported':True}).status_code==409


def test_sheet_reordering_and_removal_retains_item_ids(system):
    repo,reader,importer=system
    from backend.importer import ingest
    repo.mutate(lambda db:ingest(db,'101',77,'Please access the bills',['https://docs.google.com/spreadsheets/d/reordered/edit']))
    source=next(s for s in repo.snapshot()['Spreadsheet_Sources'] if s['spreadsheet_id']=='reordered')
    content={'BREAKDOWN':[['Username','Item','Qty'],['qye1dhds','Stand',2],['qye1dhds','Card',3],['qye1dhds','Card',3]]}
    reader.read=lambda *a,**k:content
    mapping={'tab':'BREAKDOWN','header_row':1,'username':0,'item':1,'quantity':2}
    reader.import_source(source['id'],mapping)
    original=[i for i in repo.snapshot()['Items'] if i.get('source_spreadsheet_id')=='reordered']
    content['BREAKDOWN']=[content['BREAKDOWN'][0],*reversed(content['BREAKDOWN'][1:])]
    reader.import_source(source['id'],mapping)
    after=[i for i in repo.snapshot()['Items'] if i.get('source_spreadsheet_id')=='reordered']
    assert {i['id'] for i in original}=={i['id'] for i in after}
    content['BREAKDOWN'].pop()
    reader.import_source(source['id'],mapping)
    assert len([i for i in repo.snapshot()['Items'] if i.get('source_spreadsheet_id')=='reordered'])==3
    assert any(r['kind']=='removed_source_row' for r in repo.snapshot()['Review_Queue'])


def test_failed_business_write_cannot_advance_checkpoint(system,monkeypatch):
    repo,reader,importer=system
    importer.messages['101']=[message(10,BILL)]
    original=repo.mutate
    def fail_chunk(operation):
        # The first mutation in a buyer scan is the message chunk.
        repo.mutate=original
        raise RuntimeError('Mock business write failure')
    repo.mutate=fail_chunk
    job=wait(importer,importer.start(['101']))
    assert job['failed_buyers']==['101']
    assert importer.state('101')['last_scanned_message_id']==0
    wait(importer,importer.control(job['id'],'retry'))
    assert importer.state('101')['last_scanned_message_id']==10


def test_pause_resume_and_cancel_are_explicit_and_serialized(system):
    import threading
    repo,reader,importer=system
    waiting=threading.Event()
    release=threading.Event()
    fetch=importer.fetch_page
    async def blocked(*args,**kwargs):
        waiting.set()
        release.wait(3)
        return await fetch(*args,**kwargs)
    importer.fetch_page=blocked
    importer.messages['101']=[message(7,BILL)]
    job=importer.start(['101','102'])
    assert waiting.wait(3)
    with pytest.raises(ValueError,match='already running'):
        importer.start(['103'])
    importer.control(job['id'],'pause')
    release.set()
    paused=wait(importer,job)
    assert paused['job_status']=='paused'
    assert not paused['completed_buyers']
    assert importer.state('101')['last_scanned_message_id']==7
    importer.fetch_page=fetch
    resumed=wait(importer,importer.control(job['id'],'resume'))
    assert resumed['completed_buyers']==['101','102']
    assert resumed['job_status']=='completed'


def test_cancelled_unprocessed_buyers_are_not_stuck_queued(system):
    repo,reader,importer=system
    repo.job('cancel-me',{'id':'cancel-me','job_status':'paused','job_type':'historical','buyer_ids':['101'],'completed_buyers':[],'checkpoints':{}})
    state=importer.state('101');state['historical_import_status']='queued'
    repo.operational('buyer_sync','101',state)
    importer.control('cancel-me','cancel')
    assert importer.state('101')['historical_import_status']=='not_imported'
    assert '101' in [b['id'] for b in importer.next_batch()]


def test_metadata_migration_is_additive_and_never_scans(system):
    from scripts.migrate_manual_sync import migrate
    repo,reader,importer=system
    before=repo.snapshot()
    assert migrate(repo)==6
    assert migrate(repo)==0
    assert repo.snapshot()==before
    assert not repo.jobs()


def test_pasted_usernames_resolve_aliases_and_skip_ineligible_buyers():
    from types import SimpleNamespace

    from backend.sync_routes import resolve_sync_usernames

    def buyer(key, username, aliases=(), **fields):
        return {'id': key, 'username': username, 'aliases': aliases, 'approval_status': 'approved',
                'excluded_from_import': False, 'telegram_user_id': key, 'historical_import_status': 'imported',
                **fields}

    buyers = [
        buyer('1', 'recent_one', ['OLD_ONE', 'shared']),
        buyer('2', 'second', ['shared'], excluded_from_import=True),
        buyer('3', 'new_buyer', historical_import_status='not_imported'),
    ]
    importer = SimpleNamespace(buyers=lambda: buyers)
    selected, skipped = resolve_sync_usernames(importer, '@RECENT_ONE, old_one\nshared second new_buyer missing')
    assert selected == {'1': 'recent_one', '3': 'new_buyer'}
    assert {row['handle']: row['reason'] for row in skipped} == {
        'shared': 'Matches multiple buyers',
        'second': 'Buyer is excluded or awaiting approval',
        'missing': 'Buyer not found',
    }


def test_billing_review_saves_batch_edits_and_reassigns_undetected_order(tmp_path):
    from uuid import uuid4

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.importer import ingest
    from backend.store import Repository
    from backend.sync_routes import create_router

    repo = Repository(tmp_path, demo=True)
    job = {'id': 'review-fixture', 'job_type': 'incremental', 'job_status': 'completed', 'buyer_ids': ['101', '102']}
    repo.job(job['id'], job)

    def seed_messages(db):
        ingest(db, '101', 22331, 'Thank you for your order!\n#CF23\nAcrylic badge × 2 — $12\nTotal: $12')
        ingest(db, '102', 22332, 'Thank you for your order!\nUnidentified charm × 2 — $12\nTotal: $12')
        for row in db['Source_Messages']:
            if row['telegram_message_id'] in (22331, 22332):
                row['billing_import_job_id'] = job['id']

    repo.mutate(seed_messages)
    app = FastAPI()
    app.include_router(create_router(repo, None, None, lambda: None))
    client = TestClient(app)
    endpoint = '/api/sync/billing-review/'+job['id']
    review = client.get(endpoint).json()
    tagged, undetected = review['orders']
    assert tagged['hashtag'] == '#CF23' and not undetected['hashtag']
    first, second = review['bills']
    item, = second['items']
    changes = {'request_id': str(uuid4()), 'edits': [
        {'action': 'hashtag', 'id': tagged['id'], 'revision': tagged['revision'], 'hashtag': '#CF23',
         'spreadsheet_url': 'https://docs.google.com/spreadsheets/d/example/edit'},
        {'action': 'hashtag', 'hashtag': '#Additional'},
        {'action': 'item', 'bill_id': second['id'], 'id': item['id'], 'revision': item['revision'],
         'name': 'Corrected charm', 'quantity': 3, 'cost': '18'},
        {'action': 'item', 'bill_id': first['id'], 'name': 'Missed item', 'quantity': 1, 'cost': '5'},
        {'action': 'delete', 'bill_id': first['id'], 'id': first['items'][0]['id'], 'revision': first['items'][0]['revision']},
        {'action': 'assign', 'bill_id': second['id'], 'revision': second['revision'],
         'hashtag': '#NewOrder', 'create': True},
    ]}
    first_save = client.put(endpoint, json=changes)
    assert first_save.status_code == 200, first_save.text
    saved = first_save.json()
    assert client.put(endpoint, json=changes).json() == saved
    assert client.get(endpoint).json() == saved
    tag_by_id = {row['id']: row for row in saved['orders']}
    result = {row['buyer_id']: row for row in saved['bills']}
    assert tag_by_id[result['102']['order_id']]['hashtag'] == '#NewOrder'
    assert any(row['hashtag'] == '#Additional' and not row['spreadsheet_url'] for row in saved['orders'])
    assert result['102']['items'][0]['quantity'] == 3
    assert result['102']['items'][0]['cost'] == 18
    assert [row['name'] for row in result['101']['items']] == ['Missed item']


def test_billing_sync_links_new_private_chat_and_scans_recent_bills(system):
    from fastapi import FastAPI

    from backend.domain import stable
    from backend.sync_routes import create_router

    repo, reader, importer = system
    buyer_id = stable('telegram-buyer', 201)
    recent = message(9002, BILL)
    recent.date = datetime.now(timezone.utc)
    importer.messages[buyer_id] = [message(9001, BILL), recent]
    app = FastAPI()
    app.include_router(create_router(repo, importer, reader, lambda: None))
    with TestClient(app) as client:
        response = client.post('/api/sync/usernames', json={'usernames': '@newbuyer @unknownbuyer'})
        assert response.status_code == 200
        result = response.json()
        assert result['buyers'] == {buyer_id: 'newbuyer'}
        assert result['skipped'] == [{'handle': 'unknownbuyer', 'reason': 'No matching private Telegram chat'}]
        wait(importer, result['job'])
        assert client.get('/api/sync/billing-review/' + result['job']['id']).status_code == 200

    state = importer.state(buyer_id)
    assert state['historical_import_status'] == 'not_imported'
    assert state['last_scanned_message_id'] == 0
    assert {row['id'] for row in repo.snapshot()['Source_Messages'] if row.get('buyer_id') == buyer_id} == {
        stable(201, 9002),
    }
