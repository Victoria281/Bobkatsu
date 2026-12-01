"""Manual MMU rosters, packing selections and buyer-reported shortages."""
import re
from .domain import add, get, now, stable, transition
from .parsing import normalize

INTRO='This is a packing message from Oshikatsu World! We will be packing the following items for you tomorrow. Please let us know if there any issues, thank you!'
PACKABLE=('pending','packing_announced','packed')


def create_batch(db,name,text):
    lines=list(dict.fromkeys(line.strip() for line in text.splitlines() if line.strip()))
    if not lines or len(lines)>500:
        raise ValueError('Enter between 1 and 500 buyers, one per line')
    batch=add(db,'MMU_Batches',name=name,created_on=now())
    seen=set()
    for line in lines:
        target=normalize(re.sub(r'^\s*(?:[-•]|\d+[.)])\s*','',line))
        matches=[b for b in db['Buyers'] if not b.get('dismissed') and target in {normalize(v) for v in [b.get('username',''),b['display_name'],str(b.get('telegram_user_id') or ''),*b.get('aliases',[])]}]
        buyer_id=matches[0]['id'] if len(matches)==1 else None
        if buyer_id and buyer_id in seen:
            continue
        if buyer_id:
            seen.add(buyer_id)
        add(db,'MMU_Buyers',batch_id=batch['id'],input_name=line,buyer_id=buyer_id,
            candidate_buyer_ids=[b['id'] for b in matches],status='ready' if buyer_id else 'unmatched',
            selections=[],report_ids=[],unitemized_bill_ids=[],message='')
    return batch


def available(db,item,entry_id=None):
    from .buyer_workflows import held_quantity
    reserved=sum(s['quantity'] for e in db['MMU_Buyers'] if e['id']!=entry_id
        for s in e.get('packed_selections',e.get('selections',[]) if e['status']=='packed' else []) if s['item_id']==item['id'])
    reserved=min(reserved,item['allocations'].get('packed',0))
    from .fulfilment import capacity
    return max(0,min(max(0,sum(item['allocations'].get(s,0) for s in PACKABLE)-held_quantity(db,item)),capacity(item))-reserved)


def validate_selection(db,entry,selections,report_ids,unitemized):
    if not entry.get('buyer_id'):
        raise ValueError('Match this roster row to a buyer first')
    if len({s['item_id'] for s in selections})!=len(selections):
        raise ValueError('Select each item only once')
    for selection in selections:
        item=get(db,'Items',selection['item_id'])
        handed=entry.get('handed_over_quantities',{}).get(item['id'],0)
        if item['buyer_id']!=entry['buyer_id'] or selection['quantity']<1 or selection['quantity']>available(db,item,entry['id'])+handed:
            raise ValueError('Selected quantity is unavailable or belongs to another buyer. Refresh the packing list.')
        if selection.get('revision')!=item['revision']:
            raise ValueError('An item changed. Refresh the packing list before saving.')
    if len(set(report_ids))!=len(report_ids) or len(set(unitemized))!=len(unitemized):
        raise ValueError('Select each report or order only once')
    for key in report_ids:
        report=get(db,'Discrepancies',key)
        if report.get('next_mmu_choice')=='no' or report.get('search_status')=='cannot_find':
            raise ValueError('This report is not ready for MMU packing: check the finding result and buyer attendance first')
        from .buyer_workflows import report_hold
        if report_hold(db,report):
            raise ValueError('This report has an open refund or mail-order follow-up. Resolve that follow-up before MMU packing.')
        if report['buyer_id']!=entry['buyer_id'] or report.get('status')!='open' and report.get('packed_mmu_entry_id')!=entry['id']:
            raise ValueError('Missing report is no longer open or belongs to another buyer')
        qty=report.get('missing_quantity') or 1
        if report.get('packed_mmu_entry_id')!=entry['id'] and min(report.get('arrived_quantity') or 0,report.get('secured_quantity') or 0)<qty:
            raise ValueError('Confirm the replacement arrived and is secured before packing this report')
        if report.get('item_id') in {s['item_id'] for s in selections}:
            raise ValueError('Choose either the item or its missing-item report to avoid packing it twice')
    for key in unitemized:
        bill=get(db,'Master_Bills',key)
        from .buyer_workflows import order_hold
        if order_hold(db,entry['buyer_id'],key):
            raise ValueError('This order is flagged for refund or mailing, not MMU packing')
        orders=[b for b in db['Buyer_Bills'] if b['buyer_id']==entry['buyer_id'] and b['master_bill_id']==key and not b.get('dismissed')]
        if bill.get('dismissed') or not orders or any(o.get('collection_status')=='collected' for o in orders):
            raise ValueError('This order is unavailable or already collected')
        if not all(o.get('arrival_confirmed') is True and o.get('secured_confirmed') is True for o in orders):
            raise ValueError('Confirm this old order arrived and is secured before packing it')
        if any(i['buyer_id']==entry['buyer_id'] and i['master_bill_id']==key for i in db['Items']):
            raise ValueError('This order now has items. Select individual items instead.')
        if any(e['id']!=entry['id'] and e['buyer_id']==entry['buyer_id'] and key in e.get('packed_unitemized_bill_ids',e.get('unitemized_bill_ids',[]) if e['status']=='packed' else []) for e in db['MMU_Buyers']):
            raise ValueError('This old order is already packed in another MMU')


