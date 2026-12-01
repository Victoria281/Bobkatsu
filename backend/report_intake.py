"""Review queue shared by private Apps Script submissions and local topic captures."""
import copy
from .domain import add,get,now,stable
from .tracker import USERNAME,username_key

def stage_record(db,body):
    key=stable('report-intake',body['source'],body['source_key'],body['submission_id'])
    existing=next((r for r in db['Report_Intake'] if r['id']==key),None)
    if existing:return existing
    if body['source']=='telegram_topic':
        evidence=body.get('evidence',{})
        if str(evidence.get('chat_id'))!='-1006026396650' or evidence.get('topic_id')!=2:
            raise ValueError('Only the configured Telegram topic 2 can be staged')
    for image_id in body.get('image_ids',[]):get(db,'Images',image_id)
    return add(db,'Report_Intake',**copy.deepcopy(body),id=key,status='staged',staged_at=now())

def approve_record(db,key,revision,username,buyer_id=None,reviewed=True):
    from .buyer_workflows import find_buyer
    from .mmu import create_report
    from .buyer_workflows import save_followup
    row=get(db,'Report_Intake',key)
    if row['status']=='applied':return row
    if row['revision']!=revision:raise ValueError('Intake record changed. Refresh first.')
    username=username_key(username)
    if not USERNAME.fullmatch(username):raise ValueError('Identify the buyer username from evidence before approving')
    try:buyer,_=find_buyer(db,username,buyer_id)
    except ValueError:
        row['review_reason']='Ambiguous username; select the matching buyer explicitly'
        # Save this reason in the staging operation, not through a failed transaction.
        raise
    if row.get('association_uncertain') and not reviewed:raise ValueError('Review the text/photo association first')
    if row['kind']=='Missing item':
        report=create_report(db,buyer['id'],{'description':row['description'],'reference':row.get('reference',''),
            'quantity':1,'priority':'informed','image_ids':row.get('image_ids',[])})
    else:
        report=save_followup(db,buyer,{'description':row['description'],'kind':'refund','item_ids':[],
            'reference':row.get('reference',''),'whole_order':False,'amount':None,'notes':''})
        for image_id in row.get('image_ids',[]):add(db,'Image_Links',image_id=image_id,entity_type='Buyer_Followups',entity_id=report['id'])
    report.update(report_source='telegram_topic' if row['source']=='telegram_topic' else 'buyer_tracker_submission',
        report_verification='reviewed' if reviewed else 'unverified',submitted_report_name=row.get('report_name',''),
        drive_photo_id=row.get('drive_photo_id',''),original_image_ids=list(row.get('image_ids',[])),intake_id=key,original_evidence=copy.deepcopy(row.get('evidence',{})))
    if reviewed:report.update(staff_reviewed_by='admin',staff_reviewed_at=now())
    row.update(status='applied',report_id=report['id'],buyer_id=buyer['id'],reviewed_by='admin' if reviewed else None,
        reviewed_at=now() if reviewed else None,revision=row['revision']+1)
    add(db,'Import_Logs',job_type='buyer_tracker_submission',buyer_id=buyer['id'],
        source_spreadsheet_id=row['source_key'],submission_id=row['submission_id'],report_id=report['id'],completed_at=now())
    return row
