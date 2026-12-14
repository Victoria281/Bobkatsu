import copy
import hashlib
import hmac
import os
import secrets
import time
from contextlib import asynccontextmanager
from typing import Literal

from dotenv import load_dotenv
load_dotenv()

from argon2 import PasswordHasher
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from pydantic import BaseModel, ConfigDict, Field

from .domain import ELIGIBLE, STATES, add, get, now, review, stable, transition, uid, undo, validate
from .importer import SpreadsheetReader, TelegramImporter
from .store import Repository

repo = Repository()
reader = SpreadsheetReader(repo)
importer = TelegramImporter(repo, reader)
demo = repo.demo
secret = os.getenv('JWT_SECRET') or (secrets.token_hex(32) if demo else '')
if not demo and (len(secret) < 32 or not os.getenv('ADMIN_PASSWORD_HASH')):
    raise RuntimeError('Live mode requires ADMIN_PASSWORD_HASH and a JWT_SECRET of at least 32 characters')
signer = URLSafeTimedSerializer(secret, salt='oshikatsu-admin')
demo_hash = PasswordHasher().hash('demo-admin') if demo else ''
attempts = {}


@asynccontextmanager
async def lifespan(app):
    repo.initialize()
    importer.recover()
    from .tracker import start_auto_export
    tracker_stop = start_auto_export(repo, os.getenv('TRACKER_SHEET_ID', '').strip())
    try:
        yield
    finally:
        tracker_stop.set()


app = FastAPI(title='Oshikatsu World · Admin API', lifespan=lifespan)
frontend_url = os.getenv('FRONTEND_URL', 'http://localhost:5173').rstrip('/')
app.add_middleware(CORSMiddleware, allow_origins=[frontend_url], allow_credentials=True,
                   allow_methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE'], allow_headers=['Content-Type', 'X-CSRF-Token'])


@app.exception_handler(ValueError)
async def invalid(request, exc):
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=409, content={'detail': str(exc)})


@app.middleware('http')
async def headers(request, call_next):
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Frame-Options'] = 'DENY'
    return response


def admin(request: Request):
    try:
        session = signer.loads(request.cookies.get('session', ''), max_age=8*3600)
    except (BadSignature, SignatureExpired):
        raise HTTPException(401, 'Please sign in')
    if request.method != 'GET':
        if not hmac.compare_digest(request.headers.get('X-CSRF-Token', ''), session['csrf']):
            raise HTTPException(403, 'Invalid CSRF token')
        origin = request.headers.get('origin')
        if origin and origin != frontend_url:
            raise HTTPException(403, 'Invalid request origin')
    return session


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Login(Strict):
    password: str = Field(min_length=1, max_length=1024)


@app.post('/api/auth/login')
def login(body: Login, request: Request, response: Response):
    key = request.client.host if request.client else 'local'
    recent = [t for t in attempts.get(key, []) if time.monotonic()-t < 300]
    if len(recent) >= 10:
        raise HTTPException(429, 'Too many attempts. Try again in five minutes.')
    attempts[key] = [*recent, time.monotonic()]
    try:
        PasswordHasher().verify(demo_hash if demo else os.environ['ADMIN_PASSWORD_HASH'], body.password)
    except Exception:
        raise HTTPException(401, 'Incorrect password')
    attempts.pop(key, None)
    csrf = secrets.token_urlsafe(32)
    response.set_cookie('session', signer.dumps({'admin': True, 'csrf': csrf}), httponly=True,
                        secure=os.getenv('COOKIE_SECURE', 'false').lower() == 'true', samesite='strict', max_age=8*3600)
    return {'csrf': csrf, 'demo': demo}


@app.get('/api/auth/session')
def session(auth=Depends(admin)):
    return {'csrf': auth['csrf'], 'demo': demo}


@app.post('/api/auth/logout')
def logout(response: Response, auth=Depends(admin)):
    response.delete_cookie('session')
    return {'ok': True}


@app.get('/api/health')
def health():
    return {'status': 'ok', 'mode': 'demo' if demo else 'live',
            'operational_storage': 'google_sheets' if repo.remote_operations else 'local_demo'}


@app.get('/api/version')
def version():
    return {'commit':os.getenv('RENDER_GIT_COMMIT') or os.getenv('APP_COMMIT','local'),
            'telegram_import_mode':'billing_only','packing_workflow':'mmu_v2','tracker_workflow':'reviewed_photos_v1'}


