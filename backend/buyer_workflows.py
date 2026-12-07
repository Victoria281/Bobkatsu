"""Pre-import buyer reports and refund/mailing follow-ups."""
import re
from .domain import add,get,now,stable
from .parsing import normalize

def clean_username(value):
    value=value.strip().lstrip('@')
    if not re.fullmatch(r'[A-Za-z0-9_.]{3,64}',value):
        raise ValueError('Enter a username without spaces or a Telegram URL')
    return value

def find_buyer(db,username,buyer_id=None):
    username=clean_username(username)
    matches=[b for b in db['Buyers'] if not b.get('dismissed') and normalize(username) in {normalize(v) for v in [b.get('username',''),*b.get('aliases',[])]}]
    if buyer_id:
        buyer=get(db,'Buyers',buyer_id)
        if buyer not in matches:
            raise ValueError('The selected buyer no longer matches this username')
        return buyer,False
    if len(matches)>1:
        raise ValueError('This username matches several buyers. Select the correct buyer first.')
    if matches:
        return matches[0],False
    return add(db,'Buyers',username=username,display_name=username,telegram_user_id=None,
        temporary=True,historical_import_status='not_imported',aliases=[],review_status='unreviewed',
        notes='',registration_source='manual_followup'),True

def attach_contact(db,contact):
    existing=next((b for b in db['Buyers'] if b.get('telegram_user_id')==contact['telegram_user_id'] and not b.get('dismissed')),None)
    if existing:
        return existing
    matches=[b for b in db['Buyers'] if not b.get('telegram_user_id') and not b.get('dismissed') and normalize(contact.get('username','')) in {normalize(v) for v in [b.get('username',''),*b.get('aliases',[])]}]
    if len(matches)>1:
        raise ValueError('Several temporary buyers match this Telegram username. Merge or correct them first.')
    if matches:
        buyer=matches[0]
        buyer.update(telegram_user_id=contact['telegram_user_id'],username=contact.get('username',''),
            display_name=contact.get('display_name') or buyer['display_name'],temporary=False,telegram_linked_at=now())
        return buyer
    return add(db,'Buyers',id=stable('telegram-buyer',contact['telegram_user_id']),telegram_user_id=contact['telegram_user_id'],username=contact.get('username',''),
        display_name=contact.get('display_name') or contact.get('username','Buyer'),aliases=[],notes='',review_status='unreviewed')

def merge_temporary(db,source_id,target_id):
    source=get(db,'Buyers',source_id);target=get(db,'Buyers',target_id)
    if source_id==target_id or source.get('dismissed') or target.get('dismissed'):
        raise ValueError('Select two different active buyer records')
    if source.get('telegram_user_id') or not source.get('temporary'):
        raise ValueError('Only a temporary buyer without a Telegram identity can be linked this way')
    if not target.get('telegram_user_id'):
        raise ValueError('Choose an imported buyer with a Telegram identity')
    if any(i['buyer_id']==source_id for i in db['Items']) or any(b['buyer_id']==source_id for b in db['Buyer_Bills']):
        raise ValueError('This temporary buyer has purchased orders. Reconcile them before linking accounts.')
    moved={}
    for table in ('Discrepancies','Buyer_Followups','MMU_Buyers','Packing_Notifications','Source_Messages','Refunds'):
        for row in db[table]:
            if row.get('buyer_id')==source_id:
                row.setdefault('original_buyer_id',source_id)
                row.update(buyer_id=target_id,revision=row['revision']+1)
                moved[table]=moved.get(table,0)+1
    # Merge unhandled roster rows without losing a packed roster's original evidence.
    for entry in db['MMU_Buyers']:
        if entry.get('original_buyer_id')!=source_id or entry['status']=='packed':
            continue
        other=next((e for e in db['MMU_Buyers'] if e['id']!=entry['id'] and e.get('buyer_id')==target_id and e['batch_id']==entry['batch_id'] and e.get('status')=='ready' and not e.get('dismissed')),None)
        if other:
            other['report_ids']=list(dict.fromkeys([*other.get('report_ids',[]),*entry.get('report_ids',[])]))
            other['revision']+=1
            entry.update(dismissed=True,merged_into=other['id'])
    source.update(dismissed=True,merged_into=target_id,merged_at=now())
    # A mistyped username is kept as evidence, not made an alias of a real buyer.
    add(db,'Import_Logs',job_type='temporary_buyer_merge',source_buyer_id=source_id,
        target_buyer_id=target_id,source_username=source['username'],moved=moved,completed_at=now())
    return {'buyer':target,'moved':moved}

