import pytest
from fastapi.testclient import TestClient

import backend.app as module
from backend.domain import get
from backend.importer import SpreadsheetReader, TelegramImporter
from backend.pasted_items import parse_paste
from backend.store import Repository

TEXT='Username\tItem\tQty\tPrice\tTotal\n@Vic12424123\tPC SP\t2\t3\t$6.00\n@Vic12424123\tPC Normal\t32\t1.5\t$48.00\n@otherbuyer\tOther order\t1\t20\t20'


def test_tsv_buyer_filter_totals():
    result=parse_paste(TEXT,['vic12424123'])
    assert result['units']==34 and len(result['items'])==2
    assert result['skipped_other_buyers']==1 and not result['issues']
    assert [i['line_total'] for i in result['items']]==[6,48]


@pytest.mark.parametrize('text',[
 'Item\tQty\tPrice\tTotal\nStand\t2\t3\t6',
 'Stand\t2\t3\t6',
 'Item,Qty,Price,Total\nStand,2,3,6',
 '| Item | Qty | Price | Total |\n| --- | ---: | ---: | ---: |\n| Stand | 2 | 3 | 6 |',
])
def test_table_formats(text):
    result=parse_paste(text,[])
    assert not result['issues']
    assert result['items'][0]['item_name']=='Stand'
    assert result['items'][0]['ordered_quantity']==2
    assert result['items'][0]['line_total']==6


def test_plain_item_lines_and_unknown_prices():
    result=parse_paste('Stand × 2 — $6\nPhotocard x 3',[])
    assert not result['issues'] and len(result['items'])==2
    assert result['items'][0]['unit_price'] is None
    assert result['items'][1]['line_total'] is None


def test_two_columns_and_quoted_csv_preserve_names():
    result=parse_paste('Item,Qty\n"Stand, large",2',[])
    assert result['items'][0]['item_name']=='Stand, large'
    assert result['items'][0]['unit_price'] is None
    assert not result['issues']


@pytest.mark.parametrize('text',[
 'Stand\t??', 'Stand\t0', 'Stand\t-2', 'Stand\t1.5',
 'Stand\t2\t3\t99', 'Stand\t2\tunknown\t6', 'Stand\t2\t-3\t-6',
 'Stand only', 'Item\tQty\nStand\tNaN', 'Item\tQty\nStand\tInfinity',
])
def test_ambiguous_or_invalid_rows_require_correction(text):
    result=parse_paste(text,[])
    assert not result['items'] and result['issues']


def test_no_implicit_username_carry():
    result=parse_paste('Username\tItem\tQty\n@oldhandle\tStand\t2\n\tCard\t3',['oldhandle'])
    assert len(result['items'])==1
    assert result['issues'][0]['row']==3


@pytest.fixture
def system(tmp_path,monkeypatch):
    repo=Repository(tmp_path,demo=True)
    reader=SpreadsheetReader(repo)
    monkeypatch.setattr(module,'repo',repo)
    monkeypatch.setattr(module,'reader',reader)
    monkeypatch.setattr(module,'importer',TelegramImporter(repo,reader))
    with TestClient(module.app) as client:
        csrf=client.post('/api/auth/login',json={'password':'demo-admin'}).json()['csrf']
        yield repo,client,{'X-CSRF-Token':csrf}


def test_preview_readonly_commit_scoped_and_repeat_preserves_edits(system):
    repo,client,headers=system
    body={'buyer_id':'101','text':'Item\tQty\tPrice\tTotal\nPasted badge\t2\t3\t6'}
    before=repo.snapshot()
    preview=client.post('/api/bills/b1/paste-items',headers=headers,json=body)
    assert preview.status_code==200 and preview.json()['units']==2
    assert repo.snapshot()==before
    imported=client.post('/api/bills/b1/paste-items',headers=headers,json={**body,'commit':True})
    assert imported.status_code==200 and imported.json()['created']==1
    item=next(i for i in repo.snapshot()['Items'] if i['item_name']=='Pasted badge')
    assert item['buyer_id']=='101' and item['master_bill_id']=='b1'
    assert item['allocations']=={'pending':2} and item['pasted_source_id']
    source=get(repo.snapshot(),'Source_Messages',item['pasted_source_id'])
    assert source['original_message']==body['text']
    def correct(db):
        get(db,'Items',item['id']).update(ordered_quantity=3,allocations={'received':2,'pending':1},verified=True)
    repo.mutate(correct)
    repeated=client.post('/api/bills/b1/paste-items',headers=headers,json={**body,'commit':True})
    assert repeated.json()['created']==0 and repeated.json()['existing']==1
    assert get(repo.snapshot(),'Items',item['id'])['allocations']=={'received':2,'pending':1}


def test_invalid_commit_wrong_buyer_and_csrf_do_not_write(system):
    repo,client,headers=system
    before=repo.snapshot()
    body={'buyer_id':'101','text':'Missing quantity','commit':True}
    assert client.post('/api/bills/b1/paste-items',headers=headers,json=body).status_code==409
    assert client.post('/api/bills/b1/paste-items',json=body).status_code==403
    assert client.post('/api/bills/b1/paste-items',headers=headers,json={**body,'buyer_id':'104'}).status_code==409
    assert repo.snapshot()==before


def test_repeated_identical_rows_are_distinct_but_repeat_paste_is_not(system):
    repo,client,headers=system
    body={'buyer_id':'101','text':'Stand new\t2\nStand new\t2','commit':True}
    first=client.post('/api/bills/b1/paste-items',headers=headers,json=body).json()
    second=client.post('/api/bills/b1/paste-items',headers=headers,json=body).json()
    assert first['created']==2 and second['created']==0 and second['existing']==2
