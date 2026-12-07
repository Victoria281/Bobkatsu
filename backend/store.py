"""Business repository: Google Sheets in live mode; explicit fixture adapter in demo."""
import copy
import json
import os
import random
import sqlite3
import threading
import time
from datetime import datetime, timezone
from uuid import uuid4
from contextlib import contextmanager
from pathlib import Path

import portalocker
from .remote_operations import get_record, put_record, records

TABLES = ['Buyers', 'Buyer_Aliases', 'Master_Bills', 'Buyer_Bills', 'Products', 'Items',
          'Quantity_Allocations', 'Packing_Notifications', 'Packing_Links', 'Collection_Events',
          'Status_History', 'Discrepancies', 'Refunds', 'Mailing', 'Mailing_Items', 'Images',
          'Image_Links', 'Source_Messages', 'Spreadsheet_Sources', 'Import_Logs', 'Settings', 'Review_Queue', 'Buyer_Import_History',
          'Remote_Operations', 'Write_Receipts', 'MMU_Batches', 'MMU_Buyers', 'Buyer_Followups','Receipt_Assumptions','Report_Intake']


def empty():
    return {table: [] for table in TABLES}


def retry(call):
    for attempt in range(6):
        try:
            return call()
        except Exception as exc:
            status = getattr(getattr(exc, 'resp', None), 'status', None)
            if status not in (429, 500, 502, 503, 504) or attempt == 5:
                raise
            time.sleep(min(30, 2 ** attempt) + random.random())


