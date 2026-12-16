import React,{useEffect,useRef,useState} from 'react';
import {Clipboard,ExternalLink,Plus,X} from 'lucide-react';
import {api} from './model';

export const packingStages={
 not_packing:'Not packing',not_started:'Not started',in_progress:'In progress',
 find_vinny:'Find Vinny',found_items:'Found items',packed:'Packed',
};
export type PackingStage=keyof typeof packingStages;
export const refundReasons={cannot_find:'Cannot find',unsecured:'Unsecured',other:'Other'};
export type RefundReason=keyof typeof refundReasons;
export const refundWorkflow={none:'None',vinny_to_check:'Vinny to check',passed:'Passed',on_hold:'On hold',done:'Done'};
export type RefundWorkflow=keyof typeof refundWorkflow;
export type RefundGroup='urgent'|'vinny_to_check'|'other';
export type RefundRow={
 id:string;revision:number;description:string;reference:string;order_name?:string;status:string;quantity:number;currency:string;
 amount?:number;order_cost?:{amount:string;currency:string;rate:string|null};reason?:string;notes?:string;original_amount?:string;original_currency?:string;rate?:string;
 editable?:boolean;in_overview:boolean;legacy:boolean;confirmed_amount?:number;deletable:boolean;packing_origin:boolean;workflow:RefundWorkflow;urgent:boolean;group:RefundGroup;item_ids:string[];buyer_bill_id?:string;
};
const sgd=(amount:number)=>new Intl.NumberFormat('en-SG',{style:'currency',currency:'SGD'}).format(amount);
const errors=(error:unknown)=>error instanceof Error?error.message:String(error);
const dateLabel=(value:string)=>new Intl.DateTimeFormat('en-SG',{day:'numeric',month:'short',year:'numeric',timeZone:'Asia/Singapore'}).format(new Date(value+'T00:00:00+08:00'));

export function WorkspaceModal({title,onClose,children}:{title:string;onClose:()=>void;children:React.ReactNode}){
 const dialog=useRef<HTMLDialogElement>(null);
 useEffect(()=>{dialog.current?.showModal()},[]);
 return <dialog className="pw-modal" ref={dialog} aria-label={title} onCancel={event=>{event.preventDefault();onClose()}}>
  <div className="pw-section-head"><h2>{title}</h2><button type="button" className="pw-icon" aria-label="Close" onClick={onClose}><X size={18}/></button></div>
  <div className="pw-modal-body">{children}</div>
 </dialog>;
}

