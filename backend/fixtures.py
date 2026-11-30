from .store import empty
from .domain import add, transition


def seed():
    db = empty()
    people = [('101', 'qye1dhds', 'Alyssa Tan'), ('102', 'moonlit.j', 'Jasmine Lim'), ('103', 'vinvinclub', 'Cheryl Ng'),
              ('104', 'peachykai', 'Kai Chen'), ('105', 'mellowmika', 'Mika Wong'), ('106', 'sunnyside', 'Sarah Lee')]
    for i, (key, username, name) in enumerate(people):
        add(db, 'Buyers', id=key, telegram_user_id=int(key), username=username, display_name=name,
            aliases=['oldalyssa'] if i == 0 else [], review_status='verified' if i % 2 else 'unreviewed', notes='', last_synced_at='2026-11-27T08:30:00+00:00')
    for key, name in [('e1', '28 MMU'), ('e2', 'Mailing'), ('e3', 'Self collection'), ('e4', 'December MMU')]:
        add(db, 'Collection_Events', id=key, event_name=name, event_date='', event_type='collection', active=True)
    bills = [('b1', 'Thai Book Fair', 'sheets', ['#thaibookfair']), ('b2', 'Vinvin instocks', 'direct', ['#vinvinstocks']),
             ('b3', 'Character collection', 'direct', []), ('b4', 'Unsleep · November preorder', 'direct', ['#unsleep'])]
    for key, name, source, hashtags in bills:
        add(db, 'Master_Bills', id=key, bill_name=name, source_type=source, hashtags=hashtags, aliases=[], spreadsheet_url='', notes='')
    products = [('p1', 'b1', 'Acrylic stand', 'Earth · 15 cm', 12), ('p2', 'b1', 'Photocard set', 'Book fair exclusive', 5),
                ('p3', 'b2', 'Red Unsleep PC', 'Red edition', 3), ('p4', 'b3', 'Character keychain', 'Sky blue', 8), ('p5', 'b4', 'Unsleep tote bag', 'Natural canvas', 18)]
    for key, bill, name, variation, price in products:
        add(db, 'Products', id=key, master_bill_id=bill, product_name=name, variation=variation)
    for i, buyer in enumerate(db['Buyers']):
        for j, (product, bill, name, variation, price) in enumerate(products):
            if (i + j) % 4 == 3:
                continue
            bbid = f"bb-{buyer['id']}-{bill}"
            if not any(r['id'] == bbid for r in db['Buyer_Bills']):
                source = add(db, 'Source_Messages', id=f'src-{bbid}', buyer_id=buyer['id'], telegram_chat_id=buyer['telegram_user_id'], telegram_message_id=100+j,
                             original_message=f'Thank you for your order!\n{name} × 2 — ${price*2}\nTotal: ${price*2}',
                             extracted_links=[], message_date='2026-11-20T10:00:00+00:00', message_type='billing')
                add(db, 'Buyer_Bills', id=bbid, buyer_id=buyer['id'], master_bill_id=bill, source_message_id=source['id'], billing_date='2026-11-20', review_status='unreviewed')
            quantity = 8 if product == 'p3' else 2 + (i % 3)
            item = add(db, 'Items', buyer_id=buyer['id'], buyer_bill_id=bbid, master_bill_id=bill, product_id=product, item_name=name,
                       variation=variation, ordered_quantity=quantity, unit_price=price, line_total=quantity*price,
                       currency='SGD', allocations={'pending': quantity},arrived_quantity=quantity,secured_quantity=quantity, verified=False, notes='', source_message_id=f'src-{bbid}')
            if i == 0 and product == 'p3':
                transition(db, item, 'received', event_id='e1')
                transition(db, item, 'missing', 1, 'received', notes='Buyer reported one photocard missing after collection.')
            elif (i+j) % 5 == 0:
                transition(db, item, 'received', 1, event_id='e1')
            elif (i+j) % 5 == 1:
                transition(db, item, 'packed')
            elif (i+j) % 5 == 2:
                transition(db, item, 'waiting_for_mailing')
    target = db['Items'][4]
    transition(db, target, 'pending_refund', 1, 'pending' if target['allocations'].get('pending') else 'packed')
    add(db, 'Refunds', buyer_id=target['buyer_id'], item_id=target['id'], refund_quantity=1, proposed_amount=None, confirmed_amount=None, refund_status='pending', notes='Confirm amount with buyer before payment.')
    packing = add(db, 'Packing_Notifications', buyer_id='101', original_message='We will be packing the following items for you tomorrow!\nThai Book Fair\n#vinvinstocks\nUnsleep merchandise', packing_status='announced', message_date='2026-11-27', source_message_id='fixture-packing')
    for ref, bill in [('Thai Book Fair', 'b1'), ('#vinvinstocks', 'b2'), ('Unsleep merchandise', None)]:
        add(db, 'Packing_Links', packing_notification_id=packing['id'], original_reference=ref, master_bill_id=bill,
            match_status='matched' if bill else 'unresolved', candidate_bill_ids=[bill] if bill else [])
    add(db, 'Review_Queue', reason='Unresolved packing reference: Unsleep merchandise', kind='packing', source_id=packing['id'], status='open')
    add(db, 'Review_Queue', reason='Source spreadsheet needs a column mapping', kind='spreadsheet', source_id='fixture-sheet', status='open')
    add(db, 'Spreadsheet_Sources', id='fixture-sheet', spreadsheet_id='1fZSYtXvhvrup7GU3w9GEQjrBlEeRPcMLVmOXI1RGrq4', spreadsheet_url='https://docs.google.com/spreadsheets/d/1fZSYtXvhvrup7GU3w9GEQjrBlEeRPcMLVmOXI1RGrq4/edit', spreadsheet_name='Thai Book Fair', access_status='demo', mapping_configuration={})
    image = add(db, 'Images', cloudinary_asset_id='demo-only', cloudinary_public_id='demo-only', file_hash='fixture-shared-photo',
                image_description='Acrylic stand · shared demo illustration', demo_url='/demo-product.svg', format='svg')
    add(db, 'Image_Links', image_id=image['id'], entity_type='Products', entity_id='p1')
    return db