def packing_message(db,entry,selections,report_ids,unitemized):
    groups={}
    def title(bill):return next((h for h in bill.get('hashtags',[]) if h.lower()!='#cf'),None) or bill['bill_name']
    def group_key(bill):return title(bill).strip().lstrip('#').casefold()
    for selection in selections:
        item=get(db,'Items',selection['item_id'])
        groups.setdefault(group_key(get(db,'Master_Bills',item['master_bill_id'])),[]).append((item,selection['quantity']))
    lines=[]
    for key,selected in groups.items():
        heading=title(get(db,'Master_Bills',selected[0][0]['master_bill_id']))
        masters={b['id'] for b in db['Master_Bills'] if group_key(b)==key}
        all_items=[i for i in db['Items'] if i['buyer_id']==entry['buyer_id'] and i['master_bill_id'] in masters]
        complete=len(selected)==len(all_items) and all(q==i['ordered_quantity'] for i,q in selected)
        lines.append(heading if complete else heading+' (partial)')
        if not complete:
            lines.extend(f"  - {i['item_name']}{' / '+i['variation'] if i.get('variation') else ''} × {qty}" for i,qty in selected)
    for key in unitemized:
        bill=get(db,'Master_Bills',key)
        lines.append(next(iter(bill.get('hashtags',[])),None) or bill['bill_name'])
    for key in report_ids:
        report=get(db,'Discrepancies',key)
        bill=next((b for b in db['Master_Bills'] if b['id']==report.get('master_bill_id')),None)
        reference=(next(iter(bill.get('hashtags',[])),None) or bill['bill_name']) if bill else report.get('reference','Missing item')
        item=next((i for i in db['Items'] if i['id']==report.get('item_id')),None)
        description=item['item_name'] if item else report.get('description','Missing item')
        lines.append(f"{reference} (missing item)\n  - {description} × {report.get('missing_quantity') or 1}")
    return INTRO+('\n\n'+'\n'.join(lines) if lines else '')


