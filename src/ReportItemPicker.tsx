import React,{useEffect,useState} from 'react';
import {Tables} from './model';

const key=(value:string)=>value.trim().replace(/^#/, '').toLowerCase();

export function ReferenceOptions({db,buyerId,id}:{db:Tables;buyerId?:string;id:string}){
 const masters=new Set((db.Buyer_Bills||[]).filter(b=>b.buyer_id===buyerId).map(b=>b.master_bill_id));
 const options=[...(db.Discrepancies||[]).filter(r=>r.buyer_id===buyerId).slice().reverse().map(r=>r.reference),...(db.Master_Bills||[]).filter(b=>masters.has(b.id)).flatMap(b=>[...(b.hashtags||[]),b.bill_name])].filter(Boolean);
 return <datalist id={id}>{[...new Set(options)].map(v=><option key={v} value={v}/>)}</datalist>
}

export function ReportItemPicker({db,buyerId,reference,selected,onChange}:{db:Tables;buyerId:string;reference:string;selected:string[];onChange:(ids:string[])=>void}){
 const [open,setOpen]=useState(false),[query,setQuery]=useState(''),[expanded,setExpanded]=useState<Set<string>>(new Set());
 const own=(db.Items||[]).filter(i=>i.buyer_id===buyerId),bills=(db.Master_Bills||[]).filter(b=>own.some(i=>i.master_bill_id===b.id));
 useEffect(()=>{const target=key(reference);if(!target)return;const matching=bills.filter(b=>[b.bill_name,...(b.hashtags||[]),...(b.aliases||[])].some(v=>key(v)===target));if(matching.length){setOpen(true);setExpanded(prev=>new Set([...prev,...matching.map(b=>b.id)]))}},[reference,buyerId,db]);
 useEffect(()=>{if(selected.length){setOpen(true);setExpanded(prev=>new Set([...prev,...own.filter(i=>selected.includes(i.id)).map(i=>i.master_bill_id)]))}},[selected.join('|'),buyerId]);
 if(!own.length)return null;
 const search=query.trim().toLowerCase();
 const visible=bills.filter(b=>[b.bill_name,...(b.hashtags||[]),...own.filter(i=>i.master_bill_id===b.id).map(i=>i.item_name)].join(' ').toLowerCase().includes(search));
 const toggle=(id:string,checked:boolean)=>onChange(checked?[...selected,id]:selected.filter(v=>v!==id));
 return <section className="report-item-picker"><button className="report-picker-toggle" type="button" aria-expanded={open} onClick={()=>setOpen(!open)}>Select if you can identify the item <span>{selected.length?`${selected.length} selected`:open?'Hide items':'Optional ▾'}</span></button>
 {open&&<div className="report-picker-body"><input aria-label="Search report items or hashtags" value={query} onChange={e=>setQuery(e.target.value)} placeholder="Find a hashtag, order or item"/><p>Open an order and select the missing item(s). Collected items are included.</p>
 <div className="report-item-groups">{visible.map(b=>{const items=own.filter(i=>i.master_bill_id===b.id),title=[...(b.hashtags||[]),b.bill_name].filter((v,index,all)=>all.indexOf(v)===index).join(' · '),count=items.filter(i=>selected.includes(i.id)).length;return <div className="report-item-group" key={b.id}><button type="button" className="report-group-heading" aria-label={'Open report order '+b.bill_name} aria-expanded={expanded.has(b.id)||!!search} onClick={()=>setExpanded(prev=>{const next=new Set(prev);next.has(b.id)?next.delete(b.id):next.add(b.id);return next})}><strong>{title}</strong><small>{count?`${count} selected / `:''}{items.length} items {expanded.has(b.id)||search?'▴':'▾'}</small></button>
 {(expanded.has(b.id)||!!search)&&items.map(i=><label className="report-item-row" key={i.id}><input type="checkbox" aria-label={'Report missing '+i.item_name} checked={selected.includes(i.id)} onChange={e=>toggle(i.id,e.target.checked)}/><span>{i.item_name}{i.variation&&<small>{i.variation}</small>}</span><small>{i.ordered_quantity} ordered{(i.allocations?.received||0)>0?` · ${i.allocations.received} received`:''}</small></label>)}
 </div>})}{!visible.length&&<p>No matching orders or items.</p>}</div>
 {selected.length>0&&<div className="report-picker-selection"><span>{selected.length} item(s) selected</span><button type="button" className="text-link" onClick={()=>onChange([])}>Clear selection</button></div>}</div>}
 </section>
}