@app.get('/api/data')
def data(auth=Depends(admin)):
    from .message_removal import visible_tables
    import json,tempfile
    from fastapi.responses import StreamingResponse
    spool=tempfile.SpooledTemporaryFile(max_size=256*1024,mode='w+b')
    def encode(snapshot):
        jobs=repo.jobs(snapshot);tables=visible_tables(snapshot)
        tables['Buyers']=importer.buyers(snapshot,jobs)
        result={'tables':tables,'jobs':jobs,'demo':demo,'statuses':STATES,
                'workspace_key':stable('workspace',repo.demo,repo.sheet_id if not repo.demo else str(repo.directory.resolve()))}
        for chunk in json.JSONEncoder(ensure_ascii=False,separators=(',',':')).iterencode(result):spool.write(chunk.encode('utf-8'))
        spool.seek(0)
    try:repo.read(encode)
    except Exception:
        spool.close();raise
    def chunks():
        try:
            while chunk:=spool.read(65536):yield chunk
        finally:spool.close()
    return StreamingResponse(chunks(),media_type='application/json')


def list_endpoint(table):
    def endpoint(page: int = Query(default=1, ge=1), limit: int = Query(default=50, ge=1, le=500),
                 search: str = '', status: str | None = None, auth=Depends(admin)):
        from .message_removal import visible_tables
        records = visible_tables(repo.snapshot())[table]
        if search:
            import json
            records = [r for r in records if search.casefold() in json.dumps(r, ensure_ascii=False).casefold()]
        if status:
            records = [r for r in records if r.get('status') == status or r.get('review_status') == status or r.get('refund_status') == status or r.get('allocations', {}).get(status, 0) > 0]
        return {'records': records[(page-1)*limit:page*limit], 'total': len(records), 'page': page, 'limit': limit}
    return endpoint


def detail_endpoint(table):
    def endpoint(key: str, auth=Depends(admin)):
        from .message_removal import visible_tables
        db = visible_tables(repo.snapshot())
        row = get(db, table, key)
        if table == 'Buyers':
            return {**row, 'bills': [b for b in db['Buyer_Bills'] if b['buyer_id'] == key],
                    'items': [i for i in db['Items'] if i['buyer_id'] == key],
                    'packing_history': [p for p in db['Packing_Notifications'] if p['buyer_id'] == key]}
        if table == 'Master_Bills':
            return {**row, 'buyer_bills': [b for b in db['Buyer_Bills'] if b['master_bill_id'] == key],
                    'items': [i for i in db['Items'] if i['master_bill_id'] == key]}
        if table == 'Items':
            return {**row, 'history': [h for h in db['Status_History'] if h['item_id'] == key]}
        if table == 'Packing_Notifications':
            return {**row, 'links': [l for l in db['Packing_Links'] if l['packing_notification_id'] == key]}
        if table == 'Collection_Events':
            history = [h for h in db['Status_History'] if h.get('collection_event_id') == key]
            return {**row, 'history': history, 'items': [i for i in db['Items'] if i['id'] in {h['item_id'] for h in history}]}
        return row
    return endpoint


for route, table in {'buyers': 'Buyers', 'bills': 'Master_Bills', 'items': 'Items', 'packing': 'Packing_Notifications',
                     'events': 'Collection_Events', 'discrepancies': 'Discrepancies', 'refunds': 'Refunds', 'mailing': 'Mailing',
                     'review': 'Review_Queue', 'sources': 'Spreadsheet_Sources', 'media': 'Images'}.items():
    app.add_api_route('/api/'+route, list_endpoint(table), methods=['GET'], name='list_'+table)
    app.add_api_route('/api/'+route+'/{key}', detail_endpoint(table), methods=['GET'], name='detail_'+table)


@app.get('/api/imports')
def import_jobs(auth=Depends(admin)):
    return repo.jobs()


@app.get('/api/imports/{key}')
def import_job(key: str, auth=Depends(admin)):
    row = repo.job(key)
    if not row:
        raise ValueError('Unknown import job')
    return row


@app.get('/api/export')
def export(auth=Depends(admin)):
    return repo.snapshot()


class Allocation(Strict):
    item_ids: list[str] = Field(min_length=1, max_length=500)
    to_status: str
    from_status: str | None = None
    quantity: int | None = Field(default=None, gt=0)
    collection_event_id: str | None = None
    notes: str = Field(default='', max_length=10000)
    revisions: dict[str, int] = Field(default_factory=dict)


class UndoBatch(Strict):
    history_ids: list[str] = Field(min_length=1, max_length=500)


@app.post('/api/history/undo')
def undo_batch(body: UndoBatch, auth=Depends(admin)):
    return repo.mutate(lambda db: [undo(db, key) for key in reversed(list(dict.fromkeys(body.history_ids)))])