def save_entry(db,key,body,pack=False):
    entry=get(db,'MMU_Buyers',key)
    if entry['status']=='packed':
        if pack and all(entry.get(field,[])==body[field] for field in ('selections','report_ids','unitemized_bill_ids')):
            return entry
    if body['revision']!=entry['revision']:
        raise ValueError('This packing draft changed. Refresh before continuing.')
    if entry.get('handovers') and any(entry.get(field,[])!=body[field] for field in ('selections','report_ids','unitemized_bill_ids')):
        raise ValueError('A handover is recorded. Start a new packing draft for additional items.')
    selections=body['selections'];reports=body['report_ids'];old=body['unitemized_bill_ids']
    validate_selection(db,entry,selections,reports,old)
    if pack and not selections and not reports and not old:
        raise ValueError('Select at least one item, order or missing report')
    message=packing_message(db,entry,selections,reports,old)
    if pack:
        previous={s['item_id']:s['quantity'] for s in entry.get('packed_selections',entry.get('selections',[]) if entry['status']=='packed' else [])}
        desired={s['item_id']:s['quantity'] for s in selections}
        for iid,qty in previous.items():
            removed=qty-desired.get(iid,0)
            if removed>0:
                item=get(db,'Items',iid)
                transition(db,item,'pending',removed,'packed',notes='Removed from revised MMU packing selection',revision=item['revision'])
        for selection in selections:
            item=get(db,'Items',selection['item_id'])
            packed=item['allocations'].get('packed',0)
            reserved=sum(s['quantity'] for e in db['MMU_Buyers'] if e['id']!=key for s in e.get('packed_selections',e.get('selections',[]) if e['status']=='packed' else []) if s['item_id']==item['id'])
            move=max(0,selection['quantity']-max(0,packed-reserved))
            if move:
                history=transition(db,item,'packed',quantity=move,notes='Packed for MMU: '+get(db,'MMU_Batches',entry['batch_id'])['name'])
                history['mmu_entry_id']=key
        for report_id in reports:
            report=get(db,'Discrepancies',report_id)
            item=next((i for i in db['Items'] if i['id']==report.get('item_id')),None)
            moved=0
            if item and item['allocations'].get('missing',0):
                qty=min(report.get('missing_quantity') or 1,item['allocations']['missing'])
                history=transition(db,item,'packed',quantity=qty,from_status='missing',notes='Missing item packed for next MMU')
                history['mmu_entry_id']=key
                moved=qty
            if report.get('packed_mmu_entry_id')!=key:
                report.update(packed_item_quantity=moved,handed_over_quantity=0)
            report.update(status='packed',packed_mmu_entry_id=key,packed_at=now())
        entry.update(status='packed',packed_at=now(),packed_selections=[dict(s) for s in selections],packed_unitemized_bill_ids=list(old),packed_by='admin')
        add(db,'Import_Logs',job_type='mmu_packing',buyer_id=entry['buyer_id'],mmu_entry_id=key,message=message,completed_at=now())
    if not pack and entry.get('packed_selections') and selections!=entry['packed_selections']:entry['status']='ready'
    entry.update(selections=selections,report_ids=reports,unitemized_bill_ids=old,message=message,revision=entry['revision']+1,updated_at=now())
    return entry

def mark_sent(db,key,revision):
    entry=get(db,'MMU_Buyers',key)
    if entry['revision']!=revision:raise ValueError('Draft changed. Save and review it before marking sent.')
    if not entry.get('selections') and not entry.get('report_ids') and not entry.get('unitemized_bill_ids'):raise ValueError('Save a nonempty packing draft first')
    import copy
    sent={'message':entry['message'],'sent_at':now(),'sent_by':'admin','selections':copy.deepcopy(entry.get('selections',[])),'report_ids':list(entry.get('report_ids',[])),'unitemized_bill_ids':list(entry.get('unitemized_bill_ids',[])),'signature':stable(entry.get('selections',[]),entry.get('report_ids',[]),entry.get('unitemized_bill_ids',[]))}
    entry.setdefault('sent_messages',[]).append(sent)
    entry.update(message_sent_at=sent['sent_at'],revision=entry['revision']+1)
    add(db,'Import_Logs',job_type='mmu_message_marked_sent',buyer_id=entry['buyer_id'],mmu_entry_id=key,**sent)
    return entry

