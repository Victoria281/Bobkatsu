"""Disk-backed, read-only capture of the one configured Telegram topic."""
import hashlib,html,json,re,shutil,sqlite3
from pathlib import Path

CHAT_ID=-1006026396650
TOPIC_ID=2

def belongs_to_topic(message,known=()):
    """A nearby message or a reply in another topic is never sufficient."""
    top=message.get('topic_id')
    if top is not None:return int(top)==TOPIC_ID
    reply=message.get('reply_to_message_id')
    return reply==TOPIC_ID or bool(message.get('forum_topic') and reply in known)

def text_value(value):
    if isinstance(value,str):return value
    return ''.join(v if isinstance(v,str) else v.get('text','') for v in value or [])

def stream_export(path):
    """Stream a Telegram Desktop messages array without loading the export."""
    decoder=json.JSONDecoder();buffer='';started=False
    with Path(path).open(encoding='utf-8-sig') as source:
        while True:
            chunk=source.read(65536)
            buffer+=chunk
            if not started:
                match=re.search(r'"messages"\s*:\s*\[',buffer)
                if not match:
                    if not chunk or len(buffer)>1024*1024:raise ValueError('Expected a Telegram Desktop JSON export with a messages array')
                    continue
                header=buffer[:match.start()]
                found=re.search(r'"id"\s*:\s*(-?\d+)',header)
                if not found or int(found.group(1)) not in (6026396650,CHAT_ID):raise ValueError('Export belongs to another chat')
                buffer=buffer[match.end():];started=True
            while True:
                buffer=buffer.lstrip(' \r\n\t,')
                if buffer.startswith(']'):return
                try:item,end=decoder.raw_decode(buffer)
                except json.JSONDecodeError:break
                yield item;buffer=buffer[end:]
            if not chunk:raise ValueError('Incomplete Telegram JSON export')
            if len(buffer)>16*1024*1024:raise ValueError('One export message exceeds the capture limit')