@app.post('/api/items/allocate')
def allocate(body: Allocation, auth=Depends(admin)):
    if body.from_status=='assumed_received' or body.to_status=='assumed_received':
        raise ValueError('Use the Assumed received section to stage, confirm or reject receipt assumptions with their evidence.')
    def operation(db):
        return [transition(db, get(db, 'Items', key), body.to_status, body.quantity, body.from_status,
                           body.collection_event_id, body.notes, body.revisions.get(key)) for key in dict.fromkeys(body.item_ids)]
    return repo.mutate(operation)


# Resolve services at request time, including test-isolated repositories.
class _RuntimeService:
    def __init__(self, name):
        self.name = name

    def __getattr__(self, name):
        return getattr(globals()[self.name], name)


from .sync_routes import create_router
app.include_router(create_router(_RuntimeService('repo'), _RuntimeService('importer'), _RuntimeService('reader'), admin))
from .order_arrival_routes import create_router as arrival_router
app.include_router(arrival_router(_RuntimeService('repo'), admin))
from .fulfilment_routes import create_router as fulfilment_router
app.include_router(fulfilment_router(_RuntimeService('repo'),admin))
from .mmu_routes import create_router as create_mmu_router
app.include_router(create_mmu_router(_RuntimeService('repo'),admin))
from .buyer_workflow_routes import create_router as create_buyer_workflow_router
app.include_router(create_buyer_workflow_router(_RuntimeService('repo'),_RuntimeService('importer'),admin))
from .packing_workspace import create_router as create_packing_workspace_router
app.include_router(create_packing_workspace_router(_RuntimeService('repo'), admin))


@app.post('/api/history/{key}/undo')
def undo_history(key: str, auth=Depends(admin)):
    return repo.mutate(lambda db: undo(db, key))


class ItemEdit(Strict):
    revision: int
    item_name: str = Field(min_length=1, max_length=500)
    variation: str = Field(default='', max_length=500)
    ordered_quantity: int = Field(gt=0)
    unit_price: float | None = Field(default=None, ge=0)
    line_total: float | None = Field(default=None, ge=0)
    notes: str = Field(default='', max_length=10000)


@app.patch('/api/items/{key}')
def edit_item(key: str, body: ItemEdit, auth=Depends(admin)):
    def operation(db):
        item = get(db, 'Items', key)
        if item['revision'] != body.revision:
            raise ValueError('Item changed. Refresh first.')
        before = copy.deepcopy(item)
        delta = body.ordered_quantity - item['ordered_quantity']
        if item['allocations'].get('pending', 0) + delta < 0:
            raise ValueError('Reopen allocated quantities to pending before reducing the order')
        item['allocations']['pending'] = item['allocations'].get('pending', 0) + delta
        item.update(body.model_dump(exclude={'revision'}))
        item.update(verified=True, revision=item['revision'] + 1)
        validate(item)
        add(db, 'Status_History', item_id=key, to_status='edit', quantity=abs(delta), before_item=before,
            after_item=copy.deepcopy(item), notes='Manual item correction', changed_at=now())
        return item
    return repo.mutate(operation)


class NewItem(Strict):
    buyer_id: str
    master_bill_id: str
    item_name: str = Field(min_length=1, max_length=500)
    ordered_quantity: int = Field(gt=0)
    unit_price: float | None = Field(default=None, ge=0)
    line_total: float | None = Field(default=None, ge=0)
    variation: str = ''


@app.post('/api/items')
def create_item(body: NewItem, auth=Depends(admin)):
    def operation(db):
        from .importer import import_item
        get(db, 'Buyers', body.buyer_id)
        get(db, 'Master_Bills', body.master_bill_id)
        bb = next((r for r in db['Buyer_Bills'] if r['buyer_id'] == body.buyer_id and r['master_bill_id'] == body.master_bill_id), None)
        bb = bb or add(db, 'Buyer_Bills', buyer_id=body.buyer_id, master_bill_id=body.master_bill_id, source_message_id=None, billing_date=now(), review_status='verified')
        item = import_item(db, bb, body.model_dump(exclude={'buyer_id', 'master_bill_id'}), uid(), None)
        item['verified'] = True
        return item
    return repo.mutate(operation)


class BuyerEdit(Strict):
    display_name: str = Field(min_length=1, max_length=300)
    username: str = Field(max_length=100)
    aliases: list[str] = Field(default_factory=list, max_length=100)
    notes: str = Field(default='', max_length=10000)
    review_status: Literal['verified', 'unreviewed'] = 'unreviewed'


