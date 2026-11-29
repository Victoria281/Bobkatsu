"""Explicit pasted spreadsheet rows, scoped to one buyer and bill."""
import csv
import io
import math
import re
from decimal import Decimal, InvalidOperation

from .domain import add, get, now, stable
from .parsing import money, normalize
from .sheet_mapping import ALIASES


def parse_paste(text,handles):
    text=text.strip()
    if not text:
        raise ValueError('Paste some spreadsheet rows first')
    delimiter='\t' if '\t' in text else '|' if text.lstrip().startswith('|') else ','
    rows=list(csv.reader(io.StringIO(text),delimiter=delimiter))
    if delimiter=='|':
        rows=[[c.strip() for c in row[1:-1]] if row and not row[0].strip() and not row[-1].strip() else row for row in rows]
    mapping=None
    start=0
    for index,row in enumerate(rows[:20]):
        headers=[re.sub(r'[^a-z0-9]','',normalize(c)) for c in row]
        candidate={field:[n for n,h in enumerate(headers) if h in names] for field,names in ALIASES.items()}
        if len(candidate['item'])==1 and len(candidate['quantity'])==1:
            if any(len(indices)>1 for indices in candidate.values()):
                raise ValueError('Repeated column headers are ambiguous. Keep one item and quantity column.')
            mapping={field:indices[0] if indices else None for field,indices in candidate.items()}
            start=index+1
            break
    accepted={normalize(h) for h in handles if h}
    items,issues,skipped=[],[],0
    for number,row in enumerate(rows[start:],start=start+1):
        if not any(c.strip() for c in row) or all(re.fullmatch(r'[\s:—-]*',c) for c in row):
            continue
        raw=list(row)
        fields=mapping
        if fields is None:
            offset=1 if row[0].strip().startswith('@') else 0
            count=len(row)-offset
            if count in (2,4):
                fields={'username':0 if offset else None,'item':offset,'quantity':offset+1,
                    'unit_price':offset+2 if count==4 else None,'total':offset+3 if count==4 else None}
            elif len(row)==1:
                match=re.fullmatch(r'\s*(.+?)\s*[×x]\s*(\d+)\s*(?:[—–\-:]\s*\$?(\d+(?:\.\d{1,2})?))?\s*',row[0],re.I)
                if match:
                    row=[match[1],match[2],'',match[3] or '']
                    fields={'item':0,'quantity':1,'unit_price':2,'total':3}
            if fields is None:
                issues.append({'row':number,'reason':'Could not identify columns. Include Item, Qty, Price and Total headers, or paste Item / Qty rows.'})
                continue
        def cell(field):
            col=fields.get(field)
            return row[col].strip() if col is not None and col<len(row) else ''
        if fields.get('username') is not None:
            handle=cell('username')
            if not handle:
                issues.append({'row':number,'reason':'Username is blank. Paste this buyer’s username on each row, or remove the username column.'})
                continue
            if normalize(handle) not in accepted:
                skipped+=1
                continue
        name=cell('item')
        if not name or len(name)>500:
            issues.append({'row':number,'reason':'Item name is missing or too long'})
            continue
        try:
            value=Decimal(cell('quantity'))
            if not value.is_finite() or value<1 or value!=value.to_integral_value() or value>1000000:
                raise ValueError()
            qty=int(value)
        except (InvalidOperation,ValueError):
            issues.append({'row':number,'reason':'Quantity must be an explicit positive whole number'})
            continue
        prices={}
        valid=True
        for field in ('unit_price','total'):
            raw_price=cell(field)
            amount=money(raw_price) if raw_price else None
            if raw_price and (amount is None or amount<0 or not math.isfinite(amount)):
                issues.append({'row':number,'reason':'Invalid price or total'})
                valid=False
            prices[field]=amount
        if not valid:
            continue
        if prices['unit_price'] is not None and prices['total'] is not None and abs(qty*prices['unit_price']-prices['total'])>.011:
            issues.append({'row':number,'reason':'Quantity × price does not match total. Correct the pasted row before importing.'})
            continue
        items.append({'item_name':name,'variation':cell('variation'),'ordered_quantity':qty,
            'unit_price':prices['unit_price'],'line_total':prices['total'],'source_row_reference':number,'pasted_cells':raw})
    if len(items)>500:
        raise ValueError('Paste at most 500 item rows at a time')
    return {'items':items,'issues':issues,'skipped_other_buyers':skipped,'units':sum(i['ordered_quantity'] for i in items)}


def paste_for_bill(db,bill_id,buyer_id,text,commit=False):
    buyer=get(db,'Buyers',buyer_id)
    bill=get(db,'Master_Bills',bill_id)
    if bill.get('dismissed'):
        raise ValueError('This bill was removed')
    orders=[b for b in db['Buyer_Bills'] if b['buyer_id']==buyer_id and b['master_bill_id']==bill_id and not b.get('dismissed')]
    if not orders:
        raise ValueError('This bill does not belong to the selected buyer')
    if len(orders)!=1:
        raise ValueError('This buyer has several orders under this bill. Reconcile the bill before pasting items.')
    result=parse_paste(text,[buyer.get('username',''),*buyer.get('aliases',[])])
    result.update(created=0,existing=0)
    if not commit:
        return result
    if result['issues'] or not result['items']:
        raise ValueError('Fix the preview issues and include at least one item before importing')
    from .importer import import_item
    order=orders[0]
    batch=stable('pasted-items',order['id'],result['items'])
    source_id=stable('pasted-source',batch)
    if not any(s['id']==source_id for s in db['Source_Messages']):
        add(db,'Source_Messages',id=source_id,buyer_id=buyer_id,message_type='pasted_items',
            original_message=text,master_bill_id=bill_id,message_date=now())
    seen={}
    for row in result['items']:
        values={k:v for k,v in row.items() if k not in ('pasted_cells','source_row_reference')}
        identity=stable(values)
        occurrence=seen.get(identity,0)
        seen[identity]=occurrence+1
        key=stable('pasted-item',order['id'],identity,occurrence)
        if any(i['id']==key for i in db['Items']):
            result['existing']+=1
            continue
        item=import_item(db,order,{**values,'source_row_reference':row['source_row_reference'],
            'pasted_source_id':source_id},key,source_id)
        item['notes']='Imported from pasted spreadsheet rows'
        result['created']+=1
    return result
