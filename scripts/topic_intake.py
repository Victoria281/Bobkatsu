"""Explicit local topic capture. No live Sheets access and no Telegram sends."""
import argparse,asyncio,hashlib,json,os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dotenv import dotenv_values
from backend.topic_intake import CHAT_ID,TOPIC_ID,Capture,belongs_to_topic,capture_export

def configuration(path):
    values=dotenv_values(path)
    required=['TOPIC_TELEGRAM_API_ID','TOPIC_TELEGRAM_API_HASH','TOPIC_TELEGRAM_SESSION_PATH','TOPIC_TELEGRAM_EXPECTED_USER_ID']
    if any(not values.get(key) for key in required):raise ValueError('Fill the separate account fields in secrets/topic-import.env; never copy the main billing session')
    main={**dotenv_values('.env'),**dotenv_values('secrets/local-live.env')}
    topic_path=Path(values['TOPIC_TELEGRAM_SESSION_PATH']).resolve()
    main_path=Path(main.get('TELEGRAM_SESSION_PATH','data/telegram')).resolve()
    if topic_path.with_suffix('.session')==main_path.with_suffix('.session'):raise ValueError('The topic account must have a separate session file')
    return values

async def live(args,login=False):
    from telethon import TelegramClient
    from telethon.errors import RPCError
    from telethon.tl.types import PeerChannel
    values=configuration(args.env);path=Path(values['TOPIC_TELEGRAM_SESSION_PATH']);path.parent.mkdir(parents=True,exist_ok=True)
    client=TelegramClient(str(path),int(values['TOPIC_TELEGRAM_API_ID']),values['TOPIC_TELEGRAM_API_HASH'])
    try:
        if login:await client.start()
        else:
            await client.connect()
            if not await client.is_user_authorized():raise ValueError('Authorize the second account locally with the login command first')
        me=await client.get_me()
        if me.id!=int(values['TOPIC_TELEGRAM_EXPECTED_USER_ID']):raise ValueError('Authorized account differs from TOPIC_TELEGRAM_EXPECTED_USER_ID; capture stopped')
        # An independently copied main session is also rejected by account identity.
        main={**dotenv_values('.env'),**dotenv_values('secrets/local-live.env')}
        from telethon.sessions import SQLiteSession
        billing=Path(main.get('TELEGRAM_SESSION_PATH','data/telegram'))
        if billing.with_suffix('.session').exists():
            session=SQLiteSession(str(billing))
            same=session.auth_key and client.session.auth_key and session.auth_key.key==client.session.auth_key.key
            session.close()
            if same:raise ValueError('The topic session duplicates the main billing authorization')
        if login:
            print('Second-account session authorized locally. No messages were read or sent.');return
        try:entity=await client.get_input_entity(PeerChannel(6026396650))
        except ValueError:raise ValueError('This second session has no cached access to the private group. Use a separately authorized session with group access, or the topic-only Desktop JSON export fallback. No other chat history was read.') from None
        capture=Capture(args.output);users={}
        while True:
            count=0
            async for message in client.iter_messages(entity,reply_to=TOPIC_ID,min_id=capture.checkpoint(),reverse=True,limit=args.batch_size):
                count+=1;reply=message.reply_to
                raw={'id':message.id,'topic_id':getattr(reply,'reply_to_top_id',None),'reply_to_message_id':getattr(reply,'reply_to_msg_id',None),'forum_topic':getattr(reply,'forum_topic',False)}
                parent=raw['reply_to_message_id']
                if not belongs_to_topic(raw,{parent} if parent and capture.known(parent) else ()):
                    capture.advance(message.id);continue
                if capture.known(message.id):continue
                raw.update(topic_id=TOPIC_ID,text=message.message or '',date=message.date.isoformat(),grouped_id=message.grouped_id,photos=[])
                forward=message.fwd_from
                if forward:
                    raw['forwarded_from']=forward.from_name
                    raw['forward_message_id']=forward.channel_post
                    origin=getattr(forward.from_id,'user_id',None);raw['forward_user_id']=origin
                    if origin:
                        if origin not in users:
                            try:users[origin]=(await client.get_entity(forward.from_id)).username or ''
                            except (ValueError,TypeError,RPCError):users[origin]=''
                        raw['forward_username']=users[origin]
                if message.photo or message.document and message.document.mime_type in ('image/jpeg','image/png'):
                    media=message.photo or message.document
                    destination=capture.root/'photos'/str(media.id)
                    downloaded=await client.download_media(message,file=str(destination))
                    if not downloaded:raise ValueError('Photo download incomplete; rerun to resume')
                    raw['photos']=[{'path':str(Path(downloaded).relative_to(capture.root)),'media_id':str(media.id)}]
                capture.save(raw)
            print(json.dumps(capture.manifest()),flush=True)
            if count<args.batch_size:break
    finally:await client.disconnect()