class PastedItems(Strict):
    buyer_id: str
    text: str = Field(min_length=1,max_length=100000)
    commit: bool = False


@app.post('/api/bills/{key}/paste-items')
def paste_bill_items(key: str,body: PastedItems,auth=Depends(admin)):
    from .pasted_items import paste_for_bill
    operation=lambda db:paste_for_bill(db,key,body.buyer_id,body.text,body.commit)
    return repo.mutate(operation) if body.commit else operation(repo.snapshot())


@app.patch('/api/buyers/{key}')
def edit_buyer(key: str, body: BuyerEdit, auth=Depends(admin)):
    return repo.mutate(lambda db: get(db, 'Buyers', key).update(**body.model_dump(), profile_edited_at=now()))


class BuyerTagEdit(Strict):
    tag: Literal['Missing items', 'Follow up']
    enabled: bool


@app.patch('/api/buyers/{key}/tags')
def edit_buyer_tag(key: str, body: BuyerTagEdit, auth=Depends(admin)):
    def operation(db):
        buyer = get(db, 'Buyers', key)
        if buyer.get('dismissed'):
            raise ValueError('This buyer was merged or removed')
        tags = list(buyer.get('tags', []))
        if body.enabled and body.tag not in tags:
            tags.append(body.tag)
        if not body.enabled and body.tag in tags:
            tags.remove(body.tag)
        if tags != buyer.get('tags', []):
            buyer.update(tags=tags, profile_edited_at=now(), revision=buyer['revision'] + 1)
        return buyer
    return repo.mutate(operation)


class Bill(Strict):
    bill_name: str = Field(min_length=1, max_length=500)
    aliases: list[str] = Field(default_factory=list)
    hashtags: list[str] = Field(default_factory=list)
    notes: str = ''


@app.post('/api/bills')
def create_bill(body: Bill, auth=Depends(admin)):
    return repo.mutate(lambda db: add(db, 'Master_Bills', **body.model_dump(), source_type='manual', source_references=[]))


@app.patch('/api/bills/{key}')
def edit_bill(key: str, body: Bill, auth=Depends(admin)):
    def operation(db):
        bill=get(db,'Master_Bills',key)
        values=body.model_dump()
        aliases=values['aliases']
        if bill['bill_name']!=body.bill_name and bill['bill_name'] not in aliases:
            aliases.append(bill['bill_name'])
        bill.update(**values,name_manually_edited=True,revision=bill['revision']+1)
        return bill
    return repo.mutate(operation)


@app.post('/api/bills/recover-names')
def recover_names(buyer_id: str | None = None, auth=Depends(admin)):
    from .bill_names import recover_bill_names
    return {'updated_bill_ids':repo.mutate(lambda db:recover_bill_names(db,buyer_id))}


class Regroup(Strict):
    target_bill_id: str
    buyer_bill_ids: list[str] = Field(min_length=1)


@app.post('/api/bills/regroup')
def regroup(body: Regroup, auth=Depends(admin)):
    def operation(db):
        target = get(db, 'Master_Bills', body.target_bill_id)
        for key in body.buyer_bill_ids:
            bb = get(db, 'Buyer_Bills', key)
            old = get(db, 'Master_Bills', bb['master_bill_id'])
            target['source_references'] = list(dict.fromkeys([*target.get('source_references', []), *old.get('source_references', []), old.get('spreadsheet_url', '')]))
            bb['master_bill_id'] = target['id']
            for item in db['Items']:
                if item['buyer_bill_id'] == key:
                    item['master_bill_id'] = target['id']
                    item['revision'] += 1
        return target
    return repo.mutate(operation)


class Event(Strict):
    event_name: str = Field(min_length=1, max_length=300)
    event_date: str = ''
    event_type: str = 'collection'
    active: bool = True


@app.post('/api/events')
def event(body: Event, auth=Depends(admin)):
    return repo.mutate(lambda db: add(db, 'Collection_Events', **body.model_dump()))


@app.patch('/api/events/{key}')
def edit_event(key: str, body: Event, auth=Depends(admin)):
    return repo.mutate(lambda db: get(db, 'Collection_Events', key).update(**body.model_dump()))


class PackingMatch(Strict):
    master_bill_id: str


@app.delete('/api/packing/{key}')
def remove_packing_message(key: str,auth=Depends(admin)):
    from .message_removal import dismiss_detection
    return repo.mutate(lambda db:dismiss_detection(db,'Packing_Notifications',key))


@app.delete('/api/buyer-bills/{key}')
def remove_billing_message(key: str,auth=Depends(admin)):
    from .message_removal import dismiss_detection
    return repo.mutate(lambda db:dismiss_detection(db,'Buyer_Bills',key))


