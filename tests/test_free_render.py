import copy
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from backend.domain import get
from backend.fixtures import seed
from backend.importer import SpreadsheetReader, TelegramImporter
from backend.remote_operations import records
from backend.store import Repository


class MockSheets:
    """Atomic remote snapshots survive creation of a completely new application directory."""
    def __init__(self):
        self.db = seed()
        self.commits = []
        self.fail_before = False
        self.lose_ack = False

    def commit(self, db, tables):
        if self.fail_before:
            self.fail_before = False
            raise ConnectionError('Mock connection failed before commit')
        updated = copy.deepcopy(self.db)
        for table in tables:
            updated[table] = copy.deepcopy(db[table])
        self.db = updated
        self.commits.append(set(tables))
        if self.lose_ack:
            self.lose_ack = False
            raise ConnectionError('Mock acknowledgement lost after commit')


class CloudRepository(Repository):
    def __init__(self, directory, cloud):
        # Demo supplies fake Telegram transport; operational persistence uses the real remote transaction path.
        super().__init__(directory, demo=True)
        self.remote_operations = True
        self.cloud = cloud
        self.cache = None

    def _read(self):
        if not self.remote_operations:
            return super()._read()
        return copy.deepcopy(self.cloud.db)

    def _read_remote_tables(self, tables):
        return copy.deepcopy({table: self.cloud.db[table] for table in tables})

    def _write(self, db, tables=None):
        if not self.remote_operations:
            return super()._write(db, tables)
        return self.cloud.commit(db, list(db) if tables is None else tables)


def msg(key, text=None, outgoing=True):
    return SimpleNamespace(id=key, out=outgoing, message=text or 'Thank you for your order!\nStand × 2 — $24\nTotal: $24',
                           date=datetime(2026,11,29,tzinfo=timezone.utc), edit_date=None, entities=[])


def import_job(repository):
    row = {'id':'job-1','job_status':'running','job_type':'historical','buyer_ids':['101'],'completed_buyers':[],
           'failed_buyers':[],'buyer_status':{'101':'importing'},'buyer_stats':{},'checkpoints':{},'boundaries':{},
           'start':None,'end':None,'processed_count':0,'success_count':0,'errors':[]}
    repository.job(row['id'],row)
    return row


def test_operations_survive_total_local_filesystem_replacement(tmp_path):
    cloud = MockSheets()
    first = CloudRepository(tmp_path/'old-instance',cloud)
    first.operational_batch([
        ('jobs','j',{'id':'j','job_status':'paused','buyer_ids':['101']}),
        ('buyer_sync','101',{'id':'101','last_scanned_message_id':1500,'historical_import_status':'imported'}),
        ('contacts','77',{'id':'77','classification':'excluded'}),
        ('import_preferences','config',{'historical_batch_size':10})])
    second = CloudRepository(tmp_path/'new-empty-instance',cloud)
    assert second.job('j')['job_status']=='paused'
    assert second.operational('buyer_sync','101')['last_scanned_message_id']==1500
    assert second.operational('contacts','77')['classification']=='excluded'
    assert second.operational('import_preferences','config')['historical_batch_size']==10
    with second.connection() as conn:
        assert conn.execute('SELECT COUNT(*) FROM jobs').fetchone()[0]==0


def test_message_and_checkpoint_are_one_atomic_remote_commit(tmp_path):
    cloud = MockSheets()
    repo = CloudRepository(tmp_path/'first',cloud)
    job = import_job(repo)
    importer = TelegramImporter(repo,SpreadsheetReader(repo))
    buyer = get(repo.snapshot(),'Buyers','101')
    before = len(repo.snapshot()['Items'])
    importer.process_page(job['id'],buyer,[msg(1000),msg(1001,'Incoming reply',False)],{},importer.state('101'))
    assert {'Items','Source_Messages','Remote_Operations','Import_Logs','Write_Receipts'}.issubset(cloud.commits[-1])
    restarted = CloudRepository(tmp_path/'replacement',cloud)
    fresh = TelegramImporter(restarted,SpreadsheetReader(restarted))
    assert fresh.state('101')['last_scanned_message_id']==1001
    assert restarted.job(job['id'])['checkpoints']['101']==1001
    assert len(restarted.snapshot()['Items'])==before+1
    fresh.recover()
    assert restarted.job(job['id'])['job_status']=='interrupted'
    assert not fresh.threads
    assert fresh.state('101')['last_scanned_message_id']==1001


