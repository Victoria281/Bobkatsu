"""Explicit collection confirmations; importing packing evidence alone never receives items."""
from .domain import ELIGIBLE, get, now, transition


def keep_cf_review_open(db,packing):
    """Keep excluded CF23 references actionable after other orders were received."""
    import re
    cf=lambda text:bool(re.search(r'\bcf\s*23',text or '',re.I))
    links={l['id'] for l in db['Packing_Links'] if l['packing_notification_id']==packing['id'] and cf(l.get('original_reference'))}
    if not links and not cf(packing.get('original_message','')):
        raise ValueError('This packing message has no CF23 reference to keep open')
    if packing.get('handling_status')!='handled':
        raise ValueError('This packing message is already open')
    packing.update(handling_status=None,revision=packing['revision']+1)
    reopened=[]
    for review in db['Review_Queue']:
        if review.get('kind')=='packing' and review.get('source_id') in links|{packing['id']} and review.get('status')=='resolved' and review.get('resolution')=='Orders explicitly selected and collection confirmed':
            review.update(status='open',revision=review['revision']+1)
            review.pop('resolution',None);review.pop('resolved_at',None)
            reopened.append(review['id'])
    return reopened


def receive_packing(db,key,item_ids,revisions,unitemized_bill_ids=()):
    packing=get(db,'Packing_Notifications',key)
    if packing.get('dismissed'):
        raise ValueError('This packing message was removed')
    selected=list(dict.fromkeys(item_ids))
    unitemized=list(dict.fromkeys(unitemized_bill_ids))
    if not selected and not unitemized:
        raise ValueError('Select at least one item or old order')
    if packing.get('handling_status')=='handled':
        if set(selected)==set(packing.get('handled_item_ids',[])) and set(unitemized)==set(packing.get('unitemized_bill_ids',[])):
            return {'packing':packing,'history_ids':[],'received_quantity':0,'replayed':True,'protected_quantity':0}
        raise ValueError('This message is already handled. Receive additional items from Purchased items.')
    items=[get(db,'Items',item_id) for item_id in selected]
    old_orders=[]
    for bill_id in unitemized:
        bill=get(db,'Master_Bills',bill_id)
        from .order_arrivals import incoming
        if incoming(db,bill_id):
            raise ValueError('This order is Incoming. Mark it Arrived in Settings before receiving it.')
        orders=[b for b in db['Buyer_Bills'] if b['master_bill_id']==bill_id and b['buyer_id']==packing['buyer_id'] and not b.get('dismissed')]
        if bill.get('dismissed') or not orders:
            raise ValueError('Select orders belonging to this packing message’s buyer')
        if any(i['buyer_id']==packing['buyer_id'] and i['master_bill_id']==bill_id for i in db['Items']):
            raise ValueError('This order now has items. Refresh and select its items instead.')
        old_orders.extend(orders)
    for item in items:
        if item['buyer_id']!=packing['buyer_id']:
            raise ValueError('Select orders belonging to this packing message’s buyer')
        if revisions.get(item['id'])!=item['revision']:
            raise ValueError('An item changed. Refresh the packing selection and try again.')
    eligible=lambda item:sum(item['allocations'].get(state,0) for state in ELIGIBLE)
    if not unitemized and not any(eligible(i) or i['allocations'].get('received',0) for i in items):
        raise ValueError('Selected items only have flagged, refunded or cancelled quantities. Resolve them separately.')
    history=[]
    protected=sum(i['ordered_quantity']-eligible(i)-i['allocations'].get('received',0) for i in items)
    for item in items:
        if eligible(item):
            entry=transition(db,item,'received',notes=f"Collected via packing message dated {packing.get('message_date','unknown')}",revision=item['revision'])
            entry.update(packing_notification_id=key,collection_date=packing.get('message_date'))
            history.append(entry)
    packing.update(handling_status='handled',handled_at=now(),handled_item_ids=selected,
        handled_bill_ids=list(dict.fromkeys([*(i['master_bill_id'] for i in items),*unitemized])),
        unitemized_bill_ids=unitemized,
        received_quantity=sum(h['quantity'] for h in history),protected_quantity=protected,
        collected_quantity=sum(i['allocations'].get('received',0) for i in items),
        receipt_history_ids=[h['id'] for h in history])
    packing['revision']+=1
    for order in old_orders:
        order.update(collection_status='collected',collection_basis='manual_without_items',
            collected_on=packing.get('message_date'),collected_at=now(),collection_packing_id=key,
            revision=order['revision']+1)
    if unitemized:
        from .domain import add
        add(db,'Import_Logs',job_type='manual_order_collection',buyer_id=packing['buyer_id'],
            packing_notification_id=key,master_bill_ids=unitemized,quantity=None,
            notes='Admin confirmed old orders collected without item records',completed_at=now())
    # Raw references stay as evidence, but no longer need individual resolution.
    links={l['id'] for l in db['Packing_Links'] if l['packing_notification_id']==key}
    for row in db['Review_Queue']:
        if row.get('kind')=='packing' and row.get('source_id') in {key,*links} and row.get('status')=='open':
            row.update(status='resolved',resolved_at=now(),resolution='Orders explicitly selected and collection confirmed')
    return {'packing':packing,'history_ids':[h['id'] for h in history],
        'received_quantity':packing['received_quantity'],'protected_quantity':protected,'replayed':False}