class PackingReceipt(Strict):
    item_ids: list[str] = Field(default_factory=list,max_length=500)
    revisions: dict[str,int] = Field(default_factory=dict)
    unitemized_bill_ids: list[str] = Field(default_factory=list,max_length=500)


@app.post('/api/packing/{key}/receive')
def confirm_packing_receipt(key: str,body: PackingReceipt,auth=Depends(admin)):
    from .packing import receive_packing
    return repo.mutate(lambda db:receive_packing(db,key,body.item_ids,body.revisions,body.unitemized_bill_ids))


@app.post('/api/packing/{key}/resolve')
def resolve_packing(key: str, body: PackingMatch, auth=Depends(admin)):
    def operation(db):
        link = get(db, 'Packing_Links', key)
        packing = get(db, 'Packing_Notifications', link['packing_notification_id'])
        if not any(b['master_bill_id'] == body.master_bill_id and b['buyer_id'] == packing['buyer_id'] for b in db['Buyer_Bills']):
            raise ValueError('Bill must belong to the packing notification buyer')
        link.update(master_bill_id=body.master_bill_id, item_ids=[], match_status='confirmed', reviewed_at=now())
        return link
    return repo.mutate(operation)


class ReviewAction(Strict):
    action: Literal['confirm', 'accept', 'reject']
    notes: str = ''


@app.post('/api/review/{key}')
def resolve_review(key: str, body: ReviewAction, auth=Depends(admin)):
    def operation(db):
        row = get(db, 'Review_Queue', key)
        if row.get('status') != 'open':
            raise ValueError('Review is already resolved')
        if body.action == 'accept' and row.get('kind') == 'changed_item':
            item = get(db, 'Items', row['source_id'])
            proposal = row['proposed']
            before = copy.deepcopy(item)
            delta = proposal['ordered_quantity'] - item['ordered_quantity']
            if item['allocations'].get('pending', 0) + delta < 0:
                raise ValueError('Reopen allocated quantities before accepting a reduced source quantity')
            item['allocations']['pending'] = item['allocations'].get('pending', 0) + delta
            item.update(proposal)
            item.update(source_signature=stable(proposal), source_values=copy.deepcopy(proposal), verified=True, revision=item['revision']+1)
            validate(item)
            add(db, 'Status_History', item_id=item['id'], to_status='source_accepted', before_item=before,
                after_item=copy.deepcopy(item), quantity=abs(delta), notes=body.notes, changed_at=now())
        elif body.action == 'accept':
            raise ValueError('This proposal requires manual item correction; compare the evidence before editing')
        if body.action == 'confirm' and row.get('kind') in ('changed_item', 'changed_source'):
            raise ValueError('Edit the existing item after comparing the proposal, then reject this proposal to retain your correction.')
        row.update(status='resolved' if body.action in ('confirm', 'accept') else 'rejected', resolution_notes=body.notes, resolved_at=now())
        return row
    return repo.mutate(operation)


class Refund(Strict):
    item_id: str | None = None
    buyer_bill_id: str | None = None
    refund_quantity: int = Field(gt=0)
    proposed_amount: float | None = Field(default=None, allow_inf_nan=False)
    confirmed_amount: float | None = Field(default=None, allow_inf_nan=False)
    refund_status: Literal['pending', 'partial', 'refunded', 'cancelled'] = 'pending'
    notes: str = ''


def save_refund(db, body, key=None):
    if bool(body.item_id) == bool(body.buyer_bill_id):
        raise ValueError('Choose either an item or a buyer bill for this refund')
    item = get(db, 'Items', body.item_id) if body.item_id else None
    bill = get(db, 'Buyer_Bills', body.buyer_bill_id) if body.buyer_bill_id else None
    ordered = item['ordered_quantity'] if item else sum(i['ordered_quantity'] for i in db['Items'] if i['buyer_bill_id'] == bill['id'])
    if body.refund_quantity > ordered:
        raise ValueError('Refund quantity exceeds ordered quantity')
    if body.refund_status in ('partial', 'refunded') and body.confirmed_amount is None:
        raise ValueError('Enter an explicit confirmed refund amount')
    row = get(db, 'Refunds', key) if key else add(db, 'Refunds', buyer_id=(item or bill)['buyer_id'])
    row.update(**body.model_dump(), refunded_at=now() if body.refund_status in ('partial', 'refunded') else None)
    if key:
        row.update(revision=row['revision'] + 1, updated_at=now())
    # Financial confirmation never silently moves physical quantity allocations.
    return row