def test_failed_remote_batch_cannot_save_business_or_advance_checkpoint(tmp_path):
    cloud = MockSheets()
    repo = CloudRepository(tmp_path/'instance',cloud)
    job = import_job(repo)
    importer = TelegramImporter(repo,SpreadsheetReader(repo))
    before = repo.snapshot()
    cloud.fail_before = True
    with pytest.raises(ConnectionError):
        importer.process_page(job['id'],get(before,'Buyers','101'),[msg(1000)],{},importer.state('101'))
    assert cloud.db['Items']==before['Items']
    assert repo.job(job['id'])['checkpoints']=={}
    assert importer.state('101')['last_scanned_message_id']==0


def test_lost_commit_response_is_confirmed_without_replaying_old_snapshot(tmp_path):
    cloud = MockSheets()
    repo = CloudRepository(tmp_path/'instance',cloud)
    cloud.lose_ack = True
    assert repo.operational('contacts','x',{'id':'x','classification':'excluded'})['classification']=='excluded'
    assert len(cloud.commits)==1
    assert repo.operational('contacts','x')['classification']=='excluded'
    with repo.connection() as conn:
        assert conn.execute('SELECT COUNT(*) FROM journal').fetchone()[0]==0


def test_large_200_buyer_job_roundtrips_in_chunks(tmp_path):
    cloud = MockSheets()
    repo = CloudRepository(tmp_path/'first',cloud)
    job = {'id':'large','buyer_stats':{str(n):{'notes':'雪🌸\n'*200,'messages_scanned':n} for n in range(200)}}
    repo.job('large',job)
    rows = cloud.db['Remote_Operations']
    assert len(rows)>1
    assert all(len(json.dumps(row,ensure_ascii=False))<49000 for row in rows)
    assert CloudRepository(tmp_path/'new',cloud).job('large')==job


def test_corrupt_or_missing_remote_chunks_never_reset_checkpoint_silently(tmp_path):
    cloud = MockSheets()
    repo = CloudRepository(tmp_path/'first',cloud)
    repo.job('large',{'id':'large','payload':'x'*20000})
    cloud.db['Remote_Operations'].pop()
    fresh = CloudRepository(tmp_path/'new',cloud)
    with pytest.raises(ValueError,match='incomplete'):
        fresh.job('large')


def test_remote_updates_change_only_needed_tables_and_skip_noop(tmp_path):
    cloud = MockSheets()
    repo = CloudRepository(tmp_path/'first',cloud)
    repo.operational('contacts','x',{'id':'x','classification':'excluded'})
    assert cloud.commits[-1]=={'Remote_Operations','Write_Receipts'}
    count=len(cloud.commits)
    repo.operational('contacts','x',{'id':'x','classification':'excluded'})
    assert len(cloud.commits)==count


def test_nested_remote_failure_rolls_back_all_tables(tmp_path):
    cloud = MockSheets()
    repo = CloudRepository(tmp_path/'first',cloud)
    before=repo.snapshot()
    def mutation(db):
        db['Items'].clear()
        repo.operational('contacts','x',{'id':'x'})
        raise ValueError('cancel')
    with pytest.raises(ValueError):
        repo.mutate(mutation)
    assert cloud.db==before


def test_legacy_buyer_projection_is_reused_without_inventing_checkpoint(tmp_path):
    cloud = MockSheets()
    cloud.db['Buyers'][0].update(historical_import_status='imported',first_historical_import_completed_at='2026-11-29T08:00:00+00:00',last_scanned_message_id=1234)
    repo=CloudRepository(tmp_path/'new',cloud)
    importer=TelegramImporter(repo,SpreadsheetReader(repo))
    assert importer.state('101')['last_scanned_message_id']==1234
    assert '101' in [b['id'] for b in importer.eligible()]


class RestartableImporter(TelegramImporter):
    def __init__(self,repo,messages):
        super().__init__(repo,SpreadsheetReader(repo))
        self.messages=messages
        self.requested=[]

    async def boundary(self,client,buyer):
        return max([m.id for m in self.messages],default=0)

    async def fetch_page(self,client,buyer,checkpoint,boundary=None):
        self.requested.append(checkpoint)
        return [m for m in self.messages if m.id>checkpoint and (boundary is None or m.id<=boundary)]