class Capture:
    def __init__(self,directory):
        self.root=Path(directory).resolve();self.root.mkdir(parents=True,exist_ok=True)
        (self.root/'photos').mkdir(exist_ok=True)
        self.db=sqlite3.connect(self.root/'capture.sqlite')
        self.db.execute('create table if not exists messages (id integer primary key, group_key text, payload text)')
        self.db.execute('create table if not exists metadata (key text primary key, value text)')
    def checkpoint(self):
        row=self.db.execute("select value from metadata where key='last_id'").fetchone()
        return int(row[0]) if row else 0
    def advance(self,key):
        self.db.execute("insert or replace into metadata values ('last_id',?)",(str(max(key,self.checkpoint())),));self.db.commit()
    def known(self,key):return self.db.execute('select 1 from messages where id=?',(key,)).fetchone() is not None
    def save(self,message):
        key=message['id'];group='album-'+str(message['grouped_id']) if message.get('grouped_id') else 'message-'+str(key)
        self.db.execute('insert or ignore into messages values (?,?,?)',(key,group,json.dumps(message,ensure_ascii=False)))
        self.advance(key)
    def local_photo(self,source,message_id,media_id):
        source=Path(source);name=hashlib.sha256(f'{message_id}:{media_id}'.encode()).hexdigest()+source.suffix.lower()
        destination=self.root/'photos'/name
        if not destination.exists():shutil.copyfile(source,destination)
        return str(destination.relative_to(self.root))
    def manifest(self):
        target=self.root/'reports.jsonl';temp=target.with_suffix('.tmp')
        count=uncertain=0
        with temp.open('w',encoding='utf-8') as output:
            for (group,) in self.db.execute('select group_key from messages group by group_key order by min(id)'):
                messages=[json.loads(r[0]) for r in self.db.execute('select payload from messages where group_key=? order by id limit 101',(group,))]
                if len(messages)>100:raise ValueError('Unexpected album size; inspect capture.sqlite')
                text='\n\n'.join(m.get('text','') for m in messages if m.get('text'))
                photos=[p for m in messages for p in m.get('photos',[])]
                if not text and not photos:continue
                names={m['forward_username'].lstrip('@').lower() for m in messages if m.get('forward_username')}
                origins={str(m['forward_user_id']) for m in messages if m.get('forward_user_id')}
                candidates=sorted(set(re.findall(r'(?<!\w)@([A-Za-z0-9_]{3,64})',text)))
                ambiguous=len(names)!=1 or len(origins)>1 or not text or any(m.get('photo_missing') for m in messages)
                row={'source':'telegram_topic','source_key':f'{CHAT_ID}/{TOPIC_ID}','submission_id':group,
                    'username':next(iter(names)) if len(names)==1 and len(origins)<=1 else '',
                    'kind':'Missing item','description':text or 'Photo-only report; staff must identify the missing item.',
                    'report_name':'','association_uncertain':ambiguous,'photos':photos,
                    'evidence':{'chat_id':CHAT_ID,'topic_id':TOPIC_ID,'message_ids':[m['id'] for m in messages],
                        'media_ids':[p['media_id'] for p in photos],'messages':messages,'username_candidates':candidates,
                        'association':'Same Telegram album only; nearby captions were not merged',
                        'review_reason':'Hidden/ambiguous origin, missing caption or missing photo' if ambiguous else 'Forward origin username captured; staff approval still required'}}
                output.write(json.dumps(row,ensure_ascii=False)+'\n');count+=1;uncertain+=ambiguous
        temp.replace(target)
        # A local-only evidence viewer; source text is escaped and photos never leave disk.
        with (self.root/'review.html').open('w',encoding='utf-8') as review, target.open(encoding='utf-8') as source:
            review.write('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Private topic-2 review</title><style>body{font:16px system-ui;max-width:960px;margin:24px auto;padding:12px}article{border:1px solid #ccc;padding:16px;margin:12px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere}img{max-width:160px;max-height:180px;margin:6px}</style><h1>Private topic-2 evidence — staged, not applied</h1>')
            for line in source:
                record=json.loads(line)
                review.write('<article><h2>'+html.escape(record['submission_id'])+' · '+html.escape(record['username'] or 'Identity needs review')+'</h2><p>'+html.escape(record['evidence']['review_reason'])+'</p><pre>'+html.escape(record['description'])+'</pre>')
                for photo in record['photos']:review.write('<a href="'+html.escape(photo['path'],quote=True)+'"><img src="'+html.escape(photo['path'],quote=True)+'" alt="Private captured evidence"></a>')
                review.write('<details><summary>Original message and media IDs</summary><pre>'+html.escape(json.dumps(record['evidence'],ensure_ascii=False,indent=2))+'</pre></details></article>')
        summary={'records':count,'needs_identity_or_association_review':uncertain,'last_message_id':self.checkpoint(),'applied':0}
        (self.root/'progress.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
        return summary

def capture_export(path,directory,topic_only=False):
    capture=Capture(directory);root=Path(path).resolve().parent
    for raw in stream_export(path):
        key=raw.get('id')
        if type(key) is not int or capture.known(key):continue
        reply=raw.get('reply_to_message_id')
        group=raw.get('grouped_id') or raw.get('media_group_id')
        same_album=group is not None and capture.db.execute('select 1 from messages where group_key=?',('album-'+str(group),)).fetchone() is not None
        scoped=belongs_to_topic(raw,{reply} if reply and capture.known(reply) else ())
        if raw.get('topic_id') is None and same_album:scoped=True
        if not scoped and not topic_only:continue
        message={'id':key,'text':text_value(raw.get('text','')),'date':raw.get('date'),
            'grouped_id':raw.get('grouped_id') or raw.get('media_group_id'),
            'reply_to_message_id':reply,'forwarded_from':raw.get('forwarded_from'),
            'forward_user_id':raw.get('forwarded_from_id'),'forward_username':raw.get('forwarded_from_username',''),
            'topic_id':TOPIC_ID,'photos':[]}
        if str(raw.get('forwarded_from','')).startswith('@'):message['forward_username']=raw['forwarded_from']
        if raw.get('photo'):
            source=(root/raw['photo']).resolve()
            if not source.is_relative_to(root):raise ValueError('Export photo path escapes its folder')
            if source.is_file():
                media_id=str(raw.get('photo_file_id') or key)
                message['photos'].append({'path':capture.local_photo(source,key,media_id),'media_id':media_id})
            else:message['photo_missing']=True
        capture.save(message)
    return capture.manifest()
