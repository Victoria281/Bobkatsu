import {useEffect,useRef,useState} from 'react';
import {Plus,Search} from 'lucide-react';
import {api} from './model';
import {BillingReview} from './BillingReview';
import {WorkspaceModal} from './PackingExtras';

type RefundItem={id:string;name:string;variation:string;quantity:number;pack_quantity:number;refund_pending_quantity:number;refund_queued:boolean};
type RefundOrder={id:string;name:string;items:RefundItem[]};
type Buyer={id:string;display_name:string;username:string;orders:RefundOrder[]};
type HashtagResults={buyers:Buyer[];total:number};
type Addition={buyerId:string;orderId:string;id:string;name:string;quantity:number;cost:string};

const errorText=(error:unknown)=>error instanceof Error?error.message:String(error);
const PAGE_SIZE=40;

export function HashtagRefunds(){
 const [query,setQuery]=useState(''),[hashtag,setHashtag]=useState(''),[offset,setOffset]=useState(0);
 const [result,setResult]=useState<HashtagResults|null>(null),[chosen,setChosen]=useState<Record<string,number>>({});
 const [addition,setAddition]=useState<Addition|null>(null);
 const [busy,setBusy]=useState(''),[notice,setNotice]=useState(''),[error,setError]=useState('');
 const active=useRef(false);
 const endpoint='/packing-workspace/hashtag-refunds';
 const search=(tag:string,start:number)=>new URLSearchParams({hashtag:tag,offset:String(start)});
 const refresh=async(tag:string,start:number)=>setResult(await api(endpoint+'?'+search(tag,start)));

 const run=async(label:string,action:()=>Promise<void>)=>{
  if(active.current)return;
  active.current=true;setBusy(label);setError('');setNotice('');
  try{await action()}catch(reason){setError(errorText(reason))}
  finally{active.current=false;setBusy('')}
 };
 const load=(tag:string,start:number)=>run('Loading buyers…',async()=>{
  await refresh(tag,start);
  setHashtag(tag);setOffset(start);setChosen({});
 });
 const selected=Object.entries(chosen);
 const quantities=new Map(result?.buyers.flatMap(buyer=>buyer.orders.flatMap(order=>
  order.items.map(item=>[item.id,item.pack_quantity] as const))));
 const canSend=selected.length>0&&selected.every(([id,qty])=>Number.isInteger(qty)&&qty>=1&&qty<=(quantities.get(id)??0));
 const submit=()=>run('Sending refunds…',async()=>{
  const result=await api(endpoint+'?'+search(hashtag,0),'POST',{lines:selected.map(([item_id,quantity])=>({item_id,quantity}))});
  setChosen({});
  setNotice(result.created+' sent for refund'+(result.already_queued?' · '+result.already_queued+' already queued':'')+'.');
  await refresh(hashtag,offset);
 });

 return <>
  <section className="pw-card pw-batch">
   <h1>Hashtag refunds</h1>
   <form className="pw-actions" onSubmit={event=>{event.preventDefault();if(query.trim())void load(query.trim(),0)}}>
    <label className="pw-search"><Search size={18}/><input aria-label="Refund hashtag" placeholder="#CF23" value={query}
     required maxLength={100} disabled={!!busy} onChange={event=>setQuery(event.target.value)}/></label>
    <button className="pw-primary" disabled={!!busy}>Find buyers</button>
   </form>
   {(busy||notice)&&<p role="status">{busy||notice}</p>}
   {!addition&&error&&<p className="pw-error" role="alert">{error}</p>}
  </section>
  {result&&<section className="pw-card pw-batch" aria-label="Hashtag buyers">
   <div className="pw-section-head"><h2>{hashtag.startsWith('#')?hashtag:'#'+hashtag} · {result.total} {result.total===1?'buyer':'buyers'}</h2></div>
   {!result.total&&<p className="pw-state">No buyers found for this hashtag.</p>}
   {result.buyers.map(buyer=><section className="pw-batch-buyer" key={buyer.id}>
    <h3>{buyer.display_name||buyer.username}{buyer.username&&<small> @{buyer.username}</small>}</h3>
    {buyer.orders.map(order=><div key={order.id}>
     <div className="pw-batch-order"><strong>{order.name}</strong>
      <button className="pw-button" disabled={!!busy} onClick={()=>{
       setError('');setAddition({buyerId:buyer.id,orderId:order.id,id:crypto.randomUUID(),name:'',quantity:1,cost:''});
      }} aria-label={'Add item for '+(buyer.display_name||buyer.username)+' in '+order.name}><Plus size={15}/> Add item</button>
     </div>
     {!order.items.length&&<p className="pw-helper">No imported items.</p>}
     {order.items.map(item=><div className="pw-batch-item" key={item.id}>
      <label><input type="checkbox" aria-label={'Select '+item.name+' for '+(buyer.display_name||buyer.username)}
       checked={item.id in chosen} disabled={!!busy||!item.pack_quantity||item.refund_queued} onChange={event=>{
        const next={...chosen};
        if(event.target.checked)next[item.id]=1;
        else delete next[item.id];
        setChosen(next);
       }}/>
       <span>{item.name} <small>{item.variation} · {item.quantity} ordered</small></span>
      </label>
      {item.refund_pending_quantity>0&&<small>Refund pending · {item.refund_pending_quantity}</small>}
      {item.id in chosen&&<label>Refund quantity <input type="number" min={1} max={item.pack_quantity}
       value={chosen[item.id]||''} disabled={!!busy} onChange={event=>setChosen({...chosen,[item.id]:Number(event.target.value)})}/></label>}
     </div>)}
    </div>)}
   </section>)}
   {!!result.buyers.length&&<div className="pw-actions pw-batch-submit">
    <button className="pw-primary" disabled={!!busy||!canSend} onClick={submit}>Send selected for refund{selected.length>0?' ('+selected.length+')':''}</button>
    {result.total>PAGE_SIZE&&<>
     <button className="pw-button" disabled={!!busy||!offset||!!selected.length} onClick={()=>void load(hashtag,offset-PAGE_SIZE)}>Previous buyers</button>
     <button className="pw-button" disabled={!!busy||offset+PAGE_SIZE>=result.total||!!selected.length} onClick={()=>void load(hashtag,offset+PAGE_SIZE)}>Next buyers</button>
    </>}
   </div>}
  </section>}
  {addition&&<WorkspaceModal title="Add missing order item" onClose={()=>{if(!busy)setAddition(null)}}>
   <form className="pw-stack" onSubmit={event=>{
    event.preventDefault();
    void run('Adding item…',async()=>{
     const {buyerId,...item}=addition;
     await api('/packing-workspace/buyers/'+encodeURIComponent(buyerId),'PUT',{additions:[{
      id:item.id,order_id:item.orderId,name:item.name,quantity:item.quantity,
      line_total:item.cost===''?undefined:Number(item.cost),
     }]});
     setAddition(null);setNotice('Item added to the order.');
     await refresh(hashtag,offset);
    });
   }}>
    <label>Item name<input required maxLength={500} disabled={!!busy} value={addition.name}
     onChange={event=>setAddition({...addition,name:event.target.value})}/></label>
    <label>Quantity<input type="number" min={1} max={10000} required disabled={!!busy} value={addition.quantity||''}
     onChange={event=>setAddition({...addition,quantity:Number(event.target.value)})}/></label>
    <label>Total cost (SGD)<input type="number" min="0" max="100000000" step="0.0001" disabled={!!busy} value={addition.cost}
     onChange={event=>setAddition({...addition,cost:event.target.value})} placeholder="Optional"/></label>
    <button className="pw-primary" disabled={!!busy}>{busy||'Save item'}</button>
    {error&&<p className="pw-error" role="alert">{error}</p>}
   </form>
  </WorkspaceModal>}
 </>;
}

