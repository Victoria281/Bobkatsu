import React,{useState} from 'react';
import {ChevronDown} from 'lucide-react';
import {date,eligible,Item,quantity,Row} from './model';

type Props={notifications:Row[];bills:Row[];buyerBills:Row[];items:Item[];buyerName:(id:string)=>string;showBuyer:boolean;
 onReceive:(notification:Row,items:Item[])=>Promise<boolean>;onRename:(bill:Row)=>void;onRemove:(notification:Row)=>void};

export function PackingHistory(props:Props){
 return <div className="compact-packing">{[...props.notifications].sort((a,b)=>String(b.message_date).localeCompare(String(a.message_date))).map(p=><PackingEntry key={p.id} {...props} notification={p}/>)}{!props.notifications.length&&<p className="empty-bill">No packing messages yet.</p>}</div>
}

function PackingEntry({notification:p,bills,buyerBills,items,buyerName,showBuyer,onReceive,onRemove}:Props&{notification:Row}){
 const [resolving,setResolving]=useState(false),[search,setSearch]=useState(''),[chosen,setChosen]=useState<Set<string>>(new Set()),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const own=items.filter(i=>i.buyer_id===p.buyer_id),orders=bills.filter(b=>own.some(i=>i.master_bill_id===b.id)||buyerBills.some(bb=>bb.buyer_id===p.buyer_id&&bb.master_bill_id===b.id));
 const handled=p.handling_status==='handled',selected=own.filter(i=>chosen.has(i.id));
 const [expanded,setExpanded]=useState<Set<string>>(new Set());
 const query=search.trim().toLowerCase();
 const visibleOrders=orders.filter(b=>[b.bill_name,...(b.hashtags||[]),...(b.aliases||[]),...own.filter(i=>i.master_bill_id===b.id).map(i=>i.item_name)].join(' ').toLowerCase().includes(query));
 const selectable=(i:Item)=>eligible(i)>0||(i.allocations.received||0)>0;
 const toggle=(ids:string[],checked:boolean)=>setChosen(prev=>{const next=new Set(prev);ids.forEach(id=>checked?next.add(id):next.delete(id));return next});
 const confirm=async()=>{setBusy(true);setError('');try{if(await onReceive(p,selected)){setResolving(false);setChosen(new Set())}}catch(e){setError((e as Error).message)}finally{setBusy(false)}};
 return <details className={'packing-entry '+(handled?'handled':'')} open={!handled}>
  <summary><strong>{date(p.message_date)}</strong>{showBuyer&&<span>{buyerName(p.buyer_id)}</span>}<span className={'packing-handling '+(handled?'done':'')}>{handled?'Handled':'Needs handling'}</span><ChevronDown size={14}/></summary>
  <div className="packing-entry-body">
   <div className="packing-message-actions"><details className="packing-original"><summary>Original packing message</summary><pre>{p.original_message}</pre></details><button className="text-link remove-detection" onClick={()=>onRemove(p)}>Delete message</button>{!handled&&<button className="secondary small" onClick={()=>setResolving(!resolving)}>{resolving?'Close selection':'Resolve items'}</button>}</div>
   {handled&&<p className="packing-receipt-note">{(p.handled_bill_ids||[]).map((id:string)=>bills.find(b=>b.id===id)?.bill_name||'Order').join(', ')} · {p.collected_quantity||0} units received{p.protected_quantity?` · ${p.protected_quantity} flagged/refunded units kept unchanged`:''}</p>}
   {resolving&&!handled&&<div className="packing-selector">
    <input aria-label="Search orders to collect" placeholder="Find order, hashtag or item…" value={search} onChange={e=>setSearch(e.target.value)}/>
    <div className="packing-list-caption"><span>Order / item</span><span>To receive</span></div>
    <div className="packing-order-list">{visibleOrders.map(b=>{
     const orderItems=own.filter(i=>i.master_bill_id===b.id),available=orderItems.filter(selectable),ids=available.map(i=>i.id),checked=ids.length>0&&ids.every(id=>chosen.has(id));
     const isExpanded=expanded.has(b.id),partial=ids.some(id=>chosen.has(id))&&!checked;
     return <div className="packing-order" key={b.id}><div className="packing-order-title"><label className="packing-order-choice"><input type="checkbox" ref={el=>{if(el)el.indeterminate=partial}} aria-label={'Collect order '+b.bill_name} checked={checked} disabled={busy||!ids.length} onChange={e=>toggle(ids,e.target.checked)}/><strong>{b.bill_name}<small>{orderItems.length?`${orderItems.length} items · ${quantity(orderItems)} units`:'Extract items first'}</small></strong><span className="packing-qty">{orderItems.reduce((n,i)=>n+eligible(i),0)}</span></label><button className="packing-expand" aria-label={'Choose items in '+b.bill_name} aria-expanded={isExpanded} onClick={()=>setExpanded(prev=>{const next=new Set(prev);next.has(b.id)?next.delete(b.id):next.add(b.id);return next})}>{isExpanded?'Hide':'Items'} <ChevronDown size={12}/></button></div>
      {isExpanded&&<div className="packing-order-items">{orderItems.map(i=><label className="packing-item-option" key={i.id}><input type="checkbox" aria-label={'Collect item '+i.item_name} checked={chosen.has(i.id)} disabled={busy||!selectable(i)} onChange={e=>toggle([i.id],e.target.checked)}/><span>{i.item_name}{i.variation&&<small>{i.variation}</small>}{!selectable(i)&&<small>Flagged / refunded</small>}</span><span className="packing-qty">{eligible(i)}</span></label>)}</div>}
     </div>
    })}{!visibleOrders.length&&<p>{orders.length?'No orders match your search.':'Extract purchased items from the bills first, then select them here.'}</p>}</div>
    <div className="packing-confirm"><span>{selected.length} selected · <strong>{selected.reduce((n,i)=>n+eligible(i),0)} units</strong></span><div><button className="text-link" disabled={!chosen.size||busy} onClick={()=>setChosen(new Set())}>Clear</button><button className="primary small" disabled={busy||!selected.length} onClick={confirm}>{busy?'Saving…':'Mark selected as received'}</button></div></div>
    <small>Already received and flagged quantities stay unchanged.</small>{error&&<p className="error-inline" role="alert">{error}</p>}
   </div>}
  </div>
 </details>
}
