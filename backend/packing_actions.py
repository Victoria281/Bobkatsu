"""Buyer-first packing, dated rosters and refund actions."""
import os
import re
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from io import BytesIO
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .domain import add, get, now, stable, transition

PackingStage = Literal['not_packing', 'not_started', 'in_progress', 'find_vinny', 'found_items', 'packed']
USERNAME = re.compile(r'@[A-Za-z0-9_.]{3,64}')
GOOGLE_SHEET = re.compile(r'https://docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]+)(?:[/?#].*)?$')


class Body(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Stage(Body):
    status: PackingStage


class RosterText(Body):
    text: str = Field(min_length=1, max_length=20000)


class OrderEdit(Body):
    hashtag: str = Field(min_length=1, max_length=100)
    spreadsheet_url: str | None = Field(default=None, max_length=2000)
    original_hashtag: str | None = Field(default=None, max_length=100)
    scope: Literal['hashtag', 'order'] = 'hashtag'


class RefundCost(Body):
    currency: str = Field(pattern=r'^[A-Za-z]{3}$')
    amount: Decimal = Field(max_digits=14, decimal_places=4)
    rate: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=8)


RefundReason = Literal['cannot_find', 'unsecured', 'other']


class RefundDraft(RefundCost):
    item_id: str | None = None
    name: str = Field(default='', max_length=500)
    hashtag: str = Field(default='', max_length=100)
    reason: RefundReason
    notes: str = Field(default='', max_length=2000)


RefundWorkflow = Literal['none', 'vinny_to_check', 'passed', 'on_hold', 'done']
REFUND_REVIEW_WORKFLOWS = ('vinny_to_check', 'passed', 'on_hold')


class RefundLine(Body):
    id: str = Field(min_length=1, max_length=100)
    revision: int = Field(ge=0)
    name: str | None = Field(default=None, max_length=500)
    hashtag: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=2000)
    reason: RefundReason | None = None
    quantity: int | None = Field(default=None, ge=1, le=1_000_000)
    item_id: str | None = Field(default=None, max_length=100)
    cost: RefundCost | None = None
    workflow: RefundWorkflow | None = None
    urgent: bool | None = None
    delete: bool = False


class RefundEdits(Body):
    request_id: UUID
    lines: list[RefundLine] = Field(min_length=1, max_length=500)


PACKING_SOURCES = ('pending', 'packing_announced', 'packed', 'assumed_received')


def packing_capacity(item):
    return sum((item.get('allocations') or {}).get(state, 0) for state in PACKING_SOURCES)


def trim_packing_work(item, capacity):
    from .packing_workspace import work_quantities
    quantities = {}
    for status, quantity in work_quantities(item).items():
        kept = min(capacity, quantity)
        quantities[status] = kept
        capacity -= kept
    return quantities


def reserve_refund_quantity(db, item, quantity):
    remaining = quantity
    for source in PACKING_SOURCES:
        take = min(remaining, item['allocations'].get(source, 0))
        if take:
            transition(db, item, 'pending_refund', take, from_status=source, notes='Sent for refund from packing')
            remaining -= take
    item.update(packing_work_status='pending', packing_work_quantities=trim_packing_work(item, packing_capacity(item)))


class PackingRefund(Body):
    quantity: int = Field(ge=1, le=1_000_000)


