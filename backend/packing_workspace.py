"""Scoped reads and explicit saves for the buyer-first packing workspace."""
import os
from collections import defaultdict
from decimal import Decimal
from typing import Literal

import requests
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from .domain import add, get, now, stable, transition
from .importer import import_item
from .packing_actions import (REFUND_REVIEW_WORKFLOWS, PackingRefund, RefundEdits, active_rows, can_delete_refund, hash_value, linked_refund_cost, packing_capacity,
                              queue_packing_refund, register_actions,
                              saturday, save_refund_lines, set_stage, trim_packing_work)

PackingStatus = Literal['packed', 'unable_to_find', 'pending', 'not_secured', 'find_vinny', 'to_pack']
SUMMARY_TABLES = ('Buyers', 'Buyer_Bills', 'Master_Bills', 'Items', 'Discrepancies')


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class OrderSelection(Strict):
    order_ids: list[str] = Field(min_length=1, max_length=100)


class HashtagRefundLine(PackingRefund):
    item_id: str = Field(min_length=1, max_length=100)


class HashtagRefundBatch(Strict):
    lines: list[HashtagRefundLine] = Field(min_length=1, max_length=500)


def hashtag_orders(db, hashtag):
    target = hash_value(hashtag)
    return {row['id']: row for row in visible(db['Master_Bills']) if target and
            any(hash_value(tag) == target for tag in row.get('hashtags') or [])}


def hashtag_refund_buyers(db, hashtag, offset):
    orders = hashtag_orders(db, hashtag)
    own_orders = defaultdict(set)
    items_by_buyer = defaultdict(list)
    for bill in visible(db['Buyer_Bills']):
        if bill.get('master_bill_id') in orders:
            own_orders[bill['buyer_id']].add(bill['master_bill_id'])
    for item in visible(db['Items']):
        if item.get('master_bill_id') in orders:
            own_orders[item['buyer_id']].add(item['master_bill_id'])
            items_by_buyer[item['buyer_id']].append(item)
    buyers = sorted((row for row in visible(db['Buyers']) if row['id'] in own_orders),
                    key=lambda row: ((row.get('display_name') or row.get('username') or '').casefold(), row['id']))
    results = []
    for buyer in buyers[offset:offset+40]:
        key = buyer['id']
        items = defaultdict(list)
        for item in selected_items({**db, 'Items': items_by_buyer[key]}, key, own_orders[key]):
            items[item['order_id']].append(item)
        results.append({**buyer_info(buyer), 'orders': [
            {'id': order_id, 'name': orders[order_id]['bill_name'], 'items': items[order_id]}
            for order_id in sorted(own_orders[key], key=lambda order_id: (orders[order_id]['bill_name'], order_id))
        ]})
    return {'buyers': results, 'total': len(buyers)}


def queue_hashtag_refunds(db, hashtag, body):
    orders = hashtag_orders(db, hashtag)
    if len({line.item_id for line in body.lines}) != len(body.lines):
        raise ValueError('Select each item only once.')
    created = 0
    for line in body.lines:
        item = get(db, 'Items', line.item_id)
        order = orders.get(item['master_bill_id'])
        if not order:
            raise ValueError('An item no longer belongs to this hashtag. Refresh the list.')
        reference = next(tag for tag in order['hashtags'] if hash_value(tag) == hash_value(hashtag))
        created += queue_packing_refund(db, item['buyer_id'], item['id'], line, reference=reference)['created']
    return {'created': created, 'already_queued': len(body.lines) - created}


class ReopenPacking(Strict):
    order_id: str
    item_id: str | None = None
    hashtag: str | None = Field(default=None, max_length=100)


class PackingPrice(Strict):
    revision: int
    total: float = Field(ge=0, le=100_000_000, allow_inf_nan=False)


def reopenable_quantity(item):
    return sum((item.get('allocations') or {}).get(state, 0) for state in ('packed', 'received', 'collected'))


def reopen_packing(db, buyer_id, body):
    buyer = get({'Buyers': visible(db['Buyers'])}, 'Buyers', buyer_id)
    order = get({'Master_Bills': visible(db['Master_Bills'])}, 'Master_Bills', body.order_id)
    order_ids = {order['id']}
    if body.hashtag and not body.item_id:
        matching = hashtag_orders(db, body.hashtag)
        if order['id'] not in matching:
            raise ValueError('The order no longer belongs to this hashtag.')
        order_ids = set(matching)
    order_ids -= set(buyer.get('packing_hidden_orders') or [])
    bills = [row for row in visible(db['Buyer_Bills']) if row.get('buyer_id') == buyer_id
             and row.get('master_bill_id') in order_ids]
    items = [row for row in visible(db['Items']) if row.get('buyer_id') == buyer_id
             and row.get('master_bill_id') in order_ids]
    if body.item_id:
        items = [row for row in items if row['id'] == body.item_id]
        if not items:
            raise ValueError('The item does not belong to this buyer order.')
    elif not bills and not items:
        raise ValueError('The order does not belong to this buyer.')
    done_orders = buyer.get('packing_done_orders', [])
    reopened_ids = {item['master_bill_id'] for item in items} | (order_ids if not body.item_id else set())
    remaining_done = [key for key in done_orders if key not in reopened_ids]
    if remaining_done != done_orders:
        buyer.update(packing_done_orders=remaining_done, revision=buyer['revision']+1)
    changed = {}
    reopened_units = reopened_orders = 0
    for item in items:
        quantities = work_quantities(item)
        if not reopenable_quantity(item) and not quantities.get('packed'):
            continue
        old_revision = item['revision']
        legacy_collected = item['allocations'].pop('collected', 0)
        if legacy_collected:
            item['allocations']['received'] = item['allocations'].get('received', 0) + legacy_collected
        for state in ('packed', 'received'):
            quantity = item['allocations'].get(state, 0)
            if quantity:
                transition(db, item, 'pending', quantity, from_status=state, notes='Reopened for packing')
                reopened_units += quantity
        item.update(packing_work_status='pending', packing_work_quantities={
            key: value for key, value in quantities.items() if key != 'packed'
        }, packing_work_updated_at=now())
        if old_revision == item['revision']:
            item['revision'] += 1
        changed[item['id']] = {'from_revision': old_revision, 'revision': item['revision']}
    if not body.item_id:
        for bill in bills:
            if bill.get('collection_status') == 'collected':
                bill.update(collection_status='pending', collection_basis=None, collected_at=None,
                            collected_on=None, collection_packing_id=None, revision=bill['revision']+1)
                reopened_orders += 1
    return {'items': changed, 'reopened_units': reopened_units, 'reopened_orders': reopened_orders}


