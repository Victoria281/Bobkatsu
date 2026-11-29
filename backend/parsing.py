"""Conservative deterministic parsing. Unknown fields remain unknown."""
import re
import unicodedata
from decimal import Decimal, InvalidOperation


def normalize(value):
    return unicodedata.normalize('NFKC', str(value)).strip().lstrip('@').casefold()


def money(value):
    try:
        return float(Decimal(re.sub(r'[^\d.\-]', '', str(value))))
    except InvalidOperation:
        return None


def billing_name(text):
    """The order name explicitly enclosed by the shop greeting and heart marker."""
    match=re.search(r'Oshikatsu\s+World\s*[-–—]\s*([^\r\n]+?)\s*♡',text,re.I)
    return match[1].strip() if match else None


def parse_message(text, links=()):
    urls = list(dict.fromkeys([*links, *re.findall(r'https?://[^\s<>]+', text)]))
    sheets = re.findall(r'docs\.google\.com/spreadsheets/d/([\w-]+)', ' '.join(urls))
    hashtags = re.findall(r'#[\w]+', text, flags=re.UNICODE)
    # Billing templates often mention the packing notification that will follow later.
    # A quoted/future packing phrase must not outrank the actual billing content.
    primary_packing=bool(re.match(r'\s*(?:(?:hi|hello)[!,.:]?\s*)?(?:this is (?:a |your )?packing (?:message|notification)|(?:we |i )?(?:will be|are|am) packing (?:the following|your|these)|packing(?: list| notice| update)?\s*[:!\n])',text,re.I))
    explicit_billing=bool(billing_name(text) or re.search(r'^\s*(?:billing(?: message| notice| update)?|invoice)\s*(?:[:!\n]|$)|\bthis is (?:a |your )?billing message\b',text,re.I))
    billing_context=bool(sheets or explicit_billing or re.search(r'\bbilling\b|\b(?:paynow|paylah|total payable)\b',text,re.I))
    packing_notice=re.search(r'\b(?:packing (?:message|notification)|(?:will be|are|am) packing (?:the following|your|these)|(?:already|have|has) packed|items (?:are|were) packed|mass meetup)\b',text,re.I)
    packing_list=re.search(r'^\s*(?:packing|packed)(?:\s+(?:list|update|notice))?\s*[:!]?\s*$',text,re.I|re.M) and ('\n' in text and (hashtags or len(text.splitlines())>2))
    if (packing_notice or packing_list) and not explicit_billing and (primary_packing or not billing_context):
        references = []
        for line in text.splitlines():
            line = line.strip(' \t•*-')
            if not line or re.search(r'\b(hello|notification|pack(?:ing|ed)?|tomorrow|thank|meetup|collect)\b', line, re.I):
                continue
            references.append(line)
        entries = []
        for reference in references:
            explicit = re.fullmatch(r'(.+?)\s*(?:[×x]\s*(\d+)|(\d+)\s*pcs?)', reference, re.I)
            entries.append({'original_reference': reference, 'reference': explicit[1].strip() if explicit else reference,
                            'quantity': int(explicit[2] or explicit[3]) if explicit else None})
        return {'kind': 'packing', 'references': references, 'entries': entries, 'reported_packed': bool(re.search(r'\b(?:already packed|have packed|items (?:are|were) packed)\b', text, re.I)), 'links': urls}
    billing_notice=re.search(r'\b(?:total(?: payable)?\s*[:=]?\s*(?:SGD|S\$|\$)?\s*\d|thank you.*(?:order|purchas)|(?:your|the) bill\b|please (?:access|check|view|pay).*(?:bill|payment))',text,re.I)
    if not (sheets or billing_notice or explicit_billing):
        if re.search(r'\bbilling\b',text,re.I):
            return {'kind':'review','reason':'Billing-related message requires interpretation','links':urls}
        if re.search(r'\b(refund|mailed|merchandise|shipping|order amendment)\b', text, re.I):
            return {'kind': 'review', 'reason': 'Merchandise message requires interpretation', 'links': urls}
        return {'kind': 'ignore'}
    result = {'kind': 'billing', 'sheets': list(dict.fromkeys(sheets)), 'hashtags': hashtags, 'links': urls, 'items': [], 'charges': [], 'warnings': []}
    total = re.search(r'\btotal(?: payable)?\s*[:=]?\s*(?:SGD|S\$|\$)?\s*(\d+(?:\.\d{1,2})?)', text, re.I)
    result['stated_total'] = float(total[1]) if total else None
    greeting_name=billing_name(text)
    result['bill_name'] = greeting_name or (hashtags[0] if hashtags else 'Imported merchandise')
    previous = ''
    amount = r'(\d+(?:\.\d{1,2})?)'
    for raw in text.splitlines():
        line = raw.strip(' \t•*-')
        if not line:
            continue
        if re.match(r'(?:shipping|postage|delivery fee|other fee)\b', line, re.I):
            fee = re.search(r'(?:SGD|S\$|\$)\s*(\d+(?:\.\d{1,2})?)', line, re.I)
            result['charges'].append({'description': line, 'amount': float(fee[1]) if fee else None})
            if not fee:
                result['warnings'].append('Charge amount requires review: ' + line)
            continue
        if re.search(r'\b(total|paynow|paylah|deadline|payment|transfer|phone|contact)\b|https?://|^#', line, re.I):
            continue
        detail = re.search(r'(?:Qty\s*:\s*|[×x]\s*)(\d+)\s*[×x]\s*\$?'+amount+r'\s*=\s*\$?'+amount, line, re.I)
        inline = re.match(r'(.+?)\s*[×x]\s*(\d+)\s*[—–\-:]\s*\$?'+amount+r'\s*$', line)
        pcs = re.match(r'(.+?)\s+(\d+)\s*pcs?\s*[—–\-:]\s*\$?'+amount+r'\s*$', line, re.I)
        if detail:
            name = line[:detail.start()].strip(' —–-:') or previous
            quantity, unit, total_value = int(detail[1]), float(detail[2]), float(detail[3])
        elif inline or pcs:
            match = inline or pcs
            name, quantity, total_value, unit = match[1], int(match[2]), float(match[3]), None
            # Inline amount is a line total. Never infer a unit price when not explicitly labelled.
        else:
            if re.search(r'(?:\$\s*\d|\bqty\s*:|\d+\s*pcs?\b|[×x]\s*\d)', line, re.I):
                result['warnings'].append('Unparsed merchandise line: ' + line)
            if not re.search(r'\b(hi|hello|thank|order|purchas|please)\b', line, re.I):
                previous = line
            continue
        if not name or quantity < 1:
            result['warnings'].append('Item has no reliable name or quantity')
            continue
        if unit is not None and abs(quantity * unit - total_value) > .011:
            result['warnings'].append(f'Quantity × price does not equal total: {name}')
        result['items'].append({'item_name': name, 'ordered_quantity': quantity, 'unit_price': unit, 'line_total': total_value})
        previous = ''
    if not result['items'] and not sheets:
        result['warnings'].append('No complete item lines identified')
    if result['items'] and not hashtags and not greeting_name:
        result['bill_name'] = result['items'][0]['item_name'] + (' & more' if len(result['items']) > 1 else '')
    calculated = sum(i['line_total'] for i in result['items']) + sum(c['amount'] or 0 for c in result['charges'])
    if result['items'] and result['stated_total'] is not None and abs(calculated - result['stated_total']) > .011:
        result['warnings'].append('Parsed lines do not match stated total')
    return result


