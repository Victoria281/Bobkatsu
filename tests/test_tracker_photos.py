from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from backend.store import empty
from backend import tracker_photos as photos
from backend import tracker

def fixture_repo():
    db=empty();db['Buyers']=[{'id':'buyer','username':'alice'}]
    db['Discrepancies']=[{'id':'report','buyer_id':'buyer','revision':1,'status':'open','drive_photo_id':'private_drive_file_123'}]
    repo=SimpleNamespace(snapshot=lambda:db,mutate=lambda fn:fn(db))
    return repo,db['Discrepancies'][0]

def test_only_configured_folder_and_real_image_types_allowed(monkeypatch):
    monkeypatch.setenv('TRACKER_DRIVE_FOLDER_ID','private-folder')
    service=Mock();service.files.return_value.get.return_value.execute.return_value={'parents':['elsewhere'],'mimeType':'image/png','size':'20'}
    with pytest.raises(ValueError,match='configured private folder'):photos.check_drive_file(service,'valid_file_id_123')
    assert photos.image_mime(b'\x89PNG\r\n\x1a\nfixture')=='image/png'
    with pytest.raises(ValueError):photos.image_mime(b'<script>')

@pytest.mark.parametrize('opens',[True,False])
def test_successful_and_failed_copy_retains_private_original(monkeypatch,opens):
    repo,record=fixture_repo();service=Mock()
    monkeypatch.setattr(photos,'drive_service',lambda:service)
    monkeypatch.setattr(photos,'check_drive_file',lambda *_:{})
    class Downloader:
        def __init__(self,buffer,*args,**kwargs):self.buffer=buffer
        def next_chunk(self):self.buffer.write(b'\xff\xd8\xfffixture');return None,True
    import googleapiclient.http,cloudinary.uploader
    monkeypatch.setattr(googleapiclient.http,'MediaIoBaseDownload',Downloader)
    monkeypatch.setenv('CLOUDINARY_CLOUD_NAME','fixture');monkeypatch.setenv('CLOUDINARY_API_KEY','fixture');monkeypatch.setenv('CLOUDINARY_API_SECRET','fixture')
    url='https://res.cloudinary.com/fixture/image/upload/report.jpg'
    upload=Mock(return_value={'secure_url':url});monkeypatch.setattr(cloudinary.uploader,'upload',upload)
    def verify(_):
        if not opens:raise ValueError('copy does not open')
    monkeypatch.setattr(photos,'verify_public_photo',verify)
    if opens:
        assert photos.copy_photo(repo,'missing','report')['tracker_photo_copy_url']==url
        assert upload.call_args.kwargs['type']=='upload'
    else:
        with pytest.raises(ValueError,match='does not open'):photos.copy_photo(repo,'missing','report')
        assert not record.get('tracker_photo_copy_url')
    assert not record.get('drive_photo_discarded_at')
    service.files.return_value.update.assert_not_called()

def test_failed_export_cannot_enable_original_disposal(monkeypatch):
    repo,record=fixture_repo();url='https://res.cloudinary.com/fixture/image/upload/report.jpg'
    record.update(tracker_title='Safe name',tracker_include_photo=True,tracker_photo_copy_url=url)
    with pytest.raises(ValueError,match='successfully export'):photos.discard_original(repo,'missing','report')
    service=Mock();service.get.return_value.execute.return_value={'sheets':[]}
    service.batchUpdate.return_value.execute.side_effect=RuntimeError('export failed')
    monkeypatch.setattr(tracker,'tracker_service',lambda *_:(service,'writer@example.com'))
    with pytest.raises(RuntimeError):tracker.sync_export(repo,'tracker')
    assert not record.get('tracker_photo_exported_url')
    service.batchUpdate.return_value.execute.side_effect=None
    tracker.sync_export(repo,'tracker')
    assert record['tracker_photo_exported_url']==url
    drive=Mock();monkeypatch.setattr(photos,'drive_service',lambda:drive);monkeypatch.setattr(photos,'check_drive_file',lambda *_:{})
    monkeypatch.setattr(photos,'verify_public_photo',lambda _:None)
    photos.discard_original(repo,'missing','report')
    assert record['drive_photo_discarded_at']
    assert drive.files.return_value.update.call_args.kwargs['body']=={'trashed':True}
