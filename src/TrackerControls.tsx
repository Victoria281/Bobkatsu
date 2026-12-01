import React,{useState} from 'react';
import {api,Row,Tables,date} from './model';

export {TrackerPublish} from './TrackerPublish';
import {BuyerFollowupBoard} from './BuyerFollowupBoard';

function IntakeCard({row,db,onChanged}:{row:Row;db:Tables;onChanged:()=>Promise<void>}){
 const [username,setUsername]=useState(row.username||''),[buyer,setBuyer]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const matches=(db.Buyers||[]).filter(b=>!b.dismissed&&[b.username,...b.aliases||[]].some(n=>String(n||'').toLowerCase()===username.trim().replace(/^@/,'').toLowerCase()));
 return <details className="padded intake-card"><summary>{row.report_name||'Telegram / inbox report'} · {row.username?'@'+row.username:'Buyer identity needs review'} · Choose buyer</summary><p>{row.description}</p><p>{row.review_reason||row.evidence?.review_reason}</p><pre>{JSON.stringify(row.evidence,null,2)}</pre>
  {row.drive_photo_id&&<a href={'https://drive.google.com/file/d/'+encodeURIComponent(row.drive_photo_id)+'/view'} target="_blank" rel="noreferrer">Open private Drive photo</a>}
  {(row.image_ids||[]).map((id:string)=><button key={id} className="text-link" onClick={async()=>{try{const r=await api('/media/'+id+'/url');window.open(r.url,'_blank','noopener,noreferrer')}catch(e){setError((e as Error).message)}}}>Open private captured photo</button>)}
  <label>Confirmed buyer username<input value={username} onChange={e=>{setUsername(e.target.value);setBuyer('')}}/></label>
  {matches.length>1&&<label>Ambiguous username — select buyer<select aria-label="Resolve ambiguous buyer" value={buyer} onChange={e=>setBuyer(e.target.value)}><option value="">Select the correct buyer</option>{matches.map(b=><option value={b.id} key={b.id}>{b.display_name} · {b.telegram_user_id||'Not imported'}</option>)}</select></label>}
  <p>{matches.length===0?'No matching buyer: approval creates a temporary Not imported buyer.':'Review the original text and photos before approving.'}</p>
  <button className="primary small" disabled={busy||username.trim().length<3||matches.length>1&&!buyer} onClick={async()=>{setBusy(true);try{await api('/tracker/intake/'+row.id+'/approve','POST',{revision:row.revision,username,buyer_id:buyer||null});await onChanged()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}}>Checked · add to buyer notes</button>{error&&<p role="alert">{error}</p>}
 </details>
}

export function TrackerSettings({onChanged,db,onBuyer}:{onChanged:()=>Promise<void>;db?:Tables;onBuyer?:(id:string)=>void}){
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[exported,setExported]=useState<Row|null>(null),[imported,setImported]=useState<Row|null>(null);
 return <div className="panel"><div className="panel-heading"><h2>Buyer report tracker</h2></div><div className="padded tracker-settings"><p>Sync reports from the buyer dashboard, check them into buyer notes and choose what to do next. Private evidence stays here; buyer-facing updates are optional.</p>
  <div className="button-row"><button className="primary small" disabled={busy} onClick={async()=>{setBusy(true);setError('');try{setExported(await api('/tracker/export','POST'))}catch(e){setError((e as Error).message)}finally{setBusy(false)}}}>Export to Google Sheets</button>
  <button className="secondary small" disabled={busy} onClick={async()=>{setBusy(true);setError('');setImported(null);try{setImported(await api('/tracker/import','POST'));await onChanged()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}}>Sync buyer submissions</button></div>
  {busy&&<p role="status">Syncing with Google Sheets…</p>}{imported&&<p role="status">{imported.imported} imported · {imported.already_imported} already imported{imported.skipped_rows.length>0&&` · Review inbox rows ${imported.skipped_rows.join(', ')} below (or check malformed rows in the private inbox).`}</p>}
  {exported&&<p role="status">{exported.exported} rows exported. {exported.skipped>0&&`${exported.skipped} reports need a valid unique username. `}<a href={exported.url} target="_blank" rel="noreferrer">Open private tracker spreadsheet</a></p>}{error&&<p role="alert">{error}</p>}</div>
  {db&&(db.Report_Intake||[]).filter(r=>r.status==='staged').map(r=><IntakeCard row={r} db={db} key={r.id} onChanged={onChanged}/>)}
  {db&&<BuyerFollowupBoard db={db} onChanged={onChanged} onVisit={id=>onBuyer?.(id)} submissionsOnly/>}
 </div>
}

export function TrackerTitleField({title,onChange}:{title:string;onChange:(value:string)=>void}){
 return <label>Public Google Sheets label (optional)<input value={title} maxLength={120} onChange={e=>onChange(e.target.value)} placeholder="E.g. Missing photocard"/><small>Enter a buyer-safe label to publish; leave blank for a private report.</small></label>
}