def test_cold_restart_resumes_and_later_incremental_sync_skips_saved_messages(tmp_path):
    cloud=MockSheets()
    first=CloudRepository(tmp_path/'first',cloud)
    job=import_job(first)
    importer=RestartableImporter(first,[msg(1000)])
    before=len(first.snapshot()['Items'])
    importer.process_page(job['id'],get(first.snapshot(),'Buyers','101'),[msg(1000)],{},importer.state('101'))
    second=CloudRepository(tmp_path/'second',cloud)
    resumed=RestartableImporter(second,[msg(1000),msg(1001),msg(1002,'reply',False)])
    resumed.recover()
    active=resumed.control(job['id'],'resume')
    resumed.threads[active['id']].join(10)
    assert second.job(job['id'])['job_status']=='completed'
    assert resumed.requested[0]==1000
    assert resumed.state('101')['last_scanned_message_id']==1002
    assert len(second.snapshot()['Items'])==before+2
    third=CloudRepository(tmp_path/'third',cloud)
    incremental=RestartableImporter(third,[msg(1000),msg(1001),msg(1002,'reply',False)])
    timestamp=incremental.state('101')['last_new_message_imported_at']
    active=incremental.start(['101'],incremental=True)
    incremental.threads[active['id']].join(10)
    assert incremental.requested==[1002]
    assert incremental.state('101')['last_sync_result']=='no_new_relevant_messages'
    assert incremental.state('101')['last_new_message_imported_at']==timestamp
    assert len(third.snapshot()['Items'])==before+2


def test_legacy_local_journal_is_not_replayed_over_live_sheet_data(tmp_path):
    cloud=MockSheets()
    repo=CloudRepository(tmp_path/'live',cloud)
    old=copy.deepcopy(cloud.db)
    old['Items'].clear()
    with repo.connection() as conn:
        conn.execute('INSERT INTO journal(snapshot) VALUES (?)',(json.dumps(old),))
    assert repo.snapshot()['Items']==cloud.db['Items']
    assert cloud.commits==[]


def test_entity_cache_is_rebuilt_after_restoring_session_seed(tmp_path,monkeypatch):
    from unittest.mock import AsyncMock
    from telethon.tl.types import User
    cloud=MockSheets()
    repo=CloudRepository(tmp_path/'instance',cloud)
    repo.demo=False
    client=SimpleNamespace(connect=AsyncMock(),is_user_authorized=AsyncMock(return_value=True),
                           get_entity=AsyncMock(side_effect=[ValueError('Missing entity cache'),User(id=101)]),
                           get_dialogs=AsyncMock(return_value=[]),get_messages=AsyncMock(return_value=[]),disconnect=AsyncMock())
    importer=TelegramImporter(repo,SpreadsheetReader(repo))
    monkeypatch.setattr(importer,'client',lambda:client)
    job=importer.start(['101'])
    importer.threads[job['id']].join(10)
    assert repo.job(job['id'])['job_status']=='completed'
    client.get_dialogs.assert_awaited_once()
    assert client.get_entity.await_count==2


def test_explicit_sqlite_migration_keeps_remote_records_and_does_not_touch_business(tmp_path):
    from scripts.migrate_remote_operations import migrate
    old=Repository(tmp_path/'old-live',demo=True)
    old.job('migrate',{'id':'migrate','job_status':'paused','buyer_ids':['101']})
    old.operational('contacts','existing',{'id':'existing','classification':'unreviewed'})
    cloud=MockSheets()
    remote=CloudRepository(tmp_path/'remote',cloud)
    remote.demo=False
    remote.operational('contacts','existing',{'id':'existing','classification':'excluded'})
    before=copy.deepcopy(cloud.db['Items'])
    assert migrate(remote,old.directory/'operations.sqlite')==1
    assert migrate(remote,old.directory/'operations.sqlite')==0
    assert remote.job('migrate')['job_status']=='paused'
    assert remote.operational('contacts','existing')['classification']=='excluded'
    assert cloud.db['Items']==before


