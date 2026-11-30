import React,{useEffect,useRef,useState} from 'react';
import {api,Item,Row,Tables,date,timestamp,sentDraftDiff,packable,orderHeld,reportHeld,reportDescription} from './model';
import {ReferenceOptions,ReportItemPicker} from './ReportItemPicker';
import {uploadPhoto} from './mediaUpload';
import {X} from 'lucide-react';
import {TrackerPublish,TrackerTitleField} from './TrackerControls';
import {SubmissionStatus} from './SubmissionStatus';
import {ReportAttachment} from './ReportAttachment';
import {ReportLinker} from './BuyerIssues';

export function MMUPage({db,onChanged,onOpen}:{db:Tables;onChanged:()=>Promise<void>;onOpen:(buyerId:string,entryId:string)=>void}){
 const [name,setName]=useState(''),[text,setText]=useState(''),[batchId,setBatchId]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const batches=db.MMU_Batches||[],batch=batchId||batches.at(-1)?.id,entries=(db.MMU_Buyers||[]).filter(e=>e.batch_id===batch);
 const create=async()=>{setBusy(true);setError('');try{const b=await api('/mmu/batches','POST',{name:name.trim()||'MMU '+date(new Date().toISOString()),buyers_text:text});await onChanged();setBatchId(b.id);setText('')}catch(e){setError((e as Error).message)}finally{setBusy(false)}};
 return <><details className="panel mmu-create" open={!batches.length}><summary>Create MMU buyer list</summary><div className="form-stack padded"><label>MMU name<input value={name} onChange={e=>setName(e.target.value)} placeholder="December MMU"/></label><label>Buyer names or usernames<textarea rows={5} value={text} onChange={e=>setText(e.target.value)} placeholder={'One buyer per line\n@username\nBuyer display name'}/></label><button className="primary small" disabled={busy||!text.trim()} onClick={create}>Create buyer table</button>{error&&<p role="alert" className="error-inline">{error}</p>}</div></details>
 <section className="panel"><div className="panel-heading"><h2>MMU packing list</h2><select aria-label="MMU batch" value={batch||''} onChange={e=>setBatchId(e.target.value)}><option value="">Select MMU</option>{batches.map(b=><option key={b.id} value={b.id}>{b.name}</option>)}</select></div><div className="table-scroll"><table><thead><tr><th>Buyer</th><th>Packing / message</th><th>Urgent / informed</th><th>Action</th></tr></thead><tbody>{entries.map(e=>{const buyer=(db.Buyers||[]).find(b=>b.id===e.buyer_id),reports=(db.Discrepancies||[]).filter(r=>r.buyer_id===e.buyer_id&&r.status==='open');return <tr key={e.id}><td>{buyer?<button className="text-link" onClick={()=>onOpen(buyer.id,e.id)}>{buyer.display_name} <small>@{buyer.username}</small></button>:e.input_name}</td><td><span className={'badge '+(e.status==='packed'?'received':'unreviewed')}>{e.status==='packed'?'Packed':e.status==='unmatched'?'Match buyer':'To pack'}</span><small>{(e.packed_selections||(e.status==='packed'?e.selections:[])||[]).reduce((n:number,s:Row)=>n+Math.max(0,s.quantity-(e.handed_over_quantities?.[s.item_id]||0)),0)} units still packed {e.packed_at?timestamp(e.packed_at):''}</small><small>{e.message_sent_at?'Message sent '+timestamp(e.message_sent_at):'Message not sent'}</small>{e.last_handover_at&&<small>Handover {timestamp(e.last_handover_at)}</small>}{sentDraftDiff(e)&&<small>Draft differs from sent message</small>}</td><td>{reports.length?`${reports.filter(r=>r.priority!=='informed').length} urgent · ${reports.filter(r=>r.priority==='informed').length} informed`:'—'}</td><td>{buyer?<button className="secondary small" onClick={()=>onOpen(buyer.id,e.id)}>{e.status==='packed'?'View packed':'Pack for MMU'}</button>:<select aria-label={'Match buyer '+e.input_name} defaultValue="" onChange={async event=>{try{await api('/mmu/entries/'+e.id+'/match','POST',{buyer_id:event.target.value});await onChanged()}catch(err){setError((err as Error).message)}}}><option value="">Choose existing buyer</option>{(db.Buyers||[]).map(b=><option key={b.id} value={b.id}>{b.display_name} @{b.username}</option>)}</select>}</td></tr>})}</tbody></table></div>{!entries.length&&<p className="padded muted">Create a roster from your buyer names to start packing.</p>}{error&&batches.length>0&&<p role="alert" className="error-inline padded">{error}</p>}</section></>
}