@app.post('/api/refunds')
def refund(body: Refund, auth=Depends(admin)):
    return repo.mutate(lambda db: save_refund(db, body))


@app.patch('/api/refunds/{key}')
def edit_refund(key: str, body: Refund, auth=Depends(admin)):
    return repo.mutate(lambda db: save_refund(db, body, key))


class Discrepancy(Strict):
    investigation_notes: str = ''
    resolution: str = ''
    status: Literal['open', 'resolved']


@app.patch('/api/discrepancies/{key}')
def edit_discrepancy(key: str, body: Discrepancy, auth=Depends(admin)):
    def operation(db):
        row = get(db, 'Discrepancies', key)
        if body.status == 'resolved' and get(db, 'Items', row['item_id'])['allocations'].get('missing', 0):
            raise ValueError('Resolve the missing quantity allocation before closing this investigation')
        row.update(**body.model_dump(), resolved_at=now() if body.status == 'resolved' else None)
        return row
    return repo.mutate(operation)


class Mailing(Strict):
    item_ids: list[str] = Field(min_length=1)
    tracking_number: str = ''
    notes: str = ''


@app.post('/api/mailing')
def mailing(body: Mailing, auth=Depends(admin)):
    def operation(db):
        items = [get(db, 'Items', key) for key in dict.fromkeys(body.item_ids)]
        buyers = {i['buyer_id'] for i in items}
        if len(buyers) != 1:
            raise ValueError('Create one mailing batch per buyer')
        batch = add(db, 'Mailing', **body.model_dump(), buyer_id=items[0]['buyer_id'], mailing_status='mailed', mailed_at=now())
        for item in items:
            qty = item['allocations'].get('waiting_for_mailing', 0)
            transition(db, item, 'mailed', qty, 'waiting_for_mailing', notes=body.notes)
            add(db, 'Mailing_Items', mailing_id=batch['id'], item_id=item['id'], quantity=qty)
        return batch
    return repo.mutate(operation)


@app.get('/api/telegram/dialogs')
async def dialogs(auth=Depends(admin)):
    return await importer.discover()


class Dialog(Strict):
    telegram_user_id: int
    username: str
    display_name: str


@app.post('/api/telegram/buyers')
def select_buyers(body: list[Dialog], auth=Depends(admin)):
    def operation(db):
        for dialog in body:
            from .buyer_workflows import attach_contact
            attach_contact(db,dialog.model_dump())
        return db['Buyers']
    return repo.mutate(operation)


class ImportJob(Strict):
    buyer_ids: list[str]
    start: str | None = None
    end: str | None = None
    incremental: bool = False
    job_type: str | None = None
    confirmed: bool = False


@app.post('/api/imports')
def start_import(body: ImportJob, auth=Depends(admin)):
    from datetime import date
    for value in [body.start, body.end]:
        if value:
            date.fromisoformat(value)
    if body.start and body.end and body.start > body.end:
        raise ValueError('Start date must precede end date')
    return importer.start(**body.model_dump())


@app.post('/api/imports/{key}/{action}')
def job_action(key: str, action: str, auth=Depends(admin)):
    return importer.control(key, action)


class Mapping(Strict):
    mapping: dict


class SourceReviewNote(Strict):
    note: str = Field(min_length=1, max_length=3000)


@app.patch('/api/sources/{key}/review-note')
def source_review_note(key: str, body: SourceReviewNote, auth=Depends(admin)):
    return reader.annotate_source(key, body.note)


class MappingTemplate(Strict):
    name: str = Field(min_length=1, max_length=200)
    mapping: dict


@app.post('/api/mapping-templates')
def save_mapping_template(body: MappingTemplate, auth=Depends(admin)):
    def operation(db):
        key = stable('mapping_template', body.name)
        row = next((r for r in db['Settings'] if r['id'] == key), None)
        if not row:
            return add(db, 'Settings', id=key, setting_key='mapping_template', setting_value=body.model_dump())
        row['setting_value'] = body.model_dump()
        return row
    return repo.mutate(operation)


@app.get('/api/sources/{key}/tabs')
def tabs(key: str, auth=Depends(admin)):
    source = get(repo.snapshot(), 'Spreadsheet_Sources', key)
    return reader.read(source['spreadsheet_id'], refresh=True)


@app.post('/api/sources/{key}/{action}')
def source_action(key: str, action: str, body: Mapping, auth=Depends(admin)):
    if action not in ('preview', 'import', 'configure'):
        raise ValueError('Unknown source action')
    if action == 'configure':
        return reader.configure_source(key, body.mapping)
    return reader.import_source(key, body.mapping, preview=action == 'preview')


