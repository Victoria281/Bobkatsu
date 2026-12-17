"""Explicitly triggered scanning. No scheduler or listener exists in this module."""
import asyncio
import copy
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import portalocker

from .domain import add, get, now, stable, uid

KINDS = ('historical', 'incremental', 'billing', 'reimport', 'range', 'recent')


class ManualJobs:
    def state(self, buyer_id):
        buyer = get(self.repository.snapshot(), 'Buyers', buyer_id)
        saved = self.repository.operational('buyer_sync', buyer_id)
        if saved:
            return saved
        return self.initial_state(buyer_id,self.repository.jobs(),buyer)

    def initial_state(self,buyer_id,jobs,buyer=None):
        # Legacy full scans have trustworthy all-message cursors; relevant-message IDs alone do not.
        legacy = [j for j in jobs if 'job_type' not in j and j.get('job_status')=='completed'
                  and not j.get('start') and not j.get('end') and not j.get('incremental') and buyer_id in j.get('completed_buyers',[])]
        previous = max(legacy, key=lambda j:j.get('completed_at',''), default=None)
        state = {
            'id': buyer_id, 'historical_import_status': 'not_imported', 'last_scanned_message_id': 0,
            'approval_status': 'approved', 'excluded_from_import': False, 'sync_mode': 'manual_only',
            'last_sync_status': 'never_synced',
            **({'historical_import_status':'imported','last_scanned_message_id':previous.get('checkpoints',{}).get(buyer_id,0),
                'first_historical_import_completed_at':previous.get('completed_at'), 'last_successful_sync_at':previous.get('completed_at')} if previous else {})}
        if self.repository.remote_operations and buyer and buyer.get('first_historical_import_completed_at') and buyer.get('historical_import_status') == 'imported':
            state.update({k:v for k,v in buyer.items() if k.startswith(('historical_', 'first_historical_', 'last_', 'earliest_', 'latest_'))})
        if self.repository.remote_operations and buyer:
            state.update({k:buyer[k] for k in ('approval_status','excluded_from_import','exclusion_reason') if k in buyer})
        return state

    def buyers(self, db=None, jobs=None):
        if db is None:
            db = self.repository.snapshot()
        saved = {state['id']: state for state in self.repository.operational_all('buyer_sync', db)}
        if jobs is None:
            jobs = self.repository.jobs(db)
        return [{**buyer, **(saved.get(buyer['id']) or self.initial_state(buyer['id'],jobs,buyer))} for buyer in db['Buyers'] if not buyer.get('dismissed')]

    def eligible(self):
        return [b for b in self.buyers() if b['historical_import_status'] == 'imported'
                and b['approval_status'] == 'approved' and not b['excluded_from_import']]

    def next_batch(self, size=10, search=''):
        if type(size) is not int or not 1 <= size <= 200:
            raise ValueError('Batch size must be between 1 and 200')
        from .import_selection import queue
        candidates = [b for b in queue(self) if b['historical_import_status'] == 'not_imported'
                      and not b['excluded_from_import']
                      and search.casefold() in (b.get('display_name', '')+' '+b.get('username', '')).casefold()]
        result = sorted(candidates, key=lambda b: int(b['telegram_user_id']))[:size]
        self.repository.operational('import_preferences', 'selection', {'id': 'selection', 'selection_version':2, 'batch_size': size, 'search': search, 'buyer_ids': [b['id'] for b in result]})
        return result

    def set_buyer(self, key, approval_status='approved', excluded_from_import=False, exclusion_reason=''):
        if approval_status not in ('approved', 'potential', 'unreviewed'):
            raise ValueError('Unknown approval status')
        state = self.state(key)
        state.update(approval_status=approval_status, excluded_from_import=excluded_from_import,
                     exclusion_reason=exclusion_reason, sync_mode='manual_only', updated_at=now())
        def persist(db):
            get(db, 'Buyers', key).update(**{k:v for k,v in state.items() if k!='id'})
            if self.repository.remote_operations:
                self.repository.operational('buyer_sync',key,state)
        self.repository.mutate(persist)
        if not self.repository.remote_operations:
            self.repository.operational('buyer_sync', key, state)
        return state

    def recover(self):
        """Classify interrupted jobs; never start/resume a job at startup."""
        def restore(_db=None):
            changes=[]
            for job in self.repository.jobs():
                if job['job_status'] in ('running', 'pending'):
                    job.update(job_status='interrupted',stage='Awaiting manual resume')
                    changes.append(('jobs',job['id'],job))
                    for key in job['buyer_ids']:
                        if key not in job.get('completed_buyers', []):
                            state = self.state(key)
                            if job.get('job_type', 'historical') == 'historical':
                                state['historical_import_status'] = 'partially_imported' if job.get('checkpoints', {}).get(key) else 'paused'
                            state['last_sync_status'] = 'interrupted'
                            changes.append(('buyer_sync',key,state))
            if changes:
                self.repository.operational_batch(changes)
        if not any(job.get('job_status') in ('running', 'pending') for job in self.repository.jobs()):
            return
        if self.repository.remote_operations:
            self.repository.mutate(restore)
        else:
            restore()

    def start(self, buyer_ids, start=None, end=None, incremental=False, job_id=None, job_type=None, confirmed=False):
        kind = job_type or ('incremental' if incremental else 'range' if start or end else 'historical')
        if kind not in KINDS:
            raise ValueError('Unsupported manual job type')
        if kind == 'reimport' and not confirmed:
            raise ValueError('Confirm full historical reimport explicitly')
        if kind == 'range' and (not start or not end):
            raise ValueError('Custom rescans require start and end dates')
        with self.guard:
            if any(t.is_alive() for t in self.threads.values()):
                raise ValueError('An import is already running. Pause it before starting another.')
            for existing in self.repository.jobs():
                if existing['job_status'] in ('running', 'pending'):
                    raise ValueError('A scanning job is already active')
            job = self.repository.job(job_id) if job_id else None
            if job_id and not job:
                raise ValueError('Unknown import job')
            if job:
                if job['job_status'] not in ('paused', 'interrupted', 'failed', 'completed_with_errors'):
                    raise ValueError('This job cannot be resumed')
                kind = job.get('job_type', 'historical')
                for field,value in {'job_type':kind,'boundaries':{},'buyer_stats':{},'buyer_status':{},'checkpoints':{},'completed_buyers':[],'errors':[]}.items():
                    job.setdefault(field,value)
                job.setdefault('failed_buyers', [])
                job['failed_buyers'] = []
            else:
                if not buyer_ids:
                    raise ValueError('Select at least one buyer')
                buyer_ids = list(dict.fromkeys(buyer_ids))
                recent_buyers = []
                for key in buyer_ids:
                    if not get(self.repository.snapshot(),'Buyers',key).get('telegram_user_id'):
                        raise ValueError('Discover and select this buyer’s Telegram chat before importing')
                    state = self.state(key)
                    if state['excluded_from_import'] or state['approval_status'] != 'approved':
                        raise ValueError('Only approved, non-excluded buyers can be scanned')
                    if kind == 'incremental' and state['historical_import_status'] != 'imported':
                        raise ValueError('Incremental sync requires a completed historical import for every selected buyer')
                    if kind == 'billing' and state['historical_import_status'] != 'imported':
                        recent_buyers.append(key)
                    if kind == 'historical' and state['historical_import_status'] == 'imported':
                        raise ValueError('Buyer already imported. Use Sync Now or explicitly confirm a full reimport.')
                job = {'id': uid(), 'buyer_ids': buyer_ids, 'job_type': kind, 'trigger_type': 'manual',
                       'start': start, 'end': end, 'incremental': kind == 'incremental', 'checkpoints': {}, 'boundaries': {},
                       'completed_buyers': [], 'failed_buyers': [], 'buyer_status': {key:'queued' for key in buyer_ids},
                       'buyer_stats': {}, 'processed_count': 0, 'success_count': 0, 'errors': [], 'created_at': now()}
                if recent_buyers:
                    preferences = self.repository.operational('import_preferences', 'config') or {}
                    days = preferences.get('recent_message_reconciliation_days', 7)
                    job.update(recent_buyer_ids=recent_buyers,
                               recent_start=(datetime.now(timezone.utc).date() - timedelta(days=days)).isoformat())
            job.update(job_status='running', stage='Connecting to Telegram', error_summary=None, started_at=job.get('started_at') or now())
            # File lease remains held for the entire scan; protects against a second worker/process.
            lease = portalocker.Lock(str(self.repository.directory / 'telegram-scan.lock'), timeout=0)
            try:
                lease.acquire()
            except portalocker.exceptions.LockException:
                raise ValueError('A Telegram scan is already active in another process')
            try:
                queued = []
                if kind=='historical':
                    for buyer_id in job['buyer_ids']:
                        if buyer_id not in job['completed_buyers']:
                            state=self.state(buyer_id)
                            state['historical_import_status']='queued'
                            queued.append(('buyer_sync',buyer_id,state))
                self.repository.operational_batch([*queued, ('jobs',job['id'],job)])
                import threading
                def worker():
                    try:
                        asyncio.run(self.run(job['id']))
                    finally:
                        lease.release()
                thread = threading.Thread(target=worker, daemon=True)
                self.threads[job['id']] = thread
                thread.start()
            except Exception:
                lease.release()
                raise
            return copy.deepcopy(job)

    def control(self, key, action):
        job = self.repository.job(key)
        if not job:
            raise ValueError('Unknown import job')
        if action in ('resume', 'retry'):
            if action == 'retry' and not job.get('failed_buyers'):
                raise ValueError('This job has no failed buyers to retry')
            return self.start([], job_id=key)
        if action not in ('pause', 'cancel') or job['job_status'] not in ('running', 'paused', 'interrupted'):
            raise ValueError('Action is not valid for this job state')
        status = 'paused' if action == 'pause' else 'cancelled'
        def stop(_db=None):
            changed=self.repository.update_job(key, lambda row: row.update(job_status=status, stage='Stopped by admin', stopped_at=now()))
            changes=[]
            if job.get('job_type','historical')=='historical':
                for buyer_id in job['buyer_ids']:
                    if buyer_id not in job.get('completed_buyers',[]):
                        state=self.state(buyer_id)
                        state['historical_import_status']='partially_imported' if job.get('checkpoints',{}).get(buyer_id) else 'paused' if action=='pause' else 'not_imported'
                        changes.append(('buyer_sync',buyer_id,state))
            if changes:
                self.repository.operational_batch(changes)
            return changed
        return self.repository.mutate(stop) if self.repository.remote_operations else stop()

    async def fetch_page(self, client, buyer, checkpoint, boundary=None):
        if self.repository.demo:
            return [SimpleNamespace(id=9001, out=True, message='Thank you for your order!\n#vinvinstocks\nRed Unsleep PC\nQty: 8 × $3.00 = $24.00\nTotal payable: $24.00', date=datetime(2026,11,29,tzinfo=timezone.utc), edit_date=None, entities=[])] if checkpoint < 9001 and (boundary is None or boundary >= 9001) else []
        options = {}
        if checkpoint==0 and getattr(self,'scan_start',None):
            options['offset_date']=datetime.fromisoformat(self.scan_start).replace(tzinfo=timezone.utc)
        return await client.get_messages(int(buyer['telegram_user_id']), min_id=checkpoint,
                                         max_id=(boundary+1) if boundary is not None else 0, limit=100, reverse=True,**options)

    async def boundary(self, client, buyer):
        if self.repository.demo:
            return 9001
        latest = await client.get_messages(int(buyer['telegram_user_id']), limit=1)
        return latest[0].id if latest else 0

    def process_page(self, key, buyer, messages, progress, state):
        from .importer import ingest
        job = self.repository.job(key)
        recent_start = job.get('recent_start') if buyer['id'] in job.get('recent_buyer_ids', []) else None
        scan_start = recent_start or job['start']
        kind = 'recent' if recent_start else job['job_type']
        checkpoint = max(m.id for m in messages)
        chunk_id = stable('chunk', key, buyer['id'], progress.get('cursor', 0), checkpoint)
        def save_progress(result):
            self.repository.operational('buyer_sync', buyer['id'], result['state'])
            def advance(row):
                row['checkpoints'][buyer['id']] = checkpoint
                row['buyer_stats'][buyer['id']] = result['progress']
                row['processed_count'] = sum(p.get('messages_scanned',0) for p in row['buyer_stats'].values())
                row['success_count'] = sum(p.get('relevant_messages',0) for p in row['buyer_stats'].values())
                row['stage'] = 'Scanning outgoing messages'
            self.repository.update_job(key, advance)
        def persist(db):
            existing = next((r for r in db['Import_Logs'] if r['id'] == chunk_id), None)
            if existing:
                restored=copy.deepcopy(existing['result'])
                if self.repository.remote_operations:
                    current=self.repository.operational('buyer_sync',buyer['id'])
                    if current and current.get('last_scanned_message_id',0)>restored['state'].get('last_scanned_message_id',0):
                        restored['state']=current
                    save_progress(restored)
                return restored
            counts = {name:0 for name in ('messages_scanned','relevant_messages','billing_messages','packing_messages','bills_created','items_created','duplicates_skipped','unresolved_records')}
            before = {table:len(db[table]) for table in ('Buyer_Bills','Items','Review_Queue')}
            updated = copy.deepcopy(state)
            for message in messages:
                counts['messages_scanned'] += 1
                date = message.date.isoformat()
                updated['earliest_message_scanned_at'] = min(updated.get('earliest_message_scanned_at') or date, date)
                updated['latest_message_scanned_at'] = max(updated.get('latest_message_scanned_at') or date, date)
                in_range = (not scan_start or date[:10]>=scan_start) and (not job['end'] or date[:10]<=job['end'])
                if not message.out or not in_range:
                    continue
                links = [e.url for e in (message.entities or []) if getattr(e,'url',None)]
                result = ingest(db, buyer['id'], message.id, message.message or '', links, date, outgoing=True,billing_only=True)
                counts['duplicates_skipped'] += result == 'duplicate'
                source = next((r for r in db['Source_Messages'] if r['id']==stable(buyer['telegram_user_id'],message.id)), None)
                if source:
                    source.update(edited_at=message.edit_date.isoformat() if getattr(message,'edit_date',None) else None,
                                  last_reconciled_at=now())
                if result == 'imported':
                    if source:
                        source.update(import_job_id=key, billing_import_job_id=key)
                    counts['relevant_messages'] += 1
                    updated['last_new_message_imported_at'] = now()
                    if source and source['message_type'] in ('billing','packing'):
                        counts[source['message_type']+'_messages'] += 1
                        updated['last_'+source['message_type']+'_message_at'] = date
            for table, field in [('Buyer_Bills','bills_created'),('Items','items_created'),('Review_Queue','unresolved_records')]:
                counts[field] = len(db[table])-before[table]
            if kind not in ('range','recent'):
                updated['last_scanned_message_id'] = max(updated['last_scanned_message_id'],checkpoint)
                updated['last_scanned_message_at'] = max(messages, key=lambda m:m.id).date.isoformat()
            cumulative = {**progress, **{field:progress.get(field,0)+value for field,value in counts.items()}}
            cumulative['cursor'] = checkpoint
            add(db, 'Import_Logs', id=chunk_id, job_id=key, buyer_id=buyer['id'], result={'progress':cumulative,'state':updated})
            get(db,'Buyers',buyer['id']).update(**{k:v for k,v in updated.items() if k!='id'})
            result = {'progress':cumulative,'state':updated}
            if self.repository.remote_operations:
                save_progress(result)
            return result
        result = self.repository.mutate(persist)
        if not self.repository.remote_operations:
            # Demo/local adapter keeps its existing SQLite checkpoint boundary.
            save_progress(result)
        return result['progress'], result['state']

    def finish_buyer(self, job, buyer, state, progress, status, started, error=None):
        elapsed = round(time.monotonic()-started, 3)
        state.update(last_sync_method=job['job_type'], last_sync_duration=elapsed, last_sync_status=status,
                     last_sync_error=error, sync_mode='manual_only')
        if status == 'completed':
            state['last_successful_sync_at'] = now()
            state['last_synced_at'] = state['last_successful_sync_at']
            state['last_sync_result'] = 'new_records' if progress.get('relevant_messages') else 'no_new_relevant_messages'
            if job['job_type'] in ('historical','reimport'):
                state.update(historical_import_status='imported', last_full_import_at=now())
                state.setdefault('first_historical_import_completed_at', now())
        elif job['job_type']=='historical':
            state['historical_import_status'] = 'partially_imported' if progress.get('messages_scanned') else 'failed' if status=='failed' else 'not_imported' if status=='cancelled' else 'paused'
        history = {'job_id':job['id'], 'buyer_id':buyer['id'], 'job_type':job['job_type'], 'trigger_type':'manual',
                   'status':status, 'completed_at':now(), 'duration':elapsed, 'previous_checkpoint':progress.get('previous_checkpoint',0),
                   'new_checkpoint':state['last_scanned_message_id'], **progress, 'error_summary':error}
        def persist(db):
            get(db,'Buyers',buyer['id']).update(**{k:v for k,v in state.items() if k!='id'})
            key = stable('buyer-history',job['id'],buyer['id'])
            row = next((r for r in db['Buyer_Import_History'] if r['id']==key), None)
            if row:
                row.update(history)
            else:
                add(db,'Buyer_Import_History',id=key,**history)
            if self.repository.remote_operations:
                self.repository.operational('buyer_sync',buyer['id'],state)
                self.repository.update_job(job['id'],finish)
        def finish(row):
            row['buyer_stats'][buyer['id']]=progress
            row['buyer_status'][buyer['id']] = status
            if status=='completed' and buyer['id'] not in row['completed_buyers']:
                row['completed_buyers'].append(buyer['id'])
            if status=='completed':
                for prior_error in row['errors']:
                    if prior_error.get('buyer_id')==buyer['id']:
                        prior_error['resolved_at']=now()
            if status=='failed':
                if buyer['id'] not in row['failed_buyers']:
                    row['failed_buyers'].append(buyer['id'])
                row['errors'].append({'at':now(), 'buyer_id':buyer['id'], 'message':error})
        self.repository.mutate(persist)
        if not self.repository.remote_operations:
            self.repository.operational('buyer_sync',buyer['id'],state)
            self.repository.update_job(job['id'],finish)

    async def run(self, key):
        from telethon.errors import FloodWaitError
        client = None
        try:
            if not self.repository.demo:
                client = self.client()
                await client.connect()
                if not await client.is_user_authorized():
                    raise ValueError('Telegram reconnection required. Run the local login script.')
            chunk_size=(self.repository.operational('import_preferences','config') or {}).get('incremental_chunk_size',10)
            for index,buyer_id in enumerate(self.repository.job(key)['buyer_ids']):
                if index and index%chunk_size==0:
                    await asyncio.sleep(.1)
                job = self.repository.job(key)
                if buyer_id in job['completed_buyers']:
                    continue
                if job['job_status']!='running':
                    return
                buyer = get(self.repository.snapshot(),'Buyers',buyer_id)
                state = self.state(buyer_id)
                first_billing_scan = buyer_id in job.get('recent_buyer_ids', [])
                self.scan_start = job.get('recent_start') if first_billing_scan else job.get('start')
                started = time.monotonic()
                progress = job.get('buyer_stats',{}).get(buyer_id,{})
                state['last_sync_attempt_at'] = now()
                if job['job_type']=='historical':
                    state['historical_import_status'] = 'importing'
                    state.setdefault('historical_import_started_at', now())
                self.repository.operational('buyer_sync',buyer_id,state)
                self.repository.update_job(key,lambda row:row.update(current_buyer_id=buyer_id, stage='Reading conversation'))
                try:
                    if client:
                        from telethon.tl.types import User
                        try:
                            entity = await client.get_entity(int(buyer['telegram_user_id']))
                        except ValueError:
                            # A free host may have restored an older session seed without the entity cache.
                            # Dialog metadata fills the ID/access-hash cache without importing personal messages.
                            await client.get_dialogs()
                            entity = await client.get_entity(int(buyer['telegram_user_id']))
                        if not isinstance(entity,User) or getattr(entity,'bot',False) or getattr(entity,'is_self',False):
                            raise ValueError('Selected conversation is not a private buyer')
                    incremental = job['job_type'] in ('incremental', 'billing') and not first_billing_scan
                    cursor = job['checkpoints'].get(buyer_id, state['last_scanned_message_id'] if incremental else 0)
                    progress.setdefault('previous_checkpoint',state['last_scanned_message_id'])
                    progress.setdefault('started_at',now())
                    boundary = job.get('boundaries',{}).get(buyer_id)
                    if boundary is None:
                        boundary = await self.boundary(client,buyer)
                        self.repository.update_job(key,lambda row:row['boundaries'].update({buyer_id:boundary}))
                    while True:
                        if self.repository.job(key)['job_status']!='running':
                            self.finish_buyer(job,buyer,state,progress,self.repository.job(key)['job_status'],started)
                            return
                        try:
                            messages = await self.fetch_page(client,buyer,cursor,boundary)
                            if not messages:
                                # One catch-up boundary includes messages sent during the initial scan.
                                if job['job_type'] in ('historical','reimport') and not progress.get('caught_up'):
                                    progress['caught_up'] = True
                                    boundary = await self.boundary(client,buyer)
                                    self.repository.update_job(key,lambda row:row['boundaries'].update({buyer_id:boundary}))
                                    if boundary>cursor:
                                        continue
                                break
                            progress, state = self.process_page(key,buyer,messages,progress,state)
                            cursor = max(m.id for m in messages)
                        except FloodWaitError as exc:
                            self.repository.update_job(key,lambda row:row.update(stage='Telegram rate limit wait',wait_seconds=exc.seconds))
                            for _ in range(exc.seconds+1):
                                if self.repository.job(key)['job_status']!='running':
                                    break
                                await asyncio.sleep(1)
                    # Only sources belonging to this buyer, cached once across this job.
                    self.repository.update_job(key,lambda row:row.update(stage='Reconciling spreadsheets'))
                    db = self.repository.snapshot()
                    counts_before={t:len(db[t]) for t in ('Items','Review_Queue')}
                    sheet_ids = {m.get('spreadsheet_id') for m in db['Master_Bills'] if any(b['buyer_id']==buyer_id and b['master_bill_id']==m['id'] for b in db['Buyer_Bills'])}
                    source_errors = []
                    for source in db['Spreadsheet_Sources']:
                        if source['spreadsheet_id'] not in sheet_ids:
                            continue
                        try:
                            self.reader.extract_source(source['id'],buyer_ids={buyer_id})
                        except Exception as exc:
                            source_errors.append(type(exc).__name__)
                    after=self.repository.snapshot()
                    progress['items_created']=progress.get('items_created',0)+len(after['Items'])-counts_before['Items']
                    progress['unresolved_records']=progress.get('unresolved_records',0)+len(after['Review_Queue'])-counts_before['Review_Queue']
                    self.finish_buyer(job,buyer,state,progress,'completed',started)
                    if source_errors:
                        self.repository.update_job(key,lambda row:row['errors'].append({'at':now(),'buyer_id':buyer_id,'message':'Message scan completed; spreadsheet extraction failed. Retry the source after checking access.'}))
                except Exception as exc:
                    # Do not expose message content, credentials or Telegram RPC details in errors.
                    self.finish_buyer(job,buyer,state,progress,'failed',started,'Buyer scan failed ('+type(exc).__name__+'). Check connection/access and retry.')
            def complete(row):
                if row['job_status']=='running':
                    row.update(job_status='completed_with_errors' if any(not error.get('resolved_at') for error in row['errors']) else 'completed',completed_at=now(),stage='Finished; awaiting your next action')
            self.repository.update_job(key,complete)
        except Exception as exc:
            self.repository.update_job(key,lambda row:row.update(job_status='failed',stage='Telegram reconnection or storage recovery required',error_summary=type(exc).__name__))
        finally:
            if client:
                await client.disconnect()
