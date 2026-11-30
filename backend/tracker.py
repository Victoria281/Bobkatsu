"""Build a static spreadsheet of approved buyer report summaries."""
import logging
import os
import re
from datetime import datetime
from threading import Event, Lock, Thread
from zoneinfo import ZoneInfo

from .domain import add, get, now

TABLES = {'missing': 'Discrepancies', 'follow-up': 'Buyer_Followups'}
STATUS = {
    'packed': 'Packed for MMU',
    'resolved': 'Resolved',
    'completed': 'Closed',
    'cancelled': 'Closed',
    'pending': 'Received',
    'in_progress': 'In progress',
}
USERNAME = re.compile(r'[A-Za-z0-9_.]{3,64}')
TAB_NAME = 'Buyer tracker export'
PROTECTION = 'Bobkatsu managed buyer tracker export'
EXPORT_LOCK = Lock()
COLUMN_WIDTHS = (150, 120, 280, 215, 110, 260)
HEADER = ['Telegram username', 'Report type', 'Report', 'Status', 'Reported on', 'Submission ID']


def color(red, green, blue):
    return {'red': red, 'green': green, 'blue': blue}


def export_rows(entries):
    white = color(1, 1, 1)
    burgundy = color(0.42, 0.16, 0.13)
    muted = color(0.96, 0.93, 0.90)
    green = color(0.88, 0.95, 0.86)
    gold = color(0.99, 0.93, 0.78)

    def row(values, background, bold=False, font_color=None, status_color=None, size=10):
        cells = []
        for index, value in enumerate(values):
            format_ = {'backgroundColor': (status_color or background) if index == 3 else background,
                       'verticalAlignment': 'MIDDLE', 'wrapStrategy': 'WRAP',
                       'textFormat': {'bold': bold or (index == 3 and status_color is not None),
                                      'fontSize': size}}
            if font_color:
                format_['textFormat']['foregroundColor'] = font_color
            cells.append({'userEnteredValue': {'stringValue': value}, 'userEnteredFormat': format_})
        return {'values': cells}

    result = [
        row(['✦ Oshikatsu World', '', 'Buyer report tracker', '', '', ''], burgundy, True, white, size=13),
        row(['Find your username', '', 'Use Find in Google Sheets', '', '', ''], muted),
        row(HEADER, burgundy, True, white),
    ]
    for index, entry in enumerate(entries):
        status = entry['status']
        emphasis = gold if status == 'Prioritized for next MMU' else green if status in ('Packed for MMU', 'Resolved') else None
        result.append(row([entry[key] for key in ('username', 'type', 'title', 'status', 'reported_on')] + [entry.get('submission_id', '')],
                          white if index % 2 == 0 else muted, status_color=emphasis))
    return result



def username_key(value):
    return value.strip().removeprefix('@').lower()


def set_visibility(db, kind, key, title):
    record = get(db, TABLES[kind], key)
    if record.get('dismissed'):
        raise ValueError('This report was removed')
    record.update(tracker_title=title, updated_at=now())
    return {'title': title}


def reported_date(record):
    value = record.get('reported_at') or record.get('created_on') or record.get('created_at')
    if not value:
        return ''
    try:
        return datetime.fromisoformat(value).astimezone(ZoneInfo('Asia/Singapore')).date().isoformat()
    except ValueError:
        return ''


def tracker_entries(db):
    owners = {}
    for buyer in db['Buyers']:
        key = username_key(buyer.get('username') or '')
        if not buyer.get('dismissed') and USERNAME.fullmatch(key):
            owners.setdefault(key, []).append(buyer['id'])
    names = {ids[0]: key for key, ids in owners.items() if len(ids) == 1}
    receipts = {log.get('report_id'): log.get('submission_id') for log in db['Import_Logs']
                if log.get('job_type') == 'buyer_tracker_submission' and log.get('submission_id')}
    entries = []
    for kind, table in TABLES.items():
        for record in db[table]:
            name = names.get(record.get('buyer_id'))
            title = record.get('tracker_title')
            if not name or not title or record.get('dismissed'):
                continue
            status = STATUS.get(record.get('status'), 'Reported')
            if kind == 'missing' and record.get('status') == 'open':
                status = 'Prioritized for next MMU' if record.get('priority') == 'urgent' else 'Under follow-up'
            entries.append({'username': name, 'type': 'Missing item' if kind == 'missing' else 'Follow-up',
                            'title': title, 'status': status, 'reported_on': reported_date(record)})
            if record.get('id') in receipts:
                entries[-1]['submission_id'] = receipts[record['id']]
    return sorted(entries, key=lambda row: row['reported_on'], reverse=True)


