"""Scoped reads and explicit saves for the buyer-first packing workspace."""
import os
from collections import defaultdict
from typing import Literal

import requests
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from .domain import add, get, now, stable
from .importer import import_item
from .packing_actions import active_rows, register_actions, saturday

PackingStatus = Literal['packed', 'unable_to_find', 'pending', 'not_secured']
SUMMARY_TABLES = ('Buyers', 'Buyer_Bills', 'Master_Bills', 'Items', 'Discrepancies')


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class OrderSelection(Strict):
    order_ids: list[str] = Field(min_length=1, max_length=100)


class ItemChange(Strict):
    id: str
    revision: int
    status: PackingStatus


class ItemAddition(Strict):
    id: str
    order_id: str
    name: str = Field(min_length=1, max_length=500)
    quantity: int = Field(ge=1, le=10000)
    status: PackingStatus = 'pending'
    drive_url: str = Field(default='', max_length=2000)


class PackingSave(Strict):
    changes: list[ItemChange] = Field(default_factory=list, max_length=500)
    additions: list[ItemAddition] = Field(default_factory=list, max_length=500)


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
        done = all(item_status(item) == 'packed' for item in items) if items else any(
            bill.get('master_bill_id') == key and bill.get('collection_status') == 'collected' for bill in own_bills)
        result.append({'id': key, 'name': order['bill_name'], 'hashtags': tags, 'done': done and not has_report,
                       'spreadsheet_url': order.get('spreadsheet_url') or ''})
    return result


def safe_drive_link(value):
    from urllib.parse import urlparse
    url = urlparse(value or '')
    return value if url.scheme == 'https' and url.netloc.lower() in ('drive.google.com', 'docs.google.com') else ''


def selected_items(db, buyer_id, order_ids):
    return [{
        'id': item['id'], 'order_id': item['master_bill_id'], 'revision': item['revision'],
        'name': item['item_name'], 'variation': item.get('variation') or '',
        'quantity': item['ordered_quantity'], 'status': item_status(item),
        'pack_quantity': max(0, item['ordered_quantity'] - sum((item.get('allocations') or {}).get(status, 0)
                             for status in ('received', 'collected', 'refunded', 'cancelled', 'mailed', 'waiting_for_mailing', 'pending_refund'))),
        'drive_url': (f"https://drive.google.com/open?id={item['tracker_drive_photo_id']}"
                      if item.get('tracker_drive_photo_id') and item['tracker_drive_photo_id'].replace('-', '').replace('_', '').isalnum()
                      else safe_drive_link(item.get('drive_url') or item.get('google_drive_url'))),
    } for item in visible(db['Items']) if item.get('buyer_id') == buyer_id and item.get('master_bill_id') in order_ids]


def apply_save(db, buyer_id, body):
    get(db, 'Buyers', buyer_id)
    if len({row.id for row in body.changes}) != len(body.changes):
        raise ValueError('An item was included twice.')
    for change in body.changes:
        item = get(db, 'Items', change.id)
        if item.get('buyer_id') != buyer_id or item.get('dismissed'):
            raise ValueError('Item does not belong to this buyer.')
        if item['revision'] != change.revision:
            if item.get('packing_work_status') == change.status:
                continue
            raise ValueError('An item changed in Google Sheets. Reload its order before saving.')
        if item.get('packing_work_status') != change.status:
            item.update(packing_work_status=change.status, packing_work_updated_at=now(), revision=item['revision']+1)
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
                                    'unit_price': None, 'line_total': None}, key, None)
        if entry.drive_url and not safe_drive_link(entry.drive_url):
            raise ValueError('Use an HTTPS Google Drive link for item photos.')
        item.update(verified=True, packing_work_status=entry.status, packing_work_updated_at=now(),
                    drive_url=entry.drive_url)
    return {'saved': len(body.changes) + len(body.additions)}


def refund_rows(db, key):
    return [{'id': row['id'], 'description': row.get('description') or row.get('reason') or '',
                  'reference': row.get('reference') or 'Refund', 'status': row.get('refund_status') or row.get('status') or '',
                  'amount': row.get('amount', row.get('proposed_amount')), 'notes': row.get('notes') or '',
                  'original_amount': row.get('original_amount'), 'original_currency': row.get('original_currency'),
                  'reason': row.get('refund_reason') or row.get('reason'), 'editable': True}
                 for row in visible(db.get('Refunds', []) + [row for row in db.get('Buyer_Followups', [])
                                    if row.get('kind') == 'refund']) if row.get('buyer_id') == key]


