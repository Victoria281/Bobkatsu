import React,{useState} from 'react';
import {ChevronDown} from 'lucide-react';
import {date,eligible,Item,quantity,Row} from './model';

type Props={notifications:Row[];bills:Row[];buyerBills:Row[];items:Item[];buyerName:(id:string)=>string;showBuyer:boolean;
 onReceive:(notification:Row,items:Item[])=>Promise<boolean>;onRename:(bill:Row)=>void};

export function PackingHistory(props:Props){
 return <div className="compact-packing">{[...props.notifications].sort((a,b)=>String(b.message_date).localeCompare(String(a.message_date))).map(p=><PackingEntry key={p.id} {...props} notification={p}/>)}{!props.notifications.length&&<p className="empty-bill">No packing messages yet.</p>}</div>
}

function PackingEntry({notification:p,bills,buyerBills,items,buyerName,showBuyer,onReceive,onRename}:Props&{notification:Row}){
 const [resolving,setResolving]=useState(false),[search,setSearch]=useState(''),[chosen,setChosen]=useState<Set<string>>(new Set()),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const own=items.filter(i=>i.buyer_id===p.buyer_id),orders=bills.filter(b=>own.some(i=>i.master_bill_id===b.id)||buyerBills.some(bb=>bb.buyer_id===p.buyer_id&&bb.master_bill_id===b.id));
 const handled=p.handling_status==='handled',selected=own.filter(i=>chosen.has(i.id));
 const selectable=(i:Item)=>eligible(i)>0||(i.allocations.received||0)>0;
 const toggle=(ids:string[],checked:boolean)=>setChosen(prev=>{const next=new Set(prev);ids.forEach(id=>checked?next.add(id):next.delete(id));return next});
 const confirm=async()=>{setBusy(true);setError('');try{if(await onReceive(p,selected)){setResolving(false);setChosen(new Set())}}catch(e){setError((e as Error).message)}finally{setBusy(false)}};
 return <details className={'packing-entry '+(handled?'handled':'')} open={!handled}>
  <summary><strong>{date(p.message_date)}</strong>{showBuyer&&<span>{buyerName(p.buyer_id)}</span>}<span className={'packing-handling '+(handled?'done':'')}>{handled?'Handled':'Needs handling'}</span><ChevronDown size={14}/></summary>
  <div className="packing-entry-body">
   <div className="packing-message-actions"><details className="packing-original"><summary>Original packing message</summary><pre>{p.original_message}</pre></details>{!handled&&<button className="secondary small" onClick={()=>setResolving(!resolving)}>{resolving?'Close selection':'Resolve items'}</button>}</div>
   {handled&&<p className="packing-receipt-note">{(p.handled_bill_ids||[]).map((id:string)=>bills.find(b=>b.id===id)?.bill_name||'Order').join(', ')} · {p.collected_quantity||0} units received{p.protected_quantity?` · ${p.protected_quantity} flagged/refunded units kept unchanged`:''}</p>}
   {resolving&&!handled&&<div className="packing-selector">
    <p>Select orders passed to the buyer. Expand an order to select individual items.</p>
    <input aria-label="Search orders to collect" placeholder="Search order name or hashtag" value={search} onChange={e=>setSearch(e.target.value)}/>
    <div className="packing-order-list">{orders.filter(b=>[b.bill_name,...(b.hashtags||[]),...(b.aliases||[])].join(' ').toLowerCase().includes(search.toLowerCase())).map(b=>{
     const orderItems=own.filter(i=>i.master_bill_id===b.id),available=orderItems.filter(selectable),ids=available.map(i=>i.id),checked=ids.length>0&&ids.every(id=>chosen.has(id));
     return <div className="packing-order" key={b.id}><div className="packing-order-title"><label><input type="checkbox" aria-label={'Collect order '+b.bill_name} checked={checked} disabled={busy||!ids.length} onChange={e=>toggle(ids,e.target.checked)}/><strong>{b.bill_name}</strong><small>{orderItems.length?`${quantity(orderItems)} units`:'Extract items first'}</small></label><button className="text-link" onClick={()=>onRename(b)}>Rename</button></div>
      <details><summary>Choose items · {orderItems.length}</summary>{orderItems.map(i=><label className="packing-item-option" key={i.id}><input type="checkbox" aria-label={'Collect item '+i.item_name} checked={chosen.has(i.id)} disabled={busy||!selectable(i)} onChange={e=>toggle([i.id],e.target.checked)}/><span>{i.item_name}{i.variation?' · '+i.variation:''}</span><small>{eligible(i)} to receive · {i.allocations.received||0} received{!selectable(i)?' · Flagged / refunded':''}</small></label>)}</details>
     </div>
    })}{!orders.length&&<p>Extract purchased items from the bills first, then select them here.</p>}</div>
    <div className="packing-confirm"><span>{selected.length} item rows · {selected.reduce((n,i)=>n+eligible(i),0)} units to receive</span><button className="primary small" disabled={busy||!selected.length} onClick={confirm}>{busy?'Saving…':'Mark selected as received'}</button></div>
    <small>Already received and flagged quantities stay unchanged.</small>{error&&<p className="error-inline" role="alert">{error}</p>}
   </div>}
  </div>
 </details>
}