def save_packing_price(db, buyer_id, item_id, body):
    item = get({'Items': visible(db['Items'])}, 'Items', item_id)
    if item['buyer_id'] != buyer_id:
        raise ValueError('The item does not belong to this buyer.')
    if item['revision'] != body.revision:
        raise HTTPException(409, 'The item changed. Reload the order before saving its price.')
    total = Decimal(str(body.total))
    item.update(line_total=float(total), unit_price=float(total / item['ordered_quantity']),
                revision=item['revision']+1)
    add(db, 'Status_History', item_id=item_id, to_status='price_edit', quantity=0,
        notes='Order price entered in packing', changed_at=now(), item_revision_after=item['revision'])
    return {'revision': item['revision']}


class Quantities(Strict):
    packed: int = Field(default=0, ge=0)
    unable_to_find: int = Field(default=0, ge=0)
    find_vinny: int = Field(default=0, ge=0)
    not_secured: int = Field(default=0, ge=0)
    to_pack: int = Field(default=0, ge=0)


class ItemChange(Strict):
    id: str
    revision: int
    status: PackingStatus
    quantities: Quantities | None = None


class ItemAddition(Strict):
    id: str
    order_id: str
    name: str = Field(min_length=1, max_length=500)
    quantity: int = Field(ge=1, le=10000)
    status: PackingStatus = 'pending'
    drive_url: str = Field(default='', max_length=2000)
    line_total: float | None = Field(default=None, ge=0, le=100_000_000, allow_inf_nan=False)


class DraftItemRefund(Strict):
    item: ItemAddition
    quantity: int = Field(ge=1, le=10000)


class PackingSave(Strict):
    changes: list[ItemChange] = Field(default_factory=list, max_length=500)
    additions: list[ItemAddition] = Field(default_factory=list, max_length=500)


class MarkPackingDone(PackingSave):
    order_id: str


class PackingMessage(Strict):
    text: str = Field(min_length=1, max_length=4096)


def visible(rows):
    return [row for row in rows if not row.get('dismissed') and not row.get('ignored')]


def buyer_info(row):
    return {**{key: row.get(key) for key in ('id', 'display_name', 'username', 'aliases')},
            'follow_up': 'Follow up' in (row.get('tags') or [])}


def workspace_key(repo):
    return stable('packing-workspace', repo.demo, repo.sheet_id if not repo.demo else str(repo.directory.resolve()))


def item_status(item):
    if item.get('packing_work_status'):
        return item['packing_work_status']
    allocations = item.get('allocations') or {}
    if sum(allocations.get(key, 0) for key in ('packed', 'received', 'collected')) >= item['ordered_quantity']:
        return 'packed'
    return item.get('packing_work_status', 'pending')


def order_summary(db, buyer_id):
    orders = {row['id']: row for row in visible(db['Master_Bills'])}
    own_bills = visible([row for row in db['Buyer_Bills'] if row.get('buyer_id') == buyer_id])
    by_order = defaultdict(list)
    for row in visible([row for row in db['Items'] if row.get('buyer_id') == buyer_id]):
        by_order[row['master_bill_id']].append(row)
    reports = visible([row for row in db['Discrepancies'] if row.get('buyer_id') == buyer_id])
    open_reports = [row for row in reports if row.get('status') not in ('resolved', 'packed', 'dismissed')]
    references = {str(row.get('reference') or '').strip().casefold().lstrip('#') for row in open_reports}
    reported_orders = {row.get('master_bill_id') for row in open_reports}
    hidden = set(get(db, 'Buyers', buyer_id).get('packing_hidden_orders', []))
    marked_done = set(get(db, 'Buyers', buyer_id).get('packing_done_orders', []))
    order_ids = dict.fromkeys([row['master_bill_id'] for row in own_bills] + list(by_order))
    result = []
    for key in order_ids:
        order = orders.get(key)
        if not order or key in hidden:
            continue
        tags = order.get('hashtags') or []
        has_report = key in reported_orders or bool(references.intersection(
            str(ref).strip().casefold().lstrip('#') for ref in [order.get('bill_name', ''), *tags, *(order.get('aliases') or [])]))
        items = by_order[key]
        done = all(not available(item) and not (item.get('allocations') or {}).get('missing') for item in items) if items else any(
            bill.get('master_bill_id') == key and bill.get('collection_status') == 'collected' for bill in own_bills)
        if key in marked_done:
            done = all(work_quantities(item).get('packed', 0) >= available(item)
                       and not (item.get('allocations') or {}).get('missing') for item in items)
        result.append({'id': key, 'name': order['bill_name'], 'hashtags': tags, 'done': done and not has_report,
                       'spreadsheet_url': order.get('spreadsheet_url') or ''})
    return result


def safe_drive_link(value):
    from urllib.parse import urlparse
    url = urlparse(value or '')
    return value if url.scheme == 'https' and url.netloc.lower() in ('drive.google.com', 'docs.google.com') else ''


def available(item):
    return packing_capacity(item)


def work_quantities(item):
    saved = item.get('packing_work_quantities')
    if saved is not None:
        return saved
    state = item_status(item)
    return {state: available(item)} if state != 'pending' else {}