type Roster={date:string;entries:{id:string;handle:string;buyer_id:string|null;name:string|null;status:PackingStage}[]};
export function MmuQueue({onOpen}:{onOpen:(buyer:{id:string;display_name:string;username:string})=>void}){
 const [data,setData]=useState<Roster|null>(null),[edit,setEdit]=useState(false),[text,setText]=useState(''),[busy,setBusy]=useState(false),[notice,setNotice]=useState(''),[error,setError]=useState('');
 const refresh=async()=>setData(await api('/packing-workspace/mmu'));
 useEffect(()=>{refresh().catch(error=>setError(errors(error)))},[]);
 return <section className="pw-card" aria-label="Saturday MMU queue">
  <div className="pw-section-head"><h2>{data?dateLabel(data.date)+' MMU':'Saturday MMU'}</h2><div className="pw-actions">
   <button className="pw-button" disabled={!data} onClick={()=>{setError('');setEdit(true)}}><Plus size={16}/> Add usernames</button>
   <button className="pw-button" disabled={!data?.entries.length} onClick={async()=>{
    try{await navigator.clipboard.writeText(data!.entries.map(row=>row.handle).join('\n'));setNotice('MMU list copied.')}catch(e){setError(errors(e))}
   }}><Clipboard size={16}/> Copy list</button>
  </div></div>
  {data?.entries.map(row=><button type="button" className="pw-buyer" key={row.id} disabled={!row.buyer_id} onClick={()=>{
   if(row.buyer_id)onOpen({id:row.buyer_id,display_name:row.name||row.handle,username:row.handle.slice(1)});
  }}><span className="pw-avatar">{row.handle.slice(1,3).toUpperCase()}</span><span><strong>{row.name||row.handle}</strong><small>{row.name?row.handle+' · ':''}{row.buyer_id?packingStages[row.status]:'Buyer not matched'}</small></span></button>)}
  {data&&!data.entries.length&&<p className="pw-state">No buyers queued for this MMU.</p>}
  {notice&&<p className="pw-state" role="status">{notice}</p>}
  {!edit&&error&&<p className="pw-error" role="alert">{error}</p>}
  {edit&&<WorkspaceModal title="Add usernames to MMU" onClose={()=>{if(!busy)setEdit(false)}}>
   <form className="pw-stack" onSubmit={async event=>{
    event.preventDefault();setError('');setBusy(true);
    try{const result=await api('/packing-workspace/mmu','POST',{text});await refresh();setNotice(result.added+' added to the MMU.');setEdit(false);setText('')}
    catch(e){setError(errors(e))}finally{setBusy(false)}
   }}>
    <label>Paste usernames<textarea placeholder={'Missing items\n@buyer_one\n@buyer_two'} rows={8} required value={text} onChange={event=>setText(event.target.value)}/></label>
    <p className="pw-helper">Only lines with an @username are added. The list keeps your order.</p>
    <button type="submit" className="pw-primary" disabled={busy}>{busy?'Adding…':'Add to MMU'}</button>
    {error&&<p className="pw-error" role="alert">{error}</p>}
   </form>
  </WorkspaceModal>}
 </section>;
}

export function DrivePicture({url}:{url:string}){
 const [broken,setBroken]=useState(false);
 const parsed=new URL(url);
 const id=parsed.searchParams.get('id')||parsed.pathname.match(/\/file\/d\/([\w-]+)/)?.[1];
 return <div className="pw-drive-picture">
  {id&&!broken&&<img src={'/api/packing-workspace/drive-photo/'+encodeURIComponent(id)} alt="Item photo" loading="lazy" referrerPolicy="no-referrer" onError={()=>setBroken(true)}/>}
  <a className="pw-link" href={url} target="_blank" rel="noreferrer">Open Drive photo <ExternalLink size={13}/></a>
 </div>;
}

