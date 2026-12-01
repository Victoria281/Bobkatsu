from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.store import empty
from backend.tracker import PROTECTION, TAB_NAME, sync_export, tracker_entries


def test_tracker_omits_ambiguous_usernames():
    db = empty()
    db['Buyers'] = [{'id': 'buyer1', 'username': 'One'}, {'id': 'buyer2', 'username': 'one'}]
    db['Discrepancies'] = [{'buyer_id': 'buyer1', 'tracker_title': 'Badge'}]
    assert tracker_entries(db) == []


def test_tracker_export_writes_literal_rows_and_protects_dedicated_tab(monkeypatch):
    from google.oauth2.service_account import Credentials

    email = 'writer@example.com'
    monkeypatch.setenv('GOOGLE_SERVICE_ACCOUNT_JSON_PATH', 'mock.json')
    monkeypatch.setattr(Credentials, 'from_service_account_file',
                        lambda _, **kwargs: SimpleNamespace(service_account_email=email))
    db = empty()
    db['Buyers'] = [{'id': 'buyer1', 'username': 'Buyer1'}]
    db['Buyer_Followups'] = [{'buyer_id': 'buyer1', 'tracker_title': '=1+1', 'status': 'pending',
                              'notes': 'Private', 'amount': 42}]
    google = Mock()
    google.get.return_value.execute.return_value = {'sheets': [{
        'properties': {'title': 'Other tab', 'sheetId': 0},
    }]}
    repo = SimpleNamespace(demo=False, sheet_id='primary-sheet', snapshot=lambda: db, service=google)
    destination = 'dedicated_sheet_00000000000000'
    result = sync_export(repo, destination, service_factory=lambda _: google)
    assert result['exported'] == 1
    request = google.batchUpdate.call_args.kwargs
    assert request['spreadsheetId'] == destination
    add, protect, *formatting, write = request['body']['requests']
    assert formatting[0]['updateSheetProperties']['properties']['gridProperties']['frozenRowCount'] == 3
    assert add['addSheet']['properties']['title'] == TAB_NAME
    assert protect['addProtectedRange']['protectedRange'] == {
        'range': {'sheetId': 1}, 'description': PROTECTION, 'warningOnly': False, 'editors': {'users': [email]},
    }
    row = write['updateCells']['rows'][3]['values']
    assert [cell['userEnteredValue']['stringValue'] for cell in row] == ['buyer1', 'Follow-up', '=1+1', 'Received', '', '', '', '']
    google.get.return_value.execute.return_value['sheets'][0]['properties']['title'] = TAB_NAME
    google.values.return_value.get.return_value.execute.return_value = {'values': [['Existing data']]}
    with pytest.raises(ValueError, match='expected protection'):
        sync_export(repo, destination, service_factory=lambda _: google)
    assert google.batchUpdate.call_count == 1

    google.values.return_value.get.return_value.execute.return_value = {'values': []}
    tab = google.get.return_value.execute.return_value['sheets'][0]
    tab['properties']['gridProperties'] = {'rowCount': 2, 'columnCount': 3}
    assert sync_export(repo, destination, service_factory=lambda _: google)['exported'] == 1
    repair = google.batchUpdate.call_args.kwargs['body']['requests']
    assert repair[0]['addProtectedRange']['protectedRange']['range'] == {'sheetId': 0}
    assert [item['appendDimension']['dimension'] for item in repair[1:3]] == ['COLUMNS', 'ROWS']

    google.get.return_value.execute.return_value = {'sheets': [{
        'properties': {'title': TAB_NAME, 'sheetId': 1, 'gridProperties': {'rowCount': 100}},
        'protectedRanges': [{**protect['addProtectedRange']['protectedRange'], 'editors': {}, 'requestingUserCanEdit': True}],
    }]}
    db['Buyer_Followups'][0]['tracker_title'] = ''
    assert sync_export(repo, destination, service_factory=lambda _: google)['exported'] == 0
    refresh = google.batchUpdate.call_args.kwargs['body']['requests'][-1]
    assert refresh['updateCells']['range']['sheetId'] == 1
    assert 'endRowIndex' not in refresh['updateCells']['range']
    assert len(refresh['updateCells']['rows']) == 3


def test_auto_export_runs_at_startup_and_after_a_new_change(monkeypatch):
    from queue import Queue
    from threading import Event
    from backend import tracker

    calls = Queue()
    repo = SimpleNamespace(demo=False, tracker_dirty=Event())
    monkeypatch.setattr(tracker, 'sync_export', lambda repository, destination: calls.put((repository, destination)))
    stop = tracker.start_auto_export(repo, 'destination')
    try:
        assert calls.get(timeout=2) == (repo, 'destination')
        repo.tracker_dirty.set()
        assert calls.get(timeout=2) == (repo, 'destination')
    finally:
        stop.set()


def test_imports_buyer_submissions_once_without_publishing_or_prioritizing(monkeypatch):
    from backend import tracker

    db = empty()
    sheet = Mock()
    sheet.get.return_value.execute.return_value = {'sheets': [{'properties': {'title': tracker.INBOX_NAME}}]}
    sheet.values.return_value.get.return_value.execute.return_value = {'values': [
        tracker.INBOX_HEADER,
        ['01234567-0123-0123-0123-012345678901', 46100, 'alice', 'Missing item', 'Missing badge', 'Needs review'],
        ['01234567-0123-0123-0123-012345678902', 46100, 'alice', 'Refund follow-up', 'Check refund', 'Needs review'],
        ['not-a-submission', 46100, 'alice', 'Missing item', 'Invalid', 'Needs review'],
    ]}
    repo = SimpleNamespace(mutate=lambda operation: operation(db))
    monkeypatch.setattr(tracker, 'tracker_service', lambda *_: (sheet, 'writer@example.com'))

    assert tracker.import_submissions(repo, 'destination') == {
        'imported': 2, 'already_imported': 0, 'skipped_rows': [4],
    }
    assert tracker.import_submissions(repo, 'destination') == {
        'imported': 0, 'already_imported': 2, 'skipped_rows': [4],
    }
    [buyer] = db['Buyers']
    [missing] = db['Discrepancies']
    [refund] = db['Buyer_Followups']
    assert missing['buyer_id'] == refund['buyer_id'] == buyer['id']
    assert missing['priority'] == 'informed'
    assert refund['amount'] is None
    assert tracker.tracker_entries(db) == []
    sheet.batchUpdate.assert_not_called()

    missing['tracker_title'] = 'Missing badge'
    [published] = tracker.tracker_entries(db)
    assert published['submission_id'] == '01234567-0123-0123-0123-012345678901'
