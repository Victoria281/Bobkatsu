import copy
import pytest
from backend.domain import add,transition
from backend.order_arrivals import preview,set_arrival,incoming
from backend.buyer_workflows import followup_hold,order_hold
from backend.mmu import available,validate_selection
from backend.packing import receive_packing
from backend.store import empty


def database():
    db=empty()
    for mid in ['a','b']:
        add(db,'Master_Bills',id=mid,bill_name='Old shipment '+mid,hashtags=['#TestGO'],aliases=[])
        add(db,'Buyer_Bills',id='bill-'+mid,buyer_id=mid,master_bill_id=mid,collection_status='collected')
        add(db,'Items',id='item-'+mid,buyer_id=mid,master_bill_id=mid,ordered_quantity=5,
            allocations={'received':2,'missing':1,'pending_refund':1,'cancelled':1})
    add(db,'Master_Bills',id='cf',bill_name='#CF23',hashtags=['#CF23'],aliases=[])
    add(db,'Items',id='cf-item',buyer_id='a',master_bill_id='cf',ordered_quantity=1,allocations={'received':1})
    return db


def update(db,reference,status,request_id='request'):
    return set_arrival(db,reference,status,preview(db,reference)['token'],request_id)


def test_global_incoming_reopens_all_buyers_preserves_issues_and_other_orders():
    db=database();before=copy.deepcopy(db)
    p=preview(db,'testgo')
    assert p['buyers']==2 and p['received_units']==4
    result=set_arrival(db,'#TestGO','incoming',p['token'],'incoming')
    assert result['reopened_units']==4
    for item in db['Items'][:2]:
        assert item['allocations']=={'received':0,'pending':2,'missing':1,'pending_refund':1,'cancelled':1}
        assert followup_hold(db,item) and order_hold(db,item['buyer_id'],item['master_bill_id'])
        assert available(db,item)==0
    assert db['Items'][2]==before['Items'][2]
    assert all(b['collection_status']=='pending' for b in db['Buyer_Bills'])
    assert len(db['Status_History'])==2
    assert set_arrival(db,'#TestGO','incoming',p['token'],'incoming')['replayed']
    assert len(db['Status_History'])==2


def test_arrived_releases_for_packing_without_receiving():
    db=database();update(db,'TestGO','incoming')
    update(db,'#TESTGO','arrived','arrived')
    assert not incoming(db,'a') and available(db,db['Items'][0])==0
    from backend.fulfilment import correct_availability
    item=db['Items'][0]
    correct_availability(db,item['id'],item['revision'],5,5,'Fixture confirms stock and buyer allocation')
    assert available(db,item)==2
    assert db['Items'][0]['allocations']['received']==0
    assert db['Buyer_Bills'][0]['collection_status']=='pending'


def test_preview_conflict_prevents_partial_change_and_exact_matching():
    db=database();p=preview(db,'TestGO');db['Items'][0]['revision']+=1
    before=copy.deepcopy(db)
    with pytest.raises(ValueError,match='changed'):set_arrival(db,'TestGO','incoming',p['token'],'stale')
    assert db==before
    with pytest.raises(ValueError,match='No orders'):preview(db,'test')
    assert not incoming(db,'cf')


def test_incoming_blocks_receipt_and_future_imported_rows():
    db=database();update(db,'TestGO','incoming')
    item=add(db,'Items',id='new',buyer_id='a',master_bill_id='a',ordered_quantity=1,allocations={'pending':1})
    with pytest.raises(ValueError,match='Incoming'):transition(db,item,'received')
    assert available(db,item)==0
    add(db,'Master_Bills',id='empty',bill_name='Unextracted',hashtags=['#TestGO'],aliases=[])
    add(db,'Buyer_Bills',id='empty-bill',buyer_id='a',master_bill_id='empty')
    add(db,'Packing_Notifications',id='notice',buyer_id='a')
    with pytest.raises(ValueError,match='Incoming'):receive_packing(db,'notice',[],{},['empty'])


def test_overlapping_hashtags_remain_held_until_all_incoming_overrides_clear():
    db=database();update(db,'TestGO','incoming')
    update(db,'Old shipment a','incoming','second')
    result=update(db,'TestGO','arrived','release')
    assert result['still_incoming_groups']==1
    assert incoming(db,'a') and not incoming(db,'b')
