from typing import Literal
from fastapi import APIRouter,Depends
from pydantic import Field
from .mmu_routes import Body,Report
from .mmu import create_reports
from .buyer_workflows import find_buyer,merge_temporary,save_followup
from .domain import add,get,now,stable

class Inbox(Report):
    username:str=Field(min_length=1,max_length=100)
    buyer_id:str|None=None

class Merge(Body):
    target_buyer_id:str

class RecordAction(Body):
    kind:Literal['delete_packing','delete_billing','collect','reclassify_billing','keep_cf_open']
    id:str
    revision:int
    item_ids:list[str]=Field(default_factory=list,max_length=500)
    item_revisions:dict[str,int]=Field(default_factory=dict)
    unitemized_bill_ids:list[str]=Field(default_factory=list,max_length=500)

class RecordEdits(Body):
    request_id:str=Field(min_length=1,max_length=100)
    actions:list[RecordAction]=Field(default_factory=list,max_length=500)
    mark_reviewed:bool=False
    expected_checkpoint:int=0
    expected_review_generation:int=0

class BuyerRecordEdits(RecordEdits):
    buyer_id:str

class RecordEditsBatch(Body):
    entries:list[BuyerRecordEdits]=Field(min_length=1,max_length=10)

class FollowupQuantity(Body):
    item_id:str
    quantity:int=Field(gt=0)

class Followup(Body):
    buyer_id:str|None=None
    username:str=''
    kind:Literal['refund','mail_order']
    item_ids:list[str]=Field(default_factory=list,max_length=500)
    reference:str=Field(default='',max_length=500)
    description:str=Field(default='',max_length=5000)
    tracker_title:str=Field(default='',max_length=120)
    whole_order:bool=False
    amount:float|None=Field(default=None,ge=0,allow_inf_nan=False)
    notes:str=Field(default='',max_length=5000)
    item_quantities:list[FollowupQuantity]=Field(default_factory=list,max_length=500)

class FollowupEdit(Body):
    revision:int
    status:Literal['pending','in_progress','completed','cancelled']
    notes:str=Field(default='',max_length=5000)
    tracking_number:str=Field(default='',max_length=200)
    description:str|None=Field(default=None,max_length=5000)
    dispatch_status:Literal['planned','ordered','dispatched']|None=None

class FollowupBatchEntry(FollowupEdit):
    id:str

class FollowupBatch(Body):
    request_id:str=Field(min_length=1,max_length=100)
    entries:list[FollowupBatchEntry]=Field(min_length=1,max_length=100)

def update_followup(db,key,body):
    row=get(db,'Buyer_Followups',key)
    if row['revision']!=body.revision:
        raise ValueError('This follow-up changed. Refresh first.')
    row.update(**body.model_dump(exclude={'revision','id'},exclude_none=True),revision=row['revision']+1,updated_at=now())
    if body.dispatch_status=='dispatched':row.update(dispatched_at=now(),dispatched_by='admin')
    return row

def create_router(repo,importer,admin):
    router=APIRouter(prefix='/api',dependencies=[Depends(admin)])

    @router.post('/buyers/{key}/record-edits')
    def record_edits(key:str,body:RecordEdits):
        from .record_edits import apply_record_edits
        return repo.mutate(lambda db:apply_record_edits(db,key,body.model_dump()))

    @router.post('/buyer-record-edits/batch')
    def record_edits_batch(body:RecordEditsBatch):
        from .record_edits import apply_record_edits
        if len({entry.buyer_id for entry in body.entries})!=len(body.entries):
            raise ValueError('Choose each buyer only once per batch')
        return repo.mutate(lambda db:[apply_record_edits(db,entry.buyer_id,entry.model_dump(exclude={'buyer_id'})) for entry in body.entries])

    @router.post('/missing-inbox')
    def inbox(body:Inbox):
        def operation(db):
            buyer,created=find_buyer(db,body.username,body.buyer_id)
            reports=create_reports(db,buyer['id'],body.model_dump(exclude={'username','buyer_id'}))
            return {'buyer':buyer,'report':reports[0],'reports':reports,'created':created}
        return repo.mutate(operation)

    @router.post('/buyers/{key}/merge-temporary')
    def merge(key:str,body:Merge):
        if importer.state(body.target_buyer_id)['historical_import_status']!='imported':
            raise ValueError('Choose a buyer whose Telegram history has been imported')
        return repo.mutate(lambda db:merge_temporary(db,key,body.target_buyer_id))

    @router.post('/buyer-followups')
    def create_followup(body:Followup):
        def operation(db):
            if body.buyer_id:
                buyer=get(db,'Buyers',body.buyer_id)
                if buyer.get('dismissed'):
                    raise ValueError('This buyer was merged or removed. Select the current buyer.')
            else:
                buyer,_=find_buyer(db,body.username)
            return save_followup(db,buyer,body.model_dump())
        return repo.mutate(operation)

    @router.patch('/buyer-followups/{key}')
    def edit_followup(key:str,body:FollowupEdit):
        return repo.mutate(lambda db:update_followup(db,key,body))

    @router.post('/buyer-followups/batch')
    def edit_followups(body:FollowupBatch):
        def operation(db):
            receipt=stable('followup-batch',body.request_id)
            signature=stable([entry.model_dump() for entry in body.entries])
            previous=next((r for r in db['Import_Logs'] if r['id']==receipt),None)
            if previous:
                if previous['signature']!=signature:raise ValueError('This request ID was used for different follow-up changes')
                return {**previous['result'],'replayed':True}
            if len({e.id for e in body.entries})!=len(body.entries):raise ValueError('Select each follow-up only once')
            rows=[update_followup(db,e.id,e) for e in body.entries]
            result={'updated_ids':[row['id'] for row in rows]}
            add(db,'Import_Logs',id=receipt,job_type='followup_batch',signature=signature,result=result,completed_at=now())
            return result
        return repo.mutate(operation)
    return router
