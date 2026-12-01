from typing import Literal
from fastapi import APIRouter,Depends
from pydantic import BaseModel,ConfigDict,Field
from .domain import get,now
from .mmu import create_batch,create_reports,save_entry,packing_message,validate_selection,mark_sent,handover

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
    reference:str|None=Field(default=None,max_length=500)
    item_id:str|None=None
    master_bill_id:str|None=None
    quantity:int|None=Field(default=None,gt=0)
    arrived_quantity:int|None=Field(default=None,ge=0)
    secured_quantity:int|None=Field(default=None,ge=0)

class Revision(Body):
    revision:int
class ReportHandling(Revision):
    checked_for_buyer:bool|None=None
    search_status:Literal['finding','cannot_find','found']|None=None
    find_next_mmu:bool|None=None
    next_mmu_choice:Literal['unknown','yes','no']|None=None
class ReplacementHandover(Body):
    report_id:str
    quantity:int=Field(gt=0)
class Handover(Revision):
    selections:list[Selection]=Field(default_factory=list,max_length=500)
    unitemized_bill_ids:list[str]=Field(default_factory=list,max_length=500)
    reports:list[ReplacementHandover]=Field(default_factory=list,max_length=500)

def create_router(repo,admin):
    router=APIRouter(prefix='/api',dependencies=[Depends(admin)])

    @router.post('/missing-reports/{key}/handling')
    def handling(key:str,body:ReportHandling):
        from .report_handling import handle_report
        return repo.mutate(lambda db:handle_report(db,key,body.revision,body.model_dump(exclude={'revision'},exclude_none=True)))

    @router.post('/mmu/entries/{key}/sent')
    def sent(key:str,body:Revision):
        return repo.mutate(lambda db:mark_sent(db,key,body.revision))

    @router.post('/mmu/entries/{key}/handover')
    def received(key:str,body:Handover):
        return repo.mutate(lambda db:handover(db,key,body.revision,[s.model_dump() for s in body.selections],body.unitemized_bill_ids,[r.model_dump() for r in body.reports]))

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
            link_changes=body.model_dump(exclude_none=True,exclude={'status','priority','arrived_quantity','secured_quantity'})
            if link_changes:
                item=get(db,'Items',body.item_id) if body.item_id else None
                if item and item['buyer_id']!=row['buyer_id']:raise ValueError('Choose this buyer’s item')
                mid=item['master_bill_id'] if item else body.master_bill_id
                if mid and not any(b['buyer_id']==row['buyer_id'] and b['master_bill_id']==mid and not b.get('dismissed') for b in db['Buyer_Bills']):raise ValueError('Choose this buyer’s order')
                import copy
                row.setdefault('original_report',copy.deepcopy(row))
                row.setdefault('link_history',[]).append({'changed_by':'admin','changed_at':now(),'before':{k:row.get(k) for k in ('item_id','master_bill_id','reference','missing_quantity')},'changes':link_changes})
                if item:row['item_id']=item['id']
                elif 'item_id' in body.model_fields_set:row['item_id']=None
                if mid:row['master_bill_id']=mid
                elif 'master_bill_id' in body.model_fields_set:row['master_bill_id']=None
                if body.reference is not None:row['reference']=body.reference
                if body.quantity is not None:row['missing_quantity']=body.quantity
            for value in (body.arrived_quantity,body.secured_quantity):
                if value is not None and value>(row.get('missing_quantity') or 1):raise ValueError('Replacement availability exceeds report quantity')
            if body.status=='resolved' and row.get('item_id') and get(db,'Items',row['item_id'])['allocations'].get('missing',0):
                raise ValueError('Reconcile the item’s missing quantity before closing the report')
            row.update(**body.model_dump(exclude_none=True,exclude={'item_id','master_bill_id','reference','quantity'}),updated_at=now())
            return row
        return repo.mutate(operation)
    return router
