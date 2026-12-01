import copy,json
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from backend.store import Repository,empty,TABLES

def test_remote_delta_writes_only_changed_rows_and_clears_deleted_tail(tmp_path,monkeypatch):
    repo=Repository(tmp_path,demo=False);repo.sheet_id='fixture';service=Mock();repo._service=service
    service.get.return_value.execute.return_value={'sheets':[{'properties':{'title':t,'sheetId':n,'gridProperties':{'rowCount':1000}}} for n,t in enumerate(TABLES)]}
    baseline=empty();baseline['Buyers']=[{'id':str(i),'revision':1,'username':f'buyer{i}'} for i in range(100)]
    db=copy.deepcopy(baseline);db['Buyers'][40]['username']='corrected';db['Buyers'].pop()
    repo.active.before=baseline;monkeypatch.setattr('backend.store.time.sleep',lambda _:None)
    repo._write(db,['Buyers'])
    updates=[r['updateCells'] for r in service.batchUpdate.call_args.kwargs['body']['requests'] if 'updateCells' in r]
    assert sum(len(u.get('rows',[])) for u in updates)==2 # header + edited row, not all 99 buyers
    assert updates[1]['range']['startRowIndex']==41
    assert json.loads(updates[1]['rows'][0]['values'][2]['userEnteredValue']['stringValue'])['username']=='corrected'
    assert updates[-1]['range']['startRowIndex']==100 and updates[-1]['range']['endRowIndex']==101
    assert not updates[-1].get('rows')

def test_read_pages_keep_rows_beyond_first_page_and_stop_at_grid_limit(tmp_path):
    repo=Repository(tmp_path,demo=False);repo.sheet_id='fixture';service=Mock();repo._service=service
    service.get.return_value.execute.return_value={'sheets':[{'properties':{'title':t,'gridProperties':{'rowCount':1101 if t=='Source_Messages' else 10}}} for t in TABLES]}
    calls=[]
    def request(**kwargs):
        calls.extend(kwargs['ranges']);values=[]
        for range_ in kwargs['ranges']:
            table=range_.split("'")[1];start=int(range_.split('!A')[1].split(':')[0]);end=int(range_.split(':C')[1])
            rows=[[str(i),'1',json.dumps({'text':'fixture '+str(i)})] for i in range(start,min(end,1101)+1)] if table=='Source_Messages' else []
            values.append({'values':rows})
        return SimpleNamespace(execute=lambda:{'valueRanges':values})
    service.values.return_value.batchGet.side_effect=request
    db=repo._read();assert len(db['Source_Messages'])==1100
    assert db['Source_Messages'][-1]['id']=='1101'
    assert "'Source_Messages'!A1002:C1101" in calls
    assert all(int(r.split(':C')[1])-int(r.split('!A')[1].split(':')[0])<500 for r in calls)

def test_projection_never_clones_unrelated_history(tmp_path):
    repo=Repository(tmp_path,demo=True)
    class NoCopy(dict):
        def __deepcopy__(self,memo):raise AssertionError('Whole history must not be copied by projection')
    repo.cache=empty();repo.cache['Source_Messages']=[NoCopy(text='private history')]
    import time
    repo.cached_at=time.monotonic()
    assert repo.read(lambda db:len(db['Source_Messages']))==1