def legacy_refund_quantities(db, buyer_id):
    quantities = defaultdict(int)
    for row in visible(db.get('Buyer_Followups', [])):
        if (row.get('buyer_id') == buyer_id and row.get('packing_refund_item')
                and not row.get('packing_refund_reserved') and row.get('status') in ('pending', 'in_progress', 'open')):
            quantities[row['packing_refund_item']] += row.get('refund_quantity') or 1
    return quantities


def selected_items(db, buyer_id, order_ids):
    legacy = legacy_refund_quantities(db, buyer_id)
    queued = {row['packing_refund_item'] for row in visible(db.get('Buyer_Followups', []))
              if row.get('buyer_id') == buyer_id and row.get('packing_refund_item')
              and row.get('status') in ('pending', 'in_progress', 'open')}
    return [{
        'id': item['id'], 'order_id': item['master_bill_id'], 'revision': item['revision'],
        'name': item['item_name'], 'variation': item.get('variation') or '',
        'quantity': item['ordered_quantity'], 'status': item_status(item),
        'pack_quantity': max(0, available(item) - legacy[item['id']]),
        'refund_pending_quantity': item['allocations'].get('pending_refund', 0) + legacy[item['id']],
        'refund_queued': item['id'] in queued,
        'reopenable_quantity': reopenable_quantity(item),
        'unit_price': item.get('unit_price'), 'line_total': item.get('line_total'),
        'currency': item.get('currency') or 'SGD',
        'quantities': trim_packing_work(item, max(0, available(item) - legacy[item['id']])),
        'drive_url': (f"https://drive.google.com/open?id={item['tracker_drive_photo_id']}"
                      if item.get('tracker_drive_photo_id') and item['tracker_drive_photo_id'].replace('-', '').replace('_', '').isalnum()
                      else safe_drive_link(item.get('drive_url') or item.get('google_drive_url'))),
    } for item in visible(db['Items']) if item.get('buyer_id') == buyer_id and item.get('master_bill_id') in order_ids]


def apply_save(db, buyer_id, body):
    get(db, 'Buyers', buyer_id)
    if len({row.id for row in body.changes}) != len(body.changes):
        raise ValueError('An item was included twice.')
    legacy = legacy_refund_quantities(db, buyer_id)
    for change in body.changes:
        item = get(db, 'Items', change.id)
        if item.get('buyer_id') != buyer_id or item.get('dismissed'):
            raise ValueError('Item does not belong to this buyer.')
        quantities = change.quantities.model_dump() if change.quantities is not None else None
        if quantities is not None and not quantities['to_pack']:
            del quantities['to_pack']
        if quantities is not None and sum(quantities.values()) > max(0, available(item) - legacy[item['id']]):
            raise ValueError('Packing quantities exceed the remaining item quantity.')
        if item['revision'] != change.revision:
            if item.get('packing_work_status') == change.status and item.get('packing_work_quantities') == quantities:
                continue
            raise ValueError('An item changed in Google Sheets. Reload its order before saving.')
        if item.get('packing_work_status') != change.status or item.get('packing_work_quantities') != quantities:
            item.update(packing_work_status=change.status, packing_work_quantities=quantities, packing_work_updated_at=now(), revision=item['revision']+1)
    for entry in body.additions:
        name = entry.name.strip()
        if not name:
            raise ValueError('Enter an item name.')
        matches = [bill for bill in visible(db['Buyer_Bills']) if bill.get('buyer_id') == buyer_id and
                   bill.get('master_bill_id') == entry.order_id]
        existing_item = next((item for item in visible(db['Items']) if item.get('buyer_id') == buyer_id and
                              item.get('master_bill_id') == entry.order_id), None)
        if not matches and not existing_item:
            raise ValueError('Order does not belong to this buyer.')
        key = stable('packing-workspace-item', buyer_id, entry.order_id, entry.id)
        if any(item['id'] == key for item in db['Items']):
            continue
        bill = matches[0] if matches else add(db, 'Buyer_Bills', buyer_id=buyer_id, master_bill_id=entry.order_id,
                                             source_message_id=None, billing_date=now(), review_status='verified')
        item = import_item(db, bill, {'item_name': name, 'variation': '', 'ordered_quantity': entry.quantity,
                                    'unit_price': entry.line_total / entry.quantity if entry.line_total is not None else None,
                                    'line_total': entry.line_total}, key, None)
        if entry.drive_url and not safe_drive_link(entry.drive_url):
            raise ValueError('Use an HTTPS Google Drive link for item photos.')
        item.update(verified=True, packing_work_status=entry.status, packing_work_updated_at=now(),
                    drive_url=entry.drive_url)
    return {'saved': len(body.changes) + len(body.additions)}


def mark_packing_done(db, buyer_id, body):
    buyer = get({'Buyers': visible(db['Buyers'])}, 'Buyers', buyer_id)
    order = next((row for row in order_summary(db, buyer_id) if row['id'] == body.order_id), None)
    if not order:
        raise ValueError('The order does not belong to this buyer.')
    for change in body.changes:
        item = get(db, 'Items', change.id)
        if item.get('master_bill_id') != body.order_id:
            raise ValueError('Only include packing changes for this order.')
    if any(entry.order_id != body.order_id for entry in body.additions):
        raise ValueError('Only include packing changes for this order.')
    apply_save(db, buyer_id, body)
    done_orders = buyer.setdefault('packing_done_orders', [])
    if body.order_id not in done_orders:
        done_orders.append(body.order_id)
        buyer['revision'] += 1
    if not next(row for row in order_summary(db, buyer_id) if row['id'] == body.order_id)['done']:
        raise ValueError('Pack all remaining units and resolve missing item reports before marking this order done.')
    return {'done': True}


REFUND_GROUPS = ('urgent', 'vinny_to_check', 'other')