def followup_hold(db,item):
    from .order_arrivals import incoming
    if incoming(db,item['master_bill_id']):return True
    return any(not f.get('dismissed') and f['buyer_id']==item['buyer_id'] and f['status'] in ('pending','in_progress') and
        (item['id'] in f.get('item_ids',[]) or f.get('whole_order') and f.get('master_bill_id')==item['master_bill_id'])
        for f in db['Buyer_Followups'])

def held_quantity(db,item):
    from .order_arrivals import incoming
    if incoming(db,item['master_bill_id']):return item['ordered_quantity']
    held=0
    for f in db['Buyer_Followups']:
        if f.get('dismissed') or f['buyer_id']!=item['buyer_id'] or f['status'] not in ('pending','in_progress'):continue
        quantities=f.get('item_quantities',[])
        if quantities:held+=sum(q['quantity'] for q in quantities if q['item_id']==item['id'])
        elif item['id'] in f.get('item_ids',[]) or f.get('whole_order') and f.get('master_bill_id')==item['master_bill_id']:held+=item['ordered_quantity']
    return min(held,item['ordered_quantity'])

def order_hold(db,buyer_id,bill_id):
    from .order_arrivals import incoming
    if incoming(db,bill_id):return True
    return any(not f.get('dismissed') and f['buyer_id']==buyer_id and f['status'] in ('pending','in_progress') and f.get('whole_order') and f.get('master_bill_id')==bill_id for f in db['Buyer_Followups'])

def report_hold(db,report):
    item=next((i for i in db['Items'] if i['id']==report.get('item_id')),None)
    return bool(item and followup_hold(db,item) or report.get('master_bill_id') and order_hold(db,report['buyer_id'],report['master_bill_id']))

def save_followup(db,buyer,body,*,record_id=None):
    ids=list(dict.fromkeys(body['item_ids']))
    for key in ids:
        if get(db,'Items',key)['buyer_id']!=buyer['id']:
            raise ValueError('Choose items belonging to this buyer')
    if not ids and not body['description'].strip():
        raise ValueError('Select purchased items or describe the item')
    reference=body['reference'].strip()
    own={b['master_bill_id'] for b in db['Buyer_Bills'] if b['buyer_id']==buyer['id'] and not b.get('dismissed')}
    matches=[m for m in db['Master_Bills'] if m['id'] in own and normalize(reference).lstrip('#') in {normalize(v).lstrip('#') for v in [m['bill_name'],*m.get('hashtags',[]),*m.get('aliases',[])]}] if reference else []
    if body['whole_order'] and len(matches)!=1:
        raise ValueError('Select an unambiguous order reference to flag the whole order')
    quantities=body.get('item_quantities',[])
    if len({q['item_id'] for q in quantities})!=len(quantities):raise ValueError('Select each follow-up item once')
    for q in quantities:
        item=get(db,'Items',q['item_id'])
        if q['item_id'] not in ids or q['quantity']<1 or q['quantity']>item['ordered_quantity']:raise ValueError('Follow-up quantities must belong to selected items and fit the order')
    row=add(db,'Buyer_Followups',**({'id':record_id} if record_id else {}),buyer_id=buyer['id'],item_ids=ids,item_quantities=quantities,reference=reference,
        master_bill_id=matches[0]['id'] if len(matches)==1 else None,whole_order=body['whole_order'],
        tracker_title=body.get('tracker_title','').strip(), description=body['description'].strip(),kind=body['kind'],status='pending',
        amount=body['amount'],notes=body['notes'],created_on=now(),dispatch_status='planned' if body['kind']=='mail_order' else None)
    add(db,'Import_Logs',job_type='buyer_followup',buyer_id=buyer['id'],followup_id=row['id'],completed_at=now())
    return row
