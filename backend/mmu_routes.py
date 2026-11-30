from typing import Literal
from fastapi import APIRouter,Depends
from pydantic import BaseModel,ConfigDict,Field
from .domain import get,now
from .mmu import create_batch,create_reports,save_entry,packing_message,validate_selection

class Body(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)

class Batch(Body):
    name:str=Field(min_length=1,max_length=200)
    buyers_text:str=Field(min_length=1,max_length=30000)

class Match(Body):
    buyer_id:str

class Selection(Body):
    item_id:str
    quantity:int=Field(gt=0,le=1000000)
    revision:int

class Draft(Body):
    revision:int
    selections:list[Selection]=Field(default_factory=list,max_length=500)
    report_ids:list[str]=Field(default_factory=list,max_length=500)
    unitemized_bill_ids:list[str]=Field(default_factory=list,max_length=500)

class Report(Body):
    item_id:str|None=None
    item_ids:list[str]=Field(default_factory=list,max_length=500)
    reference:str=Field(default='',max_length=500)
    description:str=Field(default='',max_length=5000)
    tracker_title:str=Field(default='',max_length=120)
    quantity:int=Field(default=1,gt=0,le=1000000)
    priority:Literal['informed','urgent']='urgent'
    image_ids:list[str]=Field(default_factory=list,max_length=10)

class ReportEdit(Body):
    priority:Literal['informed','urgent']|None=None
    status:Literal['open','resolved']|None=None

def create_router(repo,admin):
    router=APIRouter(prefix='/api',dependencies=[Depends(admin)])

    @router.post('/mmu/batches')
    def batch(body:Batch):
        return repo.mutate(lambda db:create_batch(db,body.name,body.buyers_text))

    @router.post('/mmu/entries/{key}/match')
    def match(key:str,body:Match):
        def operation(db):
            entry=get(db,'MMU_Buyers',key)
            if entry['status']!='unmatched':
                raise ValueError('Only unmatched roster rows can be assigned')
            get(db,'Buyers',body.buyer_id)
            if any(e['batch_id']==entry['batch_id'] and e.get('buyer_id')==body.buyer_id for e in db['MMU_Buyers']):
                raise ValueError('This buyer is already in this MMU')
            entry.update(buyer_id=body.buyer_id,status='ready',revision=entry['revision']+1)
            return entry
        return repo.mutate(operation)

    @router.post('/mmu/entries/{key}/preview')
    def preview(key:str,body:Draft):
        db=repo.snapshot();entry=get(db,'MMU_Buyers',key);values=body.model_dump()
        validate_selection(db,entry,values['selections'],values['report_ids'],values['unitemized_bill_ids'])
        return {'message':packing_message(db,entry,values['selections'],values['report_ids'],values['unitemized_bill_ids'])}

    @router.post('/mmu/entries/{key}/draft')
    def draft(key:str,body:Draft):
        return repo.mutate(lambda db:save_entry(db,key,body.model_dump()))

    @router.post('/mmu/entries/{key}/pack')
    def pack(key:str,body:Draft):
        return repo.mutate(lambda db:save_entry(db,key,body.model_dump(),pack=True))

    @router.post('/buyers/{key}/missing-reports')
    def report(key:str,body:Report):
        def operation(db):
            reports=create_reports(db,key,body.model_dump())
            return {'reports':reports,'count':len(reports)} if body.item_ids else reports[0]
        return repo.mutate(operation)

    @router.patch('/missing-reports/{key}')
    def edit_report(key:str,body:ReportEdit):
        def operation(db):
            row=get(db,'Discrepancies',key)
            if body.status=='resolved' and row.get('item_id') and get(db,'Items',row['item_id'])['allocations'].get('missing',0):
                raise ValueError('Reconcile the item’s missing quantity before closing the report')
            row.update(**body.model_dump(exclude_none=True),updated_at=now())
            return row
        return repo.mutate(operation)
    return router
