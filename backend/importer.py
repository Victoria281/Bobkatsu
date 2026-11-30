import asyncio
import hashlib
import json
import os
import re
import threading
from datetime import datetime, timezone

from .domain import add, get, now, review, stable, uid
from .parsing import extract_rows, normalize, parse_message
from .store import retry


def packing_candidates(db, buyer_id, reference):
    own = {r['master_bill_id'] for r in db['Buyer_Bills'] if r['buyer_id'] == buyer_id and not r.get('dismissed')}
    target = normalize(reference)
    return [r['id'] for r in db['Master_Bills'] if r['id'] in own and target in
            {normalize(x) for x in [r['bill_name'], *r.get('hashtags', []), *r.get('aliases', [])]}]


def ingest(db, buyer_id, message_id, text, links=(), date=None, outgoing=True, billing_only=False):
    if not outgoing:
        return 'ignored'
    buyer = get(db, 'Buyers', buyer_id)
    key = stable(buyer['telegram_user_id'], message_id)
    fingerprint = hashlib.sha256(json.dumps([text, list(links)], ensure_ascii=False).encode()).hexdigest()
    old = next((r for r in db['Source_Messages'] if r['id'] == key), None)
    if old:
        if old.get('ignored'):
            return 'ignored'
        if old['fingerprint'] != fingerprint:
            from .record_edits import needs_buyer_review
            needs_buyer_review(buyer)
            review(db, 'Source message edited; existing records preserved', key, 'changed_source', {'text': text, 'links': list(links)}, old)
            return 'changed'
        from .bill_names import recover_bill_names
        recover_bill_names(db,buyer_id)
        return 'duplicate'
    parsed = parse_message(text, links)
    if billing_only and parsed['kind']!='billing':
        return 'ignored'
    if parsed['kind'] == 'ignore':
        return 'ignored'
    source = add(db, 'Source_Messages', id=key, buyer_id=buyer_id, telegram_chat_id=buyer['telegram_user_id'],
                 telegram_message_id=message_id, original_message=text, extracted_links=parsed.get('links', []),
                 message_date=date or now(), message_type=parsed['kind'], fingerprint=fingerprint)
    from .record_edits import needs_buyer_review
    needs_buyer_review(buyer)
    if parsed['kind'] == 'review':
        review(db, parsed['reason'], key)
    elif parsed['kind'] == 'packing':
        packing = add(db, 'Packing_Notifications', buyer_id=buyer_id, source_message_id=key, original_message=text,
                      message_date=date or now(), packing_status='reported_packed' if parsed['reported_packed'] else 'announced')
        for entry in parsed['entries']:
            ref = entry['reference']
            candidates = packing_candidates(db, buyer_id, ref)
            matched_items = []
            if not candidates:
                matches = [i for i in db['Items'] if i['buyer_id'] == buyer_id and normalize(i['item_name']) == normalize(ref)]
                if len(matches) == 1:
                    matched_items = [matches[0]['id']]
                    candidates = [matches[0]['master_bill_id']]
            link = add(db, 'Packing_Links', packing_notification_id=packing['id'], original_reference=entry['original_reference'],
                       matched_quantity=entry['quantity'], item_ids=matched_items,
                       candidate_bill_ids=candidates, master_bill_id=candidates[0] if len(candidates) == 1 else None,
                       match_status='matched' if len(candidates) == 1 else 'unresolved')
            if len(candidates) != 1:
                review(db, f'Packing reference has {len(candidates)} matches: {ref}', link['id'], 'packing')
        # Packing evidence never advances actual fulfilment automatically.
    elif parsed['kind'] == 'billing':
        for warning in parsed['warnings']:
            review(db, warning, key, 'billing', parsed)
        spreadsheet_ids = parsed['sheets'] or [None]
        for sheet_id in spreadsheet_ids:
            post = next((url for url in parsed['links'] if re.fullmatch(r'https?://t\.me/(?:c/)?[\w-]+/\d+(?:\?.*)?', url)), None)
            master_id = stable('sheet', sheet_id, 'default') if sheet_id else stable('post', post) if post else stable('direct', key)
            master = next((b for b in db['Master_Bills'] if b['id'] == master_id), None)
            if not master:
                master = add(db, 'Master_Bills', id=master_id, bill_name=parsed['bill_name'], source_type='sheets' if sheet_id else 'direct',
                             spreadsheet_id=sheet_id, spreadsheet_url=f'https://docs.google.com/spreadsheets/d/{sheet_id}/edit' if sheet_id else '',
                             hashtags=parsed['hashtags'], aliases=[], batch_identifier='default', source_references=[key])
            elif key not in master.get('source_references', []):
                master.setdefault('source_references', []).append(key)
            master.pop('dismissed',None)
            for source_sheet in db['Spreadsheet_Sources']:
                if sheet_id and source_sheet['spreadsheet_id']==sheet_id:
                    source_sheet.pop('dismissed',None)
            # Same spreadsheet sent again to one buyer creates evidence, not duplicate order quantities.
            buyer_bill_id = stable('buyer_bill', buyer_id, master_id) if sheet_id else stable('buyer_bill', key)
            bb = next((b for b in db['Buyer_Bills'] if b['id'] == buyer_bill_id), None)
            if bb and bb.get('dismissed'):
                bb.update(dismissed=False,source_message_id=key)
            if not bb:
                bb = add(db, 'Buyer_Bills', id=buyer_bill_id, buyer_id=buyer_id, master_bill_id=master_id, source_message_id=key,
                         billing_date=date or now(), stated_total=parsed['stated_total'], charges=parsed['charges'], currency='SGD', review_status='unreviewed')
                if not sheet_id:
                    for index, item in enumerate(parsed['items']):
                        import_item(db, bb, item, stable(key, index), key)
            if sheet_id and not any(s['spreadsheet_id'] == sheet_id for s in db['Spreadsheet_Sources']):
                source_sheet = add(db, 'Spreadsheet_Sources', spreadsheet_id=sheet_id, spreadsheet_url=master['spreadsheet_url'], spreadsheet_name=master['bill_name'],
                                   mapping_configuration={}, access_status='pending', import_status='pending')
                review(db, 'Spreadsheet items await extraction; unclear layouts require a mapping', source_sheet['id'], 'spreadsheet')
    from .bill_names import recover_bill_names
    recover_bill_names(db,buyer_id)
    buyer['last_synced_at'] = now()
    return 'imported'