export function Refunds({buyerId,rows,onChanged}:{buyerId:string;rows:RefundRow[];onChanged:()=>Promise<void>}){
 const [busy,setBusy]=useState(''),[error,setError]=useState('');
 const requests=useRef(new Map<string,string>());
 const [selected,setSelected]=useState<string[]>([]);
 const endpoint='/packing-workspace/buyers/'+encodeURIComponent(buyerId)+'/refunds';
 const open=rows.filter(row=>row.in_overview);
 const canComplete=(row:RefundRow)=>row.editable||row.workflow!=='done';
 const eligible=open.filter(row=>canComplete(row)&&row.workflow!=='on_hold');
 const chosen=eligible.filter(row=>selected.includes(row.id));
 const groups=new Map<string,RefundRow[]>();
 for(const row of open){
  const name=row.reference||row.order_name||'Manual items';
  groups.set(name,[...(groups.get(name)||[]),row]);
 }
 const runAction=async(action:()=>Promise<void>)=>{
  if(busy)return;
  setBusy('Saving…');setError('');
  try{await action();await onChanged()}
  catch(reason){setError(errors(reason))}
  finally{setBusy('')}
 };
 const complete=(items:RefundRow[])=>{
  if(!window.confirm('Mark '+items.length+' selected '+(items.length===1?'refund':'refunds')+' done? Open refund payments will be recorded as paid.'))return;
  void runAction(async()=>{
   await api(endpoint+'/complete','POST',{lines:items.map(({id,revision})=>({id,revision}))});
   setSelected(previous=>previous.filter(id=>!items.some(item=>item.id===id)));
  });
 };
 const setItemStatus=(row:RefundRow,workflow:RefundWorkflow)=>{
  if(workflow==='done'){complete([row]);return}
  void runAction(async()=>{
   const key=row.id+':'+row.revision+':'+workflow;
   const requestId=requests.current.get(key)||crypto.randomUUID();
   requests.current.set(key,requestId);
   await api(endpoint,'PUT',{request_id:requestId,lines:[{id:row.id,revision:row.revision,workflow}]});
   requests.current.delete(key);
   if(workflow==='on_hold')setSelected(previous=>previous.filter(id=>id!==row.id));
  });
 };
 const remove=(row:RefundRow)=>{
  if(!window.confirm('Delete this refund request? Any units reserved for it will return to Pending.'))return;
  void runAction(async()=>{
   const key=row.id+':'+row.revision;
   const requestId=requests.current.get(key)||crypto.randomUUID();
   requests.current.set(key,requestId);
   await api(endpoint,'PUT',{request_id:requestId,lines:[{id:row.id,revision:row.revision,delete:true}]});
   requests.current.delete(key);
  });
 };
 return <div className="pw-refund-items">
  {!open.length&&<p className="pw-state">No open refunds.</p>}
  {!!eligible.length&&<div className="pw-actions pw-refund-bulk">
   <label><input type="checkbox" checked={chosen.length===eligible.length} disabled={!!busy}
    onChange={event=>setSelected(event.target.checked?eligible.map(row=>row.id):[])}/> Select all</label>
   <button className="pw-primary" disabled={!!busy||!chosen.length} onClick={()=>complete(chosen)}>
    Mark selected done{chosen.length?' ('+chosen.length+')':''}</button>
  </div>}
  {busy&&<p className="pw-state" role="status">{busy}</p>}
  {[...groups].map(([name,entries])=><section key={name} className="pw-refund-overview-list" aria-label={name}>
   <h3>{name}</h3>
   <div className="pw-refund-overview-columns pw-refund-overview-head" aria-hidden="true"><span/><span>Item</span><span>Qty</span><span>Cost</span><span>Reason</span></div>
   {entries.map(row=><article key={row.id}>
    <div className="pw-refund-overview-columns">
     <input type="checkbox" aria-label={'Select '+(row.description||'refund')} disabled={!!busy||!eligible.includes(row)}
      checked={selected.includes(row.id)} onChange={event=>setSelected(previous=>event.target.checked?[...previous,row.id]:previous.filter(id=>id!==row.id))}/>
     <strong>{row.description||'Refund'}</strong><span>{row.quantity}</span>
     <small>{typeof row.amount==='number'?new Intl.NumberFormat('en-SG',{style:'currency',currency:row.currency}).format(row.amount):'Amount pending'}</small>
     <small>{row.reason?(refundReasons[row.reason as RefundReason]||row.reason):'—'}</small>
    </div>
    <div className="pw-refund-item-controls">
     {canComplete(row)&&<select className="pw-refund-status" aria-label={'Refund status for '+(row.description||'item')}
      value={row.workflow} disabled={!!busy} onChange={event=>setItemStatus(row,event.target.value as RefundWorkflow)}>
      {Object.entries(refundWorkflow).map(([value,label])=>
       <option key={value} value={value}>{value==='done'?'Refunded':label}</option>)}
     </select>}
     <details className="pw-refund-line-details">
      <summary>Details{row.urgent?' · Urgent':''}</summary>
      {row.original_currency&&row.original_currency!==row.currency&&<p>{row.original_amount} {row.original_currency}</p>}
      {row.notes&&<p>{row.notes}</p>}
      <div className="pw-actions">
       {row.deletable&&<button className="pw-button" disabled={!!busy} onClick={()=>remove(row)}>Delete refund</button>}
       {row.editable&&<button className="pw-button" disabled={!!busy} onClick={()=>void runAction(
        ()=>api(endpoint+'/'+encodeURIComponent(row.id),'PATCH',{status:'missing_item'}))}>Move to missing items</button>}
      </div>
     </details>
    </div>
   </article>)}
  </section>)}
  {error&&<p className="pw-error" role="alert">{error}</p>}
 </div>;
}