type SyncJob={id:string;job_status:string;buyer_status:Record<string,string>;current_buyer_id?:string;error_summary?:string;completed_buyers:string[]};
type Skipped={handle:string;reason:string};
const running=(job:SyncJob|null)=>job?.job_status==='running'||job?.job_status==='pending';
const label=(value:string)=>value.replaceAll('_',' ');

export function BillingSync(){
 const [text,setText]=useState(''),[job,setJob]=useState<SyncJob|null>(null);
 const [buyers,setBuyers]=useState<Record<string,string>>({}),[skipped,setSkipped]=useState<Skipped[]>([]);
 const [busy,setBusy]=useState(false),[error,setError]=useState('');
 const submitting=useRef(false);
 const jobId=job?.id;
 const isRunning=running(job);
 const completed=job?.completed_buyers.length||0;
 useEffect(()=>{
  if(!jobId||!isRunning)return;
  let active=true;
  let timer:number;
  const poll=async()=>{
   try{
    const next:SyncJob=await api('/imports/'+encodeURIComponent(jobId));
    if(!active)return;
    setError('');setJob(next);
    if(running(next))timer=window.setTimeout(poll,2500);
   }catch(reason){
    if(!active)return;
    setError(errorText(reason));timer=window.setTimeout(poll,5000);
   }
  };
  timer=window.setTimeout(poll,1200);
  return()=>{active=false;window.clearTimeout(timer)};
 },[jobId,isRunning]);

 const preview=busy?[...new Set(text.trim().split(/[\s,;]+/).map(value=>value.replace(/^@/,'').toLowerCase()).filter(Boolean))]:[];
 const showReview=job?.job_status==='completed'||job?.job_status==='completed_with_errors';

 return <div className="pw-billing-workspace"><section className="pw-card pw-batch">
  <h1>Billing sync</h1>
  <form className="pw-stack" onSubmit={async event=>{
   event.preventDefault();
   if(submitting.current||isRunning)return;
   submitting.current=true;setBusy(true);setError('');
   try{
    const result=await api('/sync/usernames','POST',{usernames:text});
    setJob(result.job);setBuyers(result.buyers);setSkipped(result.skipped);
   }catch(reason){setError(errorText(reason))}
   finally{submitting.current=false;setBusy(false)}
  }}>
   <label>Telegram usernames<textarea rows={7} required maxLength={15000} value={text}
    placeholder={'@buyer_one\n@buyer_two'} disabled={busy||isRunning} onChange={event=>setText(event.target.value)}/></label>
   <p className="pw-helper">Paste usernames to sync billing messages. First-time buyers are matched to private Telegram chats and scanned for recent bills.</p>
   <button className="pw-primary" disabled={busy||isRunning||!text.trim()}>{busy?'Starting sync…':'Sync new billing messages'}</button>
  </form>
  {job&&<p role="status">Billing sync {label(job.job_status)} · {completed} {completed===1?'buyer':'buyers'} synced</p>}
  <div className="pw-sync-cards" aria-live="polite">
   {preview.map(handle=><article className="pw-review-row" key={handle}><strong>@{handle}</strong><span>Scraping…</span></article>)}
   {!busy&&Object.entries(buyers).map(([id,handle])=>{
    const state=job?.buyer_status?.[id]||'queued';
    const status=state==='completed'?'Done':isRunning&&job?.current_buyer_id===id&&state==='queued'?'Scraping…':
     state==='queued'&&isRunning?'Queued':state==='queued'?'Skipped':label(state);
    return <article className="pw-review-row" key={id}><strong>@{handle}</strong><span>{status}</span></article>;
   })}
  </div>
  {!!skipped.length&&<div><h3>Skipped usernames</h3><ul className="pw-batch-results">{skipped.map(entry=>
   <li key={entry.handle}>@{entry.handle} · {entry.reason}</li>)}</ul></div>}
  {(error||job?.error_summary)&&<p role="alert" className="pw-error">{error||job?.error_summary}</p>}
 </section>
 {showReview&&jobId&&<BillingReview key={jobId} jobId={jobId} handles={buyers}/>}
 </div>;
}
