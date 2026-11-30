"""Availability evidence and explicitly confirmed receipt assumptions."""
from .domain import add,get,now,stable,transition
from .order_arrivals import incoming

def capacity(item):
    arrived=item.get('arrived_quantity');secured=item.get('secured_quantity')
    if arrived is None or secured is None:return 0
    consumed=sum(item['allocations'].get(s,0) for s in ('received','mailed','waiting_for_mailing','assumed_received'))
    return max(0,min(arrived,secured)-consumed)

def availability(db,item):
    arrived=0 if incoming(db,item['master_bill_id']) else item.get('arrived_quantity')
    secured=item.get('secured_quantity');ordered=item['ordered_quantity']
    if item['allocations'].get('pending_refund',0):state='Needs refund'
    elif arrived is None:state='Unknown'
    elif arrived==0:state="Hasn't arrived yet"
    elif arrived<ordered:state='Partially arrived'
    elif secured is None:state='Arrived · securing Unknown'
    elif secured<ordered:state='Arrived · not fully secured for this buyer'
    else:state='Arrived and secured'
    return {'ordered':ordered,'arrived':arrived,'secured':secured,'outstanding':ordered-sum(item['allocations'].get(s,0) for s in ('received','refunded','cancelled')),'state':state}

def correct_availability(db,key,revision,arrived,secured,notes,actor='admin'):
    item=get(db,'Items',key)
    if item['revision']!=revision:raise ValueError('Item changed. Refresh before correcting availability.')
    if any(v is not None and (type(v) is not int or v<0 or v>item['ordered_quantity']) for v in (arrived,secured)):
        raise ValueError('Arrival and secured quantities must be unknown or between zero and ordered quantity')
    before={k:item.get(k) for k in ('arrived_quantity','secured_quantity')}
    item.update(arrived_quantity=arrived,secured_quantity=secured,availability_notes=notes,availability_corrected_by=actor,availability_corrected_at=now(),revision=item['revision']+1)
    add(db,'Status_History',item_id=key,to_status='availability_corrected',quantity=0,before_availability=before,after_availability={'arrived_quantity':arrived,'secured_quantity':secured},notes=notes,confirmed_by=actor,changed_at=now())
    return item

def assumption_key(entry):
    return stable('receipt-assumption',entry['buyer_id'],sorted(set(entry.get('source_ids',[]))),entry['reason'].strip(),sorted((s['item_id'],s['quantity']) for s in entry['selections']))

def assumption_preview(db,entries):
    rows=[]
    for entry in entries:
        get(db,'Buyers',entry['buyer_id'])
        if not entry.get('reason','').strip() or not entry.get('selections'):raise ValueError('Give a reason and explicit item quantities for each assumption')
        if len({s['item_id'] for s in entry['selections']})!=len(entry['selections']):raise ValueError('Select each item once')
        for mid in entry.get('source_ids',[]):
            if get(db,'Source_Messages',mid)['buyer_id']!=entry['buyer_id']:raise ValueError('Assumption evidence must belong to this buyer')
        key=assumption_key(entry);status='ready'
        if any(a['id']==key for a in db['Receipt_Assumptions']):status='duplicate'
        revisions=[]
        for selection in entry['selections']:
            item=get(db,'Items',selection['item_id']);revisions.append((item['id'],item['revision']))
            if item['buyer_id']!=entry['buyer_id']:raise ValueError('Assumption items must belong to the buyer')
            quantity=selection['quantity']
            if type(quantity) is not int or quantity<1:raise ValueError('Enter explicit positive quantities')
            pending=sum(item['allocations'].get(s,0) for s in ('pending','packing_announced'))
            if status!='duplicate' and pending<quantity:status='already_received' if item['allocations'].get('received',0)>=quantity else 'conflict'
            if status not in ('duplicate','already_received'):
                used=sum(item['allocations'].get(s,0) for s in ('received','mailed','assumed_received'))
                if any(item.get(k) is not None and item[k]-used<quantity for k in ('arrived_quantity','secured_quantity')):status='conflict'
            if any(r.get('buyer_id')==item['buyer_id'] and r.get('status')=='open' and (r.get('item_id')==item['id'] or r.get('master_bill_id')==item['master_bill_id']) for r in db['Discrepancies']):status='conflict'
            from .buyer_workflows import followup_hold
            if followup_hold(db,item):status='conflict'
        rows.append({'id':key,'status':status,'entry':entry,'revisions':revisions})
    return {'rows':rows,'token':stable('assumption-preview',rows)}

def import_assumptions(db,entries,token,selected):
    preview=assumption_preview(db,entries)
    if token!=preview['token']:raise ValueError('Assumption evidence or item quantities changed. Preview again.')
    created=[]
    for row in preview['rows']:
        if row['id'] not in selected:continue
        if row['status']=='duplicate':continue
        if row['status']!='ready':raise ValueError('Only reviewed ready assumptions can be imported; committed receipts stay unchanged')
        e=row['entry']
        a=add(db,'Receipt_Assumptions',id=row['id'],buyer_id=e['buyer_id'],reason=e['reason'],source_ids=e.get('source_ids',[]),selections=[],status='pending',created_by='admin',created_on=now())
        for s in e['selections']:
            item=get(db,'Items',s['item_id']);remaining=s['quantity']
            for state in ('pending','packing_announced'):
                qty=min(remaining,item['allocations'].get(state,0))
                if qty:
                    history=transition(db,item,'assumed_received',qty,state,notes='Assumption only: '+e['reason'],revision=item['revision'])
                    history.update(assumption_id=a['id'],source_ids=e.get('source_ids',[]),staged_by='admin',staged_at=now())
                    remaining-=qty
            a['selections'].append({**s,'remaining':s['quantity']})
        created.append(a)
    return created

def decide_assumption(db,key,revision,selections,confirm,actor='admin'):
    a=get(db,'Receipt_Assumptions',key)
    if a['revision']!=revision:raise ValueError('Assumption changed. Refresh first.')
    if not selections:raise ValueError('Select quantities to confirm or reject')
    if len({s['item_id'] for s in selections})!=len(selections):raise ValueError('Select each item once')
    for s in selections:
        saved=next((x for x in a['selections'] if x['item_id']==s['item_id']),None)
        if not saved or s['quantity']<1 or s['quantity']>saved['remaining']:raise ValueError('Quantity exceeds this pending assumption')
        item=get(db,'Items',s['item_id'])
        history=transition(db,item,'received' if confirm else 'pending',s['quantity'],'assumed_received',notes=('Admin confirmed receipt: ' if confirm else 'Admin rejected assumption: ')+a['reason'],revision=item['revision'])
        history.update(assumption_id=a['id'],source_ids=a.get('source_ids',[]),confirmed_by=actor,confirmed_at=now())
        saved['remaining']-=s['quantity']
    a.setdefault('decisions',[]).append({'confirmed_by':actor,'confirmed_at':now(),'action':'confirm' if confirm else 'reject','selections':selections})
    a.update(status='pending' if any(s['remaining'] for s in a['selections']) else 'reviewed',revision=a['revision']+1)
    return a
