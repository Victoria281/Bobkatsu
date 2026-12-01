import React,{useState} from 'react';
import {api,Row,Tables,date} from './model';

const statuses=['Under review','Under follow-up','Prioritized for next MMU','Packed for MMU','Resolved','Refund pending','Refunded','Closed'];
export function TrackerPublish({row,kind,onChanged}:{row:Row;kind:'missing'|'follow-up';onChanged:()=>Promise<void>}){
 const [title,setTitle]=useState(row.tracker_title||''),[status,setStatus]=useState(row.tracker_status||''),[note,setNote]=useState(row.tracker_handling_note||''),[photo,setPhoto]=useState(!!row.tracker_include_photo),[busy,setBusy]=useState(false),[error,setError]=useState('');
 async function work(fn:()=>Promise<any>){setBusy(true);setError('');try{await fn();await onChanged()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 const save=(value:string)=>work(async()=>{await api('/tracker/'+kind+'/'+row.id,'PATCH',{title:value,status,handling_note:note,include_photo:!!value&&photo});setTitle(value)});
 const original=row.drive_photo_id&&!row.drive_photo_discarded_at;
 const [selectedPhoto,setSelectedPhoto]=useState('');
 return <details className="tracker-publish"><summary>{row.tracker_title?'Published · Edit tracker entry':'Publish to tracker'}</summary>
  <form onSubmit={e=>{e.preventDefault();void save(title.trim())}} className="form-stack">
   <label>Public report label<input value={title} onChange={e=>setTitle(e.target.value)} maxLength={120} required disabled={busy} placeholder="E.g. Missing photocard"/></label>
   <label>Public status<select aria-label="Public status" value={status} onChange={e=>setStatus(e.target.value)}><option value="">Follow staff report status</option>{statuses.map(s=><option key={s}>{s}</option>)}</select></label>
   <label>Buyer-safe handling note<textarea value={note} maxLength={500} onChange={e=>setNote(e.target.value)}/></label>
   <p className="muted">Anyone who knows the username can see the public label, status and handling note. Keep the private description and payment details out of these fields.</p>
   {original&&<a href={'https://drive.google.com/file/d/'+encodeURIComponent(row.drive_photo_id)+'/view'} target="_blank" rel="noreferrer">Open private Drive original (authorized staff only)</a>}
   {(original||row.report_source==='telegram_topic')&&!row.tracker_photo_copy_url&&<div><p>Creating an approved photo copy makes it accessible to anyone with its URL. The original evidence stays private.</p>{row.original_image_ids?.length>1&&<label>Approved album photo<select aria-label="Approved album photo" value={selectedPhoto} onChange={e=>setSelectedPhoto(e.target.value)}><option value="">Choose original photo</option>{row.original_image_ids.map((id:string,n:number)=><option value={id} key={id}>Photo {n+1}</option>)}</select></label>}<button type="button" className="secondary small" disabled={busy||row.original_image_ids?.length>1&&!selectedPhoto} onClick={()=>void work(()=>api('/tracker/'+kind+'/'+row.id+'/copy-photo','POST',{image_id:selectedPhoto||null}))}>Create approved public photo copy</button></div>}
   {row.tracker_photo_copy_url&&<><a href={row.tracker_photo_copy_url} target="_blank" rel="noreferrer">Open verified Cloudinary copy</a><label className="check-label"><input type="checkbox" checked={photo} onChange={e=>setPhoto(e.target.checked)}/>Include this photo in the buyer update. Anyone with the published URL can open it.</label></>}
   <div className="button-row"><button className="primary small" disabled={busy||!title.trim()}>{busy?'Saving…':'Publish label'}</button>{row.tracker_title&&<button type="button" className="text-link" disabled={busy} onClick={()=>void save('')}>Unpublish</button>}</div>
   {original&&row.tracker_photo_copy_url&&<button type="button" className="text-link" disabled={busy||row.tracker_photo_exported_url!==row.tracker_photo_copy_url||!row.tracker_include_photo||!row.tracker_title} onClick={()=>void work(()=>api('/tracker/'+kind+'/'+row.id+'/discard-original','POST'))}>Discard Drive original after verified copy and successful export</button>}
   {row.tracker_title&&<p className="muted">Saved in Bobkatsu; published changes sync automatically. Export manually below to check the result.</p>}{error&&<p className="error-inline" role="alert">{error}</p>}
  </form></details>;
}

function IntakeCard({row,db,onChanged}:{row:Row;db:Tables;onChanged:()=>Promise<void>}){
 const [username,setUsername]=useState(row.username||''),[buyer,setBuyer]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const matches=(db.Buyers||[]).filter(b=>!b.dismissed&&[b.username,...b.aliases||[]].some(n=>String(n||'').toLowerCase()===username.trim().replace(/^@/,'').toLowerCase()));
 return <details className="padded intake-card"><summary>{row.report_name||'Telegram / inbox report'} · {row.username?'@'+row.username:'Buyer identity needs review'} · Awaiting approval</summary><p>{row.description}</p><p>{row.review_reason||row.evidence?.review_reason}</p><pre>{JSON.stringify(row.evidence,null,2)}</pre>
  {row.drive_photo_id&&<a href={'https://drive.google.com/file/d/'+encodeURIComponent(row.drive_photo_id)+'/view'} target="_blank" rel="noreferrer">Open private Drive photo</a>}
  {(row.image_ids||[]).map((id:string)=><button key={id} className="text-link" onClick={async()=>{try{const r=await api('/media/'+id+'/url');window.open(r.url,'_blank','noopener,noreferrer')}catch(e){setError((e as Error).message)}}}>Open private captured photo</button>)}
  <label>Confirmed buyer username<input value={username} onChange={e=>{setUsername(e.target.value);setBuyer('')}}/></label>
  {matches.length>1&&<label>Ambiguous username — select buyer<select aria-label="Resolve ambiguous buyer" value={buyer} onChange={e=>setBuyer(e.target.value)}><option value="">Select the correct buyer</option>{matches.map(b=><option value={b.id} key={b.id}>{b.display_name} · {b.telegram_user_id||'Not imported'}</option>)}</select></label>}
  <p>{matches.length===0?'No matching buyer: approval creates a temporary Not imported buyer.':'Review the original text and photos before approving.'}</p>
  <button className="primary small" disabled={busy||username.trim().length<3||matches.length>1&&!buyer} onClick={async()=>{setBusy(true);try{await api('/tracker/intake/'+row.id+'/approve','POST',{revision:row.revision,username,buyer_id:buyer||null});await onChanged()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}}>Approve and create staff report</button>{error&&<p role="alert">{error}</p>}
 </details>
}

export function TrackerSettings({onChanged,db,onBuyer}:{onChanged:()=>Promise<void>;db?:Tables;onBuyer?:(id:string)=>void}){
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[exported,setExported]=useState<Row|null>(null),[imported,setImported]=useState<Row|null>(null);
 const submissions=(db?[...(db.Discrepancies||[]),...(db.Buyer_Followups||[])]:[]).filter(r=>['buyer_tracker_submission','telegram_topic'].includes(r.report_source)).sort((a,b)=>String(b.reported_at||b.created_on||'').localeCompare(String(a.reported_at||a.created_on||'')));
 const buyers=new Map((db?.Buyers||[]).map(row=>[row.id,row]));
 return <div className="panel"><div className="panel-heading"><h2>Buyer report tracker</h2></div><div className="padded tracker-settings"><p>Review private buyer submissions and staged topic-2 captures here. Nothing is published until a staff member supplies a buyer-safe label.</p>
  <div className="button-row"><button className="primary small" disabled={busy} onClick={async()=>{setBusy(true);setError('');try{setExported(await api('/tracker/export','POST'))}catch(e){setError((e as Error).message)}finally{setBusy(false)}}}>Export to Google Sheets</button>
  <button className="secondary small" disabled={busy} onClick={async()=>{setBusy(true);setError('');setImported(null);try{setImported(await api('/tracker/import','POST'));await onChanged()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}}>Sync buyer submissions</button></div>
  {busy&&<p role="status">Syncing with Google Sheets…</p>}{imported&&<p role="status">{imported.imported} imported · {imported.already_imported} already imported{imported.skipped_rows.length>0&&` · Review inbox rows ${imported.skipped_rows.join(', ')} below (or check malformed rows in the private inbox).`}</p>}
  {exported&&<p role="status">{exported.exported} rows exported. {exported.skipped>0&&`${exported.skipped} reports need a valid unique username. `}<a href={exported.url} target="_blank" rel="noreferrer">Open private tracker spreadsheet</a></p>}{error&&<p role="alert">{error}</p>}</div>
  {db&&(db.Report_Intake||[]).filter(r=>r.status==='staged').map(r=><IntakeCard row={r} db={db} key={r.id} onChanged={onChanged}/>)}
  {db&&<div className="table-scroll">{submissions.length?<table><thead><tr><th>Buyer</th><th>Report and private evidence</th><th>Review / publish</th><th>Imported</th></tr></thead><tbody>{submissions.map(row=>{const buyer=buyers.get(row.buyer_id);return <tr key={row.id}><td><button className="text-link" onClick={()=>onBuyer?.(row.buyer_id)}>{buyer?.display_name||buyer?.username||'Open buyer'}</button><div>@{buyer?.username} {buyer?.temporary?'· Not imported':''}</div></td><td><strong>{row.submitted_report_name||'Report received'}</strong><p>{row.description}</p>{row.drive_photo_id&&!row.drive_photo_discarded_at&&<a href={'https://drive.google.com/file/d/'+encodeURIComponent(row.drive_photo_id)+'/view'} target="_blank" rel="noreferrer">Open private Drive photo</a>}</td><td><span>{row.report_verification==='reviewed'?'Staff reviewed':'Unverified · Awaiting staff review'}</span><TrackerPublish row={row} kind={row.kind==='refund'?'follow-up':'missing'} onChanged={onChanged}/></td><td>{date(row.reported_at||row.created_on)}</td></tr>})}</tbody></table>:<p className="padded muted">No buyer submissions imported yet.</p>}</div>}
 </div>
}

export function TrackerTitleField({title,onChange}:{title:string;onChange:(value:string)=>void}){
 return <label>Public Google Sheets label (optional)<input value={title} maxLength={120} onChange={e=>onChange(e.target.value)} placeholder="E.g. Missing photocard"/><small>Enter a buyer-safe label to publish; leave blank for a private report.</small></label>
}