def stage(args):
    import getpass,requests
    from urllib.parse import urlparse
    base=args.api.rstrip('/');parsed=urlparse(base)
    if parsed.scheme!='https' and not (parsed.scheme=='http' and parsed.hostname in ('localhost','127.0.0.1')):raise ValueError('Use HTTPS or a local backend URL')
    client=requests.Session();password=getpass.getpass('Bobkatsu admin password (local input only): ')
    response=client.post(base+'/api/auth/login',json={'password':password},timeout=30);response.raise_for_status();csrf=response.json()['csrf']
    # CSRF and the login cookie are sent only to this explicit backend, never Cloudinary.
    def api(path,body):
        response=client.post(base+'/api'+path,json=body,headers={'X-CSRF-Token':csrf},timeout=60,allow_redirects=False);response.raise_for_status();return response.json()
    manifest=Path(args.manifest).resolve();root=manifest.parent
    with manifest.open(encoding='utf-8') as source:
        for line in source:
            record=json.loads(line);image_ids=[]
            for photo in record.pop('photos',[]):
                path=(root/photo['path']).resolve()
                if not path.is_relative_to(root):raise ValueError('Photo path escapes the capture folder')
                if path.stat().st_size>10*1024*1024:raise ValueError('Original photo exceeds the normal private media limit')
                digest=hashlib.sha256(path.read_bytes()).hexdigest();signed=api('/media/sign',{'file_hash':digest})
                if signed.get('existing'):image=signed['existing']
                else:
                    with path.open('rb') as file:
                        uploaded=requests.post('https://api.cloudinary.com/v1_1/'+signed['cloud_name']+'/image/upload',data={**signed['params'],'signature':signed['signature'],'api_key':signed['api_key']},files={'file':file},timeout=90)
                    uploaded.raise_for_status();image=api('/media/register',{'public_id':uploaded.json()['public_id'],'file_hash':digest,'image_description':'Private topic-2 report evidence'})
                image_ids.append(image['id'])
            record['image_ids']=image_ids
            # Local paths remain in private evidence for traceability; nothing publishes automatically.
            result=api('/tracker/intake/stage',record)
            print(json.dumps({'id':result['id'],'status':result['status']}),flush=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    for command in ('login','live'):
        child=sub.add_parser(command);child.add_argument('--env',default='secrets/topic-import.env');child.add_argument('--output',default='data/topic-2-intake');child.add_argument('--batch-size',type=int,default=100,choices=range(1,101))
    export=sub.add_parser('export');export.add_argument('path');export.add_argument('--output',default='data/topic-2-intake');export.add_argument('--topic-only-export',action='store_true',help='Explicitly attest this export contains only topic 2 when Desktop omits topic metadata')
    upload=sub.add_parser('stage');upload.add_argument('manifest');upload.add_argument('--api',required=True)
    args=parser.parse_args()
    if args.command in ('login','live'):asyncio.run(live(args,args.command=='login'))
    elif args.command=='export':print(json.dumps(capture_export(args.path,args.output,args.topic_only_export)))
    else:stage(args)

if __name__=='__main__':main()
