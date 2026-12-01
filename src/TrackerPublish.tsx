import React,{useState} from 'react';
import {api,Row} from './model';

const statuses=['Will be finding','Found','Cannot find','Under follow-up','Prioritized for next MMU','Packed for MMU','Resolved','Refund pending','Refunded','Closed'];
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

