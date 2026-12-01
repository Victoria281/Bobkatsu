import pytest
from backend.domain import add,get
from backend.fixtures import seed
from backend.report_handling import handle_report
from backend.mmu import validate_selection,create_batch

def test_checked_note_is_idempotent_and_keeps_manual_notes_and_original_evidence():
    db=seed();buyer=get(db,'Buyers','101');buyer['notes']='Keep this original manual note.'
    report=add(db,'Discrepancies',buyer_id='101',status='open',description='Missing blue badge',reference='#CF23',missing_quantity=1,original_evidence={'message_ids':[7]})
    handle_report(db,report['id'],report['revision'],{'checked_for_buyer':True})
    handle_report(db,report['id'],report['revision'],{'checked_for_buyer':True})
    assert buyer['notes'].count('Missing blue badge')==1
    assert 'Keep this original manual note.' in buyer['notes']
    assert report['original_evidence']=={'message_ids':[7]}
    handle_report(db,report['id'],report['revision'],{'search_status':'cannot_find'})
    assert 'Cannot find.' in buyer['notes'] and 'Will be finding.' not in buyer['notes']
    assert report['status']=='open' # no invented refund, handover or resolution

def test_finding_for_next_mmu_stays_open_when_buyer_not_joining_and_cannot_pack():
    db=seed();batch=create_batch(db,'Fixture MMU','qye1dhds');entry=next(e for e in db['MMU_Buyers'] if e['batch_id']==batch['id'])
    report=add(db,'Discrepancies',buyer_id='101',status='open',description='Replacement badge',reference='#CF23',missing_quantity=1,arrived_quantity=1,secured_quantity=1)
    handle_report(db,report['id'],report['revision'],{'find_next_mmu':True,'next_mmu_choice':'no'})
    assert report['find_next_mmu'] and report['status']=='open'
    with pytest.raises(ValueError,match='attendance'):validate_selection(db,entry,[],[report['id']],[])
    handle_report(db,report['id'],report['revision'],{'next_mmu_choice':'yes'})
    validate_selection(db,entry,[],[report['id']],[])
    assert not report.get('packed_at')

def test_stale_handling_revision_does_not_overwrite_a_newer_decision():
    db=seed();report=add(db,'Discrepancies',buyer_id='101',status='open',description='Badge')
    old=report['revision'];handle_report(db,report['id'],old,{'search_status':'cannot_find'})
    with pytest.raises(ValueError,match='changed'):handle_report(db,report['id'],old,{'search_status':'finding'})
    assert report['search_status']=='cannot_find'

def test_found_updates_checked_notes_and_published_status_without_handover():
    import copy
    from backend.tracker import tracker_entries
    db=seed();items=copy.deepcopy(db['Items'])
    report=add(db,'Discrepancies',buyer_id='101',status='open',description='Blue photocard',missing_quantity=1,
        tracker_title='Blue photocard',tracker_status='Will be finding')
    handle_report(db,report['id'],report['revision'],{'checked_for_buyer':True})
    handle_report(db,report['id'],report['revision'],{'search_status':'found'})
    assert 'Found.' in get(db,'Buyers','101')['notes']
    assert report['status']=='open' and not report.get('packed_at')
    assert report['tracker_status']=='Found'
    assert next(r for r in tracker_entries(db) if r['title']=='Blue photocard')['status']=='Found'
    assert db['Items']==items
