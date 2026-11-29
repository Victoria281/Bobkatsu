import base64
import sqlite3
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from backend.web import install_frontend
from backend.telegram_session import session_path


def test_frontend_routes_do_not_swallow_api_or_expose_other_files(tmp_path):
    public=tmp_path/'dist';public.mkdir()
    (public/'index.html').write_text('<main>App</main>',encoding='utf-8')
    (public/'assets').mkdir()
    (public/'assets'/'app.js').write_text('console.log(1)',encoding='utf-8')
    (tmp_path/'secret.txt').write_text('private',encoding='utf-8')
    app=FastAPI()
    @app.get('/api/health')
    def health():
        return {'status':'ok'}
    install_frontend(app,public)
    with TestClient(app) as client:
        assert client.get('/').text=='<main>App</main>'
        assert client.get('/buyers/profile').text=='<main>App</main>'
        assert client.get('/assets/app.js').status_code==200
        assert client.get('/api/health').json()=={'status':'ok'}
        assert client.get('/api/no-such-endpoint').status_code==404
        assert client.get('/assets/missing.js').status_code==404
        assert client.get('/%2e%2e/secret.txt').status_code==404


def test_session_seed_is_private_and_does_not_overwrite_existing(tmp_path,monkeypatch):
    original=tmp_path/'original.session'
    with sqlite3.connect(original) as connection:
        connection.execute('CREATE TABLE test(value INTEGER)')
    target=tmp_path/'persisted'/'telegram'
    monkeypatch.setenv('TELEGRAM_SESSION_PATH',str(target))
    monkeypatch.setenv('TELEGRAM_SESSION_BASE64',base64.b64encode(original.read_bytes()).decode())
    assert session_path()==str(target)
    path=target.with_suffix('.session')
    assert path.read_bytes()==original.read_bytes()
    before=path.read_bytes()
    monkeypatch.setenv('TELEGRAM_SESSION_BASE64','invalid')
    session_path()
    assert path.read_bytes()==before


def test_invalid_session_seed_fails_without_writing(tmp_path,monkeypatch):
    monkeypatch.setenv('TELEGRAM_SESSION_PATH',str(tmp_path/'telegram'))
    monkeypatch.setenv('TELEGRAM_SESSION_BASE64','not-valid')
    with pytest.raises(ValueError,match='valid SQLite'):
        session_path()
    assert not (tmp_path/'telegram.session').exists()


def test_render_secret_file_can_seed_session(tmp_path,monkeypatch):
    original=tmp_path/'original.session'
    with sqlite3.connect(original) as connection:
        connection.execute('CREATE TABLE test(value INTEGER)')
    seed=tmp_path/'telegram-session.txt'
    seed.write_text(base64.b64encode(original.read_bytes()).decode(),encoding='utf-8')
    monkeypatch.delenv('TELEGRAM_SESSION_BASE64',raising=False)
    monkeypatch.setenv('TELEGRAM_SESSION_BASE64_FILE',str(seed))
    monkeypatch.setenv('TELEGRAM_SESSION_PATH',str(tmp_path/'persisted'))
    session_path()
    assert (tmp_path/'persisted.session').read_bytes()==original.read_bytes()
