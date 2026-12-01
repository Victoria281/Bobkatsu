import pytest
from fastapi.testclient import TestClient
import backend.app as module
from backend.importer import SpreadsheetReader, TelegramImporter
from backend.store import Repository


@pytest.fixture
def client(tmp_path, monkeypatch):
    repository = Repository(tmp_path, demo=True)
    monkeypatch.setattr(module, 'repo', repository)
    reader = SpreadsheetReader(repository)
    monkeypatch.setattr(module, 'reader', reader)
    monkeypatch.setattr(module, 'importer', TelegramImporter(repository, reader))
    with TestClient(module.app) as client:
        yield client


def login(client):
    response = client.post('/api/auth/login', json={'password': 'demo-admin'})
    assert response.status_code == 200
    return {'X-CSRF-Token': response.json()['csrf']}


def test_auth_csrf_and_logout(client):
    assert client.get('/api/data').status_code == 401
    assert client.post('/api/auth/login', json={'password': 'wrong'}).status_code == 401
    headers = login(client)
    assert client.get('/api/data').status_code == 200
    assert client.post('/api/events', json={'event_name': 'December'}).status_code == 403
    assert client.post('/api/events', headers={**headers, 'Origin': 'https://evil.invalid'}, json={'event_name': 'December'}).status_code == 403
    assert client.post('/api/events', headers=headers, json={'event_name': 'December'}).status_code == 200
    assert client.post('/api/auth/logout', headers=headers).status_code == 200
    assert client.get('/api/data').status_code == 401


def test_cross_view_receipt_and_atomic_bulk_failure(client):
    headers = login(client)
    db = client.get('/api/data').json()['tables']
    item = next(i for i in db['Items'] if i['allocations'].get('pending', 0) >= 2)
    result = client.post('/api/items/allocate', headers=headers, json={'item_ids': [item['id'], 'invalid'], 'to_status': 'received'})
    assert result.status_code == 409
    assert client.get('/api/data').json()['tables']['Items'] == db['Items']
    result = client.post('/api/items/allocate', headers=headers, json={'item_ids': [item['id']], 'to_status': 'received', 'collection_event_id': 'e1'})
    assert result.status_code == 200
    changed = next(i for i in client.get('/api/data').json()['tables']['Items'] if i['id'] == item['id'])
    assert changed['buyer_id'] == item['buyer_id'] and changed['master_bill_id'] == item['master_bill_id']
    assert changed['allocations']['received'] == changed['ordered_quantity']
    assert client.post('/api/history/'+result.json()[0]['id']+'/undo', headers=headers).status_code == 200


def test_manual_edit_preserves_total_and_rejects_invalid_reduction(client):
    headers = login(client)
    db = client.get('/api/data').json()['tables']
    item = next(i for i in db['Items'] if i['allocations'].get('packed', 0) > 1)
    payload = {'revision': item['revision'], 'item_name': item['item_name'], 'ordered_quantity': 1}
    assert client.patch('/api/items/'+item['id'], headers=headers, json=payload).status_code == 409


def test_refund_requires_amount_and_does_not_receive(client):
    headers = login(client)
    db = client.get('/api/data').json()['tables']
    item = db['Items'][0]
    payload = {'item_id': item['id'], 'refund_quantity': 1, 'refund_status': 'refunded'}
    assert client.post('/api/refunds', headers=headers, json=payload).status_code == 409
    payload['confirmed_amount'] = 3.0
    assert client.post('/api/refunds', headers=headers, json=payload).status_code == 200
    assert client.get('/api/data').json()['tables']['Items'] == db['Items']


def test_unauthenticated_image_access_and_demo_upload_disabled(client):
    assert client.get('/api/media/anything/url').status_code == 401
    headers = login(client)
    assert client.post('/api/media/sign', headers=headers, json={'filename': 'a.png', 'content_type': 'image/png', 'size': 10, 'file_hash': 'a'*64}).status_code == 409


def test_openapi_available(client):
    assert '/api/items/allocate' in client.get('/openapi.json').json()['paths']


def test_bill_level_refund_and_mapping_template(client):
    headers = login(client)
    db = client.get('/api/data').json()['tables']
    bb = db['Buyer_Bills'][0]
    payload = {'buyer_bill_id': bb['id'], 'refund_quantity': 1, 'refund_status': 'partial', 'confirmed_amount': 2.0}
    assert client.post('/api/refunds', headers=headers, json=payload).status_code == 200
    template = {'name': 'Standard BREAKDOWN', 'mapping': {'tab': 'BREAKDOWN', 'username': 0, 'item': 1, 'quantity': 3}}
    assert client.post('/api/mapping-templates', headers=headers, json=template).status_code == 200
    assert client.post('/api/mapping-templates', headers=headers, json=template).status_code == 200
    saved = client.get('/api/data').json()['tables']['Settings']
    assert len([r for r in saved if r['setting_key'] == 'mapping_template']) == 1