class MediaRequest(Strict):
    filename: str
    content_type: Literal['image/jpeg', 'image/png', 'image/webp']
    size: int = Field(gt=0, le=10*1024*1024)
    file_hash: str = Field(pattern=r'^[a-f0-9]{64}$')


def cloud_setup():
    if demo:
        raise HTTPException(409, 'Cloudinary uploads require live credentials. Demo never uploads private files.')
    required = ('CLOUDINARY_CLOUD_NAME', 'CLOUDINARY_API_KEY', 'CLOUDINARY_API_SECRET')
    if any(not os.getenv(name, '').strip() for name in required):
        raise HTTPException(503, 'Cloudinary is not configured. Set its cloud name, API key and API secret on the backend.')
    import cloudinary
    cloudinary.config(cloud_name=os.environ['CLOUDINARY_CLOUD_NAME'], api_key=os.environ['CLOUDINARY_API_KEY'], api_secret=os.environ['CLOUDINARY_API_SECRET'], secure=True)


@app.post('/api/media/sign')
def sign_upload(body: MediaRequest, auth=Depends(admin)):
    cloud_setup()
    import cloudinary.utils
    existing = next((i for i in repo.snapshot()['Images'] if i['file_hash'] == body.file_hash), None)
    if existing:
        return {'existing': existing}
    # Sign the exact multipart values sent by the browser, including overwrite=false.
    params = {'timestamp': str(int(time.time())), 'public_id': 'oshikatsu/' + uid(), 'type': 'authenticated', 'overwrite': 'false'}
    return {'params': params, 'signature': cloudinary.utils.api_sign_request(params, os.environ['CLOUDINARY_API_SECRET']),
            'api_key': os.environ['CLOUDINARY_API_KEY'], 'cloud_name': os.environ['CLOUDINARY_CLOUD_NAME']}


class MediaRegister(Strict):
    public_id: str
    file_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    image_description: str = ''


@app.post('/api/media/register')
def register_media(body: MediaRegister, auth=Depends(admin)):
    cloud_setup()
    if not body.public_id.startswith('oshikatsu/'):
        raise ValueError('Invalid asset folder')
    import cloudinary.api
    resource = cloudinary.api.resource(body.public_id, resource_type='image', type='authenticated')
    if resource['bytes'] > 10*1024*1024 or resource['format'] not in ('jpg', 'jpeg', 'png', 'webp'):
        import cloudinary.uploader
        cloudinary.uploader.destroy(body.public_id, type='authenticated', invalidate=True)
        raise ValueError('Unsupported or oversized uploaded image')
    def operation(db):
        existing = next((i for i in db['Images'] if i['file_hash'] == body.file_hash), None)
        return existing or add(db, 'Images', **body.model_dump(), cloudinary_public_id=body.public_id, cloudinary_asset_id=resource['asset_id'], format=resource['format'], bytes=resource['bytes'])
    return repo.mutate(operation)


class ImageLink(Strict):
    image_id: str
    entity_type: Literal['Items', 'Products', 'Master_Bills', 'Packing_Notifications', 'Discrepancies', 'Refunds', 'Mailing']
    entity_id: str


@app.post('/api/media/link')
def link_image(body: ImageLink, auth=Depends(admin)):
    def operation(db):
        get(db, 'Images', body.image_id)
        get(db, body.entity_type, body.entity_id)
        return add(db, 'Image_Links', **body.model_dump())
    return repo.mutate(operation)


@app.delete('/api/media/links/{key}')
def unlink(key: str, auth=Depends(admin)):
    def operation(db):
        get(db, 'Image_Links', key)
        db['Image_Links'] = [r for r in db['Image_Links'] if r['id'] != key]
    return repo.mutate(operation)


@app.get('/api/media/{key}/url')
def image_url(key: str, auth=Depends(admin)):
    row = repo.read(lambda db:dict(get(db,'Images',key)))
    if demo and row.get('demo_url'):
        return {'url': row['demo_url']}
    cloud_setup()
    import cloudinary.utils
    url = cloudinary.utils.private_download_url(row['cloudinary_public_id'], row['format'], type='authenticated', attachment=False, expires_at=int(time.time())+300)
    return {'url': url}


@app.delete('/api/media/{key}')
def delete_image(key: str, auth=Depends(admin)):
    cloud_setup()
    def operation(db):
        row = get(db, 'Images', key)
        if any(l['image_id'] == key for l in db['Image_Links']):
            raise ValueError('Remove all image associations before deleting this shared asset')
        import cloudinary.uploader
        cloudinary.uploader.destroy(row['cloudinary_public_id'], type='authenticated', invalidate=True)
        db['Images'].remove(row)
    return repo.mutate(operation)


