"""Discovery is metadata only. Only explicitly selected chats become buyer records."""
import copy
from .domain import add, get, now, stable
from .parsing import normalize


def queue(importer):
    buyers=importer.buyers()
    contacts=importer.repository.operational_all('contacts')
    by_telegram={b['telegram_user_id']:b for b in buyers if b.get('telegram_user_id')}
    result=[{**b,'buyer_id':b['id'],'is_discovered_chat':False} for b in buyers if b.get('telegram_user_id')]
    by_id={b['telegram_user_id']:b for b in result}
    for contact in contacts:
        telegram_id=contact['telegram_user_id']
        if telegram_id in by_telegram:
            if contact.get('classification')=='excluded':
                by_id[telegram_id]['excluded_from_import']=True
            continue
        temporary=[b for b in buyers if not b.get('telegram_user_id') and normalize(contact.get('username','')) and normalize(contact.get('username','')) in {normalize(v) for v in [b.get('username',''),*b.get('aliases',[])]}]
        linked=temporary[0] if len(temporary)==1 else None
        result.append({'id':linked['id'] if linked else f'chat:{telegram_id}','buyer_id':linked['id'] if linked else None,'telegram_user_id':telegram_id,
                       'username':contact.get('username',''),'display_name':contact.get('display_name',''),
                       'aliases':[],'historical_import_status':'not_imported','approval_status':'unreviewed',
                       'excluded_from_import':contact.get('classification')=='excluded',
                       'exclusion_reason':contact.get('exclusion_reason',''),'last_sync_status':'never_synced',
                       'last_scanned_message_id':0,'is_discovered_chat':True})
    return sorted(result,key=lambda row:(int(row['telegram_user_id']),row['id']))


def selected_rows(importer,keys):
    available={row['id']:row for row in queue(importer)}
    result=[]
    for key in dict.fromkeys(keys):
        if key not in available:
            raise ValueError('A selected chat is no longer available. Discover conversations again.')
        row=available[key]
        if row['excluded_from_import']:
            raise ValueError('Excluded conversations cannot be imported. Include them again explicitly first.')
        result.append(row)
    if not result:
        raise ValueError('Select at least one conversation')
    return result


def register_selected(importer,keys,kind='historical'):
    selected=selected_rows(importer,keys)
    if kind=='historical' and any(r['historical_import_status']=='imported' for r in selected):
        raise ValueError('Already imported chats need Sync Now, a date-range rescan or confirmed reimport.')
    states={r['buyer_id']:importer.state(r['buyer_id']) for r in selected if r['buyer_id']}
    contacts={str(c['telegram_user_id']):c for c in importer.repository.operational_all('contacts')}
    def persist(db):
        operations=[]
        buyer_ids=[]
        for row in selected:
            from .buyer_workflows import attach_contact
            buyer=attach_contact(db,row)
            state=copy.deepcopy(states[buyer['id']]) if row['buyer_id'] else importer.initial_state(buyer['id'],[])
            state.update(approval_status='approved',excluded_from_import=False,sync_mode='manual_only')
            buyer.update(approval_status='approved',excluded_from_import=False)
            buyer_ids.append(buyer['id'])
            operations.append(('buyer_sync',buyer['id'],state))
            contact=copy.deepcopy(contacts.get(str(row['telegram_user_id'])))
            if contact:
                contact.update(buyer_id=buyer['id'],classification='approved',selected_for_import_at=now())
                operations.append(('contacts',str(row['telegram_user_id']),contact))
        if importer.repository.remote_operations:
            importer.repository.operational_batch(operations)
        return buyer_ids,operations
    buyer_ids,operations=importer.repository.mutate(persist)
    if not importer.repository.remote_operations:
        importer.repository.operational_batch(operations)
    return buyer_ids


def exclude_selected(importer,keys):
    available={row['id']:row for row in queue(importer)}
    if not keys or any(key not in available for key in keys):
        raise ValueError('Select known conversations to exclude')
    states={r['buyer_id']:importer.state(r['buyer_id']) for r in available.values() if r['buyer_id'] and r['id'] in keys}
    contacts={str(c['telegram_user_id']):c for c in importer.repository.operational_all('contacts')}
    def persist(db):
        operations=[]
        for key in dict.fromkeys(keys):
            row=available[key]
            contact=copy.deepcopy(contacts.get(str(row['telegram_user_id'])))
            if contact:
                contact.update(classification='excluded',exclusion_reason='Personal contact excluded by admin')
                operations.append(('contacts',str(row['telegram_user_id']),contact))
            if row['buyer_id']:
                state=copy.deepcopy(states[row['buyer_id']])
                state.update(excluded_from_import=True,exclusion_reason='Excluded manually from import selection')
                get(db,'Buyers',row['buyer_id']).update(excluded_from_import=True,exclusion_reason=state['exclusion_reason'])
                operations.append(('buyer_sync',row['buyer_id'],state))
        if importer.repository.remote_operations:
            importer.repository.operational_batch(operations)
        return operations
    operations=importer.repository.mutate(persist)
    if not importer.repository.remote_operations:
        importer.repository.operational_batch(operations)