const buyerRefundFlags={none:'No flag',to_go_through:'To go through',confirmed:'Confirmed'};
type BuyerRefundFlag=keyof typeof buyerRefundFlags;
export type RefundOverviewBuyer={id:string;display_name:string;username:string;count?:number;refund_total?:number|null;
 refund_amounts_pending?:number;refund_group?:RefundGroup;review_count?:number;refund_review_flag?:BuyerRefundFlag;refund_review_note?:string};

export function OtherRefundBuyers({buyers,onOpen,onChanged,onMoved,loading}:{
 buyers:RefundOverviewBuyer[];onOpen:(buyer:RefundOverviewBuyer)=>void;onChanged:()=>void;
 onMoved:(message:string)=>void;loading:boolean;
}){
 const [selected,setSelected]=useState<string[]>([]),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const saving=useRef(false);
 const eligible=buyers.filter(buyer=>!!buyer.review_count).map(buyer=>buyer.id);
 const chosen=eligible.filter(id=>selected.includes(id));
 const move=async()=>{
  if(saving.current||!chosen.length)return;
  saving.current=true;setBusy(true);setError('');
  try{
   const result=await api('/packing-workspace/refunds/vinny-to-check','POST',{buyer_ids:chosen});
   setSelected([]);
   onMoved(result.lines?('Moved '+result.lines+' refund '+(result.lines===1?'line':'lines')+' for '+result.buyers+
    ' '+(result.buyers===1?'buyer':'buyers')+' to Vinny to check.'):'No unreviewed refunds to move.');
  }catch(reason){setError(errors(reason))}
  finally{saving.current=false;setBusy(false)}
 };
 return <details className="pw-refund-group">
  <summary>Other refunds</summary>
  {!!eligible.length&&<div className="pw-actions pw-refund-bulk">
   <label><input type="checkbox" checked={chosen.length===eligible.length} disabled={busy||loading}
    onChange={event=>setSelected(event.target.checked?eligible:[])}/> Select all buyers on this page</label>
   <button className="pw-primary" disabled={!chosen.length||busy||loading} onClick={()=>void move()}>
    {busy?'Moving…':'Move to Vinny to check'+(chosen.length?' ('+chosen.length+')':'')}
   </button>
  </div>}
  {error&&<p role="alert" className="pw-error">{error}</p>}
  {buyers.map(buyer=><div className="pw-other-refund-buyer" key={buyer.id}>
   {buyer.review_count?<input type="checkbox" aria-label={'Select '+(buyer.display_name||buyer.username)+' for Vinny to check'}
    checked={selected.includes(buyer.id)} disabled={busy||loading} onChange={event=>
     setSelected(previous=>event.target.checked?[...previous,buyer.id]:previous.filter(id=>id!==buyer.id))}/>:<span/>}
   <RefundBuyerRow buyer={buyer} onOpen={()=>onOpen(buyer)} onChanged={onChanged}/>
  </div>)}
 </details>;
}

