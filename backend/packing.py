"""Explicit collection confirmations; importing packing evidence alone never receives items."""
from .domain import ELIGIBLE, get, now, transition


def receive_packing(db,key,item_ids,revisions):
    packing=get(db,'Packing_Notifications',key)
    if packing.get('dismissed'):
        raise ValueError('This packing message was removed')
    selected=list(dict.fromkeys(item_ids))
    if not selected:
        raise ValueError('Select at least one purchased item')
    if packing.get('handling_status')=='handled':
        if set(selected)==set(packing.get('handled_item_ids',[])):
            return {'packing':packing,'history_ids':[],'received_quantity':0,'replayed':True,'protected_quantity':0}
        raise ValueError('This message is already handled. Receive additional items from Purchased items.')
    items=[get(db,'Items',item_id) for item_id in selected]
    for item in items:
        if item['buyer_id']!=packing['buyer_id']:
            raise ValueError('Select orders belonging to this packing message’s buyer')
        if revisions.get(item['id'])!=item['revision']:
            raise ValueError('An item changed. Refresh the packing selection and try again.')
    eligible=lambda item:sum(item['allocations'].get(state,0) for state in ELIGIBLE)
    if not any(eligible(i) or i['allocations'].get('received',0) for i in items):
        raise ValueError('Selected items only have flagged, refunded or cancelled quantities. Resolve them separately.')
    history=[]
    protected=sum(i['ordered_quantity']-eligible(i)-i['allocations'].get('received',0) for i in items)
    for item in items:
        if eligible(item):
            entry=transition(db,item,'received',notes=f"Collected via packing message dated {packing.get('message_date','unknown')}",revision=item['revision'])
            entry.update(packing_notification_id=key,collection_date=packing.get('message_date'))
            history.append(entry)
    packing.update(handling_status='handled',handled_at=now(),handled_item_ids=selected,
        handled_bill_ids=list(dict.fromkeys(i['master_bill_id'] for i in items)),
        received_quantity=sum(h['quantity'] for h in history),protected_quantity=protected,
        collected_quantity=sum(i['allocations'].get('received',0) for i in items),
        receipt_history_ids=[h['id'] for h in history])
    # Raw references stay as evidence, but no longer need individual resolution.
    links={l['id'] for l in db['Packing_Links'] if l['packing_notification_id']==key}
    for row in db['Review_Queue']:
        if row.get('kind')=='packing' and row.get('source_id') in {key,*links} and row.get('status')=='open':
            row.update(status='resolved',resolved_at=now(),resolution='Orders explicitly selected and collection confirmed')
    return {'packing':packing,'history_ids':[h['id'] for h in history],
        'received_quantity':packing['received_quantity'],'protected_quantity':protected,'replayed':False}