def extract_rows(rows, mapping, handles):
    """Explicit zero-based mapping. No fuzzy matches, no implicit merged-cell carry."""
    handles = {normalize(h) for h in handles if h}
    found, unresolved, carry = [], [], ''
    header = mapping.get('header_row', 1)
    for index, row in enumerate(rows[header:], start=header + 1):
        def cell(field):
            col = mapping.get(field)
            return row[col] if type(col) is int and 0 <= col < len(row) else ''
        username = str(cell('username')).strip()
        if username:
            carry = username
        elif mapping.get('carry_username'):
            username = carry
        name = str(cell('item')).strip()
        if not name:
            continue
        if normalize(username) not in handles:
            continue
        quantity_text = str(cell('quantity')).strip()
        if not re.fullmatch(r'\d+', quantity_text) or int(quantity_text) < 1:
            unresolved.append({'row': index, 'reason': 'Missing or invalid quantity', 'values': row})
            continue
        quantity=int(quantity_text)
        unit_price,total=money(cell('unit_price')),money(cell('total'))
        if unit_price is not None and total is not None and abs(quantity*unit_price-total)>.011:
            unresolved.append({'row':index,'reason':'Quantity times unit price does not match the source total','values':row})
        found.append({'item_name': name, 'variation': str(cell('variation')), 'ordered_quantity': quantity,
                      'unit_price': unit_price, 'line_total': total, 'source_row_reference': index})
    return found, unresolved
