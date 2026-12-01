import json
from pathlib import Path
import pytest
from backend.topic_intake import Capture,belongs_to_topic,capture_export,CHAT_ID
from backend.store import empty
from backend.report_intake import stage_record,approve_record
from backend.tracker import apply_submissions,tracker_entries,set_visibility

def test_scope_rejects_other_topics_even_when_reply_is_known():
    assert belongs_to_topic({'topic_id':2})
    assert belongs_to_topic({'reply_to_message_id':2})
    assert belongs_to_topic({'forum_topic':True,'reply_to_message_id':8},{8})
    assert not belongs_to_topic({'topic_id':3,'reply_to_message_id':8},{8})
    assert not belongs_to_topic({'reply_to_message_id':8},{8})

def test_export_albums_hidden_origins_and_resume(tmp_path):
    photo=tmp_path/'a.jpg';photo.write_bytes(b'\xff\xd8\xfffixture')
    export=tmp_path/'result.json'
    export.write_text(json.dumps({'id':6026396650,'messages':[
        {'id':4,'topic_id':3,'text':'Wrong topic'},
        {'id':5,'topic_id':2,'grouped_id':'a','text':'Missing stand','forwarded_from_username':'alice','photo':'a.jpg'},
        {'id':6,'topic_id':2,'grouped_id':'a','text':'','forwarded_from_username':'alice','photo':'a.jpg'},
        {'id':7,'topic_id':2,'text':'Nearby @bob caption, unrelated','forwarded_from':'Hidden origin'},
    ]}),encoding='utf-8')
    directory=tmp_path/'capture'
    result=capture_export(export,directory)
    assert result['records']==2 and result['needs_identity_or_association_review']==1
    rows=[json.loads(line) for line in (directory/'reports.jsonl').read_text().splitlines()]
    assert rows[0]['username']=='alice' and len(rows[0]['photos'])==2
    assert rows[0]['evidence']['message_ids']==[5,6]
    assert rows[1]['username']=='' and rows[1]['evidence']['username_candidates']==['bob']
    assert capture_export(export,directory)==result
    assert len(list((directory/'photos').iterdir()))==2

def test_export_requires_correct_chat_and_explicit_topic_attestation(tmp_path):
    path=tmp_path/'result.json';path.write_text(json.dumps({'id':1,'messages':[]}))
    with pytest.raises(ValueError,match='another chat'):capture_export(path,tmp_path/'capture')
    path.write_text(json.dumps({'id':6026396650,'messages':[{'id':8,'text':'No topic metadata'}]}))
    assert capture_export(path,tmp_path/'capture')['records']==0
    assert capture_export(path,tmp_path/'capture',True)['records']==1

def test_staging_is_separate_from_approval_and_identity_never_guessed():
    db=empty();body={'source':'telegram_topic','source_key':'topic-2','submission_id':'album-7','username':'',
        'kind':'Missing item','description':'Original forwarded evidence','report_name':'',
        'association_uncertain':True,'image_ids':[],'evidence':{'chat_id':CHAT_ID,'topic_id':2,'message_ids':[4,5]}}
    staged=stage_record(db,body)
    assert not db['Buyers'] and not db['Discrepancies']
    assert stage_record(db,body)['id']==staged['id']
    with pytest.raises(ValueError,match='Identify'):approve_record(db,staged['id'],1,'')
    approve_record(db,staged['id'],1,'alice')
    assert db['Buyers'][0]['historical_import_status']=='not_imported'
    assert db['Discrepancies'][0]['original_evidence']['message_ids']==[4,5]
    approve_record(db,staged['id'],1,'alice')
    assert len(db['Discrepancies'])==1
    assert not tracker_entries(db)
    set_visibility(db,'missing',db['Discrepancies'][0]['id'],'Safe name','Under review','We are checking')
    public=tracker_entries(db)[0]
    assert public['submission_id']=='album-7'
    assert 'Original forwarded evidence' not in json.dumps(public)

def test_ambiguous_inbox_stays_reviewable_then_links_to_selected_buyer():
    db=empty();db['Buyers']=[{'id':'a','revision':1,'username':'alice','aliases':[]},{'id':'b','revision':1,'username':'alice','aliases':[]}]
    row=['01234567-0123-0123-0123-012345678901','2026-12-01','alice','Missing item','Private text','Needs review','Safe report','private_drive_file_123']
    result=apply_submissions(db,'tracker',[row]);assert result['skipped_rows']==[2]
    assert not db['Discrepancies']
    [staged]=db['Report_Intake'];assert 'Ambiguous' in staged['review_reason']
    approve_record(db,staged['id'],staged['revision'],'alice','b')
    assert db['Discrepancies'][0]['buyer_id']=='b'
    assert apply_submissions(db,'tracker',[row])['already_imported']==1

def test_extended_inbox_retains_name_and_private_photo_without_auto_publish():
    db=empty();row=['01234567-0123-0123-0123-012345678901','2026-12-01','alice','Missing item','Private description','Needs review','Public-safe name','private_drive_file_123']
    assert apply_submissions(db,'tracker',[row])['imported']==1
    [report]=db['Discrepancies']
    assert report['submitted_report_name']=='Public-safe name'
    assert report['report_verification']=='unverified'
    assert report['drive_photo_id']=='private_drive_file_123'
    assert not tracker_entries(db)
