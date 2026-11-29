from .domain import get, now
from .parsing import billing_name, normalize


def recover_bill_names(db,buyer_id=None):
    if buyer_id:
        get(db,'Buyers',buyer_id)
    own={b['master_bill_id'] for b in db['Buyer_Bills'] if not buyer_id or b['buyer_id']==buyer_id}
    changed=[]
    for bill in db['Master_Bills']:
        if bill['id'] not in own or bill.get('name_manually_edited') or bill.get('dismissed'):
            continue
        old=bill['bill_name']
        if normalize(old)!='imported merchandise' and not old.startswith('#'):
            continue
        references=set(bill.get('source_references',[]))
        references.update(b.get('source_message_id') for b in db['Buyer_Bills'] if b['master_bill_id']==bill['id'])
        names={name for source in db['Source_Messages'] if source['id'] in references
            if (name:=billing_name(source.get('original_message','')))}
        if len(names)==1:
            name=names.pop()
            if name!=old:
                bill.setdefault('aliases',[])
                if old not in bill['aliases']:
                    bill['aliases'].append(old)
                bill.update(bill_name=name,name_recovered_at=now(),revision=bill['revision']+1)
                changed.append(bill['id'])
    return changed