def tracker_service(repo, spreadsheet_id, service_factory=None):
    if repo.demo:
        raise ValueError('Spreadsheet sync is available in the live workspace.')
    if not re.fullmatch(r'[A-Za-z0-9_-]{20,}', spreadsheet_id) or spreadsheet_id == repo.sheet_id:
        raise ValueError('Set TRACKER_SHEET_ID to a separate buyer tracker spreadsheet ID.')
    from google.oauth2.service_account import Credentials
    credentials = Credentials.from_service_account_file(
        os.environ['GOOGLE_SERVICE_ACCOUNT_JSON_PATH'], scopes=['https://www.googleapis.com/auth/spreadsheets'])
    if service_factory is None:
        from googleapiclient.discovery import build
        service_factory = lambda credentials: build('sheets', 'v4', credentials=credentials, cache_discovery=False).spreadsheets()
    return service_factory(credentials), credentials.service_account_email


def export_protection(sheet_id, email):
    return {'addProtectedRange': {'protectedRange': {'range': {'sheetId': sheet_id}, 'description': PROTECTION,
                                                   'warningOnly': False, 'editors': {'users': [email]}}}}


def repair_export_tab(service, spreadsheet_id, tab, email):
    sheet_id = tab['properties']['sheetId']
    rules = tab.get('protectedRanges', [])
    for rule in rules:
        if (rule.get('description') == PROTECTION and rule.get('range') == {'sheetId': sheet_id}
                and not rule.get('warningOnly') and not rule.get('unprotectedRanges')
                and (rule.get('requestingUserCanEdit') or email in rule.get('editors', {}).get('users', []))):
            return []
    if not rules:
        # A manually created blank tab can be adopted without replacing anyone's data.
        data = service.values().get(spreadsheetId=spreadsheet_id, range=f"'{TAB_NAME}'",
                                    valueRenderOption='FORMULA').execute().get('values', [])
        if not any(cell != '' for row in data for cell in row):
            return [export_protection(sheet_id, email)]
    raise ValueError('The export tab already exists without the expected protection. Rename that tab to keep its '
                     'contents, then export again to create a fresh Buyer tracker export tab.')


def sync_export(repo, spreadsheet_id, *, service_factory=None):
    service, email = tracker_service(repo, spreadsheet_id, service_factory)
    with EXPORT_LOCK:
        db = repo.snapshot()
        entries = tracker_entries(db)
        rows = export_rows(entries)
        sheets = service.get(spreadsheetId=spreadsheet_id, fields='sheets(properties,protectedRanges)').execute().get('sheets', [])
        tab = next((sheet for sheet in sheets if sheet['properties']['title'] == TAB_NAME), None)
        requests = []
        if tab:
            props = tab['properties']
            sheet_id = props['sheetId']
            requests.extend(repair_export_tab(service, spreadsheet_id, tab, email))
            extra_columns = len(COLUMN_WIDTHS) - props['gridProperties'].get('columnCount', len(COLUMN_WIDTHS))
            if extra_columns > 0:
                requests.append({'appendDimension': {'sheetId': sheet_id, 'dimension': 'COLUMNS', 'length': extra_columns}})
            extra = max(4, len(rows)) - props['gridProperties']['rowCount']
            if extra > 0:
                requests.append({'appendDimension': {'sheetId': sheet_id, 'dimension': 'ROWS', 'length': extra}})
        else:
            used = {sheet['properties']['sheetId'] for sheet in sheets}
            sheet_id = next(index for index in range(len(used) + 1) if index not in used)
            requests.extend([
                {'addSheet': {'properties': {'title': TAB_NAME, 'sheetId': sheet_id, 'gridProperties': {
                    'rowCount': max(100, len(rows)), 'columnCount': len(HEADER), 'frozenRowCount': 3, 'hideGridlines': True,
                }}}},
                export_protection(sheet_id, email),
            ])
        requests.extend([
            {'updateSheetProperties': {'properties': {'sheetId': sheet_id, 'gridProperties': {
                'frozenRowCount': 3, 'hideGridlines': True,
            }}, 'fields': 'gridProperties.frozenRowCount,gridProperties.hideGridlines'}},
            {'updateDimensionProperties': {'range': {'sheetId': sheet_id, 'dimension': 'ROWS',
                                                     'startIndex': 0, 'endIndex': 3},
                                           'properties': {'pixelSize': 32}, 'fields': 'pixelSize'}},
        ])
        for index, width in enumerate(COLUMN_WIDTHS):
            requests.append({'updateDimensionProperties': {'range': {'sheetId': sheet_id, 'dimension': 'COLUMNS',
                                                                     'startIndex': index, 'endIndex': index + 1},
                                                           'properties': {'pixelSize': width}, 'fields': 'pixelSize'}})
        requests.append({'updateDimensionProperties': {
            'range': {'sheetId': sheet_id, 'dimension': 'COLUMNS', 'startIndex': 5, 'endIndex': 6},
            'properties': {'hiddenByUser': True}, 'fields': 'hiddenByUser',
        }})
        requests.append({'updateCells': {'range': {'sheetId': sheet_id, 'startRowIndex': 0, 'startColumnIndex': 0,
                                                   'endColumnIndex': len(HEADER)},
                                          'rows': rows,
                                          'fields': 'userEnteredValue,userEnteredFormat'}})
        service.batchUpdate(spreadsheetId=spreadsheet_id, body={'requests': requests}).execute()
        published = sum(bool(record.get('tracker_title')) and not record.get('dismissed')
                        for table in TABLES.values() for record in db[table])
        return {'exported': len(entries), 'skipped': published - len(entries), 'url': f'https://docs.google.com/spreadsheets/d/{spreadsheet_id}/edit#gid={sheet_id}'}



