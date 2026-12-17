import hashlib
import json
import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from .billing_review import BillingEdits, apply_review, project_review
from .domain import add, get, now, review, stable, uid


class Body(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Sync(Body):
    buyer_ids: list[str] = Field(default_factory=list)
    all_imported: bool = False


class UsernameSync(Body):
    usernames: str = Field(min_length=1, max_length=15000)


def resolve_sync_usernames(importer, text):
    handles = dict.fromkeys(value.lstrip('@').casefold() for value in re.split(r'[\s,;]+', text.strip()) if value)
    if not handles or len(handles) > 200 or any(not re.fullmatch(r'[a-z0-9_.]{3,64}', value) for value in handles):
        raise ValueError('Enter 1 to 200 Telegram usernames, separated by spaces, commas or new lines.')
    matches = {handle: [] for handle in handles}
    for buyer in importer.buyers():
        names = {(value or '').strip().lstrip('@').casefold()
                 for value in [buyer.get('username'), *(buyer.get('aliases') or [])]}
        for handle in names.intersection(matches):
            matches[handle].append(buyer)

    selected = {}
    skipped = []
    for handle, match in matches.items():
        if len(match) != 1:
            skipped.append({'handle': handle, 'reason': 'Matches multiple buyers' if match else 'Buyer not found'})
            continue
        buyer = match[0]
        if buyer.get('ignored') or buyer['excluded_from_import'] or buyer['approval_status'] != 'approved':
            skipped.append({'handle': handle, 'reason': 'Buyer is excluded or awaiting approval'})
        elif not buyer.get('telegram_user_id'):
            skipped.append({'handle': handle, 'reason': 'Telegram chat not linked'})
        else:
            selected.setdefault(buyer['id'], handle)
    return selected, skipped


class Classification(Body):
    action: str
    reason: str = ''


class BuyerSettings(Body):
    approval_status: str = 'approved'
    excluded_from_import: bool = False
    exclusion_reason: str = ''


class Preferences(Body):
    historical_batch_size: int = Field(default=10, ge=1, le=200)
    incremental_chunk_size: int = Field(default=10, ge=1, le=50)
    recent_message_reconciliation_days: int = Field(default=7, ge=1, le=365)


class Selection(Body):
    buyer_ids: list[str] = Field(default_factory=list, max_length=500)
    batch_size: int = Field(default=10, ge=1, le=200)
    search: str = Field(default='', max_length=300)
    selection_version: int = Field(default=2,ge=2,le=2)


class SelectedImport(Body):
    selection_ids: list[str] = Field(min_length=1,max_length=500)
    start: str | None = None
    end: str | None = None


class BillExtraction(Body):
    buyer_id: str
    spreadsheet_url: str | None = None


def create_router(repository, importer, reader, admin):
    router = APIRouter(prefix='/api', dependencies=[Depends(admin)])

    @router.get('/sync/config')
    def configuration():
        return {**{'historical_batch_size':10,'incremental_chunk_size':10,'recent_message_reconciliation_days':7},
                **(repository.operational('import_preferences','config') or {}),
                'sync_mode':'manual_only','telegram_import_mode':'billing_only','automatic_sync_enabled':False,'live_listener_enabled':False,
                'next_scheduled_sync':None,'timezone':'Asia/Singapore',
                'operational_storage':'google_sheets' if repository.remote_operations else 'local_demo'}

    @router.post('/sync/config')
    def preferences(body: Preferences):
        return repository.operational('import_preferences','config',{'id':'config',**body.model_dump()})

    @router.get('/sync/buyers')
    def buyers():
        return importer.buyers()

    @router.get('/sync/next-batch')
    def batch(size: int = Query(default=10,ge=1,le=200),search: str=''):
        return importer.next_batch(size,search)

    @router.get('/sync/import-queue')
    def import_queue():
        from .import_selection import queue
        return queue(importer)

    @router.post('/sync/import-selected')
    def import_selected(body: SelectedImport):
        from .import_selection import register_selected
        from datetime import date
        for value in (body.start,body.end):
            if value:
                date.fromisoformat(value)
        if bool(body.start)!=bool(body.end) or body.start and body.start>body.end:
            raise ValueError('Provide both dates in chronological order for a custom range')
        with importer.guard:
            if any(t.is_alive() for t in importer.threads.values()) or any(j['job_status'] in ('running','pending') for j in repository.jobs()):
                raise ValueError('An import is already running')
            kind='range' if body.start else 'historical'
            ids=register_selected(importer,body.selection_ids,kind)
            return importer.start(ids,job_type=kind,start=body.start,end=body.end)

    @router.post('/sync/exclude-selected')
    def exclude_selection(body: Selection):
        from .import_selection import exclude_selected
        exclude_selected(importer,body.buyer_ids)
        return {'excluded':len(set(body.buyer_ids))}

    @router.get('/sync/selection')
    def selection():
        saved=repository.operational('import_preferences','selection')
        if saved is not None and saved.get('selection_version')==2:
            return saved
        size=(saved or {}).get('batch_size',configuration()['historical_batch_size'])
        search=(saved or {}).get('search','')
        return {'buyer_ids':[b['id'] for b in importer.next_batch(size,search)],'batch_size':size,'search':search,'selection_version':2}

    @router.post('/sync/selection')
    def save_selection(body: Selection):
        from .import_selection import queue
        known={b['id'] for b in queue(importer)}
        if any(key not in known for key in body.buyer_ids):
            raise ValueError('Unknown buyer in selection')
        return repository.operational('import_preferences','selection',{'id':'selection',**body.model_dump()})

    @router.post('/sync')
    def sync(body: Sync):
        ids = [b['id'] for b in importer.eligible()] if body.all_imported else body.buyer_ids
        return importer.start(ids,job_type='incremental')

    @router.post('/sync/usernames')
    async def sync_usernames(body: UsernameSync):
        from fastapi.concurrency import run_in_threadpool

        selected, skipped = await run_in_threadpool(resolve_sync_usernames, importer, body.usernames)
        unresolved = {row['handle'] for row in skipped
                      if row['reason'] in ('Buyer not found', 'Telegram chat not linked')}
        if unresolved:
            dialogs = await importer.discover()
            def link():
                from .buyer_workflows import attach_contact

                contacts = {str(row['telegram_user_id']): row for row in repository.operational_all('contacts')}

                def persist(db):
                    buyers = {str(row['telegram_user_id']): row for row in importer.buyers(db)
                              if row.get('telegram_user_id')}
                    blocked = {str(row['telegram_user_id']) for row in db['Buyers']
                               if row.get('telegram_user_id') and (row.get('dismissed') or row.get('ignored'))}
                    linked = {}
                    rejected = {}
                    for dialog in dialogs:
                        handle = (dialog.get('username') or '').casefold()
                        if handle not in unresolved:
                            continue
                        telegram_id = str(dialog['telegram_user_id'])
                        buyer = buyers.get(telegram_id)
                        if (telegram_id in blocked or contacts.get(telegram_id, {}).get('classification') == 'excluded'
                                or buyer and (buyer['excluded_from_import'] or buyer['approval_status'] != 'approved')):
                            rejected[handle] = 'Buyer is excluded or awaiting approval'
                            continue
                        buyer = attach_contact(db, dialog)
                        linked.setdefault(buyer['id'], handle)
                    return linked, rejected

                return repository.mutate(persist)

            if any((dialog.get('username') or '').casefold() in unresolved for dialog in dialogs):
                linked, rejected = await run_in_threadpool(link)
                for buyer_id, handle in linked.items():
                    selected.setdefault(buyer_id, handle)
                resolved = set(linked.values())
            else:
                resolved, rejected = set(), {}
            skipped = [{'handle': row['handle'],
                        'reason': rejected.get(row['handle'], 'No matching private Telegram chat')}
                       if row['handle'] in unresolved else row
                       for row in skipped if row['handle'] not in resolved]
        job = await run_in_threadpool(importer.start, list(selected), job_type='billing') if selected else None
        return {'job': job, 'buyers': selected, 'skipped': skipped}

    def review_job(key):
        job = repository.job(key)
        if not job or job.get('job_type') not in ('incremental', 'billing'):
            raise ValueError('Billing sync batch not found.')
        if job.get('job_status') in ('running', 'pending'):
            raise ValueError('Wait for billing sync to finish before reviewing the batch.')
        return job

    @router.get('/sync/billing-review/{key}')
    def billing_review(key: str):
        job = review_job(key)
        db = repository.read_tables('Source_Messages', 'Master_Bills', 'Buyer_Bills', 'Items')
        return project_review(db, job)

    @router.put('/sync/billing-review/{key}')
    def save_billing_review(key: str, body: BillingEdits):
        job = review_job(key)
        return repository.mutate(lambda db: apply_review(db, job, body))

    @router.get('/sync/buyers/{key}')
    def buyer_state(key: str):
        return importer.state(key)

    @router.patch('/sync/buyers/{key}')
    def settings(key: str, body: BuyerSettings):
        return importer.set_buyer(key,**body.model_dump())

    @router.get('/sync/buyers/{key}/history')
    def history(key: str):
        get(repository.snapshot(),'Buyers',key)
        return {'records':[h for h in repository.snapshot()['Buyer_Import_History'] if h['buyer_id']==key],
                'jobs':[j for j in repository.jobs() if key in j['buyer_ids']]}

    @router.post('/sync/buyers/{key}')
    def sync_buyer(key: str):
        return importer.start([key],job_type='incremental')

    @router.post('/sync/buyers/{key}/recent')
    def recent(key: str):
        days=configuration()['recent_message_reconciliation_days']
        today=datetime.now(timezone.utc).date()
        return importer.start([key],job_type='recent',start=(today-timedelta(days=days)).isoformat(),end=today.isoformat())

    @router.get('/telegram/contacts')
    def contacts():
        return sorted(repository.operational_all('contacts'),key=lambda c:int(c['telegram_user_id']))

    @router.post('/telegram/discover')
    async def discover():
        dialogs = await importer.discover()
        db=repository.snapshot()
        existing={b['telegram_user_id']:b for b in db['Buyers']}
        previous={str(c['telegram_user_id']):c for c in repository.operational_all('contacts')}
        updates=[]
        for dialog in dialogs:
            key=str(dialog['telegram_user_id'])
            old=previous.get(key,{})
            buyer=existing.get(dialog['telegram_user_id'])
            contact={**old,**dialog,'id':key,'buyer_id':buyer['id'] if buyer else None,
                     'classification':old.get('classification','approved' if buyer else 'unreviewed'),
                     'discovered_at':old.get('discovered_at',now()),'last_discovered_at':now(),
                     'reason':'Private conversation discovered; select it in Historical Import to import'}
            updates.append(('contacts',key,contact))
        repository.operational_batch(updates)
        # Refresh identity without discarding historical handles, notes or verified records.
        changes=[(existing[d['telegram_user_id']],d) for d in dialogs if d['telegram_user_id'] in existing and (existing[d['telegram_user_id']].get('username')!=d['username'] or existing[d['telegram_user_id']].get('display_name')!=d['display_name'])]
        if changes:
            def update(db):
                for old,dialog in changes:
                    buyer=get(db,'Buyers',old['id'])
                    if buyer.get('username') and buyer['username']!=dialog['username']:
                        buyer['aliases']=list(dict.fromkeys([*buyer.get('aliases',[]),buyer['username']]))
                    buyer.update(username=dialog['username'],display_name=dialog['display_name'])
            repository.mutate(update)
        return contacts()

    @router.post('/telegram/contacts/{key}')
    def classify(key: str, body: Classification):
        contact=repository.operational('contacts',key)
        if not contact:
            raise ValueError('Discover this conversation first')
        if body.action not in ('approve','exclude','potential','unreviewed'):
            raise ValueError('Unknown classification')
        if body.action=='approve':
            def approve(db):
                from .buyer_workflows import attach_contact
                return attach_contact(db,contact)
            buyer=repository.mutate(approve)
            contact['buyer_id']=buyer['id']
            importer.set_buyer(buyer['id'],excluded_from_import=False)
        elif contact.get('buyer_id'):
            importer.set_buyer(contact['buyer_id'],approval_status='approved' if body.action=='exclude' else body.action,
                               excluded_from_import=body.action=='exclude',exclusion_reason=body.reason)
        contact.update(classification='approved' if body.action=='approve' else 'excluded' if body.action=='exclude' else body.action,exclusion_reason=body.reason)
        repository.operational('contacts',key,contact)
        return contact

    @router.post('/telegram/connection')
    async def connection():
        if repository.demo:
            return {'status':'demo','message':'Mock Telegram connection; live credentials are not used'}
        client=importer.client()
        try:
            await client.connect()
            return {'status':'connected' if await client.is_user_authorized() else 'reconnection_required'}
        except Exception:
            return {'status':'reconnection_required','message':'Check credentials and run the secure local login script'}
        finally:
            await client.disconnect()

    def refresh_sources(sources,buyer_id=None):
        result=[]
        for source in sources:
            if source.get('dismissed'):
                continue
            attempted=now()
            repository.mutate(lambda db:get(db,'Spreadsheet_Sources',source['id']).update(last_refresh_attempt_at=attempted,refresh_status='refreshing'))
            try:
                content=reader.read(source['spreadsheet_id'],refresh=True)
                content_hash=hashlib.sha256(json.dumps(content,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
                def checkpoint(db):
                    row=get(db,'Spreadsheet_Sources',source['id'])
                    if row.get('content_hash') and row['content_hash']!=content_hash:
                        review(db,'Spreadsheet data changed; inspect mappings and proposed item changes',source['id'],'spreadsheet_changed',{'content_hash':content_hash})
                        row['last_data_change_at']=now()
                    row.update(content_hash=content_hash,last_successful_refresh_at=now(),refresh_status='fetched',cache_timestamp=now())
                repository.mutate(checkpoint)
                report=reader.extract_source(source['id'],buyer_ids={buyer_id} if buyer_id else None)
                repository.mutate(lambda db:get(db,'Spreadsheet_Sources',source['id']).update(refresh_status='completed',error_summary=''))
                result.append({'source_id':source['id'],'status':'completed','report':report})
            except Exception as exc:
                repository.mutate(lambda db:get(db,'Spreadsheet_Sources',source['id']).update(refresh_status='failed',error_summary=type(exc).__name__))
                message=str(exc) if isinstance(exc,ValueError) else 'Spreadsheet extraction failed. Check source access and column mapping in Spreadsheet Sources.'
                result.append({'source_id':source['id'],'status':'failed','error':message})
        def audit(db):
            refresh_id=uid()
            add(db,'Import_Logs',id=refresh_id,job_type='spreadsheet_refresh',trigger_type='manual',completed_at=now(),results=result)
            if buyer_id:
                add(db,'Buyer_Import_History',job_id=refresh_id,buyer_id=buyer_id,job_type='spreadsheet_refresh',trigger_type='manual',
                    status='completed_with_errors' if any(r['status']=='failed' for r in result) else 'completed',completed_at=now(),sources=result)
        repository.mutate(audit)
        return result

    @router.post('/sync/sources/refresh')
    def refresh_all():
        return refresh_sources(repository.snapshot()['Spreadsheet_Sources'])

    @router.post('/sync/sources/{key}/refresh')
    def refresh_source(key: str):
        return refresh_sources([get(repository.snapshot(),'Spreadsheet_Sources',key)])

    @router.post('/sync/buyers/{key}/sources')
    def refresh_buyer_sources(key: str):
        db=repository.snapshot()
        get(db,'Buyers',key)
        masters={bb['master_bill_id'] for bb in db['Buyer_Bills'] if bb['buyer_id']==key}
        sheets={m.get('spreadsheet_id') for m in db['Master_Bills'] if m['id'] in masters}
        return refresh_sources([s for s in db['Spreadsheet_Sources'] if s['spreadsheet_id'] in sheets],key)

    @router.post('/sync/bills/{key}/extract')
    def extract_bill(key: str,body: BillExtraction):
        import re
        db=repository.snapshot()
        bill=get(db,'Master_Bills',key)
        get(db,'Buyers',body.buyer_id)
        if not any(bb['master_bill_id']==key and bb['buyer_id']==body.buyer_id for bb in db['Buyer_Bills']):
            raise ValueError('This bill does not belong to the selected buyer')
        supplied=body.spreadsheet_url or bill.get('spreadsheet_url','')
        match=re.match(r'^https://docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]+)(?:/|$)',supplied)
        spreadsheet_id=bill.get('spreadsheet_id') or (match[1] if match else None)
        if not spreadsheet_id:
            raise ValueError('No spreadsheet link is associated with this bill. Add the original Google Sheets URL.')
        if body.spreadsheet_url and (not match or bill.get('spreadsheet_id') and match[1]!=bill['spreadsheet_id']):
            raise ValueError('The URL must be a Google spreadsheet matching this bill’s original source')
        def associate(db):
            row=get(db,'Master_Bills',key)
            row.update(spreadsheet_id=spreadsheet_id,spreadsheet_url=f'https://docs.google.com/spreadsheets/d/{spreadsheet_id}/edit',source_type='sheets')
            source=next((s for s in db['Spreadsheet_Sources'] if s['spreadsheet_id']==spreadsheet_id),None)
            return source or add(db,'Spreadsheet_Sources',spreadsheet_id=spreadsheet_id,spreadsheet_url=row['spreadsheet_url'],
                spreadsheet_name=row['bill_name'],mapping_configuration={},access_status='pending',import_status='pending')
        source=repository.mutate(associate)
        return refresh_sources([source],body.buyer_id)

    return router
