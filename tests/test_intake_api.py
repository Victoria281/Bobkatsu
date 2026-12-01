import pytest
from fastapi.testclient import TestClient
import backend.app as module
from backend.store import Repository
from backend.importer import SpreadsheetReader,TelegramImporter

def test_intake_requires_auth_csrf_and_correct_topic_then_approves_once(tmp_path,monkeypatch):
    repo=Repository(tmp_path,demo=True);reader=SpreadsheetReader(repo)
    monkeypatch.setattr(module,'repo',repo);monkeypatch.setattr(module,'reader',reader);monkeypatch.setattr(module,'importer',TelegramImporter(repo,reader))
    body={'source_key':'fixture-topic','submission_id':'message-7','username':'fixture_buyer','description':'Private source text','evidence':{'chat_id':-1006026396650,'topic_id':2,'message_ids':[7]}}
    with TestClient(module.app) as client:
        assert client.post('/api/tracker/intake/stage',json=body).status_code==401
        csrf=client.post('/api/auth/login',json={'password':'demo-admin'}).json()['csrf'];headers={'X-CSRF-Token':csrf}
        assert client.post('/api/tracker/intake/stage',json=body).status_code==403
        assert client.post('/api/tracker/intake/stage',json={**body,'evidence':{'chat_id':-1006026396650,'topic_id':3}},headers=headers).status_code==409
        staged=client.post('/api/tracker/intake/stage',json=body,headers=headers).json()
        assert staged['status']=='staged' and not any(r.get('intake_id')==staged['id'] for r in repo.snapshot()['Discrepancies'])
        for _ in range(2):assert client.post('/api/tracker/intake/'+staged['id']+'/approve',json={'revision':staged['revision'],'username':'fixture_buyer'},headers=headers).status_code==200
        [report]=[r for r in repo.snapshot()['Discrepancies'] if r.get('intake_id')==staged['id']]
        assert not report.get('tracker_title')
        assert client.post('/api/tracker/missing/'+report['id']+'/discard-original',headers=headers).status_code==409
