import copy
import pytest
from backend.domain import add,get,transition
from backend.fixtures import seed
from backend.importer import ingest
from backend.fulfilment import assumption_preview,import_assumptions,decide_assumption,correct_availability
from backend.mmu import create_batch,available,save_entry,mark_sent,handover,packing_message
from backend.buyer_workflows import save_followup

def setup():
    db=seed();batch=create_batch(db,'Test MMU','qye1dhds');entry=next(e for e in db['MMU_Buyers'] if e['batch_id']==batch['id'])
    item=next(i for i in db['Items'] if i['buyer_id']=='101' and i['allocations'].get('pending',0)>=2)
    return db,entry,item

def body(entry,item,qty=1):return {'revision':entry['revision'],'selections':[{'item_id':item['id'],'quantity':qty,'revision':item['revision']}],'report_ids':[],'unitemized_bill_ids':[]}

def test_billing_only_future_and_historical_reimport_preserve_all_packing_evidence():
    db=seed();notice='We will be packing the following items tomorrow\n#vinvinstocks'
    ingest(db,'101',880,notice)
    preserved=copy.deepcopy({t:db[t] for t in ['Packing_Notifications','Packing_Links']})
    assert ingest(db,'101',880,notice,billing_only=True)=='duplicate'
    assert ingest(db,'101',881,notice,billing_only=True)=='ignored'
    assert all(db[t]==rows for t,rows in preserved.items())
    billing='Hi! Thank you so much for your order from Oshikatsu World - Fee GO\nPlease access the bills HERE!\nItem x2 - $8\nTotal: $8\nPacking and mailing fees will be billed separately.'
    assert ingest(db,'101',882,billing,billing_only=True)=='imported'
    assert db['Source_Messages'][-1]['message_type']=='billing'

def test_unknown_arrival_and_secured_partial_are_independent_of_receipt_states():
    db,e,i=setup();i.pop('arrived_quantity');i.pop('secured_quantity')
    assert available(db,i)==0
    correct_availability(db,i['id'],i['revision'],2,0,'Arrived, not secured')
    assert available(db,i)==0 and i['allocations']=={'pending':2}
    correct_availability(db,i['id'],i['revision'],1,2,'Only one arrived')
    assert available(db,i)==1
    with pytest.raises(ValueError):correct_availability(db,i['id'],i['revision'],3,2,'Too many')

def test_packed_sent_copied_and_partial_handover_are_separate_with_immutable_sent_text():
    db,e,i=setup();save_entry(db,e['id'],body(e,i,2))
    message=e['message'];before=copy.deepcopy(i)
    mark_sent(db,e['id'],e['revision'])
    assert i==before and e['sent_messages'][0]['message']==message and e['status']=='ready'
    save_entry(db,e['id'],body(e,i,1))
    assert e['sent_messages'][0]['message']==message and e['message']!=message
    save_entry(db,e['id'],body(e,i,1),pack=True)
    assert i['allocations'].get('packed')==1 and i['allocations'].get('received',0)==0
    handover(db,e['id'],e['revision'],[{'item_id':i['id'],'quantity':1,'revision':i['revision']}],[])
    assert i['allocations']['received']==1 and i['allocations']['pending']==1
    assert e['handovers'][0]['confirmed_by']=='admin' and e['last_handover_at']
    with pytest.raises(ValueError):handover(db,e['id'],e['revision'],[{'item_id':i['id'],'quantity':1,'revision':i['revision']}],[])

def test_assumption_preview_is_read_only_duplicate_safe_and_partial_confirm_reject_audited():
    db,e,i=setup();entries=[{'buyer_id':'101','reason':'Older C omitted; unconfirmed receipt, review needed','source_ids':[],'selections':[{'item_id':i['id'],'quantity':2}]}]
    before=copy.deepcopy(db);p=assumption_preview(db,entries);assert db==before
    a=import_assumptions(db,entries,p['token'],[p['rows'][0]['id']])[0]
    assert i['allocations'].get('received',0)==0 and i['allocations']['assumed_received']==2 and available(db,i)==0
    duplicate=assumption_preview(db,entries);assert duplicate['rows'][0]['status']=='duplicate'
    assert import_assumptions(db,entries,duplicate['token'],[a['id']])==[]
    decide_assumption(db,a['id'],a['revision'],[{'item_id':i['id'],'quantity':1}],True)
    assert i['allocations']['received']==1 and i['allocations']['assumed_received']==1
    decide_assumption(db,a['id'],a['revision'],[{'item_id':i['id'],'quantity':1}],False)
    assert i['allocations']['pending']==1 and i['allocations']['received']==1
    assert all(d['confirmed_by']=='admin' and d['confirmed_at'] for d in a['decisions'])

def test_committed_receipts_never_reapplied_and_open_missing_report_blocks_assumptions():
    db,e,i=setup();transition(db,i,'received')
    entries=[{'buyer_id':'101','reason':'Old local decision','source_ids':[],'selections':[{'item_id':i['id'],'quantity':1}]}]
    assert assumption_preview(db,entries)['rows'][0]['status']=='already_received'
    add(db,'Discrepancies',buyer_id='101',item_id=i['id'],status='open')
    assert assumption_preview(db,entries)['rows'][0]['status']=='conflict'

def test_partial_unsecured_cf23_mail_order_reserves_only_affected_quantities():
    db,e,i=setup()
    f=save_followup(db,get(db,'Buyers','101'),{'item_ids':[i['id']],'item_quantities':[{'item_id':i['id'],'quantity':1}],'reference':'#CF23','description':'One unit unsecured, planned mail order','kind':'mail_order','whole_order':False,'amount':None,'notes':'Awaiting artist; not dispatch'})
    assert f['dispatch_status']=='planned' and available(db,i)==1
    assert i['allocations']=={'pending':2}
    correct_availability(db,i['id'],i['revision'],2,1,'One procured; other unit planned mail order')
    assert available(db,i)==1

def test_partial_message_lists_actual_quantities_and_same_hashtag_is_grouped():
    db,e,i=setup();m=get(db,'Master_Bills',i['master_bill_id']);m['hashtags']=['#Batch']
    other=add(db,'Master_Bills',bill_name='Second invoice',hashtags=['#Batch'])
    j=add(db,'Items',buyer_id='101',master_bill_id=other['id'],item_name='Other variant',variation='Blue',ordered_quantity=1,allocations={'pending':1},arrived_quantity=1,secured_quantity=1)
    message=packing_message(db,e,[{'item_id':i['id'],'quantity':1},{'item_id':j['id'],'quantity':1}],[],[])
    assert message.count('#Batch')==1 and '(partial)' in message and '× 1' in message and 'Blue' in message

def test_received_purchase_missing_report_stays_independent_until_replacement_handover():
    db,e,i=setup();transition(db,i,'received')
    r=add(db,'Discrepancies',buyer_id='101',item_id=i['id'],master_bill_id=i['master_bill_id'],description='Two replacement pieces',status='open',missing_quantity=2,arrived_quantity=2,secured_quantity=2)
    save_entry(db,e['id'],{'revision':e['revision'],'selections':[],'report_ids':[r['id']],'unitemized_bill_ids':[]},pack=True)
    assert r['status']=='packed' and i['allocations']['received']==2
    handover(db,e['id'],e['revision'],[],[],[{'report_id':r['id'],'quantity':1}])
    assert r['status']=='packed' and r['handed_over_quantity']==1 and i['allocations']['received']==2
    handover(db,e['id'],e['revision'],[],[],[{'report_id':r['id'],'quantity':1}])
    assert r['status']=='resolved' and r['handed_over_by']=='admin' and i['allocations']['received']==2
