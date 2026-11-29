import pytest
from fastapi.testclient import TestClient
import backend.app as module
from backend.importer import SpreadsheetReader,TelegramImporter
from backend.store import Repository


@pytest.fixture
def setup(tmp_path,monkeypatch):
    repo=Repository(tmp_path,demo=True)
    reader=SpreadsheetReader(repo)
    importer=TelegramImporter(repo,reader)
    dialogs=[{'telegram_user_id':1000+n,'username':f'person{n}','display_name':f'Person {n:02}'} for n in range(15)]
    async def discover():return dialogs
    monkeypatch.setattr(importer,'discover',discover)
    monkeypatch.setattr(module,'repo',repo)
    monkeypatch.setattr(module,'reader',reader)
    monkeypatch.setattr(module,'importer',importer)
    # Remove fixtures so the first ten are actual discovered chats, not pre-registered buyers.
    repo.mutate(lambda db:db['Buyers'].clear())
    with TestClient(module.app) as client:
        token=client.post('/api/auth/login',json={'password':'demo-admin'}).json()['csrf']
        yield client,{'X-CSRF-Token':token},repo,importer


def test_discovery_lists_chats_without_creating_buyers_or_scanning(setup):
    client,headers,repo,importer=setup
    assert client.post('/api/telegram/discover',headers=headers).status_code==200
    queue=client.get('/api/sync/import-queue').json()
    assert len(queue)==15
    assert all(row['buyer_id'] is None for row in queue)
    assert repo.snapshot()['Buyers']==[]
    assert repo.jobs()==[] and importer.threads=={}
    selection=client.get('/api/sync/selection').json()
    assert selection['buyer_ids']==[f'chat:{1000+n}' for n in range(10)]


def test_only_checked_chats_become_buyers_when_import_is_clicked(setup):
    client,headers,repo,importer=setup
    client.post('/api/telegram/discover',headers=headers)
    checked=[f'chat:{1000+n}' for n in range(10) if n!=3]
    response=client.post('/api/sync/import-selected',headers=headers,json={'selection_ids':checked})
    assert response.status_code==200
    job=response.json()
    importer.threads[job['id']].join(10)
    buyers=repo.snapshot()['Buyers']
    assert {b['telegram_user_id'] for b in buyers}=={int(key.split(':')[1]) for key in checked}
    assert len(job['buyer_ids'])==9
    assert all(importer.state(b['id'])['historical_import_status']=='imported' for b in buyers)
    queue=client.get('/api/sync/import-queue').json()
    assert len(queue)==15
    assert next(row for row in queue if row['telegram_user_id']==1003)['buyer_id'] is None
    assert len(repo.jobs())==1  # no automatic next batch


def test_permanent_exclusion_survives_rediscovery_and_blocks_import(setup):
    client,headers,repo,importer=setup
    client.post('/api/telegram/discover',headers=headers)
    assert client.post('/api/sync/exclude-selected',headers=headers,json={'buyer_ids':['chat:1000']}).status_code==200
    client.post('/api/telegram/discover',headers=headers)
    next_batch=client.get('/api/sync/next-batch?size=10').json()
    assert [r['telegram_user_id'] for r in next_batch]==list(range(1001,1011))
    assert client.post('/api/sync/import-selected',headers=headers,json={'selection_ids':['chat:1000']}).status_code==409
    assert repo.snapshot()['Buyers']==[]


def test_saved_deselections_and_clear_selection_are_not_refilled(setup):
    client,headers,repo,importer=setup
    client.post('/api/telegram/discover',headers=headers)
    initial=client.get('/api/sync/selection').json()['buyer_ids']
    checked=initial[1:]
    assert client.post('/api/sync/selection',headers=headers,json={'buyer_ids':checked}).status_code==200
    assert client.get('/api/sync/selection').json()['buyer_ids']==checked
    client.post('/api/sync/selection',headers=headers,json={'buyer_ids':[]})
    assert client.get('/api/sync/selection').json()['buyer_ids']==[]
    assert not repo.jobs()


def test_invalid_or_excluded_selection_is_rejected_as_a_whole(setup):
    client,headers,repo,importer=setup
    client.post('/api/telegram/discover',headers=headers)
    response=client.post('/api/sync/import-selected',headers=headers,json={'selection_ids':['chat:1000','chat:99999']})
    assert response.status_code==409
    assert repo.snapshot()['Buyers']==[] and repo.jobs()==[]


def test_discovery_persists_contacts_in_one_batch(setup,monkeypatch):
    client,headers,repo,importer=setup
    original=repo.operational_batch
    calls=[]
    def batch(changes):
        calls.append(changes)
        return original(changes)
    monkeypatch.setattr(repo,'operational_batch',batch)
    client.post('/api/telegram/discover',headers=headers)
    assert len(calls)==1 and len(calls[0])==15
