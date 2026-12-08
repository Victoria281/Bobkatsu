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
export const refundWorkflow={none:'None',vinny_to_check:'Vinny to check',done:'Done'};
export type RefundWorkflow=keyof typeof refundWorkflow;
export type RefundGroup='urgent'|'vinny_to_check'|'other';
export type RefundRow={
 id:string;revision:number;description:string;reference:string;status:string;quantity:number;currency:string;
 amount?:number;reason?:string;notes?:string;original_amount?:string;original_currency?:string;rate?:string;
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
 const endpoint='/packing-workspace/buyers/'+encodeURIComponent(buyerId)+'/refunds';
 const open=rows.filter(row=>row.in_overview);
 const runAction=async(row:RefundRow,action:'settled'|'missing_item'|'delete'|'done')=>{
  if(busy)return;
  if(action==='delete'&&!window.confirm('Delete this refund request? Any units reserved for it will return to Pending.'))return;
  if(action==='settled'&&!window.confirm('Mark this refund as paid?'))return;
  setBusy(row.id);setError('');
  try{
   if(action==='delete'||action==='done'){
    const key=row.id+':'+row.revision+':'+action;
    const requestId=requests.current.get(key)||crypto.randomUUID();
    requests.current.set(key,requestId);
    await api(endpoint,'PUT',{request_id:requestId,lines:[{id:row.id,revision:row.revision,
     ...(action==='delete'?{delete:true}:{workflow:'done'})}]});
    requests.current.delete(key);
   }else await api(endpoint+'/'+encodeURIComponent(row.id),'PATCH',{status:action});
   await onChanged();
  }catch(reason){setError(errors(reason))}
  finally{setBusy('')}
 };
 return <div className="pw-refund-items">
  {!open.length&&<p className="pw-state">No open refunds.</p>}
  {open.map(row=><article key={row.id}>
   <strong>{row.description||'Refund'}</strong> <small>{row.reference||'Refund'} · Qty {row.quantity} · {typeof row.amount==='number'?new Intl.NumberFormat('en-SG',{style:'currency',currency:row.currency}).format(row.amount):'Amount pending'}</small>
   {row.workflow!=='none'&&<p>{refundWorkflow[row.workflow]}</p>}
   {row.urgent&&<p>Urgent</p>}
   {row.original_currency&&row.original_currency!==row.currency&&<p>{row.original_amount} {row.original_currency}</p>}
   {row.reason&&<p>{refundReasons[row.reason as RefundReason]||row.reason}</p>}
   {row.notes&&<p>{row.notes}</p>}
   <div className="pw-actions">
    {(row.editable||row.workflow!=='done')&&<button className="pw-primary" disabled={!!busy}
     onClick={()=>void runAction(row,row.editable?'settled':'done')}>Refund done</button>}
    {row.deletable&&<button className="pw-button" disabled={!!busy}
     onClick={()=>void runAction(row,'delete')}>Delete refund</button>}
    {row.editable&&<button className="pw-button" disabled={!!busy}
     onClick={()=>void runAction(row,'missing_item')}>Move to missing items</button>}
    {busy===row.id&&<small role="status">Saving…</small>}
   </div>
  </article>)}
  {error&&<p className="pw-error" role="alert">{error}</p>}
 </div>;
}

export function RefundBuyerRow({buyer,onOpen,onChanged}:{buyer:{id:string;display_name:string;username:string;count?:number;refund_total?:number|null;refund_amounts_pending?:number;refund_group?:RefundGroup};onOpen:()=>void;onChanged:()=>void}){
 const [rows,setRows]=useState<RefundRow[]|null>(null),[error,setError]=useState('');
 const count=buyer.count||0;
 const pending=buyer.refund_amounts_pending||0;
 const total=buyer.refund_total;
 const amountLabel=total==null?(pending?'Amount pending':'No SGD total'):sgd(total)+(pending?' + amounts pending':'');
 const refresh=async()=>{
  try{setRows((await api('/packing-workspace/buyers/'+encodeURIComponent(buyer.id)+'/refunds')).refunds)}
  catch(e){setError(errors(e))}
 };
 return <details className="pw-refund-row" onToggle={event=>{if(event.currentTarget.open&&!rows)void refresh()}}>
  <summary><strong>{buyer.display_name||buyer.username}</strong><span>{count} {count===1?'item':'items'} · {amountLabel}</span></summary>
  {rows?<Refunds buyerId={buyer.id} rows={rows.filter(row=>row.group===buyer.refund_group)} onChanged={async()=>{await refresh();onChanged()}}/>:
   <p className={error?'pw-error':'pw-state'} role={error?'alert':'status'}>{error||'Loading refunds…'}</p>}
  <button className="pw-back pw-refund-link" onClick={onOpen}>Open buyer</button>
 </details>;
}