def linked_refund_cost(item, quantity):
    currency = str(item.get('currency') or 'SGD').strip().upper()
    if not re.fullmatch(r'[A-Z]{3}', currency) or not quantity or not item.get('ordered_quantity'):
        return None
    try:
        if item.get('line_total') is not None:
            value = Decimal(str(item['line_total'])) * quantity / item['ordered_quantity']
        elif item.get('unit_price') is not None:
            value = Decimal(str(item['unit_price'])) * quantity
        else:
            return None
        if not value.is_finite() or not 0 <= value < 10**10:
            return None
        amount = value.quantize(Decimal('0.01') if currency == 'SGD' else Decimal('0.0001'), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return None
    return {'currency': currency, 'amount': str(amount), 'rate': None}


def queue_packing_refund(db, buyer_id, item_id, body, *, reference=None):
    from .buyer_workflows import save_followup

    buyer = get(db, 'Buyers', buyer_id)
    item = get(db, 'Items', item_id)
    if (buyer.get('dismissed') or buyer.get('ignored') or item.get('buyer_id') != buyer_id
            or item.get('dismissed') or item.get('ignored')):
        raise ValueError('Choose an item for this buyer.')
    for row in db['Buyer_Followups']:
        if (row.get('packing_refund_item') == item_id and row.get('buyer_id') == buyer_id
                and row.get('status') in ('pending', 'in_progress', 'open')
                and not row.get('dismissed') and not row.get('ignored')):
            if not row.get('packing_refund_reserved'):
                quantity = row.get('refund_quantity') or 1
                if quantity > packing_capacity(item):
                    raise ValueError('The existing refund quantity exceeds the remaining packing quantity.')
                reserve_refund_quantity(db, item, quantity)
                row.update(packing_refund_reserved=quantity, revision=row['revision']+1)
            return {'created': False}
    if body.quantity > packing_capacity(item):
        raise ValueError('Refund quantity exceeds the remaining packing quantity.')
    order = get(db, 'Master_Bills', item['master_bill_id'])
    cost = linked_refund_cost(item, body.quantity)
    row = save_followup(db, buyer, {
        'description': item['item_name'], 'kind': 'refund', 'item_ids': [item_id],
        'reference': reference or (order.get('hashtags') or [''])[0], 'whole_order': False, 'amount': None, 'notes': '',
        'item_quantities': [{'item_id': item_id, 'quantity': body.quantity}],
    })
    if cost:
        row.update(original_amount=cost['amount'], original_currency=cost['currency'])
        if cost['currency'] == 'SGD':
            row.update(amount=float(cost['amount']), sgd_rate='1')
    reserve_refund_quantity(db, item, body.quantity)
    row.update(packing_refund_item=item_id, refund_quantity=body.quantity, packing_refund_reserved=body.quantity,
               refund_workflow='vinny_to_check')
    return {'created': True}


class RefundState(Body):
    status: Literal['rejected', 'settled', 'missing_item']


def saturday(at=None):
    local = (at or datetime.now(ZoneInfo('Asia/Singapore'))).astimezone(ZoneInfo('Asia/Singapore'))
    today = local.date()
    if today.weekday() == 5 and (local.hour, local.minute) >= (23, 50):
        today += timedelta(days=1)
    return (today + timedelta(days=(5 - today.weekday()) % 7)).isoformat()


def roster_key(day):
    return stable('packing-workspace-saturday', day)


def active_rows(db, day):
    return [row for row in db['MMU_Buyers'] if row.get('batch_id') == roster_key(day) and
            not row.get('dismissed') and not row.get('packing_queue_removed')]


def ensure_batch(db, day):
    key = roster_key(day)
    if not any(row['id'] == key for row in db['MMU_Batches']):
        add(db, 'MMU_Batches', id=key, name=f'{day} MMU', event_date=day, created_on=now())


def username(value):
    return str(value or '').strip().lstrip('@').casefold()


def buyer_for_handle(db, handle):
    matches = [b for b in db['Buyers'] if not b.get('dismissed') and username(handle) in
               {username(value) for value in [b.get('username'), *(b.get('aliases') or [])]}]
    return matches[0]['id'] if len(matches) == 1 else None


def append_roster(db, day, handles):
    rows = active_rows(db, day)
    seen = {username(row['input_name']) for row in rows}
    buyers = {row.get('buyer_id') for row in rows if row.get('buyer_id')}
    ensure_batch(db, day)
    count = 0
    for handle in handles:
        buyer_id = buyer_for_handle(db, handle)
        if username(handle) in seen or buyer_id in buyers:
            continue
        add(db, 'MMU_Buyers', batch_id=roster_key(day), input_name=handle, buyer_id=buyer_id,
            status='ready' if buyer_id else 'unmatched', packing_stage='not_started',
            selections=[], report_ids=[], unitemized_bill_ids=[], message='')
        seen.add(username(handle))
        if buyer_id:
            buyers.add(buyer_id)
        count += 1
    return count


def set_stage(db, buyer_id, stage, day):
    buyer = get(db, 'Buyers', buyer_id)
    row = next((row for row in db['MMU_Buyers'] if row.get('batch_id') == roster_key(day) and
                row.get('buyer_id') == buyer_id and not row.get('dismissed')), None)
    if stage == 'not_packing':
        if row:
            row.update(packing_queue_removed=True, revision=row['revision']+1)
        return {'status': stage, 'date': day}
    if not row:
        handle = '@' + str(buyer.get('username') or '').lstrip('@')
        if not USERNAME.fullmatch(handle):
            raise ValueError('Add a Telegram username for this buyer before starting packing.')
        ensure_batch(db, day)
        row = next((entry for entry in active_rows(db, day) if not entry.get('buyer_id') and
                    username(entry['input_name']) == username(handle)), None)
        if row:
            row.update(buyer_id=buyer_id, status='ready')
        else:
            row = add(db, 'MMU_Buyers', batch_id=roster_key(day), input_name=handle, buyer_id=buyer_id,
                      status='ready', selections=[], report_ids=[], unitemized_bill_ids=[], message='')
    row.update(packing_stage=stage, packing_queue_removed=False, packing_stage_updated_at=now(), revision=row['revision']+1)
    return {'status': stage, 'date': day}


def hash_value(value):
    return value.strip().lstrip('#').casefold()


def checked_tag(value):
    if not re.fullmatch(r'#?[A-Za-z0-9_][A-Za-z0-9_ -]{0,98}', value.strip()):
        raise ValueError('Enter a hashtag using letters, numbers, spaces, underscores or hyphens.')
    return '#' + value.strip().lstrip('#')


def attach_order(db, buyer_id, hashtag):
    get(db, 'Buyers', buyer_id)
    tag = checked_tag(hashtag)
    matching = [row for row in db['Master_Bills'] if not row.get('dismissed') and
                any(hash_value(label) == hash_value(tag) for label in row.get('hashtags', []))]
    if len(matching) > 1:
        raise ValueError('This hashtag matches several orders. Review the existing order records first.')
    order = matching[0] if matching else add(db, 'Master_Bills', bill_name=tag, hashtags=[tag], aliases=[],
                                             source_type='manual', spreadsheet_url='', notes='')
    buyer = get(db, 'Buyers', buyer_id)
    if order['id'] in buyer.get('packing_hidden_orders', []):
        buyer.update(packing_hidden_orders=[key for key in buyer['packing_hidden_orders'] if key != order['id']],
                     revision=buyer['revision']+1)
    if not any(row.get('buyer_id') == buyer_id and row.get('master_bill_id') == order['id']
               and not row.get('dismissed') for row in db['Buyer_Bills']):
        add(db, 'Buyer_Bills', buyer_id=buyer_id, master_bill_id=order['id'], source_message_id=None,
            billing_date=now(), review_status='verified')
    return {'id': order['id']}


def hide_order(db, buyer_id, order_id):
    buyer = get(db, 'Buyers', buyer_id)
    get(db, 'Master_Bills', order_id)
    hidden = buyer.get('packing_hidden_orders', [])
    if order_id not in hidden:
        buyer.update(packing_hidden_orders=[*hidden, order_id], revision=buyer['revision']+1)
    return {'hidden': order_id}


def edit_order(db, order_id, body):
    order = get(db, 'Master_Bills', order_id)
    tag = checked_tag(body.hashtag)
    tags = order.get('hashtags') or []
    old = hash_value(body.original_hashtag or (tags[0] if tags else ''))
    if old and not any(hash_value(value) == old for value in tags):
        raise ValueError('This hashtag changed. Reload the order before editing.')
    url = body.spreadsheet_url.strip() if body.spreadsheet_url is not None else None
    match = GOOGLE_SHEET.fullmatch(url) if url else None
    if url and not match:
        raise ValueError('Enter a Google Sheets spreadsheet link.')
    group = [row for row in db['Master_Bills'] if not row.get('dismissed') and
             (row['id'] == order_id or body.scope == 'hashtag' and old
              and any(hash_value(label) == old for label in row.get('hashtags', [])))]
    group_ids = {row['id'] for row in group}
    if body.scope == 'hashtag' and old != hash_value(tag) and any(
        row['id'] not in group_ids and not row.get('dismissed') and
        any(hash_value(label) == hash_value(tag) for label in row.get('hashtags', []))
        for row in db['Master_Bills']
    ):
        raise ValueError('That hashtag is already assigned to a different order.')
    for row in group:
        previous = row.get('hashtags') or []
        labels = [tag if hash_value(value) == old else value for value in previous] if previous else [tag]
        unique_labels = {}
        for label in labels:
            unique_labels.setdefault(hash_value(label), label)
        if row.get('bill_name') in previous and hash_value(row['bill_name']) == old:
            row['bill_name'] = tag
        row.update(hashtags=list(unique_labels.values()), revision=row['revision']+1)
        if url is not None:
            row.update(spreadsheet_url=url, spreadsheet_id=match[1] if match else None)
    return {'updated': len(group)}


def converted_refund_cost(body):
    currency = body.currency.upper()
    rate = Decimal(1) if currency == 'SGD' else body.rate
    if rate is None:
        raise ValueError('Enter the SGD conversion rate.')
    amount = (body.amount * rate).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    return currency, rate, float(amount)


def make_refund(db, buyer_id, body, *, key=None, quantity=None):
    from .buyer_workflows import save_followup
    buyer = get(db, 'Buyers', buyer_id)
    item = get(db, 'Items', body.item_id) if body.item_id else None
    if item and item['buyer_id'] != buyer_id:
        raise ValueError('Choose an item for this buyer.')
    name = body.name.strip() or (item['item_name'] if item else '')
    if not name:
        raise ValueError('Enter an item name.')
    currency, rate, amount = converted_refund_cost(body)
    reference = checked_tag(body.hashtag) if body.hashtag.strip() else ''
    if not reference and item:
        order = get(db, 'Master_Bills', item['master_bill_id'])
        reference = (order.get('hashtags') or [''])[0]
    row = save_followup(db, buyer, {'description': name, 'kind': 'refund', 'item_ids': [item['id']] if item else [],
                                   'reference': reference, 'whole_order': False, 'amount': amount, 'notes': body.notes,
                                   'item_quantities': [{'item_id': item['id'], 'quantity': quantity}]
                                   if item and quantity is not None else []}, record_id=key)
    if quantity is not None:
        row['refund_quantity'] = quantity
    row.update(refund_reason=body.reason, original_amount=str(body.amount), original_currency=currency, sgd_rate=str(rate))
    return row


def can_delete_refund(row):
    return (row.get('confirmed_amount') is None and not row.get('refunded_at')
            and row.get('refund_status') != 'refunded' and row.get('packing_refund_outcome') != 'settled')


def delete_refund(db, row):
    if not can_delete_refund(row):
        raise ValueError('This refund has a recorded payment and cannot be deleted.')
    reserved = row.get('packing_refund_reserved') or 0
    if reserved and row.get('status') in ('pending', 'in_progress', 'open'):
        item = get(db, 'Items', row['packing_refund_item'])
        transition(db, item, 'pending', reserved, from_status='pending_refund', notes='Refund request deleted')
    elif row.get('item_id') and row.get('refund_status') == 'pending':
        item = get(db, 'Items', row['item_id'])
        if item.get('buyer_id') != row['buyer_id']:
            raise ValueError('The linked refund item does not belong to this buyer.')
        # A legacy refund has no per-request reservation. Keep quantities claimed by other requests.
        pending = item['allocations'].get('pending_refund', 0)
        other_legacy = sum(other.get('refund_quantity') or 0 for other in db['Refunds']
                           if other['id'] != row['id'] and other.get('item_id') == item['id']
                           and other.get('refund_status') in ('pending', 'partial')
                           and not other.get('dismissed') and not other.get('ignored'))
        other_reserved = sum(other.get('packing_refund_reserved') or 0 for other in db['Buyer_Followups']
                             if other.get('packing_refund_item') == item['id']
                             and other.get('status') in ('pending', 'in_progress', 'open')
                             and not other.get('dismissed') and not other.get('ignored'))
        release = min(row.get('refund_quantity') or 0, max(0, pending - other_legacy - other_reserved))
        if release:
            transition(db, item, 'pending', release, from_status='pending_refund', notes='Refund request deleted')
    row['dismissed'] = True


def save_refund_lines(db, buyer_id, body):
    buyer = get(db, 'Buyers', buyer_id)
    if buyer.get('dismissed') or buyer.get('ignored'):
        raise ValueError('Buyer is no longer available.')
    if len({line.id for line in body.lines}) != len(body.lines):
        raise ValueError('Each refund line can be saved only once per request.')
    request_id = str(body.request_id)
    legacy = {row['id']: row for row in db['Refunds']}
    followups = {row['id']: row for row in db['Buyer_Followups']}
    for line in body.lines:
        row = followups.get(line.id) or legacy.get(line.id)
        if row:
            if row.get('buyer_id') == buyer_id and row.get('refund_edit_request') == request_id:
                continue
            if row.get('buyer_id') != buyer_id or (line.id in followups and row.get('kind') != 'refund'):
                raise ValueError('Refund does not belong to this buyer.')
            if row.get('dismissed') or row.get('ignored'):
                raise HTTPException(409, 'A refund is no longer available. Your draft is still saved locally.')
            if row['revision'] != line.revision:
                raise HTTPException(409, 'A refund changed after this draft was opened. Your draft is still saved locally.')
            if line.delete:
                delete_refund(db, row)
            else:
                edit_refund_line(row, line, line.id not in followups, db)
            row.update(revision=row['revision'] + 1, updated_at=now())
        else:
            if line.revision or line.delete:
                raise HTTPException(409, 'A refund is no longer available. Your draft is still saved locally.')
            try:
                if str(UUID(line.id)) != line.id:
                    raise ValueError()
            except ValueError:
                raise ValueError('New refund lines require a unique ID.') from None
            if line.cost is None or line.quantity is None:
                raise ValueError('Enter a quantity and total refund cost.')
            row = make_refund(db, buyer_id, RefundDraft(
                **line.cost.model_dump(), item_id=line.item_id, name=line.name or '',
                hashtag=line.hashtag or '', notes=line.notes or '', reason=line.reason or 'other',
            ), key=line.id, quantity=line.quantity)
        if line.workflow is not None:
            row['refund_workflow'] = line.workflow
        if line.urgent is not None:
            row['refund_urgent'] = line.urgent
        row['refund_edit_request'] = request_id


def edit_refund_line(row, line, legacy, db):
    if line.item_id is not None:
        raise ValueError('An existing refund keeps its original item links.')
    if line.name is not None:
        if not line.name.strip():
            raise ValueError('Enter an item name.')
        row['description'] = line.name.strip()
    if line.hashtag is not None:
        row['reference'] = checked_tag(line.hashtag) if line.hashtag.strip() else ''
    if line.notes is not None:
        row['notes'] = line.notes
    if line.reason is not None:
        row['refund_reason'] = line.reason
    if line.quantity is not None:
        if row.get('packing_refund_item') and line.quantity != row.get('refund_quantity'):
            raise ValueError('The quantity sent from packing is locked.')
        item_ids = [row['item_id']] if row.get('item_id') else row.get('item_ids') or []
        if item_ids and line.quantity > sum(get(db, 'Items', key)['ordered_quantity'] for key in item_ids):
            raise ValueError('Refund quantity exceeds ordered quantity.')
        row['refund_quantity'] = line.quantity
        if not legacy and len(item_ids) == 1 and not row.get('whole_order'):
            row['item_quantities'] = [{'item_id': item_ids[0], 'quantity': line.quantity}]
    if line.cost and legacy:
        # This table stores proposed and confirmed payments in their native currency.
        currency = line.cost.currency.upper()
        if row.get('confirmed_amount') is not None and currency != (row.get('currency') or 'SGD'):
            raise ValueError('The currency of a confirmed payment cannot be changed.')
        row.update(proposed_amount=float(line.cost.amount), currency=currency)
        if row.get('original_amount') is not None:
            row.update(original_amount=str(line.cost.amount), original_currency=currency)
    elif line.cost:
        currency, rate, sgd = converted_refund_cost(line.cost)
        row.update(amount=sgd, original_amount=str(line.cost.amount), original_currency=currency, sgd_rate=str(rate))


def transition_refund(db, buyer_id, key, state):
    from .mmu import create_report
    row = next((row for row in db['Buyer_Followups'] if row['id'] == key), None)
    legacy = row is None
    if legacy:
        row = get(db, 'Refunds', key)
    if (row.get('buyer_id') != buyer_id or row.get('dismissed') or row.get('ignored')
            or not legacy and row.get('kind') != 'refund'):
        raise ValueError('Refund does not belong to this buyer.')
    current = row.get('refund_status' if legacy else 'status')
    if current not in ('pending', 'partial', 'in_progress', 'open'):
        if row.get('packing_refund_outcome') == state:
            return row
        raise ValueError('This refund has already been closed.')
    if state == 'settled' and not legacy and row.get('amount') is None:
        raise ValueError('Enter the total refund cost in the buyer’s Refunds tab before settling.')
    reserved = row.get('packing_refund_reserved', 0)
    if row.get('packing_refund_item') and not reserved and state != 'rejected':
        item = get(db, 'Items', row['packing_refund_item'])
        reserved = row.get('refund_quantity') or 1
        if reserved > packing_capacity(item):
            raise ValueError('The existing refund quantity exceeds the remaining packing quantity.')
        reserve_refund_quantity(db, item, reserved)
        row['packing_refund_reserved'] = reserved
    if reserved:
        item = get(db, 'Items', row['packing_refund_item'])
        target = {'rejected': 'pending', 'settled': 'refunded', 'missing_item': 'missing'}[state]
        transition(db, item, target, reserved, from_status='pending_refund',
                   notes=row.get('description') or 'Packing refund resolved')
        if state == 'missing_item':
            report = db['Discrepancies'][-1]
            report.update(reference=row.get('reference') or '', master_bill_id=item['master_bill_id'])
            row['converted_report_id'] = report['id']
    elif state == 'missing_item':
        item_ids = [row['item_id']] if legacy and row.get('item_id') else row.get('item_ids', [])
        item_id = item_ids[0] if len(item_ids) == 1 else None
        name = get(db, 'Items', item_id)['item_name'] if item_id else ''
        report = create_report(db, buyer_id, {'item_id': item_id,
            'description': row.get('description') or name or 'Refund moved to missing items',
            'reference': row.get('reference') or '', 'quantity': row.get('refund_quantity') or 1, 'priority': 'informed'})
        row['converted_report_id'] = report['id']
    if legacy:
        if state == 'settled':
            amount = row.get('confirmed_amount')
            if amount is None:
                amount = row.get('proposed_amount')
            if amount is None:
                raise ValueError('This refund has no amount to confirm.')
            row.update(refund_status='refunded', confirmed_amount=amount, refunded_at=now())
        else:
            row['refund_status'] = 'cancelled'
    else:
        row['status'] = 'completed' if state == 'settled' else 'cancelled'
    if state == 'settled':
        row['refund_workflow'] = 'done'
    row.update(packing_refund_outcome=state, updated_at=now(), revision=row['revision']+1)
    return row


class RefundCompletionLine(Body):
    id: str
    revision: int = Field(ge=1)


class RefundCompletion(Body):
    lines: list[RefundCompletionLine] = Field(min_length=1, max_length=500)


def complete_refunds(db, buyer_id, body):
    if len({line.id for line in body.lines}) != len(body.lines):
        raise ValueError('Select each refund only once.')
    followups = {row['id']: row for row in db['Buyer_Followups']}
    legacy = {row['id']: row for row in db['Refunds']}
    for line in body.lines:
        is_legacy = line.id not in followups
        row = (legacy if is_legacy else followups).get(line.id)
        if (not row or row.get('buyer_id') != buyer_id or row.get('dismissed') or row.get('ignored')
                or (not is_legacy and row.get('kind') != 'refund')):
            raise ValueError('Refund does not belong to this buyer.')
        if ((row.get('packing_refund_outcome') == 'settled' and row.get('refund_workflow') == 'done')
                or row.get('refund_review_completed_revision') == line.revision):
            continue
        if row['revision'] != line.revision:
            raise HTTPException(409, 'A refund changed. Refresh this buyer before marking it done.')
        status = row.get('refund_status' if is_legacy else 'status')
        if status in ('pending', 'partial', 'in_progress', 'open'):
            transition_refund(db, buyer_id, line.id, 'settled')
        elif row.get('refund_urgent') or row.get('refund_workflow') in REFUND_REVIEW_WORKFLOWS:
            row.update(refund_workflow='done', refund_review_completed_revision=line.revision,
                       revision=row['revision']+1, updated_at=now())
        else:
            raise ValueError('This refund has already been closed.')
    return {'completed': len(body.lines)}


def register_actions(router, repo):
    @router.get('/mmu')
    def roster():
        from .packing_workspace import mmu_packing_references, visible, workspace_key

        day = saturday()
        db = repo.read_tables('MMU_Buyers', 'Buyers', 'Discrepancies', 'Items', 'Master_Bills', 'Buyer_Followups')
        buyers = {row['id']: row for row in visible(db['Buyers'])}
        queue = active_rows(db, day)
        packing = mmu_packing_references(db, {row.get('buyer_id') for row in queue})
        missing = defaultdict(dict)
        for report in visible(db['Discrepancies']):
            if report.get('status') == 'open':
                reference = (report.get('reference') or '').strip()
                missing[report.get('buyer_id')].setdefault(reference.casefold(), reference)
        entries = []
        for row in queue:
            buyer_id = row.get('buyer_id')
            buyer = buyers.get(buyer_id, {})
            references = missing.get(buyer_id)
            entries.append({'id': row['id'], 'handle': row['input_name'],
                            'buyer_id': buyer_id, 'name': buyer.get('display_name'),
                            'status': row.get('packing_stage', 'not_started'),
                            'tags': buyer.get('tags') or [],
                            'packing_references': packing.get(buyer_id, []),
                            'missing_references': list(filter(None, references.values())) if references else [],
                            'has_missing': bool(references)})
        return {'date': day, 'workspace_key': workspace_key(repo), 'entries': entries}

    @router.post('/mmu')
    def add_to_roster(body: RosterText):
        handles = [line.strip() for line in body.text.splitlines() if USERNAME.fullmatch(line.strip())]
        if not handles or len(handles) > 500:
            raise ValueError('Enter 1 to 500 Telegram usernames, one @username per line.')
        return {'added': repo.mutate(lambda db: append_roster(db, saturday(), handles))}

    @router.put('/buyers/{key}/stage')
    def stage(key: str, body: Stage):
        return repo.mutate(lambda db: set_stage(db, key, body.status, saturday()))

    @router.post('/buyers/{key}/orders')
    def add_order(key: str, body: OrderEdit):
        return repo.mutate(lambda db: attach_order(db, key, body.hashtag))

    @router.delete('/buyers/{key}/orders/{order}')
    def remove_order(key: str, order: str):
        return repo.mutate(lambda db: hide_order(db, key, order))

    @router.patch('/orders/{order}')
    def update_order(order: str, body: OrderEdit):
        return repo.mutate(lambda db: edit_order(db, order, body))

    @router.post('/buyers/{key}/refunds')
    def add_refund(key: str, body: RefundDraft):
        return repo.mutate(lambda db: make_refund(db, key, body))

    @router.post('/buyers/{key}/items/{item}/refund')
    def queue_refund(key: str, item: str, body: PackingRefund):
        return repo.mutate(lambda db: queue_packing_refund(db, key, item, body))

    @router.post('/buyers/{key}/refunds/complete')
    def complete(key: str, body: RefundCompletion):
        return repo.mutate(lambda db: complete_refunds(db, key, body))

    @router.patch('/buyers/{key}/refunds/{refund}')
    def update_refund(key: str, refund: str, body: RefundState):
        return repo.mutate(lambda db: transition_refund(db, key, refund, body.status))

    @router.get('/drive-photo/{file_id}')
    def preview_photo(file_id: str):
        from fastapi import Response
        from googleapiclient.errors import HttpError
        from .tracker_photos import check_drive_file, drive_service, image_mime
        if repo.demo or not os.getenv('TRACKER_DRIVE_FOLDER_ID', '').strip():
            raise HTTPException(404, 'Private Drive preview is unavailable.')
        service = drive_service()
        try:
            check_drive_file(service, file_id)
            data = service.files().get_media(fileId=file_id, supportsAllDrives=True).execute()
            return Response(data, media_type=image_mime(data), headers={'Cache-Control': 'private, max-age=300'})
        except (HttpError, ValueError):
            raise HTTPException(404, 'This image cannot be previewed. Open it in Drive.') from None
        finally:
            service.close()

    @router.post('/drive-photo')
    async def upload_photo(request: Request):
        from fastapi.concurrency import run_in_threadpool
        from .tracker_photos import MAX_PHOTO, image_mime
        chunks = bytearray()
        async for chunk in request.stream():
            if len(chunks) + len(chunk) > MAX_PHOTO:
                raise HTTPException(413, 'Choose a JPG or PNG up to 2 MB.')
            chunks.extend(chunk)
        mime = image_mime(chunks)
        if repo.demo:
            raise HTTPException(409, 'Drive uploads are available in the live workspace.')
        return await run_in_threadpool(store_drive_photo, bytes(chunks), mime)


def store_drive_photo(data, mime):
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaIoBaseUpload
    from .tracker_photos import drive_service
    folder = os.getenv('TRACKER_DRIVE_FOLDER_ID', '').strip()
    if not folder:
        raise HTTPException(503, 'Configure the private Drive folder with TRACKER_DRIVE_FOLDER_ID.')
    service = drive_service()
    try:
        metadata = service.files().get(fileId=folder, supportsAllDrives=True,
                                       fields='mimeType,capabilities(canAddChildren),permissions(type)').execute()
        if (metadata.get('mimeType') != 'application/vnd.google-apps.folder' or
            not metadata.get('capabilities', {}).get('canAddChildren') or
            any(p.get('type') in ('anyone', 'domain') for p in metadata.get('permissions', []))):
            raise HTTPException(409, 'The configured Drive folder must be private and writable by the service account.')
        media = MediaIoBaseUpload(BytesIO(data), mimetype=mime, resumable=False)
        ext = 'png' if mime == 'image/png' else 'jpg'
        file = service.files().create(body={'name': f'packing-{stable(now(), len(data))}.{ext}', 'parents': [folder]},
                                      media_body=media, supportsAllDrives=True, fields='id').execute()
        return {'url': 'https://drive.google.com/open?id=' + file['id']}
    except HttpError as exc:
        raise HTTPException(502, 'Drive upload failed. Check folder write access and available Drive storage.') from exc
    finally:
        service.close()
