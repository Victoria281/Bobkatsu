import React,{useState} from 'react';
import {api,Row,Tables,date} from './model';

export function TrackerPublish({row,kind,onChanged}:{row:Row;kind:'missing'|'follow-up';onChanged:()=>Promise<void>}){
 const [title,setTitle]=useState(row.tracker_title||''),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const save=async(value:string)=>{
  setBusy(true);setError('');
  try{const result=await api('/tracker/'+kind+'/'+row.id,'PATCH',{title:value});setTitle(result.title);await onChanged()}
  catch(error){setError((error as Error).message)}
  finally{setBusy(false)}
 };
 return <details className="tracker-publish">
  <summary>{row.tracker_title?'Published · Edit tracker entry':'Publish to tracker'}</summary>
  <form onSubmit={event=>{event.preventDefault();void save(title.trim())}}>
   <label>Public report label<input value={title} onChange={event=>setTitle(event.target.value)} maxLength={120} required disabled={busy} placeholder="E.g. Missing photocard"/></label>
   <p className="muted">The username, public label, date and status will be visible to anyone with access to the exported spreadsheet.</p>
   <div className="button-row">
    <button className="primary small" disabled={busy||!title.trim()}>{busy?'Saving…':'Publish label'}</button>
    {row.tracker_title&&<button type="button" className="text-link" disabled={busy} onClick={()=>void save('')}>Unpublish</button>}
   </div>
   {row.tracker_title&&<p className="muted">Label saved in Bobkatsu. Check the export result in Settings → Buyer report tracker.</p>}
   {error&&<p className="error-inline" role="alert">{error}</p>}
  </form>
 </details>;
}

export function TrackerSettings({onChanged,db,onBuyer}:{onChanged:()=>Promise<void>;db?:Tables;onBuyer?:(id:string)=>void}){
 const [busy,setBusy]=useState(false),[error,setError]=useState('');
 const [exported,setExported]=useState<{exported:number;skipped:number;url:string}|null>(null);
 const [imported,setImported]=useState<{imported:number;already_imported:number;skipped_rows:number[]}|null>(null);
 const submissions=(db?[...(db.Discrepancies||[]),...(db.Buyer_Followups||[])]:[])
  .filter(row=>row.report_source==='buyer_tracker_submission')
  .sort((a,b)=>String(b.reported_at||b.created_on||'').localeCompare(String(a.reported_at||a.created_on||'')));
 const buyers=new Map((db?.Buyers||[]).map(row=>[row.id,row]));
 return <div className="panel">
  <div className="panel-heading"><h2>Buyer report tracker</h2></div>
  <div className="padded tracker-settings">
   <p>Publish reports from buyer profiles or follow-up cards. Published changes sync automatically. Sync buyer submissions to review new Apps Script reports in Bobkatsu.</p>
   <div className="button-row">
    <button className="primary small" disabled={busy} onClick={async()=>{
     setBusy(true);setError('');
     try{setExported(await api('/tracker/export','POST'))}
     catch(error){setError((error as Error).message)}
     finally{setBusy(false)}
    }}>Export to Google Sheets</button>
    <button className="secondary small" disabled={busy} onClick={async()=>{
     setBusy(true);setError('');setImported(null);
     try{
      setImported(await api('/tracker/import','POST'));
      await onChanged();
     }catch(error){setError((error as Error).message)}
     finally{setBusy(false)}
    }}>Sync buyer submissions</button>
   </div>
   {busy&&<p role="status">Syncing with Google Sheets…</p>}
   {imported&&<p role="status">{imported.imported} imported · {imported.already_imported} already imported{imported.skipped_rows.length>0&&` · Check inbox rows ${imported.skipped_rows.join(", ")}`}</p>}
   {exported&&<p role="status">{exported.exported} rows exported. {exported.skipped>0&&`${exported.skipped} published reports need a valid, unique Telegram username. `}<a className="text-link" href={exported.url} target="_blank" rel="noreferrer">Open spreadsheet</a></p>}
   {error&&<p role="alert" className="error-inline">{error}</p>}
  </div>
  {db&&<div className="table-scroll">
   {submissions.length?<table><thead><tr><th>Buyer</th><th>Submitted report</th><th>Status</th><th>Imported</th></tr></thead>
    <tbody>{submissions.map(row=>{
     const buyer=buyers.get(row.buyer_id);
     return <tr key={row.id}>
      <td><button className="text-link" onClick={()=>onBuyer?.(row.buyer_id)}>{buyer?.display_name||buyer?.username||'Open buyer'}</button>
       {buyer?.username&&<div className="muted">@{buyer.username}</div>}</td>
      <td><strong>{row.kind==='refund'?'Refund follow-up':'Missing item'}</strong><p>{row.description}</p></td>
      <td>{row.tracker_title?'Update published':(['open','pending','in_progress'].includes(row.status)?'Awaiting review':row.status)}</td>
      <td>{date(row.reported_at||row.created_on)}</td>
     </tr>;
    })}</tbody>
   </table>:<p className="padded muted">No buyer submissions imported yet.</p>}
  </div>}
 </div>;
}

export function TrackerTitleField({title,onChange}:{title:string;onChange:(value:string)=>void}){
 return <label>Public Google Sheets label (optional)
  <input value={title} maxLength={120} onChange={event=>onChange(event.target.value)} placeholder="E.g. Missing photocard"/>
  <small>Enter a label to publish this report to the buyer spreadsheet. Leave blank for a private report.</small>
 </label>;
}