def refund_workflow(row):
    status = row.get('refund_status') or row.get('status')
    return row.get('refund_workflow', 'done' if status in ('refunded', 'completed') else 'none')


def refund_group(row):
    workflow = refund_workflow(row)
    if workflow == 'done':
        return 'other'
    if row.get('refund_urgent'):
        return 'urgent'
    return 'vinny_to_check' if workflow in REFUND_REVIEW_WORKFLOWS else 'other'


def refund_in_overview(row, is_legacy):
    workflow = refund_workflow(row)
    if workflow != 'done' and (row.get('refund_urgent') or workflow in REFUND_REVIEW_WORKFLOWS):
        return True
    if is_legacy:
        return row.get('refund_status') not in ('refunded', 'cancelled')
    return row.get('status') in ('pending', 'in_progress', 'open')


def can_send_for_refund_review(row, is_legacy):
    status = row.get('refund_status' if is_legacy else 'status')
    return (status in ('pending', 'partial', 'in_progress', 'open')
            and refund_workflow(row) == 'none' and refund_group(row) == 'other')


class BuyerRefundFlag(Strict):
    flag: Literal['none', 'to_go_through', 'confirmed']


class BuyerRefundNote(Strict):
    note: str = Field(max_length=2000)


def set_buyer_refund_note(db, key, body):
    buyer = get({'Buyers': visible(db['Buyers'])}, 'Buyers', key)
    note = body.note.strip()
    if buyer.get('refund_review_note', '') != note:
        buyer.update(refund_review_note=note, revision=buyer['revision']+1)
    return {'note': note}


def set_buyer_refund_flag(db, key, body):
    buyer = get({'Buyers': visible(db['Buyers'])}, 'Buyers', key)
    if buyer.get('refund_review_flag', 'none') != body.flag:
        buyer.update(refund_review_flag=body.flag, revision=buyer['revision']+1)
    return {'flag': body.flag}


class BulkRefundReview(Strict):
    buyer_ids: list[str] = Field(min_length=1, max_length=500)


def move_refunds_to_review(db, body):
    buyer_ids = set(body.buyer_ids)
    if not buyer_ids.issubset(row['id'] for row in visible(db['Buyers'])):
        raise ValueError('A selected buyer is no longer available. Refresh the refund list.')
    moved_buyers = set()
    moved = 0
    for table, is_legacy in (('Refunds', True), ('Buyer_Followups', False)):
        for row in visible(db[table]):
            if (row.get('buyer_id') in buyer_ids and (is_legacy or row.get('kind') == 'refund')
                    and can_send_for_refund_review(row, is_legacy)):
                row.update(refund_workflow='vinny_to_check', revision=row['revision']+1, updated_at=now())
                moved_buyers.add(row['buyer_id'])
                moved += 1
    return {'buyers': len(moved_buyers), 'lines': moved}


def refund_amount(row, is_legacy):
    return row.get('proposed_amount' if is_legacy else 'amount')


def refund_rows(db, key):
    legacy = visible(db.get('Refunds', []))
    followups = [row for row in visible(db.get('Buyer_Followups', [])) if row.get('kind') == 'refund']
    items = {row['id']: row for row in db.get('Items', [])}
    bills = {row['id']: row for row in db.get('Buyer_Bills', [])}
    orders = {row['id']: row for row in db.get('Master_Bills', [])}
    rows = []
    for row, is_legacy in [(row, True) for row in legacy] + [(row, False) for row in followups]:
        if row.get('buyer_id') != key:
            continue
        item_ids = ([row['item_id']] if row.get('item_id') else []) if is_legacy else row.get('item_ids') or []
        item = items.get(item_ids[0], {}) if item_ids else {}
        bill = bills.get(row.get('buyer_bill_id'), {})
        order = orders.get(item.get('master_bill_id') or bill.get('master_bill_id') or row.get('master_bill_id'), {})
        status = row.get('refund_status' if is_legacy else 'status') or ''
        currency = (row.get('currency') or 'SGD') if is_legacy else 'SGD'
        amount = refund_amount(row, is_legacy)
        quantity = row.get('refund_quantity') or sum(q['quantity'] for q in row.get('item_quantities') or []) or 1
        order_cost = None
        if (item and row.get('packing_refund_item') == item['id'] and amount is None
                and row.get('original_amount') is None and status in ('pending', 'in_progress', 'open')):
            order_cost = linked_refund_cost(item, quantity)
        rows.append({
            'id': row['id'], 'revision': row['revision'], 'status': status,
            'order_cost': order_cost,
            'editable': status in ('pending', 'partial', 'in_progress', 'open'),
            'in_overview': refund_in_overview(row, is_legacy),
            'description': row.get('description') or item.get('item_name') or order.get('bill_name') or row.get('reason') or '',
            'reference': row.get('reference', (order.get('hashtags') or [''])[0]) or '',
            'order_name': order.get('bill_name'),
            'quantity': quantity, 'item_ids': item_ids, 'buyer_bill_id': row.get('buyer_bill_id'),
            'amount': amount, 'currency': currency, 'notes': row.get('notes') or '',
            'original_amount': row.get('original_amount'), 'original_currency': row.get('original_currency'),
            'rate': row.get('sgd_rate'), 'reason': row.get('refund_reason') or row.get('reason'),
            'confirmed_amount': row.get('confirmed_amount'), 'legacy': is_legacy,
            'workflow': refund_workflow(row),
            'urgent': bool(row.get('refund_urgent')), 'group': refund_group(row),
            'deletable': can_delete_refund(row), 'packing_origin': bool(row.get('packing_refund_item')),
        })
    return rows


class ReportLine(Strict):
    id: str
    name: str = Field(min_length=1, max_length=500)
    quantity: int = Field(ge=1, le=10000)
    status: Literal['pending', 'to_pack', 'packed', 'passed'] = 'pending'


