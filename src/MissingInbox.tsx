import {TrackerTitleField} from './TrackerControls';
import React,{useState} from 'react';
import {api,Row,Tables,usernameMatches} from './model';
import {SubmissionStatus} from './SubmissionStatus';
import {uploadPhoto} from './mediaUpload';
import {ReportAttachment} from './ReportAttachment';
import {ReferenceOptions,ReportItemPicker} from './ReportItemPicker';

export function MissingInbox({db,onChanged,onVisit,onBack,backLabel='Go back to buyers',initialBuyerId,onAdded}:{db:Tables;onChanged:()=>Promise<void>;onVisit:(id:string)=>void;onBack:()=>void;backLabel?:string;initialBuyerId?:string;onAdded?:()=>void}){
 const [username,setUsername]=useState(db.Buyers?.find(b=>b.id===initialBuyerId)?.username||''),[buyerId,setBuyerId]=useState(initialBuyerId||''),[reference,setReference]=useState(''),[description,setDescription]=useState(''),[priority,setPriority]=useState('urgent'),[qty,setQty]=useState(1),[file,setFile]=useState<File|null>(null),[image,setImage]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[saved,setSaved]=useState<Row|null>(null),[step,setStep]=useState<'username'|'report'>(initialBuyerId?'report':'username'),[selected,setSelected]=useState<string[]>([]);
 const matches=usernameMatches(db,username),buyer=matches.find(b=>b.id===buyerId)||(matches.length===1?matches[0]:undefined);
 const [progress,setProgress]=useState('');
 const [trackerTitle,setTrackerTitle]=useState(initialBuyerId?'':'Missing item');
 const save=async()=>{if(busy)return;setBusy(true);setError('');try{const image_ids=file?[await uploadPhoto(file,setProgress)]:image?[image]:[];setProgress('Saving missing report…');const result=await api('/missing-inbox','POST',{username:username.trim(),buyer_id:buyer?.id||null,reference,description,quantity:qty,priority,image_ids,item_ids:selected,tracker_title:trackerTitle});setSaved(result);await onChanged().then(()=>onAdded?.()).catch(()=>setError('Report saved. Reload the page to refresh the buyer list.'))}catch(e){setError((e as Error).message)}finally{setProgress('');setBusy(false)}};
 if(saved)return <div className="panel inbox-success">
  <SubmissionStatus done title="Added" detail={<>{saved.reports?.length>1?`${saved.reports.length} missing-item reports saved`:'Missing report saved'} for @{saved.buyer.username}.{saved.created?' Buyer registered as Not imported.':''}</>}>
   <button className="primary" disabled={busy} onClick={()=>onVisit(saved.buyer.id)}>Visit buyer · Order handling</button>
   <button className="secondary" disabled={busy} onClick={()=>{setSaved(null);setStep('username');setTrackerTitle('Missing item');setUsername('');setBuyerId('');setDescription('');setReference('');setFile(null);setImage('');setSelected([]);setQty(1);setPriority('urgent');setError('')}}>Add another report</button>
   <button className="text-link" disabled={busy} onClick={onBack}>{backLabel}</button>
  </SubmissionStatus>
  {error&&<p className="error-inline padded" role="alert">{error}</p>}
 </div>;
 if(step==='username')return <section className="panel missing-username-step"><div className="panel-heading"><h2>Who is reporting a missing item?</h2></div><form className="inbox-form padded" onSubmit={e=>{e.preventDefault();setError('');setStep('report')}}><label>Username without @<input autoComplete="off" autoCapitalize="none" spellCheck={false} list="report-buyer-usernames" pattern="@?[A-Za-z0-9_.]{3,64}" value={username} onChange={e=>{setUsername(e.target.value);setBuyerId('');setReference('');setSelected([])}} placeholder="Telegram username" required/></label><datalist id="report-buyer-usernames">{(db.Buyers||[]).map(b=><option key={b.id} value={b.username}>{b.display_name}</option>)}</datalist>
 {username.trim()&&<p className="lookup-result">{buyer?`Existing buyer: ${buyer.display_name} (@${buyer.username})`:matches.length>1?'More than one buyer matches. Choose the correct account.':'New buyer · will be registered as Not imported after you submit the report'}</p>}
 {matches.length>1&&<label>Choose matching buyer<select value={buyerId} onChange={e=>setBuyerId(e.target.value)} required><option value="">Choose buyer</option>{matches.map(b=><option key={b.id} value={b.id}>{b.display_name} @{b.username}</option>)}</select></label>}
 <button className="primary" disabled={!username.trim()||(matches.length>1&&!buyer)}>Continue to report</button></form></section>;
 return <section className="panel missing-report-step">{busy&&<SubmissionStatus title="Saving…" detail={progress}/>}<div hidden={busy}><div className="panel-heading"><h2>Report for @{buyer?.username||username.replace(/^@/,'')}</h2>{!initialBuyerId&&<button type="button" className="text-link" disabled={busy} onClick={()=>setStep('username')}>Change username</button>}</div><form className="inbox-form padded" onSubmit={e=>{e.preventDefault();save()}}>
 <label>Hashtag or order name (optional)<input list="inbox-reference-options" value={reference} onChange={e=>setReference(e.target.value)} placeholder="#CF23, CF23 or leave empty"/></label><ReferenceOptions db={db} buyerId={buyer?.id} id="inbox-reference-options"/>
 <label>Description<textarea value={description} onChange={e=>setDescription(e.target.value)} placeholder="What did the buyer say is missing? You can leave this blank if you select the items below." rows={4} required={!selected.length}/></label>
 <TrackerTitleField title={trackerTitle} onChange={setTrackerTitle}/>
 <ReportAttachment images={db.Images||[]} file={file} imageId={image} busy={busy} onFile={setFile} onImage={setImage}/>
 {buyer&&<ReportItemPicker key={buyer.id} db={db} buyerId={buyer.id} reference={reference} selected={selected} onChange={setSelected}/>}
 <details className="report-extra"><summary>Quantity and urgency</summary><div className="report-form-row"><label>{selected.length>1?'Quantity per selected item':'Quantity'}<input type="number" value={qty} min="1" step="1" onChange={e=>setQty(Number(e.target.value))}/></label><label>Flag<select value={priority} onChange={e=>setPriority(e.target.value)}><option value="urgent">Urgent for next MMU</option><option value="informed">Informed / follow up</option></select></label></div></details>
 {selected.length>0&&<p className="report-selected-note">{selected.length} item(s) selected. Each item will be saved under its own order or hashtag.</p>}
 {error&&<p className="error-inline" role="alert">{error}</p>}<button className="primary" disabled={busy||(!description.trim()&&!selected.length)||(matches.length>1&&!buyer)}>{busy?'Saving…':'Add missing report'}</button></form></div></section>
}