def import_item(db, bb, extracted, key, source_id):
    old = next((i for i in db['Items'] if i['id'] == key), None)
    signature = stable(extracted)
    if old:
        if old.get('source_signature') != signature:
            review(db, 'Source item changed; manual corrections preserved', key, 'changed_item', extracted, old)
        return old
    product_id = stable(bb['master_bill_id'], normalize(extracted['item_name']), normalize(extracted.get('variation', '')))
    if not any(p['id'] == product_id for p in db['Products']):
        add(db, 'Products', id=product_id, master_bill_id=bb['master_bill_id'], product_name=extracted['item_name'], variation=extracted.get('variation', ''))
    return add(db, 'Items', id=key, **extracted, buyer_id=bb['buyer_id'], buyer_bill_id=bb['id'], master_bill_id=bb['master_bill_id'], product_id=product_id,
               source_message_id=source_id, source_signature=signature, source_values=dict(extracted), currency='SGD', verified=False, notes='', allocations={'pending': extracted['ordered_quantity']})


class SpreadsheetReader:
    def __init__(self, repository):
        self.repository = repository
        self.cache = {}
        self.lock = threading.Lock()
        self._service = None

    @property
    def service(self):
        if self._service is None:
            from google.oauth2.service_account import Credentials
            from googleapiclient.discovery import build
            credentials = Credentials.from_service_account_file(os.environ['GOOGLE_SERVICE_ACCOUNT_JSON_PATH'], scopes=['https://www.googleapis.com/auth/spreadsheets.readonly'])
            self._service = build('sheets', 'v4', credentials=credentials, cache_discovery=False).spreadsheets()
        return self._service

    def read(self, spreadsheet_id, refresh=False):
        import time
        with self.lock:
            cached = self.cache.get(spreadsheet_id)
            if cached and not refresh and time.monotonic() - cached[0] < 300:
                return cached[1]
            if self.repository.demo:
                result = {'BREAKDOWN': [['Username', 'Item', 'Variation', 'Qty', 'Unit Price', 'Total'],
                                         ['@qye1dhds', 'Acrylic stand', 'Earth', 2, 12, 24],
                                         ['@moonlit.j', 'Photocard set', 'Exclusive', 3, 5, 15]]}
            else:
                try:
                    service = self.service
                    meta = retry(lambda: service.get(spreadsheetId=spreadsheet_id).execute())
                    names = [s['properties']['title'] for s in meta['sheets']]
                    values = retry(lambda: service.values().batchGet(spreadsheetId=spreadsheet_id, ranges=["'" + n.replace("'", "''") + "'" for n in names], valueRenderOption='UNFORMATTED_VALUE').execute())
                    result = {name: value.get('values', []) for name, value in zip(names, values['valueRanges'])}
                except Exception as exc:
                    status=getattr(getattr(exc,'resp',None),'status',None)
                    if status not in (401,403,404) and not isinstance(exc,(FileNotFoundError,KeyError)):
                        raise
                    from .public_sheets import read_public_breakdown
                    result=read_public_breakdown(spreadsheet_id)
            self.cache[spreadsheet_id] = (time.monotonic(), result)
            return result

    def extract_source(self,source_id,buyer_ids=None):
        """Use saved mappings or detect an unambiguous BREAKDOWN for a manual import/sync."""
        from .sheet_mapping import detect_mapping
        source=get(self.repository.snapshot(),'Spreadsheet_Sources',source_id)
        if source.get('dismissed'):
            return []
        mappings=[m for m in source.get('batch_mappings',{'default':source.get('mapping_configuration')}).values() if m]
        try:
            if not mappings:
                mappings=[detect_mapping(self.read(source['spreadsheet_id']))]
            reports=[]
            for mapping in mappings:
                reports.extend(self.import_source(source_id,mapping,buyer_ids=buyer_ids))
            def resolved(db):
                for entry in db['Review_Queue']:
                    if entry.get('source_id')==source_id and entry.get('kind')=='spreadsheet' and entry.get('status')=='open':
                        entry.update(status='resolved',resolved_at=now())
            self.repository.mutate(resolved)
            return reports
        except Exception as exc:
            def failed(db):
                row=get(db,'Spreadsheet_Sources',source_id)
                message=row.get('mapping_review_notes') or (str(exc) if isinstance(exc,ValueError) else 'Spreadsheet extraction failed. Check source access and column mapping.')
                row.update(import_status='failed',error_message=message)
                review(db,message,source_id,'spreadsheet')
            self.repository.mutate(failed)
            raise

    def configure_source(self, source_id, mapping):
        """Validate and save a source mapping without creating purchased items."""
        report = self.import_source(source_id, mapping, preview=True)
        def save(db):
            source = get(db, 'Spreadsheet_Sources', source_id)
            if source.get('dismissed'):
                raise ValueError('This source was removed')
            source.update(mapping_configuration=mapping, access_status='accessible',
                          mapping_configured_at=now(), error_message='')
            source.setdefault('batch_mappings', {})[mapping.get('batch_identifier') or 'default'] = mapping
            if source.get('import_status') != 'imported':
                source['import_status'] = 'configured'
            return {'source_id': source_id, 'saved': True, 'preview': report}
        return self.repository.mutate(save)

    def annotate_source(self, source_id, note):
        def save(db):
            source = get(db, 'Spreadsheet_Sources', source_id)
            source.update(mapping_review_notes=note, mapping_reviewed_at=now(), error_message=note)
            return {'source_id': source_id, 'saved': True}
        return self.repository.mutate(save)

    def import_source(self, source_id, mapping, preview=False, buyer_ids=None):
        source = get(self.repository.snapshot(), 'Spreadsheet_Sources', source_id)
        try:
            content = self.read(source['spreadsheet_id'])
            if mapping.get('tab') not in content:
                raise ValueError('Select a valid source tab')
            if any(type(mapping.get(k)) is not int or mapping[k] < 0 for k in ('username', 'item', 'quantity')):
                raise ValueError('Map username, item and quantity columns explicitly')
            if type(mapping.get('header_row', 1)) is not int or mapping.get('header_row', 1) < 1:
                raise ValueError('Header row must be a positive integer')
            def apply(db):
                report = []
                batch = mapping.get('batch_identifier') or 'default'
                if batch != 'default' and not preview:
                    original = [b for b in db['Master_Bills'] if b.get('spreadsheet_id') == source['spreadsheet_id']]
                    master_id = stable('sheet', source['spreadsheet_id'], batch)
                    if not any(b['id'] == master_id for b in db['Master_Bills']):
                        add(db, 'Master_Bills', id=master_id, bill_name=mapping.get('batch_name') or batch, source_type='sheets',
                            spreadsheet_id=source['spreadsheet_id'], spreadsheet_url=source['spreadsheet_url'], batch_identifier=batch,
                            aliases=[], hashtags=[], source_references=[source['id']])
                    recipients = [b for b in db['Buyer_Bills'] if not b.get('dismissed') and b['master_bill_id'] in {m['id'] for m in original}]
                    for bb in recipients:
                        key = stable('buyer_bill', bb['buyer_id'], master_id)
                        if not any(b['id'] == key for b in db['Buyer_Bills']):
                            add(db, 'Buyer_Bills', id=key, buyer_id=bb['buyer_id'], master_bill_id=master_id,
                                source_message_id=bb['source_message_id'], billing_date=bb.get('billing_date'), review_status='unreviewed')
                own = [b for b in db['Master_Bills'] if b.get('spreadsheet_id') == source['spreadsheet_id'] and b.get('batch_identifier', 'default') == batch]
                if preview and not own:
                    own = [b for b in db['Master_Bills'] if b.get('spreadsheet_id') == source['spreadsheet_id']]
                for bb in [b for b in db['Buyer_Bills'] if not b.get('dismissed') and b['master_bill_id'] in {m['id'] for m in own}]:
                    if buyer_ids is not None and bb['buyer_id'] not in buyer_ids:
                        continue
                    buyer = get(db, 'Buyers', bb['buyer_id'])
                    items, issues = extract_rows(content[mapping['tab']], mapping, [buyer['username'], *buyer.get('aliases', [])])
                    report.append({'buyer_id': buyer['id'], 'items': items, 'issues': issues})
                    if preview:
                        continue
                    if not items:
                        review(db, 'No matching spreadsheet rows for buyer', bb['id'], 'unmatched_buyer', {'aliases': buyer.get('aliases', [])})
                    for issue in issues:
                        review(db, issue['reason'], bb['id'], 'spreadsheet_row', issue)
                    previous = [i for i in db['Items'] if i['buyer_bill_id']==bb['id'] and i.get('source_spreadsheet_id')==source['spreadsheet_id'] and i.get('source_sheet_name')==mapping['tab']]
                    available = list(previous)
                    def comparable(item):
                        values=item.get('source_values') or item
                        return tuple(values.get(field) for field in ('item_name','variation','ordered_quantity','unit_price','line_total'))
                    matched = {}
                    # Match all unchanged rows first, independent of row ordering. Retain repeated identical purchases as separate occurrences.
                    for index,item in enumerate(items):
                        old=next((p for p in available if comparable(p)==comparable(item)),None)
                        if old:
                            matched[index]=old
                            available.remove(old)
                    for index,item in enumerate(items):
                        item['source_spreadsheet_id'] = source['spreadsheet_id']
                        item['source_sheet_name'] = mapping['tab']
                        old=matched.get(index)
                        if not old:
                            candidates=[p for p in available if (p.get('source_values') or p)['item_name']==item['item_name'] and (p.get('source_values') or p).get('variation','')==item.get('variation','')]
                            if len(candidates)==1:
                                old=candidates[0]
                                available.remove(old)
                            elif len(candidates)>1:
                                review(db,'Ambiguous changed or repeated spreadsheet rows; reconcile manually',bb['id'],'spreadsheet_row',item)
                                continue
                        if old:
                            old['latest_source_row_reference']=item['source_row_reference']
                            item['source_row_reference']=old['source_row_reference']
                            import_item(db,bb,item,old['id'],bb['source_message_id'])
                        else:
                            if available:
                                review(db,'Spreadsheet row identity changed; compare removed and new rows before creating an item',bb['id'],'spreadsheet_row',item)
                                continue
                            # New rows receive source/content occurrence IDs, not permanent row-number identities.
                            occurrence=sum(1 for prior in items[:index] if comparable(prior)==comparable(item))
                            import_item(db,bb,item,stable('sheet-item',bb['id'],mapping['tab'],comparable(item),occurrence),bb['source_message_id'])
                    for old in available:
                        review(db,'Source row removed or buyer handle changed; existing item retained',old['id'],'removed_source_row',None,old)
                if not preview:
                    row = get(db, 'Spreadsheet_Sources', source_id)
                    row.update(mapping_configuration=mapping, access_status='accessible', import_status='imported', last_synced_at=now(), error_message='')
                    row.setdefault('batch_mappings', {})[batch] = mapping
                return report
            return apply(self.repository.snapshot()) if preview else self.repository.mutate(apply)
        except Exception:
            if not preview:
                self.repository.mutate(lambda db: get(db, 'Spreadsheet_Sources', source_id).update(access_status='failed', import_status='failed', error_message='Source read failed. Check access, mapping and backend logs.'))
            raise


from .telegram_jobs import ManualJobs


class TelegramImporter(ManualJobs):
    def __init__(self, repository, reader):
        self.repository, self.reader = repository, reader
        self.threads = {}
        self.guard = threading.RLock()

    def client(self):
        from telethon import TelegramClient
        from .telegram_session import session_path
        return TelegramClient(session_path(), int(os.environ['TELEGRAM_API_ID']), os.environ['TELEGRAM_API_HASH'])

    async def discover(self):
        if self.repository.demo:
            return [{'telegram_user_id': 201, 'username': 'newbuyer', 'display_name': 'New buyer · sample', 'selected': False}]
        client = self.client()
        await client.connect()
        try:
            if not await client.is_user_authorized():
                raise ValueError('Run the local Telegram login script first')
            result = []
            async for dialog in client.iter_dialogs():
                entity = dialog.entity
                if dialog.is_user and not getattr(entity, 'bot', False) and not getattr(entity, 'is_self', False) and not getattr(entity, 'deleted', False):
                    result.append({'telegram_user_id': entity.id, 'username': entity.username or '', 'display_name': dialog.name,
                                   'latest_activity_at':dialog.date.isoformat() if dialog.date else None})
            return result
        finally:
            await client.disconnect()