class ReportEdit(Strict):
    id: str
    revision: int = 0
    reference: str = Field(default='', max_length=200)
    lines: list[ReportLine] = Field(min_length=1, max_length=100)


class Finalize(Strict):
    mmu_date: str | None = Field(default=None, pattern=r'^\d{4}-\d{2}-\d{2}$')
    order_ids: list[str] = Field(max_length=100)
    message_id: int
    text: str = Field(min_length=1, max_length=4096)


def report_lines(row):
    return row.get('packing_lines') or [{
        'id': row['id'], 'name': row.get('description') or row.get('investigation_notes') or 'Missing item',
        'quantity': row.get('missing_quantity') or 1,
        'status': 'passed' if row.get('status') == 'resolved' else 'pending',
    }]


def save_report(db, buyer_id, body):
    get(db, 'Buyers', buyer_id)
    row = next((entry for entry in db['Discrepancies'] if entry['id'] == body.id), None)
    if row is None:
        if body.revision:
            raise ValueError('Missing report changed. Refresh before editing.')
        row = add(db, 'Discrepancies', id=body.id, buyer_id=buyer_id)
    elif row.get('buyer_id') != buyer_id or row['revision'] != body.revision:
        raise ValueError('Missing report changed. Refresh before editing.')
    lines = [line.model_dump() for line in body.lines]
    if len({line['id'] for line in lines}) != len(lines) or any(not line['name'].strip() for line in lines):
        raise ValueError('Enter a name for every distinct report item.')
    if row.get('item_id'):
        item = get(db, 'Items', row['item_id'])
        previously_passed = sum(line['quantity'] for line in report_lines(row) if line['status'] == 'passed')
        passed = sum(line['quantity'] for line in lines if line['status'] == 'passed')
        if sum(line['quantity'] for line in lines) != row.get('missing_quantity', 1) or passed < previously_passed:
            raise ValueError('Keep the original total quantity and previously passed quantities for linked reports.')
        if passed > previously_passed:
            transition(db, item, 'received', passed - previously_passed, from_status='missing', notes='Found and passed previously')
    resolved = all(line['status'] == 'passed' for line in lines)
    row.update(reference=body.reference, packing_lines=lines, status='resolved' if resolved else 'open',
               resolved_at=now() if resolved else None, revision=row['revision'] + 1)
    row.setdefault('description', ', '.join(line['name'] for line in lines))
    return {'saved': True}


def finalize_packing(db, buyer_id, body):
    buyer = get(db, 'Buyers', buyer_id)
    deliveries = buyer.setdefault('packing_finalized_messages', [])
    if any(entry['message_id'] == body.message_id for entry in deliveries):
        return {'saved': True}
    orders = {row['id']: row for row in db['Master_Bills']}
    legacy = legacy_refund_quantities(db, buyer_id)
    for item in visible(db['Items']):
        if item.get('buyer_id') != buyer_id or item.get('master_bill_id') not in body.order_ids:
            continue
        quantities = trim_packing_work(item, max(0, available(item) - legacy[item['id']])) if legacy[item['id']] else work_quantities(item)
        if sum(quantities.values()) > max(0, available(item) - legacy[item['id']]):
            raise ValueError('An item quantity changed. Reload before finishing packing.')
        order = orders[item['master_bill_id']]
        reference = (order.get('hashtags') or [order['bill_name']])[0]
        for work_status, target in (('packed', 'received'), ('unable_to_find', 'missing'), ('find_vinny', 'missing'), ('not_secured', 'missing')):
            remaining = quantities.get(work_status, 0)
            for source in ('packed', 'pending', 'packing_announced', 'assumed_received'):
                quantity = min(remaining, item['allocations'].get(source, 0))
                if not quantity:
                    continue
                transition(db, item, target, quantity, from_status=source,
                           notes=f"{item['item_name']} · {work_status.replace('_', ' ')}")
                if target == 'missing':
                    db['Discrepancies'][-1].update(reference=reference, master_bill_id=order['id'])
                remaining -= quantity
        if any(quantities.get(state) for state in ('packed', 'unable_to_find', 'find_vinny', 'not_secured')):
            pending = {'to_pack': quantities['to_pack']} if quantities.get('to_pack') else {}
            item.update(packing_work_status='pending', packing_work_quantities=pending)
    for row in visible(db['Discrepancies']):
        if row.get('buyer_id') != buyer_id or row.get('status') != 'open' or not row.get('packing_lines'):
            continue
        lines = [dict(line, status='passed') if line['status'] == 'packed' else line for line in report_lines(row)]
        if lines != row['packing_lines']:
            save_report(db, buyer_id, ReportEdit(id=row['id'], revision=row['revision'],
                        reference=row.get('reference') or '', lines=lines))
    deliveries.append({'message_id': body.message_id, 'sent_text': body.text, 'finished_at': now()})
    buyer['revision'] += 1
    day = body.mmu_date or saturday()
    if buyer.get('username') or any(row.get('buyer_id') == buyer_id for row in db['MMU_Buyers']):
        set_stage(db, buyer_id, 'packed', day)
    return {'saved': True, 'mmu_date': day}


class MmuTick(Strict):
    buyer_id: str
    id: str
    line_id: str | None = None
    revision: int
    quantity: int = Field(gt=0)
    packed: bool


class MmuChecklistSave(Strict):
    date: str
    ticks: list[MmuTick] = Field(min_length=1, max_length=4)


MMU_CHECKLIST_TABLES = ('MMU_Buyers', 'Buyers', 'Items', 'Buyer_Followups', 'Master_Bills', 'Discrepancies')


