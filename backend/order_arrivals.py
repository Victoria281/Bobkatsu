"""Administrator arrival overrides for an exact order name or hashtag."""
import re
from .domain import add, now, stable, transition


def reference_key(value):
    return re.sub(r'\s+', ' ', str(value).strip().lstrip('#')).casefold()


def bill_references(bill):
    return {reference_key(v) for v in [bill['bill_name'], *bill.get('hashtags', []), *bill.get('aliases', [])] if str(v).strip()}


def incoming(db, bill_id):
    bill=next((b for b in db.get('Master_Bills',[]) if b['id']==bill_id),None)
    if not bill:return False
    refs=bill_references(bill)
    return any(s.get('setting_key')=='order_arrival' and s.get('setting_value',{}).get('status')=='incoming'
               and s['setting_value'].get('reference_key') in refs for s in db.get('Settings',[]))


def scope(db, reference):
    key=reference_key(reference)
    if not key:raise ValueError('Choose an order name or hashtag')
    bills=[b for b in db['Master_Bills'] if not b.get('dismissed') and key in bill_references(b)]
    if not bills:raise ValueError('No orders match this exact name or hashtag')
    ids={b['id'] for b in bills}
    items=[i for i in db['Items'] if not i.get('dismissed') and i['master_bill_id'] in ids]
    orders=[b for b in db['Buyer_Bills'] if not b.get('dismissed') and b['master_bill_id'] in ids]
    settings=[s for s in db['Settings'] if s.get('setting_key')=='order_arrival' and s.get('setting_value',{}).get('reference_key')==key]
    token=stable('order-arrival-preview',key,[(t,[(r['id'],r.get('revision',1)) for r in rows]) for t,rows in [('bills',bills),('items',items),('orders',orders),('settings',settings)]])
    return key,bills,items,orders,settings,token


def preview(db,reference):
    key,bills,items,orders,settings,token=scope(db,reference)
    return {'reference':reference,'token':token,'bill_groups':len(bills),'buyers':len({r['buyer_id'] for r in orders+items}),
            'item_rows':len(items),'received_units':sum(i['allocations'].get('received',0) for i in items),
            'collected_order_records':sum(b.get('collection_status')=='collected' for b in orders),
            'status':'incoming' if any(incoming(db,b['id']) for b in bills) else 'arrived'}


def set_arrival(db,reference,status,token,request_id):
    receipt_id=stable('order-arrival-request',request_id)
    signature=stable(reference_key(reference),status,token)
    previous=next((r for r in db['Import_Logs'] if r['id']==receipt_id),None)
    if previous:
        if previous['signature']!=signature:raise ValueError('This request ID was used for a different update')
        return {**previous['result'],'replayed':True}
    key,bills,items,orders,settings,current_token=scope(db,reference)
    if token!=current_token:raise ValueError('These orders changed. Preview them again before saving.')
    if status not in ('incoming','arrived'):raise ValueError('Choose incoming or arrived')
    history=[];reopened=0
    if status=='incoming':
        for item in items:
            quantity=item['allocations'].get('received',0)
            if quantity:
                h=transition(db,item,'pending',quantity,'received',notes=f'Admin marked {reference} incoming globally; received default reopened for all buyers.',revision=item['revision'])
                history.append(h['id']);reopened+=quantity
        for order in orders:
            if order.get('collection_status')=='collected':
                order.update(collection_status='pending',collection_basis='global_incoming_override',revision=order['revision']+1,updated_at=now())
    row=settings[0] if settings else add(db,'Settings',id=stable('order-arrival',key),setting_key='order_arrival')
    row.update(setting_value={'reference_key':key,'reference':reference,'status':status},revision=row['revision']+1,updated_at=now())
    result={'reference':reference,'status':status,'bill_groups':len(bills),'reopened_units':reopened,'history_count':len(history),
            'still_incoming_groups':sum(incoming(db,b['id']) for b in bills)}
    add(db,'Import_Logs',id=receipt_id,job_type='global_order_arrival',signature=signature,result=result,completed_at=now())
    return result
