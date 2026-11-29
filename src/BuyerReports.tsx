import React,{useState} from 'react';
import {api,buyerCompleted,Row,Tables} from './model';
import {MissingInbox} from './MissingInbox';
export {ReferenceOptions} from './ReportItemPicker';

export function BuyersHub({db,renderTable,onChanged,onVisit,search,onSearch}:{db:Tables;renderTable:(buyers:Row[])=>React.ReactNode;onChanged:()=>Promise<void>;onVisit:(id:string)=>void;search:string;onSearch:(value:string)=>void}){
 const [tab,setTab]=useState('buyers');
 const all=(db.Buyers||[]).filter(b=>[b.display_name,b.username,...(b.aliases||[])].join(' ').toLowerCase().includes(search.toLowerCase())).sort((a,b)=>a.display_name.localeCompare(b.display_name));
 const active=all.filter(b=>!buyerCompleted(db,b.id)),completed=all.filter(b=>buyerCompleted(db,b.id));
 return <><div className="buyer-tabs" role="tablist" aria-label="Buyers workspace"><button role="tab" aria-selected={tab==='buyers'} onClick={()=>setTab('buyers')}>Buyer list</button><button role="tab" aria-selected={tab==='report'} onClick={()=>setTab('report')}>Add missing item</button></div>{tab==='report'?<MissingInbox db={db} onChanged={onChanged} onVisit={onVisit} onBack={()=>setTab('buyers')}/>:<><section className="panel"><div className="toolbar"><input aria-label="Search workspace" placeholder="Search buyers, usernames or aliases" value={search} onChange={e=>onSearch(e.target.value)}/><span>{active.length} active buyers</span></div>{renderTable(active)}</section><details className="panel completed-buyers" open={!!search.trim()}><summary>Collected / completed buyers ({completed.length})</summary>{renderTable(completed)}{!completed.length&&<p className="padded muted">No completed buyers.</p>}</details></>}</>
}

export function MergeTemporaryBuyer({buyer,db,onChanged,onMerged}:{buyer:Row;db:Tables;onChanged:()=>Promise<void>;onMerged:(id:string)=>void}){
 const [query,setQuery]=useState(''),[target,setTarget]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
 if(!buyer.temporary||buyer.telegram_user_id)return null;
 const choices=(db.Buyers||[]).filter(b=>b.id!==buyer.id&&b.historical_import_status==='imported'&&[b.display_name,b.username].join(' ').toLowerCase().includes(query.toLowerCase()));
 return <details className="panel temporary-link"><summary>Not imported · correct or link this temporary buyer</summary><div className="inbox-form padded"><p>Reports will stay with this buyer when their chat is imported. If the username was wrong, move them to the correct imported buyer.</p><label>Find imported buyer<input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Correct username or name"/></label><label>Imported buyer<select value={target} onChange={e=>setTarget(e.target.value)}><option value="">Choose imported buyer</option>{choices.map(b=><option key={b.id} value={b.id}>{b.display_name} @{b.username}</option>)}</select></label><button className="secondary" disabled={busy||!target} onClick={async()=>{setBusy(true);setError('');try{await api('/buyers/'+buyer.id+'/merge-temporary','POST',{target_buyer_id:target});await onChanged();onMerged(target)}catch(e){setError((e as Error).message)}finally{setBusy(false)}}}>Move reports to this buyer</button>{error&&<p className="error-inline" role="alert">{error}</p>}</div></details>
}