INBOX_NAME = 'Buyer submissions'
INBOX_HEADER = ['Submission ID', 'Received at', 'Telegram username', 'Report type', 'Report', 'Review status']


def import_submissions(repo, spreadsheet_id, *, service_factory=None):
    service, _ = tracker_service(repo, spreadsheet_id, service_factory)
    meta = service.get(spreadsheetId=spreadsheet_id, fields='sheets(properties(title))').execute()
    if not any(sheet['properties']['title'] == INBOX_NAME for sheet in meta.get('sheets', [])):
        raise ValueError('Set up the Buyer submissions tab from Apps Script before syncing.')
    rows = service.values().get(spreadsheetId=spreadsheet_id, range=f"'{INBOX_NAME}'!A:F",
                                valueRenderOption='UNFORMATTED_VALUE').execute().get('values', [])
    if not rows or rows[0] != INBOX_HEADER:
        raise ValueError('The Buyer submissions headers do not match the Apps Script inbox.')
    return repo.mutate(lambda db: apply_submissions(db, spreadsheet_id, rows[1:]))


def apply_submissions(db, spreadsheet_id, rows):
    from uuid import UUID

    from .buyer_workflows import find_buyer, save_followup
    from .mmu import create_report

    imported_ids = {entry.get('submission_id') for entry in db['Import_Logs']
                    if entry.get('job_type') == 'buyer_tracker_submission'
                    and entry.get('source_spreadsheet_id') == spreadsheet_id}
    result = {'imported': 0, 'already_imported': 0, 'skipped_rows': []}
    for row_number, row in enumerate(rows, start=2):
        if not any(row):
            continue
        if len(row) != 6 or not all(isinstance(row[index], str) for index in (0, 2, 3, 4, 5)):
            result['skipped_rows'].append(row_number)
            continue
        submission, _, username, kind, description, status = row
        try:
            submission = str(UUID(submission))
        except ValueError:
            result['skipped_rows'].append(row_number)
            continue
        if submission in imported_ids:
            result['already_imported'] += 1
            continue
        username, description = username_key(username), description.strip()
        if (not USERNAME.fullmatch(username) or kind not in ('Missing item', 'Refund follow-up')
                or not 1 <= len(description) <= 1000 or status != 'Needs review'):
            result['skipped_rows'].append(row_number)
            continue
        try:
            buyer, _ = find_buyer(db, username)
        except ValueError:
            result['skipped_rows'].append(row_number)
            continue
        if kind == 'Missing item':
            report = create_report(db, buyer['id'], {'description': description, 'quantity': 1, 'priority': 'informed'})
        else:
            report = save_followup(db, buyer, {'description': description, 'kind': 'refund', 'item_ids': [],
                                               'reference': '', 'whole_order': False, 'amount': None, 'notes': ''})
        report['report_source'] = 'buyer_tracker_submission'
        add(db, 'Import_Logs', job_type='buyer_tracker_submission', buyer_id=buyer['id'],
            source_spreadsheet_id=spreadsheet_id, submission_id=submission, report_id=report['id'],
            completed_at=now())
        imported_ids.add(submission)
        result['imported'] += 1
    return result


def start_auto_export(repo, spreadsheet_id):
    """Reconcile on boot and after committed tracker-related writes."""
    stop = Event()

    def run():
        while not stop.is_set():
            if not repo.tracker_dirty.wait(timeout=1) or stop.is_set():
                continue
            # Clearing before the snapshot preserves writes that arrive during export.
            repo.tracker_dirty.clear()
            try:
                sync_export(repo, spreadsheet_id)
            except Exception as error:
                logging.getLogger(__name__).warning('Buyer tracker export failed (%s); retrying in 30 seconds.',
                                                    type(error).__name__)
                repo.tracker_dirty.set()
                stop.wait(30)

    if spreadsheet_id and not repo.demo:
        repo.tracker_dirty.set()
        Thread(target=run, name='buyer-tracker-export', daemon=True).start()
    return stop
