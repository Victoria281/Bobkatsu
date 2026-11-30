import React,{useMemo,useState} from 'react';
import {api,buyerMatches,Row,Tables} from './model';
import {MissingInbox} from './MissingInbox';
import {BuyerTag,buyerDirectory,manualBuyerTags} from './buyerDirectory';
export {ReferenceOptions} from './ReportItemPicker';

type DirectoryRow = Row & {directoryTags:string[]; lastChanged:number; mmuEntry?:Row;packingReference:string};

export type BuyerFilters = {mmu:string;reference:string;tag:string;sort:string;packingStatus?:string};

export function BuyersHub({db,renderTable,onChanged,onVisit,search,onSearch,filters,onFilter}:{
 db:Tables;renderTable:(buyers:DirectoryRow[])=>React.ReactNode;onChanged:()=>Promise<void>;
 onVisit:(id:string)=>void;search:string;onSearch:(value:string)=>void;
 filters:BuyerFilters;onFilter:(filters:BuyerFilters)=>void;
}){
 const [tab,setTab]=useState('buyers');
 const {mmu,reference,tag,sort}=filters;
 const directory=useMemo(()=>buyerDirectory(db),[db]);
 const batches=[...(db.MMU_Batches||[])].reverse();
 const roster=new Map((db.MMU_Buyers||[]).filter(entry=>entry.batch_id===mmu&&entry.buyer_id).map(entry=>[entry.buyer_id,entry]));
 const tags=[...new Set([...manualBuyerTags,...directory.buyers.flatMap(entry=>[...entry.tags]),...(tag?[tag]:[])])];
 const rows=directory.buyers
  .filter(entry=>{
   const key=search.trim().replace(/^#+/,'').toLowerCase(),target=reference||(entry.allReferences.has(key)?key:'');
   const matching=buyerMatches(entry.buyer,search)||entry.allReferences.has(key);
   const mmuEntries=(db.MMU_Buyers||[]).filter(e=>e.buyer_id===entry.buyer.id&&(!mmu||e.batch_id===mmu));
   const relevant=(e:Row)=>!target||(e.selections||[]).some((s:Row)=>{const i=(db.Items||[]).find(i=>i.id===s.item_id);return i&&entry.matchingOrders.get(i.master_bill_id)&&[entry.matchingOrders.get(i.master_bill_id)!.bill_name,...(entry.matchingOrders.get(i.master_bill_id)!.hashtags||[]),...(entry.matchingOrders.get(i.master_bill_id)!.aliases||[])].some(v=>String(v).replace(/^#+/,'').toLowerCase()===target)})||(e.unitemized_bill_ids||[]).some((id:string)=>{const b=entry.matchingOrders.get(id);return b&&[b.bill_name,...(b.hashtags||[]),...(b.aliases||[])].some(v=>String(v).replace(/^#+/,'').toLowerCase()===target)});
   const status=filters.packingStatus||'all';
   return matching&&(!mmu||roster.has(entry.buyer.id))&&(!reference||entry.allReferences.has(reference))&&(!tag||entry.tags.has(tag))&&(status==='all'||status==='still'&&(target?entry.packingReferences.has(target):entry.packingReferences.size>0)||status==='packed'&&mmuEntries.some(e=>relevant(e)&&(e.status==='packed'||e.packed_selections?.length))||status==='sent'&&mmuEntries.some(e=>relevant(e)&&e.message_sent_at));
  })
  .sort((a,b)=>(sort==='recent'?b.lastChanged-a.lastChanged:0)||a.buyer.display_name.localeCompare(b.buyer.display_name))
  .map(({buyer,tags,lastChanged,matchingOrders,allReferences})=>{const target=reference||search.trim().replace(/^#+/,'').toLowerCase();return {...buyer,directoryTags:[...tags],lastChanged,mmuEntry:roster.get(buyer.id),packingReference:reference|| (allReferences.has(target)?target:''),matchingOrders:target?[...matchingOrders.values()].filter(b=>[b.bill_name,...(b.hashtags||[]),...(b.aliases||[])].some(v=>String(v).replace(/^#+/,'').toLowerCase()===target)):[]}});
 return <>
  <div className="buyer-tabs" role="tablist" aria-label="Buyers workspace">
   <button role="tab" aria-selected={tab==='buyers'} onClick={()=>setTab('buyers')}>Buyer list</button>
   <button role="tab" aria-selected={tab==='report'} onClick={()=>setTab('report')}>Add missing item</button>
  </div>
  {tab==='report'?<MissingInbox db={db} onChanged={onChanged} onVisit={id=>{setTab('buyers');onVisit(id)}} onBack={()=>setTab('buyers')}/>:<section className="panel">
   <div className="buyer-directory-filters">
    <label>MMU roster<select value={mmu} onChange={event=>onFilter({...filters,mmu:event.target.value})}><option value="">All buyers</option>{batches.map(batch=><option key={batch.id} value={batch.id}>{batch.name}</option>)}</select></label>
    <label>Order or hashtag<select value={reference} onChange={event=>onFilter({...filters,reference:event.target.value})}><option value="">All billed orders and reports</option>{reference&&!directory.allReferences.has(reference)&&<option value={reference}>{reference}</option>}{[...directory.allReferences].sort((a,b)=>a[1].localeCompare(b[1])).map(([value,name])=><option key={value} value={value}>{name}</option>)}</select></label>
    <label>Packing progress<select value={filters.packingStatus||'all'} onChange={e=>onFilter({...filters,packingStatus:e.target.value})}><option value="all">All billed buyers</option><option value="still">Still to pack · eligible now</option><option value="packed">Already packed</option><option value="sent">Message sent</option></select></label>
    <label>Tag<select value={tag} onChange={event=>onFilter({...filters,tag:event.target.value})}><option value="">All tags</option>{tags.map(name=><option key={name}>{name}</option>)}</select></label>
    <label>Sort by<select value={sort} onChange={event=>onFilter({...filters,sort:event.target.value})}><option value="recent">Last changed</option><option value="name">Buyer name</option></select></label>
   </div>
   <div className="toolbar"><input aria-label="Search workspace" placeholder="Search buyer or hashtag, e.g. CF23" value={search} onChange={event=>onSearch(event.target.value)}/><span>{rows.length} {rows.length===1?'buyer':'buyers'}</span></div>
   {reference&&<p className="buyer-packing-hint muted">Confirm which matching items have arrived before packing.</p>}
   {renderTable(rows)}
  </section>}
 </>;
}

export function BuyerTagEditor({buyer,onChanged}:{buyer:Row;onChanged:()=>Promise<void>}){
 const [pending,setPending]=useState<{tag:BuyerTag;enabled:boolean}|null>(null),[error,setError]=useState('');
 const update=async(tag:BuyerTag,enabled:boolean)=>{
  setPending({tag,enabled});
  setError('');
  try{await api('/buyers/'+buyer.id+'/tags','PATCH',{tag,enabled});await onChanged()}
  catch(error){setError((error as Error).message)}
  finally{setPending(null)}
 };
 return <details className="buyer-tag-editor" onClick={event=>event.stopPropagation()}>
  <summary aria-label={'Edit tags for '+buyer.display_name}>Edit tags</summary>
  <fieldset disabled={!!pending} aria-label="Manual tags">
   {manualBuyerTags.map(tag=><label className="check-label" key={tag}><input type="checkbox" checked={pending?.tag===tag?pending.enabled:(buyer.tags||[]).includes(tag)} onChange={event=>void update(tag,event.target.checked)}/>{tag}</label>)}
  </fieldset>
  {error&&<p role="alert" className="error-inline">{error}</p>}
 </details>;
}

export function MergeTemporaryBuyer({buyer,db,onChanged,onMerged}:{buyer:Row;db:Tables;onChanged:()=>Promise<void>;onMerged:(id:string)=>void}){
 const [query,setQuery]=useState(''),[target,setTarget]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
 if(!buyer.temporary||buyer.telegram_user_id)return null;
 const choices=(db.Buyers||[]).filter(b=>b.id!==buyer.id&&b.historical_import_status==='imported'&&[b.display_name,b.username].join(' ').toLowerCase().includes(query.toLowerCase()));
 return <details className="panel temporary-link"><summary>Not imported · correct or link this temporary buyer</summary><div className="inbox-form padded"><p>Reports will stay with this buyer when their chat is imported. If the username was wrong, move them to the correct imported buyer.</p><label>Find imported buyer<input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Correct username or name"/></label><label>Imported buyer<select value={target} onChange={e=>setTarget(e.target.value)}><option value="">Choose imported buyer</option>{choices.map(b=><option key={b.id} value={b.id}>{b.display_name} @{b.username}</option>)}</select></label><button className="secondary" disabled={busy||!target} onClick={async()=>{setBusy(true);setError('');try{await api('/buyers/'+buyer.id+'/merge-temporary','POST',{target_buyer_id:target});await onChanged();onMerged(target)}catch(e){setError((e as Error).message)}finally{setBusy(false)}}}>Move reports to this buyer</button>{error&&<p className="error-inline" role="alert">{error}</p>}</div></details>
}