export function ReportPhoto({id}:{id:string}){
 const [url,setUrl]=useState(''),[failed,setFailed]=useState(false),[preview,setPreview]=useState(false);
 const dialog=useRef<HTMLDialogElement>(null);
 useEffect(()=>{
  let alive=true;
  const load=()=>api('/media/'+id+'/url').then(r=>{if(alive){setUrl(r.url);setFailed(false)}}).catch(()=>{if(alive)setFailed(true)});
  void load();
  return()=>{alive=false};
 },[id]);
 const open=async()=>{
  setPreview(true);
  dialog.current?.showModal();
  // Signed Cloudinary URLs expire, so request a fresh one when the preview opens.
  try{setUrl((await api('/media/'+id+'/url')).url);setFailed(false)}catch{setFailed(true)}
 };
 return <>
  <button type="button" className="report-photo-button" aria-label="Preview missing item reference photo" onClick={()=>void open()}>
   {url&&!failed?<img src={url} className="report-photo" alt="Missing item reference" onError={()=>setFailed(true)}/>:<span>View reference photo</span>}
  </button>
  <dialog ref={dialog} className="report-photo-dialog" aria-label="Missing item reference photo" onClose={()=>setPreview(false)} onClick={event=>{event.preventDefault();if(event.target===event.currentTarget)dialog.current?.close()}}>
   <div className="report-photo-preview">
    <button type="button" className="icon-button" aria-label="Close photo" onClick={()=>dialog.current?.close()}><X size={20}/></button>
    {preview&&(failed?<p role="alert">Could not load the reference photo. Close and try again.</p>:url?<img src={url} alt="Missing item reference" onError={()=>setFailed(true)}/>:<p role="status">Loading photo…</p>)}
   </div>
  </dialog>
 </>;
}

