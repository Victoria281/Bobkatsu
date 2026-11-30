"""One atomic, idempotent save for staged buyer record edits."""
from .domain import add,get,now,stable
from .message_removal import dismiss_detection
from .packing import receive_packing

def move_to_billing(db,row):
    if row.get('handling_status')=='handled':
        raise ValueError('This notification has collection history. Keep that history and use Delete to hide it instead.')
    source=get(db,'Source_Messages',row.get('source_message_id'))
    from .parsing import parse_message
    if parse_message(source['original_message'],source.get('extracted_links',[]))['kind']!='billing':
        raise ValueError('This message has no clear billing evidence. Unselect it or delete it as a false detection.')
    from .importer import ingest
    db['Source_Messages'].remove(source)
    ingest(db,row['buyer_id'],source['telegram_message_id'],source['original_message'],source.get('extracted_links',[]),source.get('message_date'))
    current=get(db,'Source_Messages',source['id'])
    protected={k:current[k] for k in ('message_type','original_message','extracted_links')}
    current.update(source);current.update(protected);current.pop('ignored',None)
    row.update(dismissed=True,reclassified_to='billing',reclassified_at=now())
    links={link['id'] for link in db['Packing_Links'] if link['packing_notification_id']==row['id']}
    for link in db['Packing_Links']:
        if link['id'] in links:
            link['dismissed']=True
    for entry in db['Review_Queue']:
        if entry.get('kind')=='packing' and entry.get('source_id') in {row['id'],*links} and entry.get('status')=='open':
            entry.update(status='resolved',resolution='Reclassified as billing',resolved_at=now())

def apply_record_edits(db,buyer_id,body):
    buyer=get(db,'Buyers',buyer_id)
    if buyer.get('dismissed'):
        raise ValueError('This buyer was merged or removed')
    receipt_id=stable('buyer-record-edits',buyer_id,body['request_id'])
    signature=stable(body['actions'],body['mark_reviewed'])
    previous=next((r for r in db['Import_Logs'] if r['id']==receipt_id),None)
    if previous:
        if previous['signature']!=signature:
            raise ValueError('This save ID was already used for different changes')
        return {**previous['result'],'replayed':True}
    if not body['actions'] and not body['mark_reviewed']:
        raise ValueError('No changes to save')
    if body['mark_reviewed'] and (buyer.get('last_scanned_message_id',0)!=body['expected_checkpoint'] or buyer.get('needs_review') and body.get('expected_review_generation')!=buyer.get('review_generation',0)):
        raise ValueError('New records arrived. Refresh and review them before marking this buyer reviewed.')
    seen=set()
    for action in body['actions']:
        table='Buyer_Bills' if action['kind']=='delete_billing' else 'Packing_Notifications'
        row=get(db,table,action['id'])
        if row['buyer_id']!=buyer_id:
            raise ValueError('Every edited record must belong to this buyer')
        identity=(table,row['id'])
        if identity in seen:
            raise ValueError('Choose only one action per record')
        seen.add(identity)
        if row.get('dismissed'):
            continue
        if row['revision']!=action['revision']:
            raise ValueError('A record changed. Refresh before saving; your local draft is retained.')
        if action['kind']=='reclassify_billing':
            move_to_billing(db,row)
            row['revision']+=1
        elif action['kind']=='keep_cf_open':
            from .packing import keep_cf_review_open
            keep_cf_review_open(db,row)
        elif action['kind']=='collect':
            result=receive_packing(db,row['id'],action['item_ids'],action['item_revisions'],action['unitemized_bill_ids'])
        else:
            dismiss_detection(db,table,row['id'])
            row['revision']+=1
    if body['mark_reviewed']:
        buyer.update(read_through_at=now(),reviewed_through_message_id=buyer.get('last_scanned_message_id',0),needs_review=False)
    result={'saved_at':now(),'applied':len(body['actions']),'reviewed':body['mark_reviewed']}
    add(db,'Import_Logs',id=receipt_id,job_type='buyer_record_edits',buyer_id=buyer_id,signature=signature,result=result,completed_at=now())
    return result

def needs_buyer_review(buyer):
    buyer['needs_review']=True
    buyer['review_generation']=buyer.get('review_generation',0)+1