def mmu_packing_references(db, buyer_ids):
    buyers = {row['id']: row for row in visible(db['Buyers']) if row['id'] in buyer_ids}
    orders = {row['id']: row for row in visible(db['Master_Bills'])}
    legacy = {buyer: legacy_refund_quantities(db, buyer) for buyer in buyers}
    references = {buyer: {} for buyer in buyers}
    for item in visible(db['Items']):
        buyer_id = item.get('buyer_id')
        if buyer_id not in buyers:
            continue
        order = orders.get(item.get('master_bill_id'))
        if not order or order['id'] in (buyers[buyer_id].get('packing_hidden_orders') or []):
            continue
        quantities = trim_packing_work(item, max(0, available(item) - legacy[buyer_id][item['id']]))
        if quantities.get('to_pack', 0):
            for label in order.get('hashtags') or [order['bill_name']]:
                references[buyer_id].setdefault(label.strip().casefold(), label)
    return {buyer: list(labels.values()) for buyer, labels in references.items()}


def mmu_checklist(db, buyer_id):
    buyer = get({'Buyers': visible(db['Buyers'])}, 'Buyers', buyer_id)
    orders = {row['id']: row for row in visible(db['Master_Bills'])
              if row['id'] not in (buyer.get('packing_hidden_orders') or [])}
    legacy = legacy_refund_quantities(db, buyer_id)
    items = [item for item in visible(db['Items']) if item.get('buyer_id') == buyer_id]
    order_by_item = {item['id']: item.get('master_bill_id') for item in items}
    rows = []
    for report in visible(db['Discrepancies']):
        if report.get('buyer_id') != buyer_id or report.get('status') != 'open':
            continue
        order = orders.get(report.get('master_bill_id') or order_by_item.get(report.get('item_id')), {})
        for line in report_lines(report):
            if line['status'] in ('to_pack', 'packed'):
                rows.append({'id': report['id'], 'line_id': line['id'], 'revision': report['revision'],
                             'label': 'Missing item', 'name': line['name'], 'quantity': line['quantity'],
                             'packed': line['status'] == 'packed',
                             'spreadsheet_url': safe_drive_link(order.get('spreadsheet_url'))})
    for item in items:
        order = orders.get(item.get('master_bill_id'))
        if not order:
            continue
        quantities = trim_packing_work(item, max(0, available(item) - legacy[item['id']]))
        quantity = quantities.get('to_pack', 0) + quantities.get('packed', 0)
        if quantity:
            rows.append({'id': item['id'], 'revision': item['revision'],
                         'label': ' · '.join(order.get('hashtags') or [order['bill_name']]),
                         'references': order.get('hashtags') or [order['bill_name']],
                         'name': ' · '.join(filter(None, (item['item_name'], item.get('variation')))),
                         'quantity': quantity, 'packed': not quantities.get('to_pack'),
                         'spreadsheet_url': safe_drive_link(order.get('spreadsheet_url'))})
    return rows


def save_mmu_ticks(db, body):
    if body.date != saturday():
        raise HTTPException(409, 'This MMU has ended. Open the current roster.')
    roster = {row.get('buyer_id') for row in active_rows(db, body.date)}
    buyers = {tick.buyer_id for tick in body.ticks}
    if not buyers <= roster:
        raise HTTPException(409, 'A buyer is no longer on this MMU roster.')
    current = {(buyer, row['id'], row.get('line_id')): row
               for buyer in buyers for row in mmu_checklist(db, buyer)}
    seen = set()
    for tick in body.ticks:
        key = (tick.buyer_id, tick.id, tick.line_id)
        row = current.get(key)
        if key in seen:
            raise ValueError('An MMU line was included twice.')
        seen.add(key)
        if not row or row['quantity'] != tick.quantity or (
                row['packed'] != tick.packed and row['revision'] != tick.revision):
            raise HTTPException(409, 'An MMU item changed. Reload the checklist before retrying.')
        if row['packed'] == tick.packed:
            continue
        state = 'packed' if tick.packed else 'to_pack'
        if tick.line_id is not None:
            report = get(db, 'Discrepancies', tick.id)
            report.update(packing_lines=[
                dict(line, status=state) if line['id'] == tick.line_id else line
                for line in report_lines(report)
            ], revision=report['revision'] + 1)
        else:
            item = get(db, 'Items', tick.id)
            quantities = trim_packing_work(item, max(0, available(item) -
                                           legacy_refund_quantities(db, tick.buyer_id)[tick.id]))
            quantities.update(packed=0, to_pack=0)
            quantities[state] = tick.quantity
            item.update(packing_work_status='pending', packing_work_quantities=quantities,
                        packing_work_updated_at=now(), revision=item['revision'] + 1)
    return {'checklists': {buyer: mmu_checklist(db, buyer) for buyer in buyers}}


