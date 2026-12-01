"""Private originals stay private; public copies and disposal require explicit staff actions."""
import hashlib,io,os,re
from urllib.parse import urlparse
import requests
from .domain import get,now
from .tracker import TABLES

MAX_PHOTO=2*1024*1024

def image_mime(data):
    if data.startswith(b'\x89PNG\r\n\x1a\n'):return 'image/png'
    if data.startswith(b'\xff\xd8\xff'):return 'image/jpeg'
    raise ValueError('Only JPG or PNG photos are supported')

def drive_service():
    from google.oauth2.service_account import Credentials
    from googleapiclient.discovery import build
    creds=Credentials.from_service_account_file(os.environ['GOOGLE_SERVICE_ACCOUNT_JSON_PATH'],scopes=['https://www.googleapis.com/auth/drive'])
    return build('drive','v3',credentials=creds,cache_discovery=False)

def check_drive_file(service,file_id):
    folder=os.getenv('TRACKER_DRIVE_FOLDER_ID','').strip()
    if not folder:raise ValueError('Configure TRACKER_DRIVE_FOLDER_ID and share the private folder with the service account')
    if not re.fullmatch(r'[\w-]{10,200}',file_id):raise ValueError('Invalid private Drive photo ID')
    meta=service.files().get(fileId=file_id,fields='id,parents,mimeType,size,trashed,permissions(type)',supportsAllDrives=True).execute()
    if meta.get('trashed') or any(p.get('type') in ('anyone','domain') for p in meta.get('permissions',[])) or folder not in meta.get('parents',[]) or meta.get('mimeType') not in ('image/jpeg','image/png') or int(meta.get('size',MAX_PHOTO+1))>MAX_PHOTO:
        raise ValueError('Photo must be a JPG/PNG up to 2 MB inside the configured private folder')
    return meta

def verify_public_photo(url):
    parsed=urlparse(url);cloud=os.environ.get('CLOUDINARY_CLOUD_NAME','')
    if parsed.scheme!='https' or parsed.netloc!='res.cloudinary.com' or not cloud or not parsed.path.startswith('/'+cloud+'/image/upload/'):
        raise ValueError('Unexpected public photo URL')
    with requests.get(url,stream=True,timeout=20,allow_redirects=False) as response:
        if response.status_code!=200 or response.headers.get('Content-Type','').split(';')[0] not in ('image/jpeg','image/png'):
            raise ValueError('The approved Cloudinary copy does not open; original retained')
        first=next(response.iter_content(32),b'');image_mime(first)

def original_photo(repo,kind,key):
    fields=('drive_photo_id','drive_photo_discarded_at')
    record=repo.read(lambda db:{field:get(db,TABLES[kind],key).get(field) for field in fields})
    if not record.get('drive_photo_id') or record.get('drive_photo_discarded_at'):raise ValueError('No private Drive original is available')
    from googleapiclient.http import MediaIoBaseDownload
    service=drive_service();check_drive_file(service,record['drive_photo_id'])
    buffer=io.BytesIO();download=MediaIoBaseDownload(buffer,service.files().get_media(fileId=record['drive_photo_id'],supportsAllDrives=True),chunksize=256*1024)
    done=False
    while not done:
        _,done=download.next_chunk()
        if buffer.tell()>MAX_PHOTO:raise ValueError('Photo exceeds 2 MB')
    data=buffer.getvalue()
    return data,image_mime(data)

def copy_photo(repo,kind,key,image_id=None):
    record=get(repo.snapshot(),TABLES[kind],key)
    if record.get('tracker_photo_copy_url') and (image_id is None or record.get('tracker_photo_source_id')==image_id):
        verify_public_photo(record['tracker_photo_copy_url']);return record
    import cloudinary,cloudinary.uploader
    cloudinary.config(cloud_name=os.environ['CLOUDINARY_CLOUD_NAME'],api_key=os.environ['CLOUDINARY_API_KEY'],api_secret=os.environ['CLOUDINARY_API_SECRET'],secure=True)
    if record.get('drive_photo_id') and not record.get('drive_photo_discarded_at'):
        from googleapiclient.http import MediaIoBaseDownload
        service=drive_service();check_drive_file(service,record['drive_photo_id'])
        buffer=io.BytesIO();downloader=MediaIoBaseDownload(buffer,service.files().get_media(fileId=record['drive_photo_id'],supportsAllDrives=True),chunksize=256*1024)
        done=False
        while not done:
            _,done=downloader.next_chunk()
            if buffer.tell()>MAX_PHOTO:raise ValueError('Photo exceeds 2 MB')
        data=buffer.getvalue();image_mime(data);source=io.BytesIO(data)
    else:
        # Telegram originals use the normal authenticated media store, never a guessed external URL.
        db=repo.snapshot();links=[l for l in db['Image_Links'] if l.get('entity_id')==key and l.get('entity_type')==TABLES[kind]]
        if not links:raise ValueError('No original photo is linked to this report')
        if len(links)>1 and not image_id:raise ValueError('Choose the specific original photo to approve')
        selected=next((l for l in links if not image_id or l['image_id']==image_id),None)
        if not selected:raise ValueError('Choose an original photo linked to this report')
        image_id=selected['image_id'];image=get(db,'Images',image_id)
        if image.get('bytes',MAX_PHOTO+1)>MAX_PHOTO or image.get('format') not in ('jpg','jpeg','png'):raise ValueError('Approved photos must be JPG/PNG up to 2 MB')
        import cloudinary.utils
        source=cloudinary.utils.private_download_url(image['cloudinary_public_id'],image['format'],type='authenticated',attachment=False,expires_at=__import__('time').time().__int__()+60)
    result=cloudinary.uploader.upload(source,public_id='oshikatsu-tracker/'+hashlib.sha256((kind+key+(image_id or record.get('drive_photo_id',''))).encode()).hexdigest(),resource_type='image',type='upload',overwrite=False)
    url=result['secure_url'];verify_public_photo(url)
    def save(db):
        row=get(db,TABLES[kind],key)
        row.update(tracker_photo_copy_url=url,tracker_photo_source_id=image_id or record.get('drive_photo_id'),tracker_include_photo=False,tracker_photo_verified_at=now(),tracker_photo_copied_by='admin',revision=row['revision']+1)
        return row
    return repo.mutate(save)

def discard_original(repo,kind,key):
    record=get(repo.snapshot(),TABLES[kind],key);url=record.get('tracker_photo_copy_url')
    if not url or record.get('tracker_photo_exported_url')!=url or not record.get('tracker_title') or not record.get('tracker_include_photo'):
        raise ValueError('Copy, verify and successfully export the approved photo before discarding its Drive original')
    verify_public_photo(url)
    service=drive_service();check_drive_file(service,record['drive_photo_id'])
    from googleapiclient.errors import HttpError
    try:service.files().update(fileId=record['drive_photo_id'],body={'trashed':True},supportsAllDrives=True).execute()
    except HttpError as error:
        if error.resp.status==403:raise ValueError('Drive retained the original. Its owner must trash it manually after verifying the exported copy.') from error
        raise
    def save(db):
        row=get(db,TABLES[kind],key);row.update(drive_photo_discarded_at=now(),drive_photo_discarded_by='admin',revision=row['revision']+1);return row
    return repo.mutate(save)