def handover(db,key,revision,selections,unitemized,reports=()):
    entry=get(db,'MMU_Buyers',key)
    if entry['revision']!=revision:raise ValueError('Packing record changed. Refresh before handover.')
    if not selections and not unitemized and not reports:raise ValueError('Select packed quantities, replacements or orders to hand over')
    packed={s['item_id']:s['quantity'] for s in entry.get('packed_selections',entry.get('selections',[]) if entry['status']=='packed' else [])}
    if len({s['item_id'] for s in selections})!=len(selections):raise ValueError('Select each item once')
    history=[]
    for s in selections:
        item=get(db,'Items',s['item_id']);done=entry.get('handed_over_quantities',{}).get(item['id'],0)
        if s['quantity']<1 or s['quantity']>packed.get(item['id'],0)-done:raise ValueError('Handover exceeds this MMU packed quantity')
        event=transition(db,item,'received',s['quantity'],'packed',notes='Explicit admin MMU handover',revision=s['revision'])
        event.update(mmu_entry_id=key,confirmed_by='admin',confirmed_at=now())
        history.append(event)
        entry.setdefault('handed_over_quantities',{})[item['id']]=done+s['quantity']
    for mid in unitemized:
        if mid not in entry.get('packed_unitemized_bill_ids',entry.get('unitemized_bill_ids',[]) if entry['status']=='packed' else []):raise ValueError('Order was not packed in this MMU')
        for bill in db['Buyer_Bills']:
            if bill['buyer_id']==entry['buyer_id'] and bill['master_bill_id']==mid:bill.update(collection_status='collected',collected_at=now(),collection_basis='explicit_mmu_handover',revision=bill['revision']+1)
    if len({s['report_id'] for s in reports})!=len(reports):raise ValueError('Select each replacement report once')
    for s in reports:
        report=get(db,'Discrepancies',s['report_id']);done=report.get('handed_over_quantity',0);qty=s['quantity']
        if report['id'] not in entry.get('report_ids',[]) or report.get('packed_mmu_entry_id')!=key or report.get('status')!='packed' or qty<1 or qty>(report.get('missing_quantity') or 1)-done:
            raise ValueError('Replacement handover exceeds this MMU packed report quantity')
        if report.get('packed_item_quantity',0)>done:
            item=get(db,'Items',report['item_id'])
            event=transition(db,item,'received',min(qty,report['packed_item_quantity']-done),'packed',notes='Explicit replacement handover',revision=item['revision'])
            event.update(mmu_entry_id=key,report_id=report['id'],confirmed_by='admin',confirmed_at=now())
        report.update(handed_over_quantity=done+qty,handed_over_at=now(),handed_over_by='admin')
        if done+qty==(report.get('missing_quantity') or 1):report.update(status='resolved',resolution='Replacement handed over explicitly by admin')
    entry.setdefault('handovers',[]).append({'confirmed_by':'admin','confirmed_at':now(),'selections':selections,'unitemized_bill_ids':unitemized,'reports':list(reports)})
    entry.update(revision=entry['revision']+1,last_handover_at=now())
    return entry


def create_report(db,buyer_id,body):
    buyer=get(db,'Buyers',buyer_id)
    if buyer.get('dismissed'):
        raise ValueError('This buyer was merged or removed. Select the current buyer.')
    from .record_edits import needs_buyer_review
    needs_buyer_review(buyer)
    item=get(db,'Items',body['item_id']) if body.get('item_id') else None
    if item and item['buyer_id']!=buyer_id:
        raise ValueError('Choose an item belonging to this buyer')
    reference=body.get('reference','').strip()
    if not reference and not item and not body.get('description','').strip():
        raise ValueError('Enter a hashtag, order name or missing item description')
    if item:
        bill_id=item['master_bill_id']
    else:
        own={b['master_bill_id'] for b in db['Buyer_Bills'] if b['buyer_id']==buyer_id and not b.get('dismissed')}
        target=normalize(reference).lstrip('#')
        matches=[b['id'] for b in db['Master_Bills'] if b['id'] in own and target and target in {normalize(v).lstrip('#') for v in [b['bill_name'],*b.get('hashtags',[]),*b.get('aliases',[])]}]
        bill_id=matches[0] if len(matches)==1 else None
    for image_id in body.get('image_ids',[]):
        get(db,'Images',image_id)
    row=add(db,'Discrepancies',buyer_id=buyer_id,item_id=item['id'] if item else None,master_bill_id=bill_id,
        tracker_title=body.get('tracker_title','').strip(), reference=reference or (get(db,'Master_Bills',bill_id)['bill_name'] if bill_id else body.get('description','').strip()),description=body.get('description','').strip() or (item['item_name'] if item else reference),
        missing_quantity=body['quantity'],priority=body['priority'],status='open',investigation_notes='',reported_at=now(),report_source='buyer_informed')
    for image_id in body.get('image_ids',[]):
        add(db,'Image_Links',image_id=image_id,entity_type='Discrepancies',entity_id=row['id'])
    return row


def create_reports(db,buyer_id,body):
    selected=list(dict.fromkeys(body.get('item_ids',[])))
    if not selected:
        return [create_report(db,buyer_id,body)]
    if body.get('item_id'):
        raise ValueError('Use either item_id or item_ids for a report, not both')
    reports=[]
    for item_id in selected:
        item=get(db,'Items',item_id)
        if item['buyer_id']!=buyer_id:
            raise ValueError('Choose items belonging to this buyer')
        bill=get(db,'Master_Bills',item['master_bill_id'])
        reference=next(iter(bill.get('hashtags',[])),None) or bill['bill_name']
        report=create_report(db,buyer_id,{**body,'item_id':item_id,'reference':reference})
        if body.get('reference'):
            report['reported_reference']=body['reference']
        reports.append(report)
    return reports