def create_router(repo, admin):
    router = APIRouter(prefix='/api/packing-workspace', dependencies=[Depends(admin)])

    register_actions(router, repo)

    @router.get('/mmu/checklist/{buyer_id}')
    def checklist(buyer_id: str):
        db = repo.read_tables(*MMU_CHECKLIST_TABLES)
        if not any(row.get('buyer_id') == buyer_id for row in active_rows(db, saturday())):
            raise HTTPException(404, 'Buyer is not on the current MMU roster.')
        return {'items': mmu_checklist(db, buyer_id)}

    @router.put('/mmu/checklist')
    def checklist_save(body: MmuChecklistSave):
        return repo.mutate(lambda db: save_mmu_ticks(db, body))

    @router.get('/hashtags')
    def hashtags(search: str = Query('', max_length=100), offset: int = Query(0, ge=0), include_orders: bool = False):
        query = hash_value(search)
        tags = {}
        named = []
        for order in visible(repo.read_tables('Master_Bills')['Master_Bills']):
            order_tags = order.get('hashtags') or []
            for tag in order_tags:
                normalized = hash_value(tag)
                if normalized and query in normalized:
                    tags.setdefault(normalized, '#' + tag.strip().lstrip('#'))
            name = order.get('bill_name') or ''
            if (include_orders and name and query in hash_value(name)
                    and not any(hash_value(name) == hash_value(tag) for tag in order_tags)):
                named.append({'id': order['id'], 'name': name, 'kind': 'order'})
        entries = [{'id': key, 'name': name} for key, name in sorted(tags.items())]
        if include_orders:
            entries = sorted([*(dict(entry, kind='hashtag') for entry in entries), *named],
                             key=lambda entry: (hash_value(entry['name']), entry['kind'], entry['id']))
        return {'hashtags': entries[offset:offset+60], 'total': len(entries)}

    @router.get('/hashtag-refunds')
    def hashtag_refunds(hashtag: str = Query(min_length=1, max_length=100), offset: int = Query(0, ge=0)):
        db = repo.read_tables('Master_Bills', 'Buyer_Bills', 'Buyers', 'Items', 'Buyer_Followups')
        return hashtag_refund_buyers(db, hashtag, offset)

    @router.post('/hashtag-refunds')
    def send_hashtag_refunds(body: HashtagRefundBatch, hashtag: str = Query(min_length=1, max_length=100)):
        return repo.mutate(lambda db: queue_hashtag_refunds(db, hashtag, body))

    @router.get('/buyers')
    def buyers(search: str = Query('', max_length=100), offset: int = Query(0, ge=0),
               view: Literal['buyers', 'missing', 'refunds'] = 'buyers', hashtag: str = Query('', max_length=100),
               group_refunds: bool = False, order_id: str = Query('', max_length=100)):
        query = search.strip().casefold().lstrip('@')
        tables = ['Buyers']
        if hashtag or order_id:
            tables.extend(('Master_Bills', 'Buyer_Bills'))
        if order_id:
            tables.append('Items')
        if view == 'missing':
            tables.append('Discrepancies')
        elif view == 'refunds':
            tables.extend(('Refunds', 'Buyer_Followups'))
        db = repo.read_tables(*tables)
        counts = defaultdict(int)
        totals = defaultdict(float)
        grouped_counts = defaultdict(int)
        grouped_totals = defaultdict(float)
        grouped_amounts = defaultdict(int)
        grouped_pending = defaultdict(int)
        review_counts = defaultdict(int)
        if view == 'missing':
            for report in visible(db['Discrepancies']):
                if report.get('status') == 'open':
                    counts[report.get('buyer_id')] += 1
        elif view == 'refunds':
            legacy = [(row, True) for row in visible(db['Refunds'])]
            followups = [(row, False) for row in visible(db['Buyer_Followups']) if row.get('kind') == 'refund']
            for row, is_legacy in legacy + followups:
                if not refund_in_overview(row, is_legacy):
                    continue
                buyer_id = row.get('buyer_id')
                counts[buyer_id] += 1
                group_key = (refund_group(row), buyer_id)
                grouped_counts[group_key] += 1
                if can_send_for_refund_review(row, is_legacy):
                    review_counts[group_key] += 1
                amount = refund_amount(row, is_legacy)
                if amount is None:
                    grouped_pending[group_key] += 1
                elif not is_legacy or (row.get('currency') or 'SGD') == 'SGD':
                    totals[buyer_id] += amount
                    grouped_totals[group_key] += amount
                    grouped_amounts[group_key] += 1
        hashtag_buyers = None
        order_name = ''
        if hashtag or order_id:
            if order_id:
                order = next((row for row in visible(db['Master_Bills']) if row['id'] == order_id), None)
                order_ids = {order_id} if order else set()
                order_name = order['bill_name'] if order else ''
            else:
                order_ids = set(hashtag_orders(db, hashtag))
            hidden = {row['id']: set(row.get('packing_hidden_orders', [])) for row in db['Buyers']}
            hashtag_buyers = {row['buyer_id'] for row in visible(db['Buyer_Bills'] + db.get('Items', []))
                              if row.get('master_bill_id') in order_ids
                              and row['master_bill_id'] not in hidden.get(row['buyer_id'], set())}
        matches = [row for row in visible(db['Buyers']) if (view == 'buyers' or counts[row['id']] or
                   view == 'missing' and 'Follow up' in (row.get('tags') or []))
                   and (hashtag_buyers is None or row['id'] in hashtag_buyers)
                   and (not query or any(query in str(v or '').casefold()
                   for v in [row.get('display_name'), row.get('username'), *(row.get('aliases') or [])]))]
        matches.sort(key=lambda row: (str(row.get('display_name') or row.get('username') or '').casefold(), row['id']))
        if view == 'refunds' and group_refunds:
            entries = [{**buyer_info(row), 'refund_group': group, 'count': grouped_counts[group, row['id']],
                        'refund_total': (round(grouped_totals[group, row['id']], 2) if grouped_amounts[group, row['id']] else None),
                        'refund_amounts_pending': grouped_pending[group, row['id']],
                        'review_count': review_counts[group, row['id']],
                        'refund_review_flag': row.get('refund_review_flag', 'none'),
                        'refund_review_note': row.get('refund_review_note') or ''}
                       for group in REFUND_GROUPS for row in matches if grouped_counts[group, row['id']]]
        else:
            entries = [{**buyer_info(row), 'count': counts[row['id']], 'refund_total': round(totals[row['id']], 2)}
                       for row in matches]
        return {'buyers': entries[offset:offset+60], 'total': len(entries), 'workspace_key': workspace_key(repo), 'order_name': order_name}

    @router.post('/refunds/vinny-to-check')
    def bulk_refund_review(body: BulkRefundReview):
        return repo.mutate(lambda db: move_refunds_to_review(db, body))

    @router.put('/buyers/{key}/refund-review-flag')
    def buyer_refund_flag(key: str, body: BuyerRefundFlag):
        return repo.mutate(lambda db: set_buyer_refund_flag(db, key, body))

    @router.put('/buyers/{key}/refund-review-note')
    def buyer_refund_note(key: str, body: BuyerRefundNote):
        return repo.mutate(lambda db: set_buyer_refund_note(db, key, body))

    @router.get('/buyers/{key}')
    def summaries(key: str, refunds: bool = False):
        db = repo.read_tables(*SUMMARY_TABLES, 'MMU_Buyers', 'Buyer_Followups', *(('Refunds',) if refunds else ()))
        buyer = get({'Buyers': visible(db['Buyers'])}, 'Buyers', key)
        reports = [{'id': row['id'], 'description': row.get('description') or row.get('investigation_notes') or '',
                    'reference': row.get('reference') or '', 'revision': row['revision'], 'lines': report_lines(row), 'status': row.get('status') or '',
                    'drive_url': f"https://drive.google.com/open?id={row['tracker_drive_photo_id']}"
                    if row.get('tracker_drive_photo_id') and row['tracker_drive_photo_id'].replace('-', '').replace('_', '').isalnum() else ''}
                   for row in visible(db['Discrepancies']) if row.get('buyer_id') == key]
        followups = refund_rows(db, key) if refunds else []
        day = saturday()
        stage = next((row.get('packing_stage', 'not_started') for row in active_rows(db, day) if row.get('buyer_id') == key), 'not_packing')
        return {'buyer': buyer_info(buyer), 'orders': order_summary(db, key), 'reports': reports, 'refunds': followups, 'stage': stage, 'mmu_date': day, 'workspace_key': workspace_key(repo)}

    @router.get('/buyers/{key}/refunds')
    def refunds(key: str):
        db = repo.read_tables('Refunds', 'Buyer_Followups')
        if any(row.get('buyer_id') == key and (row.get('item_id') or row.get('buyer_bill_id') or row.get('item_ids') or row.get('master_bill_id'))
               for row in visible(db['Refunds'] + db['Buyer_Followups'])):
            db.update(repo.read_tables('Items', 'Buyer_Bills', 'Master_Bills'))
        return {'refunds': refund_rows(db, key), 'workspace_key': workspace_key(repo)}

    @router.put('/buyers/{key}/refunds')
    def save_refunds(key: str, body: RefundEdits):
        def save(db):
            save_refund_lines(db, key, body)
            return {'refunds': refund_rows(db, key)}
        return repo.mutate(save)

    @router.post('/buyers/{key}/items')
    def items(key: str, body: OrderSelection):
        db = repo.read_tables('Items', 'Buyer_Followups')
        return {'items': selected_items(db, key, set(body.order_ids))}

    @router.post('/buyers/{key}/draft-item-refund')
    def draft_item_refund(key: str, body: DraftItemRefund):
        def save_and_queue(db):
            apply_save(db, key, PackingSave(additions=[body.item]))
            item_id = stable('packing-workspace-item', key, body.item.order_id, body.item.id)
            return queue_packing_refund(db, key, item_id, PackingRefund(quantity=body.quantity))
        return repo.mutate(save_and_queue)

    @router.post('/buyers/{key}/reopen')
    def reopen(key: str, body: ReopenPacking):
        return repo.mutate(lambda db: reopen_packing(db, key, body))

    @router.post('/buyers/{key}/mark-done')
    def mark_done(key: str, body: MarkPackingDone):
        return repo.mutate(lambda db: mark_packing_done(db, key, body))

    @router.put('/buyers/{key}/items/{item}/price')
    def item_price(key: str, item: str, body: PackingPrice):
        return repo.mutate(lambda db: save_packing_price(db, key, item, body))

    @router.put('/buyers/{key}')
    def save(key: str, body: PackingSave):
        return repo.mutate(lambda db: apply_save(db, key, body))

    @router.put('/buyers/{key}/missing-report')
    def missing_report(key: str, body: ReportEdit):
        return repo.mutate(lambda db: save_report(db, key, body))

    @router.post('/buyers/{key}/check-finish')
    def check_finish(key: str, body: Finalize):
        from copy import deepcopy
        return repo.read(lambda db: finalize_packing(deepcopy(db), key, body))

    @router.post('/buyers/{key}/finish')
    def finish(key: str, body: Finalize):
        return repo.mutate(lambda db: finalize_packing(db, key, body))

    @router.get('/telegram')
    def telegram_status():
        return {'configured': bool(not repo.demo and os.getenv('PACKING_TELEGRAM_BOT_TOKEN') and
                                   os.getenv('PACKING_TELEGRAM_CHAT_ID'))}

    @router.post('/telegram')
    def send(body: PackingMessage):
        token = os.getenv('PACKING_TELEGRAM_BOT_TOKEN', '').strip()
        channel = os.getenv('PACKING_TELEGRAM_CHAT_ID', '').strip()
        if repo.demo or not token or not channel:
            raise HTTPException(503, 'Configure the packing Telegram channel before sending.')
        if not body.text.strip():
            raise ValueError('Enter a message to send.')
        try:
            response = requests.post(f'https://api.telegram.org/bot{token}/sendMessage',
                                     json={'chat_id': channel, 'text': body.text}, timeout=12)
            payload = response.json()
        except (requests.RequestException, ValueError):
            raise HTTPException(502, 'Telegram did not confirm delivery. Check your channel before retrying.') from None
        if not response.ok or not payload.get('ok'):
            description = str(payload.get('description', '')).lower()
            if 'chat not found' in description:
                detail = 'Telegram could not find the channel. Check the -100 channel ID and make sure this bot is a channel admin.'
            elif response.status_code == 401:
                detail = 'Telegram rejected the bot token. Check PACKING_TELEGRAM_BOT_TOKEN in Render.'
            elif response.status_code == 429:
                detail = 'Telegram is rate limiting this bot. Wait before trying again.'
            else:
                detail = 'Telegram rejected the message. Check that the bot is a channel admin with Post Messages permission.'
            raise HTTPException(502, detail)
        return {'sent': True, 'message_id': payload['result']['message_id']}

    return router