def test_real_sheets_row_adapter_roundtrips_chunked_jobs(tmp_path,monkeypatch):
    from unittest.mock import MagicMock
    from backend.remote_operations import put_record
    from backend.store import TABLES,empty
    monkeypatch.setattr('backend.store.time.sleep',lambda _:None)
    service=MagicMock()
    service.get.return_value.execute.return_value={'sheets':[{'properties':{'title':t,'sheetId':i,'gridProperties':{'rowCount':1000}}} for i,t in enumerate(TABLES)]}
    db=empty()
    job={'id':'large','data':'Unicode 雪🌸\n'*10000}
    put_record(db,'jobs','large',job)
    first=Repository(tmp_path/'first',demo=False)
    first._service=service
    first.sheet_id='mock-database'
    first._write(db,tables=['Remote_Operations'])
    call=service.batchUpdate.call_args.kwargs
    written=call['body']['requests'][0]['updateCells']['rows']
    values=[[cell['userEnteredValue']['stringValue'] for cell in row['values']] for row in written[1:]]
    ranges=[{'values':values if t=='Remote_Operations' else []} for t in TABLES]
    def read_ranges(**kwargs):
        lookup=dict(zip(TABLES,ranges))
        return SimpleNamespace(execute=lambda:{'valueRanges':[copy.deepcopy(lookup[r.split("'")[1]]) for r in kwargs['ranges']]})
    service.values.return_value.batchGet.side_effect=read_ranges
    second=Repository(tmp_path/'completely-new',demo=False)
    second._service=service
    assert second.job('large')==job


def test_startup_recovers_all_incomplete_buyers_in_one_remote_batch(tmp_path):
    cloud=MockSheets()
    repo=CloudRepository(tmp_path/'first',cloud)
    job=import_job(repo)
    job['buyer_ids']=['101','102','103','104','105','106']
    job['checkpoints']={'101':17}
    repo.job(job['id'],job)
    count=len(cloud.commits)
    fresh=CloudRepository(tmp_path/'new',cloud)
    importer=TelegramImporter(fresh,SpreadsheetReader(fresh))
    importer.recover()
    assert len(cloud.commits)==count+1
    assert fresh.job(job['id'])['job_status']=='interrupted'
    assert len(fresh.operational_all('buyer_sync'))==6


def test_legacy_saved_chunk_reconciles_missing_remote_cursor_without_duplicate_items(tmp_path):
    cloud=MockSheets()
    repo=CloudRepository(tmp_path/'instance',cloud)
    job=import_job(repo)
    importer=TelegramImporter(repo,SpreadsheetReader(repo))
    buyer=get(repo.snapshot(),'Buyers','101')
    old_state=importer.state('101')
    importer.process_page(job['id'],buyer,[msg(1000)],{},old_state)
    count=len(repo.snapshot()['Items'])
    repo.operational('buyer_sync','101',old_state)
    repo.update_job(job['id'],lambda row:row.update(checkpoints={}))
    importer.process_page(job['id'],buyer,[msg(1000)],{},old_state)
    assert importer.state('101')['last_scanned_message_id']==1000
    assert repo.job(job['id'])['checkpoints']['101']==1000
    assert len(repo.snapshot()['Items'])==count


def test_selected_discovered_chats_and_exclusions_persist_atomically_on_free_host(tmp_path):
    from backend.import_selection import queue,register_selected,exclude_selected
    cloud=MockSheets()
    repo=CloudRepository(tmp_path/'first',cloud)
    importer=TelegramImporter(repo,SpreadsheetReader(repo))
    repo.operational_batch([('contacts',str(n),{'id':str(n),'telegram_user_id':n,'username':f'user{n}',
        'display_name':f'User {n}','classification':'unreviewed'}) for n in range(1000,1012)])
    before=len(cloud.db['Buyers'])
    ids=register_selected(importer,['chat:1000','chat:1002'])
    assert {'Buyers','Remote_Operations','Write_Receipts'}.issubset(cloud.commits[-1])
    assert len(cloud.db['Buyers'])==before+2
    assert len(ids)==2
    exclude_selected(importer,['chat:1001'])
    fresh=CloudRepository(tmp_path/'new-empty-instance',cloud)
    restored=TelegramImporter(fresh,SpreadsheetReader(fresh))
    rows={r['telegram_user_id']:r for r in queue(restored)}
    assert rows[1000]['buyer_id'] in ids
    assert rows[1001]['excluded_from_import']
    assert rows[1003]['buyer_id'] is None
    assert fresh.jobs()==[]
