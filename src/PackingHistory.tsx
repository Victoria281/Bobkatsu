import React,{useState} from 'react';
import {ChevronDown} from 'lucide-react';
import {date,eligible,Item,quantity,Row} from './model';
import type {BuyerEditor} from './BuyerRecordEditor';

type Props={editor?:BuyerEditor;notifications:Row[];bills:Row[];buyerBills:Row[];items:Item[];buyerName:(id:string)=>string;showBuyer:boolean;
 onReceive:(notification:Row,items:Item[],unitemizedBillIds:string[])=>Promise<boolean>;onRename:(bill:Row)=>void;onRemove:(notification:Row)=>void};

export function PackingHistory(props:Props){
 const [search,setSearch]=useState(''),[selected,setSelected]=useState<Set<string>>(new Set());
 const visible=[...props.notifications].filter(p=>(p.original_message+' '+date(p.message_date)).toLowerCase().includes(search.toLowerCase())).sort((a,b)=>String(b.message_date).localeCompare(String(a.message_date))),editor=props.editor;
 return <div className="compact-packing"><div className="packing-edit-tools"><input aria-label="Search packing messages" placeholder="Find messages, e.g. billing" value={search} onChange={e=>setSearch(e.target.value)}/>{editor?.editing&&<><label className="check-label"><input type="checkbox" aria-label="Select shown packing messages" checked={!!visible.length&&visible.every(p=>selected.has(p.id))} disabled={editor.busy} onChange={e=>setSelected(new Set(e.target.checked?visible.map(p=>p.id):[]))}/>Select shown ({visible.length})</label><span>{selected.size} selected</span><button className="secondary small" disabled={!selected.size||editor.busy} onClick={()=>{editor.stageBulk([...selected]);setSelected(new Set())}}>Mark selected for deletion</button><button className="text-link" disabled={!selected.size||editor.busy} onClick={()=>{editor.stageBulk([...selected],'reclassify_billing');setSelected(new Set())}}>Move selected to billing</button></>}</div>
 {visible.map(p=>{const pending=editor?.actions.find(a=>a.id===p.id);return <div className="packing-record-row" key={p.id}>{editor?.editing&&<input type="checkbox" className="packing-record-check" aria-label={'Select message '+date(p.message_date)+' '+p.original_message.slice(0,60)} checked={selected.has(p.id)} disabled={editor.busy} onChange={e=>setSelected(prev=>{const next=new Set(prev);e.target.checked?next.add(p.id):next.delete(p.id);return next})}/>}{pending&&pending.kind!=='collect'?<div className="staged-record"><strong>{date(p.message_date)} · {pending.kind==='reclassify_billing'?'Move to billing queued':'Deletion queued'}</strong><small>{p.original_message.slice(0,100)}</small><button className="text-link" disabled={editor?.busy} onClick={()=>editor?.undo(p.id)}>Undo</button></div>:<PackingEntry {...props} notification={{...p,pending_collection:pending?.kind==='collect'}}/>}</div>})}{!visible.length&&<p className="empty-bill">{props.notifications.length?'No messages match your search.':'No packing messages yet.'}</p>}</div>
}

