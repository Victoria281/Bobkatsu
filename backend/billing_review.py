"""Review the orders produced by one incremental billing sync."""
from collections import defaultdict
from copy import deepcopy
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .domain import add, get, now, stable, validate
from .importer import import_item
from .packing_actions import GOOGLE_SHEET, checked_tag, hash_value


class ReviewEdit(BaseModel):
    model_config = ConfigDict(extra='forbid')


class HashtagEdit(ReviewEdit):
    action: Literal['hashtag']
    id: str | None = None
    revision: int = 0
    hashtag: str = Field(min_length=1, max_length=100)
    spreadsheet_url: str = Field(default='', max_length=2000)


class Assign(ReviewEdit):
    action: Literal['assign']
    bill_id: str
    revision: int
    hashtag: str = Field(min_length=1, max_length=100)
    create: bool = False


class ItemEdit(ReviewEdit):
    action: Literal['item']
    bill_id: str
    id: str | None = None
    revision: int = 0
    name: str = Field(min_length=1, max_length=500)
    quantity: int = Field(ge=1, le=10000)
    cost: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=4)


class DeleteItem(ReviewEdit):
    action: Literal['delete']
    bill_id: str
    id: str
    revision: int


class BillingEdits(ReviewEdit):
    request_id: UUID
    edits: list[Annotated[HashtagEdit | Assign | ItemEdit | DeleteItem, Field(discriminator='action')]] = Field(min_length=1, max_length=500)


def visible_rows(db, table):
    return [row for row in db[table] if not row.get('dismissed') and not row.get('ignored')]


def batch_orders(db, job):
    sources = {row['id']: row['buyer_id'] for row in visible_rows(db, 'Source_Messages')
               if row.get('message_type') == 'billing' and
               (row.get('billing_import_job_id') or row.get('import_job_id')) == job['id']}
    orders = {row['id']: row for row in visible_rows(db, 'Master_Bills')}
    shared = {(order['id'], sources[source]) for order in orders.values()
              for source in order.get('source_references') or [] if source in sources}
    bills = {bill['id']: bill for bill in visible_rows(db, 'Buyer_Bills')
             if bill['master_bill_id'] in orders and (bill.get('source_message_id') in sources or
             (bill['master_bill_id'], bill['buyer_id']) in shared)}
    order_ids = {bill['master_bill_id'] for bill in bills.values()}
    order_ids.update(order['id'] for order in orders.values() if order.get('billing_review_job') == job['id'])
    return bills, {key: order for key, order in orders.items() if key in order_ids}


def project_review(db, job):
    bills, orders = batch_orders(db, job)
    items = defaultdict(list)
    for item in visible_rows(db, 'Items'):
        if item['buyer_bill_id'] in bills:
            items[item['buyer_bill_id']].append({
                'id': item['id'], 'revision': item['revision'], 'name': item['item_name'],
                'quantity': item['ordered_quantity'], 'cost': item.get('line_total'),
                'currency': item.get('currency') or 'SGD',
            })
    return {
        'orders': [{'id': row['id'], 'revision': row['revision'], 'name': row['bill_name'],
                    'hashtag': (row.get('hashtags') or [''])[0], 'spreadsheet_url': row.get('spreadsheet_url') or ''}
                   for row in orders.values()],
        'bills': [{'id': bill['id'], 'revision': bill['revision'], 'buyer_id': bill['buyer_id'],
                   'order_id': bill['master_bill_id'], 'items': items[bill['id']]} for bill in bills.values()],
    }


def verify_revision(row, revision):
    if row['revision'] != revision:
        raise HTTPException(409, 'A review record changed. Reload the batch before saving.')


def set_hashtag(db, job, edit, order=None):
    tag = checked_tag(edit.hashtag)
    url = edit.spreadsheet_url.strip()
    spreadsheet = GOOGLE_SHEET.fullmatch(url) if url else None
    if url and not spreadsheet:
        raise ValueError('Enter a Google Sheets spreadsheet link.')
    if (not order or hash_value(tag) not in {hash_value(value) for value in order.get('hashtags') or []}) and tag_matches(db, tag):
        raise ValueError('This hashtag already exists. Use Assign to link it to a buyer order.')
    if not order:
        return add(db, 'Master_Bills', bill_name=tag, hashtags=[tag], aliases=[], source_type='manual',
                   spreadsheet_url=url, spreadsheet_id=spreadsheet[1] if spreadsheet else None,
                   billing_review_job=job['id'])
    tags = order.get('hashtags') or []
    if not tags or order['bill_name'] == tags[0]:
        order['bill_name'] = tag
    order.update(hashtags=list(dict.fromkeys([tag, *tags[1:]])), spreadsheet_url=url,
                 spreadsheet_id=spreadsheet[1] if spreadsheet else None, revision=order['revision']+1)
    return order


