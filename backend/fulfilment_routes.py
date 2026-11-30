from fastapi import APIRouter,Depends
from pydantic import Field
from .mmu_routes import Body,Selection
from .fulfilment import correct_availability,assumption_preview,import_assumptions,decide_assumption
from .domain import get,add,now

class Availability(Body):
    revision:int
    arrived_quantity:int|None=Field(default=None,ge=0)
    secured_quantity:int|None=Field(default=None,ge=0)
    notes:str=Field(default='',max_length=5000)
class OrderAvailability(Body):
    revision:int
    arrived:bool|None=None
    secured:bool|None=None
    notes:str=Field(default='',max_length=5000)
class AssumptionSelection(Body):
    item_id:str
    quantity:int=Field(gt=0)
class Assumption(Body):
    buyer_id:str
    reason:str=Field(min_length=1,max_length=5000)
    source_ids:list[str]=Field(default_factory=list,max_length=100)
    selections:list[AssumptionSelection]=Field(min_length=1,max_length=500)
class AssumptionImport(Body):
    entries:list[Assumption]=Field(min_length=1,max_length=500)
    token:str=''
    selected_ids:list[str]=Field(default_factory=list,max_length=500)
class Decision(Body):
    revision:int
    selections:list[AssumptionSelection]=Field(min_length=1,max_length=500)
    confirm:bool

def create_router(repo,admin):
    router=APIRouter(prefix='/api',dependencies=[Depends(admin)])
    @router.patch('/buyer-bills/{key}/availability')
    def order_availability(key:str,body:OrderAvailability):
        def operation(db):
            bill=get(db,'Buyer_Bills',key)
            if bill['revision']!=body.revision:raise ValueError('Order changed. Refresh first.')
            bill.update(arrival_confirmed=body.arrived,secured_confirmed=body.secured,availability_notes=body.notes,availability_corrected_at=now(),revision=bill['revision']+1)
            add(db,'Import_Logs',job_type='order_availability_correction',buyer_id=bill['buyer_id'],buyer_bill_id=key,arrived=body.arrived,secured=body.secured,notes=body.notes,confirmed_by='admin',confirmed_at=now())
            return bill
        return repo.mutate(operation)
    @router.patch('/items/{key}/availability')
    def availability(key:str,body:Availability):
        return repo.mutate(lambda db:correct_availability(db,key,body.revision,body.arrived_quantity,body.secured_quantity,body.notes))
    @router.post('/receipt-assumptions/preview')
    def preview(body:AssumptionImport):
        return assumption_preview(repo.snapshot(),[e.model_dump() for e in body.entries])
    @router.post('/receipt-assumptions/import')
    def apply(body:AssumptionImport):
        return repo.mutate(lambda db:import_assumptions(db,[e.model_dump() for e in body.entries],body.token,body.selected_ids))
    @router.post('/receipt-assumptions/{key}/decide')
    def decide(key:str,body:Decision):
        return repo.mutate(lambda db:decide_assumption(db,key,body.revision,[s.model_dump() for s in body.selections],body.confirm))
    return router
