"""Dismiss false detections without deleting Telegram messages or receipt history."""
from .domain import get, now


def visible_tables(db):
    return {table:[row for row in rows if not row.get('dismissed') and not row.get('ignored')]
            for table,rows in db.items()}


def dismiss_detection(db,table,key):
    target=get(db,table,key)
    source_id=target.get('source_message_id')
    related=[row for row in db[table] if row['id']==key or source_id and row.get('source_message_id')==source_id]
    if table=='Buyer_Bills':
        ids={row['id'] for row in related}
        if any(i['buyer_bill_id'] in ids for i in db['Items']):
            raise ValueError('This billing message has purchased items. Reconcile those items before removing the bill.')
    affected={key,source_id}
    for row in related:
        row.update(dismissed=True,dismissed_at=now())
        affected.add(row['id'])
    for source in db['Source_Messages']:
        if source['id']==source_id:
            source.update(ignored=True,ignored_at=now(),ignore_reason='False detection removed by admin')
    if table=='Buyer_Bills':
        masters={row['master_bill_id'] for row in related}
        for master in db['Master_Bills']:
            if master['id'] in masters and not any(b['master_bill_id']==master['id'] and not b.get('dismissed') for b in db['Buyer_Bills']) and not any(i['master_bill_id']==master['id'] for i in db['Items']):
                master.update(dismissed=True,dismissed_at=now())
        for source in db['Spreadsheet_Sources']:
            masters_for_source=[m for m in db['Master_Bills'] if m.get('spreadsheet_id')==source['spreadsheet_id']]
            if masters_for_source and all(m.get('dismissed') for m in masters_for_source):
                source.update(dismissed=True,dismissed_at=now())
                affected.add(source['id'])
    if table=='Packing_Notifications':
        for link in db['Packing_Links']:
            if link['packing_notification_id'] in affected:
                link.update(dismissed=True)
                affected.add(link['id'])
    for review in db['Review_Queue']:
        if review.get('source_id') in affected and review.get('status')=='open':
            review.update(status='resolved',resolution='False detection removed by admin',resolved_at=now())
    return {'removed':key,'telegram_unchanged':True}