def tag_matches(db, tag):
    return [row for row in visible_rows(db, 'Master_Bills')
            if any(hash_value(value) == hash_value(tag) for value in row.get('hashtags') or [])]


def unallocated(item):
    return (item['allocations'].get('pending', 0) == item['ordered_quantity']
            and not any((item.get('packing_work_quantities') or {}).values())
            and item.get('packing_work_status') in (None, 'pending'))


def linked_item(db, item):
    key = item['id']
    return (any(row.get('item_id') == key for table in ('Refunds', 'Discrepancies', 'Mailing_Items')
                for row in visible_rows(db, table))
            or any(key in (row.get('item_ids') or []) for row in visible_rows(db, 'Buyer_Followups')))


def assign_bill(db, job, bill, edit):
    current = get(db, 'Master_Bills', bill['master_bill_id'])
    if current.get('hashtags'):
        raise ValueError('Only orders with an undetected hashtag can be assigned.')
    tag = checked_tag(edit.hashtag)
    items = [item for item in visible_rows(db, 'Items') if item['buyer_bill_id'] == bill['id']]
    if any(not unallocated(item) or linked_item(db, item) for item in items):
        raise ValueError('An item on this order already has packing or follow-up activity.')
    if edit.create:
        target = set_hashtag(db, job, HashtagEdit(action='hashtag', hashtag=tag))
    else:
        matches = tag_matches(db, tag)
        if len(matches) != 1:
            raise ValueError('Choose a hashtag that matches one existing order.')
        target = matches[0]
    bill.update(master_bill_id=target['id'], revision=bill['revision']+1)
    for item in items:
        old_product = next((row for row in db['Products'] if row['id'] == item.get('product_id')), None)
        if old_product:
            from .parsing import normalize
            product_id = stable(target['id'], normalize(item['item_name']), normalize(item.get('variation', '')))
            if not any(row['id'] == product_id for row in db['Products']):
                add(db, 'Products', id=product_id, master_bill_id=target['id'],
                    product_name=item['item_name'], variation=item.get('variation', ''))
            item['product_id'] = product_id
        item.update(master_bill_id=target['id'], revision=item['revision']+1)


def apply_review(db, job, body):
    receipt = stable('billing-review', job['id'], str(body.request_id))
    if any(row['id'] == receipt for row in db['Import_Logs']):
        return project_review(db, job)
    bills, orders = batch_orders(db, job)
    items = {row['id']: row for row in visible_rows(db, 'Items') if row['buyer_bill_id'] in bills}
    for edit in body.edits:
        if edit.action == 'hashtag':
            order = orders.get(edit.id) if edit.id else None
            if edit.id:
                if not order:
                    raise ValueError('Order is outside this billing batch.')
                verify_revision(order, edit.revision)
            set_hashtag(db, job, edit, order)
            continue
        bill = bills.get(edit.bill_id)
        if not bill:
            raise ValueError('Buyer order is outside this billing batch.')
        if edit.action == 'assign':
            verify_revision(bill, edit.revision)
            assign_bill(db, job, bill, edit)
            continue
        item = items.get(edit.id) if edit.id else None
        if edit.id:
            if not item or item['buyer_bill_id'] != bill['id'] or item.get('dismissed'):
                raise ValueError('Item is outside this buyer order.')
            verify_revision(item, edit.revision)
        if edit.action == 'delete':
            if not unallocated(item) or linked_item(db, item):
                raise ValueError('An item with packing or follow-up activity cannot be deleted.')
            item.update(dismissed=True, revision=item['revision']+1)
            continue
        name = edit.name.strip()
        if not name:
            raise ValueError('Enter an item name.')
        amounts = {'line_total': float(edit.cost) if edit.cost is not None else None,
                   'unit_price': float(edit.cost / edit.quantity) if edit.cost is not None else None}
        if not item:
            item = import_item(db, bill, {'item_name': name, 'variation': '', 'ordered_quantity': edit.quantity,
                                         **amounts}, stable(receipt, len(db['Items'])), None)
            item['verified'] = True
            continue
        delta = edit.quantity-item['ordered_quantity']
        pending = item['allocations'].get('pending', 0)+delta
        if pending < sum((item.get('packing_work_quantities') or {}).values()) or pending < 0:
            raise ValueError('Keep enough quantity for the units already allocated or marked for packing.')
        before = deepcopy(item)
        item['allocations']['pending'] = pending
        item.update(item_name=name, ordered_quantity=edit.quantity, **amounts,
                    verified=True, revision=item['revision']+1)
        validate(item)
        add(db, 'Status_History', item_id=item['id'], to_status='edit', quantity=abs(delta),
            before_item=before, after_item=deepcopy(item), notes='Billing batch item correction', changed_at=now())
    add(db, 'Import_Logs', id=receipt, job_id=job['id'], job_type='billing_review', completed_at=now())
    return project_review(db, job)
