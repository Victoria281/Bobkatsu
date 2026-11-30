from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from backend.domain import add
from backend.importer import SpreadsheetReader, TelegramImporter, ingest
from backend.parsing import extract_rows
from backend.public_sheets import read_public_breakdown
from backend.sheet_mapping import detect_mapping
from backend.store import Repository

SHEET='15cu84QnkMeg4k_Ryj2JYOccouuCem1ho58VbMJgmFm4'
URL=f'https://docs.google.com/spreadsheets/d/{SHEET}/edit'
# The buyer supplied these rows and confirmed the handle for a read-only live check.
ROWS=[['Username','Item','Qty','Price','Total'],
 ['@Vic12424123','Blossoms of the White Night PCs SP','2','3','$6.00'],
 ['@Vic12424123','Blossoms of the White Night PCs Normal','32','1.5','$48.00'],
 ['@Vic12424123','Borderline Boobie Mousepad','1','16','$16.00'],
 ['@fictional_other_buyer','Other order','4','10','$40.00'],
 ['', 'Unassigned row','1','9','$9.00']]


def setup_source(tmp_path):
    repo=Repository(tmp_path,demo=True)
    def prepare(db):
        buyer=add(db,'Buyers',id='vic',telegram_user_id='777',username='Vic12424123',display_name='Victoria',aliases=[])
        ingest(db,buyer['id'],9001,'Thank you for your order! #vinstocks286 Please access the bills HERE!', [URL])
    repo.mutate(prepare)
    reader=SpreadsheetReader(repo)
    reader.read=lambda *args,**kwargs:{'BREAKDOWN':ROWS}
    source=next(s for s in repo.snapshot()['Spreadsheet_Sources'] if s['spreadsheet_id']==SHEET)
    return repo,reader,source


def test_auto_extraction_exact_buyer_prices_provenance_and_repeat(tmp_path):
    repo,reader,source=setup_source(tmp_path)
    reports=reader.extract_source(source['id'],buyer_ids={'vic'})
    assert len(reports)==1 and not reports[0]['issues']
    items=[i for i in repo.snapshot()['Items'] if i['buyer_id']=='vic']
    assert len(items)==3
    assert sum(i['ordered_quantity'] for i in items)==35
    assert sum(i['line_total'] for i in items)==70
    assert [i['unit_price'] for i in items]==[3,1.5,16]
    assert all(i['source_spreadsheet_id']==SHEET and i['source_sheet_name']=='BREAKDOWN' for i in items)
    assert not any(r['source_id']==source['id'] and r['status']=='open' for r in repo.snapshot()['Review_Queue'])
    def correction(db):
        item=next(i for i in db['Items'] if i['id']==items[0]['id'])
        item.update(ordered_quantity=3,verified=True,allocations={'received':2,'pending':1})
    repo.mutate(correction)
    reader.extract_source(source['id'],buyer_ids={'vic'})
    again=[i for i in repo.snapshot()['Items'] if i['buyer_id']=='vic']
    assert len(again)==3
    assert again[0]['ordered_quantity']==3 and again[0]['verified']
    assert again[0]['allocations']=={'received':2,'pending':1}


def test_configure_source_saves_mapping_without_importing_or_changing_orders(tmp_path):
    repo,reader,source=setup_source(tmp_path)
    before=repo.snapshot()
    mapping={'tab':'BREAKDOWN','header_row':1,'username':0,'item':1,
             'quantity':2,'unit_price':3,'total':4,'carry_username':False}
    result=reader.configure_source(source['id'],mapping)
    after=repo.snapshot()
    assert result['saved'] and len(result['preview'][0]['items'])==3
    saved=next(s for s in after['Spreadsheet_Sources'] if s['id']==source['id'])
    assert saved['mapping_configuration']==mapping
    assert saved['batch_mappings']=={'default':mapping}
    assert saved['import_status']=='configured'
    for table in ('Items','Buyer_Bills','Master_Bills','Status_History','Review_Queue'):
        assert after[table]==before[table]
    reader.extract_source(source['id'],buyer_ids={'vic'})
    assert len([i for i in repo.snapshot()['Items'] if i['buyer_id']=='vic'])==3


def test_configure_invalid_mapping_does_not_change_source(tmp_path):
    repo,reader,source=setup_source(tmp_path)
    before=repo.snapshot()
    with pytest.raises(ValueError,match='valid source tab'):
        reader.configure_source(source['id'],{'tab':'Not a tab'})
    assert repo.snapshot()==before


def test_source_review_note_survives_failed_extraction_without_changing_items(tmp_path):
    repo,reader,source=setup_source(tmp_path)
    before=repo.snapshot()['Items']
    note='Shipping charges only; weight is not purchased quantity.'
    reader.annotate_source(source['id'],note)
    reader.read=lambda *args,**kwargs:{'Shipping':[['Username','Weight','Shipping Fee']]}
    with pytest.raises(ValueError):
        reader.extract_source(source['id'])
    after=repo.snapshot()
    saved=next(s for s in after['Spreadsheet_Sources'] if s['id']==source['id'])
    assert saved['error_message']==note
    assert saved['mapping_review_notes']==note
    assert after['Items']==before


def test_header_detection_prefers_breakdown_skips_payment_and_handles_title():
    mapping=detect_mapping({'TOTAL PAYMENT':ROWS,'Other':ROWS,'Breakdown':[['Title'],*ROWS]})
    assert mapping['tab']=='Breakdown' and mapping['header_row']==2
    assert mapping['quantity']==2 and mapping['unit_price']==3 and mapping['total']==4
    items,issues=extract_rows([['Title'],*ROWS],mapping,[' @vic12424123 '])
    assert len(items)==3 and not issues
    assert not mapping['carry_username']