def create_router(repo, admin):
    router = APIRouter(prefix='/api/packing-workspace', dependencies=[Depends(admin)])

    register_actions(router, repo)

    @router.get('/hashtags')
    def hashtags(search: str = Query('', max_length=100), offset: int = Query(0, ge=0)):
        query = search.strip().casefold().lstrip('#')
        tags = {}
        for order in visible(repo.read_tables('Master_Bills')['Master_Bills']):
            for tag in order.get('hashtags') or []:
                normalized = tag.strip().casefold().lstrip('#')
                if normalized and query in normalized:
                    tags.setdefault(normalized, '#' + tag.strip().lstrip('#'))
        ordered = sorted(tags.items())
        return {'hashtags': [{'id': key, 'name': name} for key, name in ordered[offset:offset+60]],
                'total': len(tags)}

    @router.get('/buyers')
    def buyers(search: str = Query('', max_length=100), offset: int = Query(0, ge=0),
               view: Literal['buyers', 'missing', 'refunds'] = 'buyers', hashtag: str = Query('', max_length=100)):
        query = search.strip().casefold().lstrip('@')
        tables = ['Buyers']
        if hashtag:
            tables.extend(('Master_Bills', 'Buyer_Bills'))
        if view == 'missing':
            tables.append('Discrepancies')
        elif view == 'refunds':
            tables.extend(('Refunds', 'Buyer_Followups'))
        db = repo.read_tables(*tables)
        counts = defaultdict(int)
        totals = defaultdict(float)
        if view == 'missing':
            for report in visible(db['Discrepancies']):
                if report.get('status') == 'open':
                    counts[report.get('buyer_id')] += 1
        elif view == 'refunds':
            for refund in visible(db['Refunds']):
                if refund.get('refund_status') not in ('refunded', 'cancelled'):
                    counts[refund.get('buyer_id')] += 1
                    if (refund.get('currency') or 'SGD') == 'SGD':
                        totals[refund.get('buyer_id')] += refund.get('proposed_amount') or 0
            for report in visible(db['Buyer_Followups']):
                if report.get('kind') == 'refund' and report.get('status') in ('pending', 'in_progress', 'open'):
                    counts[report.get('buyer_id')] += 1
                    totals[report.get('buyer_id')] += report.get('amount') or 0
        hashtag_buyers = None
        if hashtag:
            target = hashtag.strip().casefold().lstrip('#')
            order_ids = {order['id'] for order in visible(db['Master_Bills']) if any(
                target == tag.strip().casefold().lstrip('#') for tag in order.get('hashtags') or [])}
            hidden = {row['id']: set(row.get('packing_hidden_orders', [])) for row in db['Buyers']}
            hashtag_buyers = {bill['buyer_id'] for bill in visible(db['Buyer_Bills'])
                              if bill.get('master_bill_id') in order_ids
                              and bill['master_bill_id'] not in hidden.get(bill['buyer_id'], set())}
        matches = [row for row in visible(db['Buyers']) if (view == 'buyers' or counts[row['id']] or
                   view == 'missing' and 'Follow up' in (row.get('tags') or []))
                   and (hashtag_buyers is None or row['id'] in hashtag_buyers)
                   and (not query or any(query in str(v or '').casefold()
                   for v in [row.get('display_name'), row.get('username'), *(row.get('aliases') or [])]))]
        matches.sort(key=lambda row: (str(row.get('display_name') or row.get('username') or '').casefold(), row['id']))
        return {'buyers': [{**buyer_info(row), 'count': counts[row['id']], 'refund_total': round(totals[row['id']], 2)} for row in matches[offset:offset+60]],
                'total': len(matches), 'workspace_key': workspace_key(repo)}

    @router.get('/buyers/{key}')
    def summaries(key: str, refunds: bool = False):
        db = repo.read_tables(*SUMMARY_TABLES, 'MMU_Buyers', 'Buyer_Followups', *(('Refunds',) if refunds else ()))
        buyer = get({'Buyers': visible(db['Buyers'])}, 'Buyers', key)
        reports = [{'id': row['id'], 'description': row.get('description') or row.get('investigation_notes') or '',
                    'reference': row.get('reference') or '', 'status': row.get('status') or '',
                    'drive_url': f"https://drive.google.com/open?id={row['tracker_drive_photo_id']}"
                    if row.get('tracker_drive_photo_id') and row['tracker_drive_photo_id'].replace('-', '').replace('_', '').isalnum() else ''}
                   for row in visible(db['Discrepancies']) if row.get('buyer_id') == key]
        followups = refund_rows(db, key) if refunds else []
        day = saturday()
        stage = next((row.get('packing_stage', 'not_started') for row in active_rows(db, day) if row.get('buyer_id') == key), 'not_packing')
        return {'buyer': buyer_info(buyer), 'orders': order_summary(db, key), 'reports': reports, 'refunds': followups, 'stage': stage, 'mmu_date': day}

    @router.get('/buyers/{key}/refunds')
    def refunds(key: str):
        return {'refunds': refund_rows(repo.read_tables('Refunds', 'Buyer_Followups'), key)}

    @router.post('/buyers/{key}/items')
    def items(key: str, body: OrderSelection):
        db = repo.read_tables('Items')
        return {'items': selected_items(db, key, set(body.order_ids))}

    @router.put('/buyers/{key}')
    def save(key: str, body: PackingSave):
        return repo.mutate(lambda db: apply_save(db, key, body))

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
            raise HTTPException(502, 'Telegram rejected the message. Check the bot’s channel permissions.')
        return {'sent': True}

    return router
