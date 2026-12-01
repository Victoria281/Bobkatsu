"""Staff finding tasks are independent of physical packing and buyer attendance."""
from .domain import add,get,now

def handle_report(db,key,revision,changes):
    row=get(db,'Discrepancies',key)
    if row['revision']!=revision:raise ValueError('This report changed. Refresh and try again.')
    buyer=get(db,'Buyers',row['buyer_id'])
    before={field:row.get(field) for field in changes}
    row.update(changes,revision=row['revision']+1,updated_at=now(),handled_by='admin')
    labels={'finding':'Will be finding','cannot_find':'Cannot find','found':'Found'}
    if changes.get('search_status') and row.get('tracker_title'):
        row['tracker_status']=labels[changes['search_status']]
    if changes.get('checked_for_buyer'):
        row.update(checked_at=now(),checked_by='admin')
        row.setdefault('search_status','finding')
    if row.get('checked_for_buyer'):
        action=labels.get(row.get('search_status'),'Will be finding')
        title=row.get('submitted_report_name') or row.get('reference') or 'Missing item'
        note=f"Missing item · {title}\n{row.get('description','')}\n{action}."
        if row.get('find_next_mmu'):
            joining={'yes':'joining','no':'not joining','unknown':'not confirmed'}.get(row.get('next_mmu_choice'),'not confirmed')
            note+=f" Find before next MMU; buyer {joining}."
        previous=row.get('buyer_note_text')
        notes=buyer.get('notes','')
        if previous and previous in notes:notes=notes.replace(previous,note,1)
        elif note not in notes:notes=(notes.rstrip()+'\n\n'+note).strip()
        buyer.update(notes=notes,revision=buyer['revision']+1,profile_edited_at=now())
        row.update(buyer_note_text=note,buyer_note_added_at=row.get('buyer_note_added_at') or now())
    add(db,'Import_Logs',job_type='missing_report_handling',buyer_id=buyer['id'],report_id=key,
        before=before,changes=changes,handled_by='admin',completed_at=now())
    return row
