import asyncio
import hashlib
import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from .domain import add, get, now, review, stable, uid


class Body(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Sync(Body):
    buyer_ids: list[str] = Field(default_factory=list)
    all_imported: bool = False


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


def create_router(repository, importer, reader, admin):
    router = APIRouter(prefix='/api', dependencies=[Depends(admin)])

    @router.get('/sync/config')
    def configuration():
        return {**{'historical_batch_size':10,'incremental_chunk_size':10,'recent_message_reconciliation_days':7},
                **(repository.operational('import_preferences','config') or {}),
                'sync_mode':'manual_only','automatic_sync_enabled':False,'live_listener_enabled':False,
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

    @router.get('/sync/selection')
    def selection():
        return repository.operational('import_preferences','selection') or {'buyer_ids':[],'batch_size':configuration()['historical_batch_size'],'search':''}

    @router.post('/sync/selection')
    def save_selection(body: Selection):
        known={b['id'] for b in repository.snapshot()['Buyers']}
        if any(key not in known for key in body.buyer_ids):
            raise ValueError('Unknown buyer in selection')
        return repository.operational('import_preferences','selection',{'id':'selection',**body.model_dump()})

    @router.post('/sync')
    def sync(body: Sync):
        ids = [b['id'] for b in importer.eligible()] if body.all_imported else body.buyer_ids
        return importer.start(ids,job_type='incremental')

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
        for dialog in dialogs:
            key=str(dialog['telegram_user_id'])
            old=repository.operational('contacts',key) or {}
            buyer=existing.get(dialog['telegram_user_id'])
            contact={**old,**dialog,'id':key,'buyer_id':buyer['id'] if buyer else None,
                     'classification':old.get('classification','approved' if buyer else 'unreviewed'),
                     'discovered_at':old.get('discovered_at',now()),'last_discovered_at':now(),
                     'reason':'Private conversation discovered; approve before importing'}
            repository.operational('contacts',key,contact)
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
                buyer=next((b for b in db['Buyers'] if b['telegram_user_id']==contact['telegram_user_id']),None)
                return buyer or add(db,'Buyers',telegram_user_id=contact['telegram_user_id'],username=contact['username'],display_name=contact['display_name'],aliases=[],notes='',review_status='unreviewed')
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
                mappings=source.get('batch_mappings',{'default':source.get('mapping_configuration')})
                for mapping in mappings.values():
                    if mapping:
                        reader.import_source(source['id'],mapping)
                repository.mutate(lambda db:get(db,'Spreadsheet_Sources',source['id']).update(refresh_status='completed' if any(mappings.values()) else 'mapping_required'))
                result.append({'source_id':source['id'],'status':'completed' if any(mappings.values()) else 'mapping_required'})
            except Exception as exc:
                repository.mutate(lambda db:get(db,'Spreadsheet_Sources',source['id']).update(refresh_status='failed',error_summary=type(exc).__name__))
                result.append({'source_id':source['id'],'status':'failed'})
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

    return router
