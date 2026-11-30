import copy
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from uuid import uuid4

STATES = ['pending', 'packing_announced', 'packed', 'received', 'assumed_received', 'missing', 'pending_refund', 'refunded', 'waiting_for_mailing', 'mailed', 'cancelled']
for configured in os.getenv('CUSTOM_STATUSES', '').split(','):
    if configured.strip():
        if not re.fullmatch(r'[a-z][a-z0-9_]{0,39}', configured.strip()):
            raise ValueError('CUSTOM_STATUSES must contain lowercase state identifiers separated by commas')
        if configured.strip() not in STATES:
            STATES.append(configured.strip())
ELIGIBLE = ['pending', 'packing_announced', 'packed', 'waiting_for_mailing', 'mailed']


def now():
    return datetime.now(timezone.utc).isoformat()


def uid():
    return str(uuid4())


def stable(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()[:28]


def add(db, table, **fields):
    row = {'id': fields.pop('id', uid()), 'revision': 1, 'created_at': now(), **fields}
    db[table].append(row)
    return row


def get(db, table, key):
    row = next((r for r in db[table] if r['id'] == key), None)
    if not row:
        raise ValueError(f'{table} record not found')
    return row


def validate(item):
    quantity = item['ordered_quantity']
    allocations = item['allocations']
    if type(quantity) is not int or quantity < 1:
        raise ValueError('Ordered quantity must be a positive integer')
    if any(s not in STATES or type(q) is not int or q < 0 for s, q in allocations.items()):
        raise ValueError('Allocations must contain valid states and nonnegative integer quantities')
    if sum(allocations.values()) != quantity:
        raise ValueError('Allocated quantities must equal ordered quantity')


def transition(db, item, to_status, quantity=None, from_status=None, event_id=None, notes='', revision=None):
    if revision is not None and revision != item['revision']:
        raise ValueError('Item changed. Refresh and try again.')
    if to_status not in STATES:
        raise ValueError('Unknown status')
    if to_status in ('packing_announced','packed','received','mailed'):
        from .order_arrivals import incoming
        if incoming(db,item['master_bill_id']):
            raise ValueError('This order is Incoming. Mark its hashtag or order name Arrived in Settings before packing or receiving it.')
    if event_id:
        event = get(db, 'Collection_Events', event_id)
        if not event['active']:
            raise ValueError('Collection event is archived')
    allowed = [from_status] if from_status else ELIGIBLE
    if any(s not in STATES for s in allowed):
        raise ValueError('Unknown source status')
    allowed = [s for s in allowed if s != to_status]
    available = sum(item['allocations'].get(s, 0) for s in allowed)
    quantity = available if quantity is None else quantity
    if type(quantity) is not int or quantity < 1 or quantity > available:
        raise ValueError('Quantity exceeds eligible allocation; select an explicit source state to reopen protected quantities')
    before = copy.deepcopy(item['allocations'])
    remaining = quantity
    for state in allowed:
        take = min(item['allocations'].get(state, 0), remaining)
        item['allocations'][state] = item['allocations'].get(state, 0) - take
        remaining -= take
    item['allocations'][to_status] = item['allocations'].get(to_status, 0) + quantity
    validate(item)
    item['revision'] += 1
    item['verified'] = True
    history = add(db, 'Status_History', item_id=item['id'], before=before, after=copy.deepcopy(item['allocations']),
                  quantity=quantity, from_status=from_status or 'eligible', to_status=to_status,
                  collection_event_id=event_id, notes=notes, changed_at=now(), item_revision_after=item['revision'])
    if to_status == 'missing':
        add(db, 'Discrepancies', buyer_id=item['buyer_id'], item_id=item['id'], missing_quantity=quantity,
            description=notes or 'Missing quantity reported', status='open', investigation_notes='')
    return history


def undo(db, key):
    history = get(db, 'Status_History', key)
    if history.get('assumption_id'):
        raise ValueError('Review or reject receipt assumptions in the Assumed received section so the quantity audit remains consistent.')
    item = get(db, 'Items', history['item_id'])
    if history.get('undone') or item['allocations'] != history.get('after') or item['revision'] != history.get('item_revision_after'):
        raise ValueError('Undo unavailable after subsequent allocation changes')
    if history.get('to_status') == 'missing':
        raise ValueError('Resolve the discrepancy explicitly so the investigation remains accurate')
    history['undone'] = True
    item['allocations'] = copy.deepcopy(history['before'])
    item['revision'] += 1
    return add(db, 'Status_History', item_id=item['id'], before=history['after'], after=history['before'],
               undo_of=key, to_status='undo', quantity=history['quantity'], notes='Compensating undo', changed_at=now())


def review(db, reason, source_id, kind='message', proposed=None, original=None):
    key = stable('review', source_id, reason, proposed)
    existing = next((r for r in db['Review_Queue'] if r['id'] == key), None)
    return existing or add(db, 'Review_Queue', id=key, reason=reason, source_id=source_id, kind=kind,
                           proposed=proposed, original=original, status='open')
