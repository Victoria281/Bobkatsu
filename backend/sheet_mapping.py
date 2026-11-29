"""Recognize explicit tabular headers; never guess buyers or carry blank handles."""
import re
from .parsing import normalize

ALIASES={
    'username':{'username','un','telegramhandle','telegramusername','buyer','buyerusername'},
    'item':{'item','itemname','merchandise','product','productname'},
    'quantity':{'qty','quantity','orderedquantity'},
    'unit_price':{'price','unitprice','priceeach','priceperitem'},
    'total':{'total','linetotal','itemtotal','amount','totalprice'},
    'variation':{'variation','variant','character','description'},
}


def detect_mapping(content):
    candidates=[]
    for tab,rows in content.items():
        tab_key=re.sub(r'[^a-z0-9]','',normalize(tab))
        if any(word in tab_key for word in ('payment','summary')):
            continue
        for index,row in enumerate(rows[:30]):
            headers=[re.sub(r'[^a-z0-9]','',normalize(cell)) for cell in row]
            mapping={'tab':tab,'header_row':index+1,'carry_username':False}
            ambiguous=False
            for field,names in ALIASES.items():
                matches=[n for n,value in enumerate(headers) if value in names]
                if len(matches)>1:
                    ambiguous=True
                mapping[field]=matches[0] if len(matches)==1 else None
            if ambiguous or any(mapping[k] is None for k in ('username','item','quantity')):
                continue
            if mapping['unit_price'] is None and mapping['total'] is None:
                continue
            candidates.append((0 if tab_key=='breakdown' else 1,mapping))
            break
    if not candidates:
        raise ValueError('No clear item table found. Choose the tab and column mapping in Spreadsheet Sources.')
    best=min(rank for rank,_ in candidates)
    matches=[mapping for rank,mapping in candidates if rank==best]
    if len(matches)!=1:
        raise ValueError('Several item tables match. Select the correct tab in Spreadsheet Sources.')
    return matches[0]
