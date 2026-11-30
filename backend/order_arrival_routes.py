from typing import Literal
from fastapi import APIRouter, Depends
from pydantic import Field
from .mmu_routes import Body
from .order_arrivals import preview, set_arrival


class Arrival(Body):
    reference:str=Field(min_length=1,max_length=500)
    status:Literal['incoming','arrived']
    token:str=Field(min_length=1,max_length=100)
    request_id:str=Field(min_length=1,max_length=100)


def create_router(repo,admin):
    router=APIRouter(prefix='/api/order-arrivals',dependencies=[Depends(admin)])

    @router.get('/preview')
    def get_preview(reference:str):
        return preview(repo.snapshot(),reference)

    @router.post('')
    def update(body:Arrival):
        return repo.mutate(lambda db:set_arrival(db,body.reference,body.status,body.token,body.request_id))
    return router
