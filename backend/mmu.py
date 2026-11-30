"""Manual MMU rosters, packing selections and buyer-reported shortages."""
import re
from .domain import add, get, now, stable, transition
from .parsing import normalize

INTRO='This is a packing message from Oshikatsu World! We will be packing the following items for you tomorrow. Please let us know if there any issues, thank you!'
PACKABLE=('pending','packing_announced','packed','waiting_for_mailing')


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
    from .buyer_workflows import followup_hold
    if followup_hold(db,item):
        return 0
    reserved=sum(s['quantity'] for e in db['MMU_Buyers'] if e['id']!=entry_id and e['status']=='packed'
        for s in e.get('selections',[]) if s['item_id']==item['id'])
    reserved=min(reserved,item['allocations'].get('packed',0))
    return max(0,sum(item['allocations'].get(s,0) for s in PACKABLE)-reserved)


def validate_selection(db,entry,selections,report_ids,unitemized):
    if not entry.get('buyer_id'):
        raise ValueError('Match this roster row to a buyer first')
    if len({s['item_id'] for s in selections})!=len(selections):
        raise ValueError('Select each item only once')
    for selection in selections:
        item=get(db,'Items',selection['item_id'])
        if item['buyer_id']!=entry['buyer_id'] or selection['quantity']<1 or selection['quantity']>available(db,item,entry['id']):
            raise ValueError('Selected quantity is unavailable or belongs to another buyer. Refresh the packing list.')
        if selection.get('revision')!=item['revision']:
            raise ValueError('An item changed. Refresh the packing list before saving.')
    if len(set(report_ids))!=len(report_ids) or len(set(unitemized))!=len(unitemized):
        raise ValueError('Select each report or order only once')
    for key in report_ids:
        report=get(db,'Discrepancies',key)
        from .buyer_workflows import report_hold
        if report_hold(db,report):
            raise ValueError('This report has an open refund or mail-order follow-up. Resolve that follow-up before MMU packing.')
        if report['buyer_id']!=entry['buyer_id'] or report.get('status')!='open':
            raise ValueError('Missing report is no longer open or belongs to another buyer')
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
        if any(i['buyer_id']==entry['buyer_id'] and i['master_bill_id']==key for i in db['Items']):
            raise ValueError('This order now has items. Select individual items instead.')
        if any(e['id']!=entry['id'] and e['buyer_id']==entry['buyer_id'] and e['status']=='packed' and key in e.get('unitemized_bill_ids',[]) for e in db['MMU_Buyers']):
            raise ValueError('This old order is already packed in another MMU')


def packing_message(db,entry,selections,report_ids,unitemized):
    groups={}
    for selection in selections:
        item=get(db,'Items',selection['item_id'])
        groups.setdefault(item['master_bill_id'],[]).append((item,selection['quantity']))
    lines=[]
    for key,selected in groups.items():
        bill=get(db,'Master_Bills',key)
        title=next(iter(bill.get('hashtags',[])),None) or bill['bill_name']
        all_items=[i for i in db['Items'] if i['buyer_id']==entry['buyer_id'] and i['master_bill_id']==key and sum(i['allocations'].get(s,0) for s in PACKABLE)>0]
        complete=len(selected)==len(all_items) and all(q==sum(i['allocations'].get(s,0) for s in PACKABLE) for i,q in selected)
        lines.append(title if complete else title+' (partial)')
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
        raise ValueError('This buyer is already packed for this MMU')
    if body['revision']!=entry['revision']:
        raise ValueError('This packing draft changed. Refresh before continuing.')
    selections=body['selections'];reports=body['report_ids'];old=body['unitemized_bill_ids']
    validate_selection(db,entry,selections,reports,old)
    if pack and not selections and not reports and not old:
        raise ValueError('Select at least one item, order or missing report')
    message=packing_message(db,entry,selections,reports,old)
    if pack:
        for selection in selections:
            item=get(db,'Items',selection['item_id'])
            packed=item['allocations'].get('packed',0)
            reserved=sum(s['quantity'] for e in db['MMU_Buyers'] if e['id']!=key and e['status']=='packed' for s in e.get('selections',[]) if s['item_id']==item['id'])
            move=max(0,selection['quantity']-max(0,packed-reserved))
            if move:
                history=transition(db,item,'packed',quantity=move,notes='Packed for MMU: '+get(db,'MMU_Batches',entry['batch_id'])['name'])
                history['mmu_entry_id']=key
        for report_id in reports:
            report=get(db,'Discrepancies',report_id)
            item=next((i for i in db['Items'] if i['id']==report.get('item_id')),None)
            if item and item['allocations'].get('missing',0):
                qty=min(report.get('missing_quantity') or 1,item['allocations']['missing'])
                history=transition(db,item,'packed',quantity=qty,from_status='missing',notes='Missing item packed for next MMU')
                history['mmu_entry_id']=key
            report.update(status='packed',packed_mmu_entry_id=key,packed_at=now())
        entry.update(status='packed',packed_at=now())
        add(db,'Import_Logs',job_type='mmu_packing',buyer_id=entry['buyer_id'],mmu_entry_id=key,message=message,completed_at=now())
    entry.update(selections=selections,report_ids=reports,unitemized_bill_ids=old,message=message,revision=entry['revision']+1,updated_at=now())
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
