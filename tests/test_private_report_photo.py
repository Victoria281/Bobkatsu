from fastapi.testclient import TestClient
import backend.app as module
from backend import tracker_photos
from backend.store import Repository
from backend.importer import SpreadsheetReader,TelegramImporter

def test_private_photo_requires_staff_session_and_disables_caching(tmp_path,monkeypatch):
    repo=Repository(tmp_path,demo=True);reader=SpreadsheetReader(repo)
    monkeypatch.setattr(module,'repo',repo);monkeypatch.setattr(module,'reader',reader);monkeypatch.setattr(module,'importer',TelegramImporter(repo,reader))
    image=b'\xff\xd8\xfffixture'
    monkeypatch.setattr(tracker_photos,'original_photo',lambda *_:(image,'image/jpeg'))
    with TestClient(module.app) as client:
        path='/api/tracker/missing/fixture-report/original-photo'
        assert client.get(path).status_code==401
        client.post('/api/auth/login',json={'password':'demo-admin'})
        response=client.get(path)
        assert response.status_code==200 and response.content==image
        assert 'no-store' in response.headers['cache-control']
        assert response.headers['content-type']=='image/jpeg'