function PackingEntry({notification:p,bills,buyerBills,items,buyerName,showBuyer,onReceive,onRemove,editor}:Props&{notification:Row}){
 const [resolving,setResolving]=useState(false),[search,setSearch]=useState(''),[chosen,setChosen]=useState<Set<string>>(new Set()),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const own=items.filter(i=>i.buyer_id===p.buyer_id),orders=bills.filter(b=>own.some(i=>i.master_bill_id===b.id)||buyerBills.some(bb=>bb.buyer_id===p.buyer_id&&bb.master_bill_id===b.id));
 const handled=p.handling_status==='handled'||p.pending_collection,selected=own.filter(i=>chosen.has(i.id));
 const [oldOrders,setOldOrders]=useState<Set<string>>(new Set());
 const [expanded,setExpanded]=useState<Set<string>>(new Set());
 const query=search.trim().toLowerCase();
 const visibleOrders=orders.filter(b=>[b.bill_name,...(b.hashtags||[]),...(b.aliases||[]),...own.filter(i=>i.master_bill_id===b.id).map(i=>i.item_name)].join(' ').toLowerCase().includes(query));
 const selectable=(i:Item)=>eligible(i)>0||(i.allocations.received||0)>0;
 const toggle=(ids:string[],checked:boolean)=>setChosen(prev=>{const next=new Set(prev);ids.forEach(id=>checked?next.add(id):next.delete(id));return next});
 const confirm=async()=>{setBusy(true);setError('');try{if(await onReceive(p,selected,[...oldOrders])){setResolving(false);setChosen(new Set());setOldOrders(new Set())}}catch(e){setError((e as Error).message)}finally{setBusy(false)}};
 return <details className={'packing-entry '+(handled?'handled':'')} open={!handled}>
  <summary><div className="packing-summary-copy"><strong>{date(p.message_date)}</strong>{editor?.editing&&<small>{p.original_message.slice(0,180)}</small>}</div>{showBuyer&&<span>{buyerName(p.buyer_id)}</span>}<span className={'packing-handling '+(handled?'done':'')}>{p.pending_collection?'Collection staged · unsaved':handled?'Handled':'Needs handling'}</span><ChevronDown size={14}/></summary>
  <div className="packing-entry-body">
   <div className="packing-message-actions"><details className="packing-original"><summary>Original packing message</summary><pre>{p.original_message}</pre></details><button className="text-link remove-detection" onClick={()=>onRemove(p)}>Delete message</button>{!handled&&<button className="secondary small" onClick={()=>setResolving(!resolving)}>{resolving?'Close selection':'Resolve items'}</button>}</div>
   {handled&&<p className="packing-receipt-note">{(p.handled_bill_ids||[]).map((id:string)=>bills.find(b=>b.id===id)?.bill_name||'Order').join(', ')}{p.handled_item_ids?.length?` · ${p.collected_quantity||0} units received`:''}{p.unitemized_bill_ids?.length?` · ${p.unitemized_bill_ids.length} old orders collected without item records`:''}{p.protected_quantity?` · ${p.protected_quantity} flagged/refunded units kept unchanged`:''}</p>}
   {resolving&&!handled&&<div className="packing-selector">
    <input aria-label="Search orders to collect" placeholder="Find order, hashtag or item…" value={search} onChange={e=>setSearch(e.target.value)}/>
    <div className="packing-list-caption"><span>Order / item</span><span>To receive</span></div>
    <div className="packing-order-list">{visibleOrders.map(b=>{
     const orderItems=own.filter(i=>i.master_bill_id===b.id),available=orderItems.filter(selectable),ids=available.map(i=>i.id),unitemized=!orderItems.length,checked=unitemized?oldOrders.has(b.id):ids.length>0&&ids.every(id=>chosen.has(id));
     const isExpanded=expanded.has(b.id),partial=ids.some(id=>chosen.has(id))&&!checked;
     return <div className="packing-order" key={b.id}><div className="packing-order-title"><label className="packing-order-choice"><input type="checkbox" ref={el=>{if(el)el.indeterminate=partial}} aria-label={'Collect order '+b.bill_name} checked={checked} disabled={busy||(!unitemized&&!ids.length)} onChange={e=>{if(unitemized){const checked=e.target.checked;setOldOrders(prev=>{const next=new Set(prev);checked?next.add(b.id):next.delete(b.id);return next})}else toggle(ids,e.target.checked)}}/><strong>{b.bill_name}<small>{orderItems.length?`${orderItems.length} items · ${quantity(orderItems)} units`:'No item records · mark order collected'}</small></strong><span className="packing-qty">{unitemized?'—':orderItems.reduce((n,i)=>n+eligible(i),0)}</span></label>{!unitemized&&<button className="packing-expand" aria-label={'Choose items in '+b.bill_name} aria-expanded={isExpanded} onClick={()=>setExpanded(prev=>{const next=new Set(prev);next.has(b.id)?next.delete(b.id):next.add(b.id);return next})}>{isExpanded?'Hide':'Items'} <ChevronDown size={12}/></button>}</div>
      {isExpanded&&<div className="packing-order-items">{orderItems.map(i=><label className="packing-item-option" key={i.id}><input type="checkbox" aria-label={'Collect item '+i.item_name} checked={chosen.has(i.id)} disabled={busy||!selectable(i)} onChange={e=>toggle([i.id],e.target.checked)}/><span>{i.item_name}{i.variation&&<small>{i.variation}</small>}{!selectable(i)&&<small>Flagged / refunded</small>}</span><span className="packing-qty">{eligible(i)}</span></label>)}</div>}
     </div>
    })}{!visibleOrders.length&&<p>{orders.length?'No orders match your search.':'No orders found for this buyer.'}</p>}</div>
    <div className="packing-confirm"><span>{selected.length} selected · <strong>{selected.reduce((n,i)=>n+eligible(i),0)} units</strong>{oldOrders.size?` + ${oldOrders.size} old orders`:''}</span><div><button className="text-link" disabled={(!chosen.size&&!oldOrders.size)||busy} onClick={()=>{setChosen(new Set());setOldOrders(new Set())}}>Clear</button><button className="primary small" disabled={busy||(!selected.length&&!oldOrders.size)} onClick={confirm}>{busy?'Saving…':oldOrders.size?'Mark selected as collected':'Mark selected as received'}</button></div></div>
    <small>{oldOrders.size?'Old orders will be recorded as collected without creating items or quantities.':'Already received and flagged quantities stay unchanged.'}</small>{error&&<p className="error-inline" role="alert">{error}</p>}
   </div>}
  </div>
 </details>
}