class Repository:
    def __init__(self, directory=None, demo=None):
        self.directory = Path(directory or os.getenv('DATA_DIR', './data'))
        self.directory.mkdir(parents=True, exist_ok=True)
        self.demo = os.getenv('APP_MODE', 'demo') == 'demo' if demo is None else demo
        self.remote_operations = not self.demo
        self.lock = threading.RLock()
        self.active = threading.local()
        self.tracker_dirty = threading.Event()
        self.cache = None
        self.cached_at = 0
        self.table_cache = {}
        self.sheet_id = os.getenv('GOOGLE_SHEET_ID')
        self._service = None
        self.last_remote_write = 0
        with self.connection() as conn:
            conn.execute('CREATE TABLE IF NOT EXISTS journal (id INTEGER PRIMARY KEY, snapshot TEXT, done INTEGER DEFAULT 0)')
            conn.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, payload TEXT)')
            conn.execute('CREATE TABLE IF NOT EXISTS buyer_sync (id TEXT PRIMARY KEY, payload TEXT)')
            conn.execute('CREATE TABLE IF NOT EXISTS contacts (id TEXT PRIMARY KEY, payload TEXT)')
            conn.execute('CREATE TABLE IF NOT EXISTS import_preferences (id TEXT PRIMARY KEY, payload TEXT)')
        if self.demo and not (self.directory / 'demo.json').exists():
            from .fixtures import seed
            self._write(seed())

    @contextmanager
    def connection(self):
        conn = sqlite3.connect(self.directory / 'operations.sqlite', timeout=30)
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    @property
    def service(self):
        if self._service is None:
            from google.oauth2.service_account import Credentials
            from googleapiclient.discovery import build
            credentials = Credentials.from_service_account_file(
                os.environ['GOOGLE_SERVICE_ACCOUNT_JSON_PATH'],
                scopes=['https://www.googleapis.com/auth/spreadsheets'])
            self._service = build('sheets', 'v4', credentials=credentials, cache_discovery=False).spreadsheets()
        return self._service

    def initialize(self):
        if self.demo:
            return
        meta = retry(lambda: self.service.get(spreadsheetId=self.sheet_id).execute())
        existing = {s['properties']['title'] for s in meta['sheets']}
        requests = [{'addSheet': {'properties': {'title': t}}} for t in TABLES if t not in existing]
        if requests:
            retry(lambda: self.service.batchUpdate(spreadsheetId=self.sheet_id, body={'requests': requests}).execute())

    def _read(self):
        if self.demo:
            return {**empty(), **json.loads((self.directory / 'demo.json').read_text(encoding='utf-8'))}
        return self._read_remote_tables(TABLES)

    def _read_remote_tables(self, tables):
        db = {table: [] for table in tables}
        meta=retry(lambda:self.service.get(spreadsheetId=self.sheet_id,fields='sheets.properties').execute())
        limits={s['properties']['title']:s['properties']['gridProperties']['rowCount'] for s in meta['sheets']}
        pending=[(table,2) for table in tables if limits.get(table,0)>=2]
        while pending:
            batch,pending=pending[:8],pending[8:]
            ranges=[f"'{table}'!A{start}:C{min(start+499,limits[table])}" for table,start in batch]
            result=retry(lambda:self.service.values().batchGet(spreadsheetId=self.sheet_id,ranges=ranges).execute())
            for (table,start),value_range in zip(batch,result.get('valueRanges',[])):
                rows=value_range.get('values',[])
                for row in rows:
                    if len(row)>=3:
                        payload=json.loads(row[2]);row[2]='' # release raw JSON as each row is decoded
                        payload['id'],payload['revision']=str(row[0]),int(row[1]);db[table].append(payload)
                if len(rows)==500 and start+500<=limits[table]:pending.append((table,start+500))
            del result
        return db

    def _write(self, db, tables=None):
        if self.demo:
            path = self.directory / 'demo.json'
            temp = path.with_suffix('.tmp')
            temp.write_text(json.dumps(db, ensure_ascii=False), encoding='utf-8')
            temp.replace(path)
            return
        meta = retry(lambda: self.service.get(spreadsheetId=self.sheet_id, fields='sheets.properties').execute())
        ids = {s['properties']['title']: s['properties'] for s in meta['sheets']}
        requests = []
        baseline=getattr(self.active,'before',None)
        for table in tables if tables is not None else TABLES:
            props = ids[table]
            if props['gridProperties']['rowCount'] < len(db[table])+1:
                requests.append({'appendDimension': {'sheetId': props['sheetId'], 'dimension': 'ROWS', 'length': len(db[table])+1-props['gridProperties']['rowCount']}})
            old=baseline[table] if baseline is not None else []
            changed=[i for i,row in enumerate(db[table]) if baseline is None or i>=len(old) or row!=old[i]]
            # Header plus contiguous changed runs; untouched historical rows are not serialized again.
            runs=[(0,[['id','revision','payload']])]
            for i in changed:
                row=db[table][i];cells=[row['id'],str(row.get('revision',1)),json.dumps(row,ensure_ascii=False)]
                if any(len(str(cell))>49000 for cell in cells):raise ValueError('Record exceeds Sheets cell size limit; split the source before importing.')
                if runs[-1][0]+len(runs[-1][1])==i+1:runs[-1][1].append(cells)
                else:runs.append((i+1,[cells]))
            for start,rows in runs:
                request={'range':{'sheetId':props['sheetId'],'startRowIndex':start,'startColumnIndex':0,'endColumnIndex':3},'rows':[{'values':[{'userEnteredValue':{'stringValue':str(c)}} for c in row]} for row in rows],'fields':'userEnteredValue'}
                if baseline is not None:request['range']['endRowIndex']=start+len(rows)
                requests.append({'updateCells':request})
            if baseline is not None and len(old)>len(db[table]):
                requests.append({'updateCells':{'range':{'sheetId':props['sheetId'],'startRowIndex':len(db[table])+1,'endRowIndex':len(old)+1,'startColumnIndex':0,'endColumnIndex':3},'fields':'userEnteredValue'}})
        def submit():
            # Leave headroom under the per-user Sheets write quota, including job-control writes.
            delay = 1.3-(time.monotonic()-self.last_remote_write)
            if delay > 0:
                time.sleep(delay)
            self.last_remote_write = time.monotonic()
            return self.service.batchUpdate(spreadsheetId=self.sheet_id, body={'requests': requests}).execute()
        retry(submit)

    def _recover(self):
        if self.remote_operations:
            # Live writes and their checkpoints commit atomically in Sheets. Never replay a local snapshot.
            return
        with self.connection() as conn:
            pending = conn.execute('SELECT id, snapshot FROM journal WHERE done=0 ORDER BY id').fetchall()
        for key, snapshot in pending:
            self._write(json.loads(snapshot))
            with self.connection() as conn:
                conn.execute('UPDATE journal SET done=1 WHERE id=?', (key,))
                conn.execute('DELETE FROM journal WHERE done=1')
            self.cache = None

    def snapshot(self):
        active = getattr(self.active, 'db', None)
        if active is not None:
            return copy.deepcopy(active)
        with self.lock, portalocker.Lock(str(self.directory / 'writer.lock'), timeout=60):
            self._recover()
            if self.cache is None or time.monotonic() - self.cached_at > 30:
                self.cache, self.cached_at = self._read(), time.monotonic()
            return copy.deepcopy(self.cache)

    def read(self,operation):
        """Project/encode under the writer lock without copying the workbook.

        Callbacks must not mutate records or return references into the cache.
        """
        active=getattr(self.active,'db',None)
        if active is not None:return operation(active)
        with self.lock,portalocker.Lock(str(self.directory/'writer.lock'),timeout=60):
            self._recover()
            if self.cache is None or time.monotonic()-self.cached_at>30:
                self.cache,self.cached_at=self._read(),time.monotonic()
            return operation(self.cache)

    def read_tables(self, *tables):
        active = getattr(self.active, 'db', None)
        if active is not None:
            return copy.deepcopy({table: active[table] for table in tables})
        with self.lock, portalocker.Lock(str(self.directory / 'writer.lock'), timeout=60):
            self._recover()
            current = time.monotonic()
            if self.cache is not None and current - self.cached_at < 30:
                return copy.deepcopy({table: self.cache[table] for table in tables})
            if self.demo:
                db = self._read()
                return {table: db[table] for table in tables}
            missing = [table for table in tables
                       if table not in self.table_cache or current - self.table_cache[table][0] >= 30]
            if missing:
                self.table_cache.update({table: (current, rows) for table, rows in self._read_remote_tables(missing).items()})
            return copy.deepcopy({table: self.table_cache[table][1] for table in tables})

    def mutate(self, operation):
        active = getattr(self.active, 'db', None)
        if active is not None:
            return operation(active)
        with self.lock, portalocker.Lock(str(self.directory / 'writer.lock'), timeout=60):
            self._recover()
            if self.remote_operations:
                if self.cache is None or time.monotonic()-self.cached_at>=30:self.cache,self.cached_at=self._read(),time.monotonic()
                db=copy.deepcopy(self.cache)
            else:db=self._read()
            if self.remote_operations:
                self.table_cache.clear()
                return self._remote_mutate(db, operation)
            result = operation(db)
            with self.connection() as conn:
                key = conn.execute('INSERT INTO journal(snapshot) VALUES (?)', (json.dumps(db),)).lastrowid
            self._write(db)
            with self.connection() as conn:
                conn.execute('UPDATE journal SET done=1 WHERE id=?', (key,))
                conn.execute('DELETE FROM journal WHERE done=1')
            self.cache, self.cached_at = copy.deepcopy(db), time.monotonic()
            return copy.deepcopy(result)

    def _remote_mutate(self, db, operation):
        before = self.cache
        self.active.db = db
        try:
            result = operation(db)
        finally:
            del self.active.db
        changed = [table for table in TABLES if before[table] != db[table]]
        if not changed:
            self.cache, self.cached_at = db, time.monotonic()
            return copy.deepcopy(result)
        receipt = {'id':str(uuid4()), 'revision':1, 'committed_at':datetime.now(timezone.utc).isoformat()}
        db['Write_Receipts'] = [*db['Write_Receipts'][-99:], receipt]
        if 'Write_Receipts' not in changed:
            changed.append('Write_Receipts')
        try:
            # All business changes, operational changes and the commit receipt are one atomic batch.
            self.active.before=before
            self._write(db, tables=changed)
        except Exception:
            self.cache = None
            # A transport error may occur after the server committed. Confirm by the same-batch receipt.
            confirmed = self._read()
            if not any(r['id'] == receipt['id'] for r in confirmed['Write_Receipts']):
                raise
            db = confirmed
        finally:
            del self.active.before
        self.cache, self.cached_at = db, time.monotonic()
        if {'Buyers', 'Discrepancies', 'Buyer_Followups'}.intersection(changed):
            self.tracker_dirty.set()
        return copy.deepcopy(result)

    def operational_batch(self, changes):
        """Persist queued jobs and all their buyer states together, rather than one write per buyer."""
        if self.remote_operations:
            def apply(db):
                for namespace, key, value in changes:
                    put_record(db, namespace, key, value)
            self.mutate(apply)
            return
        with self.connection() as conn:
            for namespace, key, value in changes:
                if namespace not in ('jobs','buyer_sync','contacts','import_preferences'):
                    raise ValueError('Invalid operational table')
                conn.execute(f'INSERT OR REPLACE INTO {namespace} VALUES (?, ?)', (str(key), json.dumps(value)))

    def job(self, key, value=None):
        if self.remote_operations:
            if value is not None:
                return self.mutate(lambda db: put_record(db, 'jobs', key, value))
            return get_record(self.snapshot(), 'jobs', key)
        with self.connection() as conn:
            if value is not None:
                conn.execute('INSERT OR REPLACE INTO jobs VALUES (?, ?)', (key, json.dumps(value)))
                return value
            row = conn.execute('SELECT payload FROM jobs WHERE id=?', (key,)).fetchone()
            return json.loads(row[0]) if row else None

    def jobs(self, db=None):
        if self.remote_operations:
            return sorted(records(self.read_tables('Remote_Operations') if db is None else db,'jobs'),key=lambda j:j.get('created_at',j.get('started_at','')),reverse=True)
        with self.connection() as conn:
            return [json.loads(row[0]) for row in conn.execute('SELECT payload FROM jobs ORDER BY rowid DESC')]

    def operational(self, table, key, value=None):
        if table not in ('buyer_sync', 'contacts', 'import_preferences'):
            raise ValueError('Invalid operational table')
        if self.remote_operations:
            if value is not None:
                return self.mutate(lambda db: put_record(db,table,key,value))
            return get_record(self.snapshot(),table,key)
        with self.connection() as conn:
            if value is not None:
                conn.execute(f'INSERT OR REPLACE INTO {table} VALUES (?, ?)', (str(key), json.dumps(value)))
                return value
            row = conn.execute(f'SELECT payload FROM {table} WHERE id=?', (str(key),)).fetchone()
            return json.loads(row[0]) if row else None

    def operational_all(self, table, db=None):
        if table not in ('buyer_sync', 'contacts', 'import_preferences'):
            raise ValueError('Invalid operational table')
        if self.remote_operations:
            return records(self.snapshot() if db is None else db,table)
        with self.connection() as conn:
            return [json.loads(row[0]) for row in conn.execute(f'SELECT payload FROM {table}')]

    def update_job(self, key, change):
        if self.remote_operations:
            def apply(db):
                job = get_record(db,'jobs',key)
                if job is None:
                    raise ValueError('Unknown import job')
                change(job)
                put_record(db,'jobs',key,job)
                return job
            return self.mutate(apply)
        with self.connection() as conn:
            conn.execute('BEGIN IMMEDIATE')
            row = conn.execute('SELECT payload FROM jobs WHERE id=?', (key,)).fetchone()
            if not row:
                raise ValueError('Unknown import job')
            job = json.loads(row[0])
            change(job)
            conn.execute('UPDATE jobs SET payload=? WHERE id=?', (json.dumps(job), key))
            return job