export function RefundBuyerRow({buyer,onOpen,onChanged}:{buyer:RefundOverviewBuyer;onOpen:()=>void;onChanged:()=>void}){
 const [rows,setRows]=useState<RefundRow[]|null>(null),[error,setError]=useState('');
 const [flag,setFlag]=useState<BuyerRefundFlag>(buyer.refund_review_flag||'none'),[flagBusy,setFlagBusy]=useState(false);
 const [flagError,setFlagError]=useState('');
 useEffect(()=>setFlag(buyer.refund_review_flag||'none'),[buyer.refund_review_flag]);
 const saveFlag=async(next:BuyerRefundFlag)=>{
  setFlagBusy(true);setFlagError('');
  try{
   const result=await api('/packing-workspace/buyers/'+encodeURIComponent(buyer.id)+'/refund-review-flag','PUT',{flag:next});
   setFlag(result.flag);
   onChanged();
  }catch(reason){setFlagError(errors(reason))}
  finally{setFlagBusy(false)}
 };
 const [note,setNote]=useState(buyer.refund_review_note||''),[noteDraft,setNoteDraft]=useState<string|null>(null);
 const [noteBusy,setNoteBusy]=useState(false),[noteError,setNoteError]=useState('');
 useEffect(()=>setNote(buyer.refund_review_note||''),[buyer.refund_review_note]);
 const openNote=()=>{setNoteError('');setNoteDraft(note)};
 const saveNote=async(event:React.FormEvent)=>{
  event.preventDefault();
  if(noteDraft===null||noteBusy)return;
  setNoteBusy(true);setNoteError('');
  try{
   const result=await api('/packing-workspace/buyers/'+encodeURIComponent(buyer.id)+'/refund-review-note','PUT',{note:noteDraft});
   setNote(result.note);setNoteDraft(null);onChanged();
  }catch(reason){setNoteError(errors(reason))}
  finally{setNoteBusy(false)}
 };
 const count=buyer.count||0;
 const pending=buyer.refund_amounts_pending||0;
 const total=buyer.refund_total;
 const amountLabel=total==null?(pending?'Amount pending':'No SGD total'):sgd(total)+(pending?' + amounts pending':'');
 const refresh=async()=>{
  try{setRows((await api('/packing-workspace/buyers/'+encodeURIComponent(buyer.id)+'/refunds')).refunds)}
  catch(e){setError(errors(e))}
 };
 return <div className="pw-refund-card">
 <details className="pw-refund-row" onToggle={event=>{if(event.currentTarget.open&&!rows)void refresh()}}>
  <summary>
   <span className="pw-refund-buyer-name"><strong>{buyer.display_name||buyer.username}</strong>
   </span>
   <span className="pw-refund-buyer-total">{count} {count===1?'item':'items'} · {amountLabel}</span>
   {(flag!=='none'||note)&&<button type="button" className={'pw-buyer-refund-flag '+flag} onClick={event=>{
    event.preventDefault();event.stopPropagation();openNote();
   }} aria-label={buyerRefundFlags[flag]+' · Edit refund note for '+(buyer.display_name||buyer.username)}>
    <span>{flag==='none'?'Note':buyerRefundFlags[flag]}</span>
    {note&&<span className="pw-refund-note-preview">{': '+note}</span>}
   </button>}
  </summary>
  <div className="pw-refund-buyer-settings">
   <select aria-label="Buyer review flag" value={flag} disabled={flagBusy} onChange={event=>void saveFlag(event.target.value as BuyerRefundFlag)}>
    {(Object.entries(buyerRefundFlags)).map(([value,label])=><option key={value} value={value}>{label}</option>)}
   </select>
   {flag==='none'&&!note&&<button type="button" className="pw-button" onClick={openNote}>Add refund note</button>}
   {flagError&&<p className="pw-error" role="alert">{flagError}</p>}
  </div>
  {rows?<Refunds buyerId={buyer.id} rows={rows.filter(row=>row.group===buyer.refund_group)} onChanged={async()=>{await refresh();onChanged()}}/>:
   <p className={error?'pw-error':'pw-state'} role={error?'alert':'status'}>{error||'Loading refunds…'}</p>}
  <button className="pw-back pw-refund-link" onClick={onOpen}>Open buyer</button>
 </details>
 {noteDraft!==null&&<WorkspaceModal title={'Refund note for '+(buyer.display_name||buyer.username)} onClose={()=>{if(!noteBusy)setNoteDraft(null)}}>
  <form className="pw-stack" onSubmit={saveNote}>
   <label>Refund note<textarea value={noteDraft} rows={4} maxLength={2000} disabled={noteBusy} onChange={event=>setNoteDraft(event.target.value)}/></label>
   <button className="pw-primary" disabled={noteBusy}>{noteBusy?'Saving…':'Save note'}</button>
   {noteError&&<p className="pw-error" role="alert">{noteError}</p>}
  </form>
 </WorkspaceModal>}
 </div>;
}