def test_changed_item_acceptance_is_audited(client):
    from backend.domain import review
    headers = login(client)
    item = next(i for i in module.repo.snapshot()['Items'] if i['allocations'].get('pending',0)>0)
    proposed = {k:item.get(k) for k in ['item_name','ordered_quantity','unit_price','line_total']}
    proposed['ordered_quantity'] += 1
    record = module.repo.mutate(lambda db: review(db, 'changed', item['id'], 'changed_item', proposed, item))
    response = client.post('/api/review/'+record['id'], headers=headers, json={'action': 'accept'})
    assert response.status_code == 200
    changed = next(i for i in module.repo.snapshot()['Items'] if i['id'] == item['id'])
    assert changed['ordered_quantity'] == item['ordered_quantity']+1
    assert module.repo.snapshot()['Status_History'][-1]['to_status'] == 'source_accepted'


def test_atomic_bulk_undo_preserves_both_receipt_events(client):
    headers = login(client)
    db = module.repo.snapshot()
    items = [i for i in db['Items'] if i['allocations'].get('pending',0)>0][:2]
    response = client.post('/api/items/allocate', headers=headers, json={'item_ids': [i['id'] for i in items], 'to_status': 'received'})
    assert response.status_code == 200
    ids = [h['id'] for h in response.json()]
    reverse = client.post('/api/history/undo', headers=headers, json={'history_ids': ids})
    assert reverse.status_code == 200
    restored = module.repo.snapshot()
    for item in items:
        assert next(i for i in restored['Items'] if i['id']==item['id'])['allocations'] == item['allocations']
    assert len([h for h in restored['Status_History'] if h.get('undo_of') in ids]) == 2


def test_paginated_read_endpoints_use_shared_items(client):
    login(client)
    buyers = client.get('/api/buyers', params={'limit':2}).json()
    assert buyers['total'] == 6 and len(buyers['records']) == 2
    buyer = client.get('/api/buyers/101').json()
    bill = client.get('/api/bills/'+buyer['items'][0]['master_bill_id']).json()
    assert buyer['items'][0] in bill['items']
    assert client.get('/api/items',params={'status':'missing'}).json()['total'] == 1


def test_cloudinary_signature_matches_browser_form_values(client, monkeypatch):
    from cloudinary.utils import api_sign_request

    headers = login(client)
    monkeypatch.setattr(module, 'cloud_setup', lambda: None)
    monkeypatch.setenv('CLOUDINARY_API_SECRET', 'test-secret')
    monkeypatch.setenv('CLOUDINARY_API_KEY', 'test-key')
    monkeypatch.setenv('CLOUDINARY_CLOUD_NAME', 'test-cloud')
    response = client.post('/api/media/sign', headers=headers, json={
        'filename': 'reference.png', 'content_type': 'image/png', 'size': 10, 'file_hash': 'a'*64,
    })
    response.raise_for_status()
    signed = response.json()
    form = {key: str(value).lower() if isinstance(value, bool) else str(value)
            for key, value in signed['params'].items()}
    assert form['overwrite'] == 'false'
    assert form['type'] == 'authenticated'
    assert signed['signature'] == api_sign_request(form, 'test-secret')


def test_tracker_visibility_requires_admin_and_controls_static_export(client):
    from backend.domain import add
    from backend.tracker import tracker_entries

    def seed(db):
        return add(db, 'Discrepancies', buyer_id='101', status='open', priority='urgent',
                   description='private notes', reported_at='2026-11-29T17:00:00+00:00')['id']

    report_id = module.repo.mutate(seed)
    assert tracker_entries(module.repo.snapshot()) == []
    assert '/api/public/tracker' not in client.get('/openapi.json').json()['paths']
    path = f'/api/tracker/missing/{report_id}'
    assert client.patch(path, json={'title': 'Badge'}).status_code == 401
    headers = login(client)
    assert client.patch(path, headers=headers, json={'title': 'Badge'}).status_code == 200
    assert tracker_entries(module.repo.snapshot()) == [{
        'username': 'qye1dhds', 'title': 'Badge', 'type': 'Missing item',
        'status': 'Prioritized for next MMU', 'reported_on': '2026-11-30', 'handling_note':'', 'photo_url':'',
    }]
    client.patch(path, headers=headers, json={'title': ''}).raise_for_status()
    assert tracker_entries(module.repo.snapshot()) == []


def test_missing_report_and_refund_can_publish_on_submit(client):
    from backend.tracker import tracker_entries

    headers = login(client)
    missing = client.post('/api/missing-inbox', headers=headers, json={
        'username': 'sheets_buyer', 'description': 'Private missing report', 'tracker_title': 'Missing badge',
    })
    missing.raise_for_status()
    refund = client.post('/api/buyer-followups', headers=headers, json={
        'username': 'sheets_buyer', 'description': 'Private refund follow-up', 'kind': 'refund',
        'tracker_title': 'Refund requested', 'amount': 12,
    })
    refund.raise_for_status()
    entries = tracker_entries(module.repo.snapshot())
    assert {entry['title'] for entry in entries} == {'Missing badge', 'Refund requested'}
    assert all(entry['username'] == 'sheets_buyer' and 'amount' not in entry for entry in entries)