@pytest.mark.parametrize('content',[
 {'TOTAL PAYMENT':ROWS}, {'BREAKDOWN':[['Username','Item','Qty','Price','Price']]},
 {'A':ROWS,'B':ROWS}, {'BREAKDOWN':[['Username','Item','Total']]},
])
def test_unclear_tables_require_manual_mapping(content):
    with pytest.raises(ValueError):
        detect_mapping(content)


def test_inconsistent_amount_creates_issue_without_guessing():
    rows=[ROWS[0],['@Vic12424123','Stand',2,3,8]]
    items,issues=extract_rows(rows,detect_mapping({'BREAKDOWN':rows}),['Vic12424123'])
    assert items[0]['line_total']==8 and items[0]['unit_price']==3
    assert 'does not match' in issues[0]['reason']


def test_public_csv_uses_fixed_host_and_rejects_html(monkeypatch):
    response=MagicMock(status_code=200,headers={'Content-Type':'text/csv; charset=utf-8'})
    response.__enter__.return_value=response
    response.iter_content.return_value=[b'Username,Item,Qty,Price,Total\n@Vic12424123,Stand,2,3,6']
    request=MagicMock(return_value=response)
    monkeypatch.setattr('backend.public_sheets.requests.get',request)
    assert read_public_breakdown(SHEET)['BREAKDOWN'][1][1]=='Stand'
    assert request.call_args.args[0]==f'https://docs.google.com/spreadsheets/d/{SHEET}/gviz/tq'
    assert request.call_args.kwargs['allow_redirects'] is False
    response.headers={'Content-Type':'text/html'}
    with pytest.raises(ValueError,match='Viewer'):
        read_public_breakdown(SHEET)
    with pytest.raises(ValueError,match='Invalid'):
        read_public_breakdown('https://other.example')
    assert request.call_count==2


def test_public_csv_size_limit(monkeypatch):
    response=MagicMock(status_code=200,headers={'Content-Type':'text/csv'})
    response.__enter__.return_value=response
    response.iter_content.return_value=[b'x'*(10*1024*1024+1)]
    monkeypatch.setattr('backend.public_sheets.requests.get',MagicMock(return_value=response))
    with pytest.raises(ValueError,match='10 MB'):
        read_public_breakdown(SHEET)


def test_inaccessible_api_falls_back_to_public_csv(tmp_path,monkeypatch):
    from googleapiclient.errors import HttpError
    reader=SpreadsheetReader(Repository(tmp_path,demo=False))
    service=MagicMock()
    service.get.return_value.execute.side_effect=HttpError(MagicMock(status=403,reason='Forbidden'),b'{}')
    reader._service=service
    fallback=MagicMock(return_value={'BREAKDOWN':ROWS})
    monkeypatch.setattr('backend.public_sheets.read_public_breakdown',fallback)
    assert reader.read(SHEET)['BREAKDOWN']==ROWS
    fallback.assert_called_once_with(SHEET)
    reader.read(SHEET)
    assert fallback.call_count==1


def test_api_reader_uses_underlying_numbers_for_currency_formatted_quantities(tmp_path):
    reader=SpreadsheetReader(Repository(tmp_path,demo=False))
    service=MagicMock()
    service.get.return_value.execute.return_value={'sheets':[{'properties':{'title':'Purchases'}}]}
    rows=[['Username','Item','Qty','Price'],['@vic12424123','Photocard',5,0.7]]
    service.values.return_value.batchGet.return_value.execute.return_value={'valueRanges':[{'values':rows}]}
    reader._service=service
    content=reader.read(SHEET)
    assert service.values.return_value.batchGet.call_args.kwargs['valueRenderOption']=='UNFORMATTED_VALUE'
    items,issues=extract_rows(content['Purchases'],{'header_row':1,'username':0,'item':1,'quantity':2,'unit_price':3},['Vic12424123'])
    assert not issues and items[0]['ordered_quantity']==5 and items[0]['unit_price']==0.7


def test_api_extract_existing_bill_and_validate_link(tmp_path,monkeypatch):
    import backend.app as module
    repo,reader,source=setup_source(tmp_path)
    monkeypatch.setattr(module,'repo',repo)
    monkeypatch.setattr(module,'reader',reader)
    monkeypatch.setattr(module,'importer',TelegramImporter(repo,reader))
    bill=next(b for b in repo.snapshot()['Master_Bills'] if b.get('spreadsheet_id')==SHEET)
    endpoint=f"/api/sync/bills/{bill['id']}/extract"
    with TestClient(module.app) as client:
        assert client.post(endpoint,json={'buyer_id':'vic'}).status_code==401
        csrf=client.post('/api/auth/login',json={'password':'demo-admin'}).json()['csrf']
        headers={'X-CSRF-Token':csrf}
        assert client.post(endpoint,json={'buyer_id':'101'},headers=headers).status_code==409
        assert client.post(endpoint,json={'buyer_id':'vic'},headers=headers).json()[0]['status']=='completed'
        assert len([i for i in repo.snapshot()['Items'] if i['buyer_id']=='vic'])==3
        assert client.post(endpoint,json={'buyer_id':'vic','spreadsheet_url':'https://example.org/'},headers=headers).status_code==409
        assert client.post(endpoint,json={'buyer_id':'vic','spreadsheet_url':'https://docs.google.com/spreadsheets/d/wrong/edit'},headers=headers).status_code==409
        reader.read=lambda *a,**kw:{'BREAKDOWN':[['unrecognized']]}
        repo.mutate(lambda db:next(s for s in db['Spreadsheet_Sources'] if s['id']==source['id']).update(mapping_configuration={},batch_mappings={}))
        result=client.post(endpoint,json={'buyer_id':'vic'},headers=headers).json()[0]
        assert result['status']=='failed' and 'column mapping' in result['error']