class TrackerVisibility(Strict):
    title: str = Field(default='', max_length=120)
    status: str = Field(default='', max_length=80)
    handling_note: str = Field(default='', max_length=500)
    include_photo: bool = False


@app.patch('/api/tracker/{kind}/{key}')
def update_tracker_visibility(kind: Literal['missing', 'follow-up'], key: str, body: TrackerVisibility, auth=Depends(admin)):
    from .tracker import set_visibility
    if body.include_photo:
        from .tracker_photos import verify_public_photo
        from .tracker import TABLES as tracker_tables
        verify_public_photo(get(repo.snapshot(),tracker_tables[kind],key).get('tracker_photo_copy_url',''))
    return repo.mutate(lambda db: set_visibility(db,kind,key,body.title.strip(),body.status,body.handling_note.strip(),body.include_photo))


class TrackerPhotoCopy(Strict):
    image_id: str|None = None


@app.get('/api/tracker/{kind}/{key}/original-photo')
def tracker_original_photo(kind:Literal['missing','follow-up'],key:str,auth=Depends(admin)):
    from .tracker_photos import original_photo
    data,mime=original_photo(repo,kind,key)
    return Response(content=data,media_type=mime,headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})


@app.post('/api/tracker/{kind}/{key}/copy-photo')
def copy_tracker_photo(kind:Literal['missing','follow-up'],key:str,body:TrackerPhotoCopy|None=None,auth=Depends(admin)):
    cloud_setup()
    from .tracker_photos import copy_photo
    return copy_photo(repo,kind,key,body.image_id if body else None)


@app.post('/api/tracker/{kind}/{key}/discard-original')
def discard_tracker_photo(kind:Literal['missing','follow-up'],key:str,auth=Depends(admin)):
    from .tracker_photos import discard_original
    return discard_original(repo,kind,key)


class IntakeStage(Strict):
    source: Literal['telegram_topic'] = 'telegram_topic'
    source_key: str = Field(min_length=1,max_length=200)
    submission_id: str = Field(min_length=1,max_length=200)
    username: str = Field(default='',max_length=65)
    kind: Literal['Missing item','Refund follow-up'] = 'Missing item'
    description: str = Field(min_length=1,max_length=20000)
    report_name: str = Field(default='',max_length=120)
    reference: str = Field(default='',max_length=500)
    evidence: dict
    association_uncertain: bool = False
    image_ids: list[str] = Field(default_factory=list,max_length=20)


class IntakeApprove(Strict):
    revision: int
    username: str = Field(min_length=3,max_length=65)
    buyer_id: str|None = None


@app.post('/api/tracker/intake/stage')
def stage_intake(body:IntakeStage,auth=Depends(admin)):
    from .report_intake import stage_record
    return repo.mutate(lambda db:stage_record(db,body.model_dump()))


@app.post('/api/tracker/intake/{key}/approve')
def approve_intake(key:str,body:IntakeApprove,auth=Depends(admin)):
    from .report_intake import approve_record
    def operation(db):
        result=approve_record(db,key,body.revision,body.username,body.buyer_id)
        report=next((r for r in db['Discrepancies'] if r['id']==result.get('report_id')),None)
        if report and not report.get('checked_for_buyer'):
            from .report_handling import handle_report
            handle_report(db,report['id'],report['revision'],{'checked_for_buyer':True})
        return result
    return repo.mutate(operation)


def run_tracker_sync(operation):
    from googleapiclient.errors import HttpError

    sheet_id = os.getenv('TRACKER_SHEET_ID', '').strip()
    if not sheet_id:
        raise HTTPException(503, 'Set TRACKER_SHEET_ID to a separate buyer tracker spreadsheet.')
    try:
        return operation(repo, sheet_id)
    except HttpError as exc:
        if exc.resp.status in (403, 404):
            raise HTTPException(403, 'Share the tracker spreadsheet with the workspace service account as Editor.') from exc
        raise HTTPException(502, 'Google Sheets sync failed. Try again.') from exc


@app.post('/api/tracker/export')
def export_tracker(auth=Depends(admin)):
    from .tracker import sync_export
    return run_tracker_sync(sync_export)


@app.post('/api/tracker/import')
def sync_tracker_submissions(auth=Depends(admin)):
    from .tracker import import_submissions
    return run_tracker_sync(import_submissions)


# Install after every API route so /api remains authoritative.
if os.getenv('STATIC_DIR'):
    from .web import install_frontend
    install_frontend(app,os.environ['STATIC_DIR'])