export function MissingReports({buyerId,db,onChanged,compact=false}:{buyerId:string;db:Tables;onChanged:()=>Promise<void>;compact?:boolean}){
 const [selectedItems,setSelectedItems]=useState<string[]>([]),[reference,setReference]=useState(''),[description,setDescription]=useState(''),[qty,setQty]=useState(1),[priority,setPriority]=useState('urgent'),[file,setFile]=useState<File|null>(null),[existingImage,setExistingImage]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[open,setOpen]=useState(false),[added,setAdded]=useState(false);
 const own=(db.Items||[]).filter(i=>i.buyer_id===buyerId),reports=(db.Discrepancies||[]).filter(r=>r.buyer_id===buyerId);
 const panelRef=useRef<HTMLElement>(null);
 useEffect(()=>{const openReport=(event:Event)=>{const details=(event as CustomEvent).detail;if(details.buyerId===buyerId){setSelectedItems(details.itemId?[details.itemId]:[]);setOpen(true);setAdded(false);setError('');setTimeout(()=>panelRef.current?.scrollIntoView({block:'start'}),0)}};window.addEventListener('oshikatsu:missing-report',openReport);return()=>window.removeEventListener('oshikatsu:missing-report',openReport)},[buyerId]);
 const [progress,setProgress]=useState('');
 const [trackerTitle,setTrackerTitle]=useState('Missing item');
 const save=async()=>{if(busy)return;setBusy(true);setError('');try{const images=file?[await uploadPhoto(file,setProgress)]:existingImage?[existingImage]:[];setProgress('Saving missing report…');await api('/buyers/'+buyerId+'/missing-reports','POST',{item_ids:selectedItems,reference,description,quantity:qty,priority,image_ids:images,tracker_title:trackerTitle});setAdded(true);setTrackerTitle('Missing item');setDescription('');setReference('');setSelectedItems([]);setFile(null);setExistingImage('');await onChanged().catch(()=>setError('Report saved. Reload the page to refresh the report list.'))}catch(e){setError((e as Error).message)}finally{setProgress('');setBusy(false)}};
 const update=async(id:string,body:unknown)=>{try{await api('/missing-reports/'+id,'PATCH',body);await onChanged()}catch(e){setError((e as Error).message)}};
 return <section ref={panelRef} className="panel missing-reports"><div className="panel-heading"><h2>Missing items & next-MMU notes</h2><div className="report-tabs" role="tablist" aria-label="Buyer missing reports"><button role="tab" aria-selected={!open} disabled={busy} onClick={()=>{setOpen(false);setAdded(false)}}>Reports</button><button role="tab" aria-selected={open} disabled={busy} onClick={()=>{setOpen(true);setAdded(false)}}>Add missing item</button></div></div>
 {busy&&!added&&<SubmissionStatus title="Saving…" detail={progress}/>}
 {added&&<SubmissionStatus done title="Added." detail="The report is saved for this buyer and the next MMU.">
  <button className="secondary" disabled={busy} onClick={()=>{setOpen(false);setAdded(false)}}>Back to reports</button>
  <button className="primary" disabled={busy} onClick={()=>{setAdded(false);setQty(1);setPriority('urgent');setError('')}}>Add another report</button>
 </SubmissionStatus>}
 {open&&!added&&<div className="report-form padded" hidden={busy}><label>Hashtag or order name<input list={'buyer-references-'+buyerId} value={reference} onChange={e=>setReference(e.target.value)} placeholder="Optional: vinth, #vinth or order name"/></label><ReferenceOptions db={db} buyerId={buyerId} id={'buyer-references-'+buyerId}/><ReportItemPicker db={db} buyerId={buyerId} reference={reference} selected={selectedItems} onChange={setSelectedItems}/><label>Missing item / notes<textarea value={description} onChange={e=>setDescription(e.target.value)} placeholder="What should be packed next time?"/></label><div className="report-form-row"><label>Quantity<input type="number" min="1" value={qty} onChange={e=>setQty(Number(e.target.value))}/></label><label>Flag<select value={priority} onChange={e=>setPriority(e.target.value)}><option value="urgent">Urgent to pack next MMU</option><option value="informed">Informed / follow up</option></select></label></div><TrackerTitleField title={trackerTitle} onChange={setTrackerTitle}/><ReportAttachment images={db.Images||[]} file={file} imageId={existingImage} busy={busy} onFile={setFile} onImage={setExistingImage}/><button className="primary small" disabled={busy||(!selectedItems.length&&!reference.trim()&&!description.trim())} onClick={save}>{busy?'Saving…':'Save missing report'}</button></div>}
 {error&&<p className="error-inline padded" role="alert">{error}</p>}
 <details className="report-history" open={!compact} hidden={busy||added}><summary>Reports & follow-up ({reports.length})</summary>{reports.map(r=><div className={'missing-note '+(r.status==='open'&&r.priority!=='informed'?'urgent':'')} key={r.id}><div><strong>{r.reference||own.find(i=>i.id===r.item_id)?.item_name||'Missing item'}</strong><p>{reportDescription(db,r)} · {r.missing_quantity||1} qty</p><small>{r.status==='open'?(r.priority==='informed'?'Informed':'Urgent for next MMU'):r.status==='packed'?'Packed for MMU':r.status}</small>{r.report_source==='buyer_tracker_submission'&&<p className="muted">Buyer submission · unverified</p>}<ReportLinker row={r} db={db} onChanged={onChanged}/><TrackerPublish row={r} kind="missing" onChanged={onChanged}/></div><div className="report-images">{(db.Image_Links||[]).filter(l=>l.entity_type==='Discrepancies'&&l.entity_id===r.id).map(l=><ReportPhoto key={l.id} id={l.image_id}/>)}</div><div className="button-row">{r.status==='open'?<><button className="text-link" onClick={()=>update(r.id,{priority:r.priority!=='informed'?'informed':'urgent'})}>{r.priority!=='informed'?'Mark informed':'Mark urgent'}</button><button className="text-link" onClick={()=>update(r.id,{status:'resolved'})}>Resolve note</button></>:<button className="text-link" onClick={()=>update(r.id,{status:'open',priority:'urgent'})}>Reopen as urgent</button>}</div></div>)}{!reports.length&&<p className="padded muted">No missing-item reports.</p>}</details></section>
}

export {PackForMMU} from './PackForMMU';
