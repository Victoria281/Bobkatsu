import React,{useEffect,useMemo,useRef,useState} from 'react';
import {ArrowLeft,ArrowRight,Check,ChevronRight,Clipboard,ExternalLink,Flower2,Hash,LogOut,Plus,Search,Send,Users} from 'lucide-react';
import {api} from './model';
import './packing-workspace.css';

const statuses={
 packed:'Packed',unable_to_find:'Unable to find',pending:'Pending',not_secured:'Not secured',
};
type Status=keyof typeof statuses;
type Buyer={id:string;display_name:string;username:string;count?:number};
type Tab='buyers'|'hashtags'|'missing'|'refunds';
const tabs:Record<Tab,string>={buyers:'Buyers',hashtags:'Hashtags',missing:'Missing items',refunds:'Refunds'};
type Order={id:string;name:string;hashtags:string[];done:boolean;spreadsheet_url:string};
type Item={id:string;name:string;order_id:string;quantity:number;variation:string;pack_quantity:number;revision:number;status:Status;drive_url:string};
type Addition={id:string;name:string;order_id:string;quantity:number;status:Status};
type Change={id:string;revision:number;status:Status};
type Draft={changes:Change[];additions:Addition[];message:string};
type Report={id:string;reference:string;description:string;status:string;drive_url:string};
const emptyDraft=():Draft=>({changes:[],additions:[],message:''});
const matches=(value:string,query:string)=>value.toLowerCase().replace(/^#/,'').includes(query.trim().toLowerCase().replace(/^#/,''));
const errorText=(error:unknown)=>error instanceof Error?error.message:String(error);
const sheetUrl=(url:string)=>/^https:\/\/(?:docs|drive)\.google\.com\//i.test(url)?url:'';

export function PackingWorkspace(){
 const [auth,setAuth]=useState<boolean|null>(null),[password,setPassword]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const [search,setSearch]=useState(''),[offset,setOffset]=useState(0),[buyers,setBuyers]=useState<Buyer[]>([]),[total,setTotal]=useState(0),[workspace,setWorkspace]=useState(''),[loading,setLoading]=useState(false);
 const [buyer,setBuyer]=useState<Buyer|null>(null),[tab,setTab]=useState<Tab>('buyers'),[hashtag,setHashtag]=useState('');
 const [hashtags,setHashtags]=useState<{id:string;name:string}[]>([]);
 const showingTags=tab==='hashtags'&&!hashtag;
 const pickTab=(next:Tab)=>{setTab(next);setBuyer(null);setHashtag('');setSearch('');setOffset(0)};
 useEffect(()=>{
  let active=true;
  api('/auth/session').then(()=>{if(active)setAuth(true)}).catch(()=>{if(active)setAuth(false)});
  return()=>{active=false};
 },[]);
 useEffect(()=>{
  if(!auth||buyer)return;
  let active=true;
  setLoading(true);setError('');
  const timer=window.setTimeout(()=>{
   const query=new URLSearchParams({search,offset:String(offset)});
   if(!showingTags){query.set('view',tab==='hashtags'?'buyers':tab);if(hashtag)query.set('hashtag',hashtag)}
   api('/packing-workspace/'+(showingTags?'hashtags':'buyers')+'?'+query)
    .then(value=>{if(active){setTotal(value.total);if(showingTags)setHashtags(value.hashtags);else{setBuyers(value.buyers);setWorkspace(value.workspace_key)}}})
    .catch(reason=>{if(active)setError(errorText(reason))})
    .finally(()=>{if(active)setLoading(false)});
  },search?180:0);
  return()=>{active=false;window.clearTimeout(timer)};
 },[auth,buyer,search,offset,tab,hashtag,showingTags]);
 return <div className="pw-shell">
  <header className="pw-header"><div className="pw-header-inner">
   <button className="pw-brand" onClick={()=>pickTab('buyers')}><span><Flower2 size={19}/></span> Oshikatsu World</button>
   {auth&&<div className="pw-actions">
    <button className="pw-icon" aria-label="Sign out" onClick={async()=>{try{await api('/auth/logout','POST');setAuth(false);setBuyer(null);setBuyers([]);setPassword('')}catch(reason){setError(errorText(reason))}}}><LogOut size={18}/></button>
   </div>}
  </div></header>
  <main className="pw-main">
   {auth&&<nav className="pw-tabs" aria-label="Workspace sections">{(Object.keys(tabs) as Tab[]).map(value=>
    <button type="button" key={value} className={tab===value?'active':''} aria-pressed={tab===value} onClick={()=>pickTab(value)}>{tabs[value]}</button>)}</nav>}
   {auth===null?<p role="status" className="pw-state">Checking session…</p>:!auth?
    <section className="pw-card pw-login"><h1>Order workspace</h1><form onSubmit={async event=>{
     event.preventDefault();setBusy(true);setError('');
     try{await api('/auth/login','POST',{password});setAuth(true);setPassword('')}catch(reason){setError(errorText(reason))}finally{setBusy(false)}
    }}><label>Admin password<input type="password" autoComplete="current-password" value={password} onChange={event=>setPassword(event.target.value)} required/></label>
     <button className="pw-primary" disabled={busy}>{busy?'Signing in…':'Sign in'}</button></form></section>
    :buyer?<BuyerOrders key={buyer.id} buyer={buyer} workspace={workspace} initialQuery={hashtag} showRefunds={tab==='refunds'} returnLabel={hashtag||tabs[tab]} onBack={()=>setBuyer(null)}/>
    :<>
     {hashtag&&<button className="pw-back" onClick={()=>pickTab('hashtags')}><ArrowLeft size={17}/> Hashtags</button>}
     <section className="pw-card pw-directory" aria-label={hashtag?'Buyers under '+hashtag:tabs[tab]}>
      {hashtag&&<div className="pw-section-head"><h2>{hashtag}</h2></div>}
      <label className="pw-search"><Search size={19}/><input aria-label={showingTags?'Search hashtags':'Search buyers'} placeholder={showingTags?'Search hashtags':'Search name or Telegram username'} value={search} onChange={event=>{setSearch(event.target.value);setOffset(0)}}/></label>
      <div className="pw-list-head"><span>{showingTags?<Hash size={16}/>:<Users size={16}/>} {showingTags?'Hashtag':'Buyer'}</span><span>{loading?'Loading…':total+(showingTags?' hashtags':' buyers')}</span></div>
      {loading&&!(showingTags?hashtags:buyers).length&&<p className="pw-state" role="status">Loading…</p>}
      {!loading&&!(showingTags?hashtags:buyers).length&&!error&&<p className="pw-state">{showingTags?'No hashtags found.':'No buyers found.'}</p>}
      <div aria-busy={loading}>{showingTags?hashtags.map(tag=><button key={tag.id} className="pw-buyer" disabled={loading} onClick={()=>{
       setHashtag(tag.name);setSearch('');setOffset(0);setBuyers([]);setLoading(true);
      }}><span className="pw-avatar"><Hash size={18}/></span><strong>{tag.name}</strong><ChevronRight size={19}/></button>)
      :buyers.map(entry=><button key={entry.id} className="pw-buyer" disabled={loading} onClick={()=>setBuyer(entry)}>
       <span className="pw-avatar">{(entry.display_name||entry.username||'?').split(/\s+/).slice(0,2).map(part=>part[0]).join('').toUpperCase()}</span>
       <span><strong>{entry.display_name||entry.username||'Unnamed buyer'}</strong>{entry.username&&<small>@{entry.username}</small>}{!!entry.count&&<small>{entry.count} open {tab==='refunds'?'refunds':'reports'}</small>}</span>
       <ChevronRight size={19}/>
      </button>)}</div>
      {total>60&&<div className="pw-pagination"><button className="pw-button" disabled={!offset||loading} onClick={()=>setOffset(offset-60)}>Previous</button>
       <span>{offset+1}–{Math.min(offset+60,total)} of {total}</span>
       <button className="pw-button" disabled={offset+60>=total||loading} onClick={()=>setOffset(offset+60)}>Next</button></div>}
     </section>
    </>}
   {error&&<p className="pw-error" role="alert">{error}</p>}
  </main>
 </div>;
}

function BuyerOrders({buyer,workspace,initialQuery,showRefunds,returnLabel,onBack}:{buyer:Buyer;workspace:string;initialQuery:string;showRefunds:boolean;returnLabel:string;onBack:()=>void}){
 const key='packing-workspace:'+workspace+':'+buyer.id;
 const [draft,setDraft]=useState<Draft>(()=>{
  try{const data=JSON.parse(localStorage.getItem(key)||'null');return Array.isArray(data?.changes)&&Array.isArray(data?.additions)?data:emptyDraft()}catch{return emptyDraft()}
 });
 const [orders,setOrders]=useState<Order[]>([]),[reports,setReports]=useState<Report[]>([]),[refunds,setRefunds]=useState<Report[]>([]),[items,setItems]=useState<Item[]>([]);
 const [query,setQuery]=useState(initialQuery),[selected,setSelected]=useState<string[]>([]),[loaded,setLoaded]=useState<string[]>([]);
 const [loading,setLoading]=useState(true),[busy,setBusy]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const [adding,setAdding]=useState(''),[itemName,setItemName]=useState(''),[qty,setQty]=useState(1);
 const [telegram,setTelegram]=useState(false),[sent,setSent]=useState(false),[composerOpen,setComposerOpen]=useState(!!draft.message);
 const work=useRef(false);
 const summary=async()=>{const value=await api('/packing-workspace/buyers/'+encodeURIComponent(buyer.id)+(showRefunds?'?refunds=true':''));setOrders(value.orders);setReports(value.reports);setRefunds(value.refunds||[])};
 useEffect(()=>{
  summary().catch(reason=>setError(errorText(reason))).finally(()=>setLoading(false));
 },[]);
 useEffect(()=>{
  if(!composerOpen)return;
  let active=true;
  api('/packing-workspace/telegram').then(result=>{if(active)setTelegram(result.configured)}).catch(()=>{if(active)setTelegram(false)});
  return()=>{active=false};
 },[composerOpen]);
 const toggle=(id:string)=>setSelected(previous=>previous.includes(id)?previous.filter(value=>value!==id):[...previous,id]);
 const filtered=orders.filter(order=>[order.name,...order.hashtags].some(value=>matches(value,query)));
 const done=filtered.filter(order=>order.done),ongoing=filtered.filter(order=>!order.done);
 const loadedOrders=orders.filter(order=>loaded.includes(order.id));
 const changes=useMemo(()=>new Map(draft.changes.map(change=>[change.id,change])),[draft.changes]);
 const status=(item:Item)=>changes.get(item.id)?.status||item.status;
 const updateStatus=(item:Item,value:Status)=>setDraft(previous=>({...previous,changes:[
  ...previous.changes.filter(change=>change.id!==item.id),
  ...(value===item.status?[]:[{id:item.id,revision:changes.get(item.id)?.revision??item.revision,status:value}]),
 ]}));
 const run=async(label:string,action:()=>Promise<void>)=>{
  if(work.current)return;
  work.current=true;setBusy(label);setError('');setNotice('');
  try{await action()}catch(reason){setError(errorText(reason))}finally{setBusy('');work.current=false}
 };
 const loadItems=async(ids:string[])=>{
  if(!ids.length)return;
  const result=await api('/packing-workspace/buyers/'+encodeURIComponent(buyer.id)+'/items','POST',{order_ids:ids});
  setItems(result.items);setLoaded(ids);
 };
 const saveLocally=()=>run('Saving draft…',async()=>{
  localStorage.setItem(key,JSON.stringify(draft));setNotice('Draft saved on this device.');
 });
 const saveToSheets=()=>run('Saving to Google Sheets…',async()=>{
  await api('/packing-workspace/buyers/'+encodeURIComponent(buyer.id),'PUT',{changes:draft.changes,additions:draft.additions});
  const clean={...emptyDraft(),message:draft.message};
  setDraft(clean);
  try{localStorage.setItem(key,JSON.stringify(clean))}catch{/* Sheets already confirmed the save. */}
  setNotice('Saved to Google Sheets.');
  try{await summary();await loadItems(loaded)}catch{setError('Saved to Google Sheets. Reload this buyer to refresh the view.')}
 });
 const compose=()=>run('Preparing message…',async()=>{
  const lines=loadedOrders.flatMap(order=>{
   const base=items.filter(item=>item.order_id===order.id);
   const added=draft.additions.filter(item=>item.order_id===order.id);
   const packed=[...base.filter(item=>status(item)==='packed'&&item.pack_quantity>0),...added.filter(item=>item.status==='packed')];
   if(!packed.length)return [];
   const title=order.hashtags[0]||order.name;
   return packed.length===base.length+added.length&&base.every(item=>item.quantity===item.pack_quantity)?['- '+title]:['- '+title+' (partial)',...packed.map(item=>'  • '+item.name+('variation'in item&&item.variation?' ('+item.variation+')':'')+' × '+('pack_quantity'in item?item.pack_quantity:item.quantity))];
  });
  if(!lines.length)throw new Error('Mark at least one loaded item packed before forming the message.');
  const message=[buyer.username?'@'+buyer.username.replace(/^@/,''):'', 'Hello! This is a notification from Oshikatsu World. We’ve packed the following items for you:', '', ...lines].filter((line,index)=>line||index===2).join('\n');
  setDraft(previous=>({...previous,message}));setSent(false);setComposerOpen(true);
 });
 const orderChoice=(order:Order)=><label key={order.id} className={'pw-order-choice'+(selected.includes(order.id)?' selected':'')}>
  <input type="checkbox" checked={selected.includes(order.id)} disabled={!!busy} onChange={()=>toggle(order.id)}/>
  <span><strong>{order.hashtags.join(' · ')||order.name}</strong>{order.hashtags.length>0&&<small>{order.name}</small>}</span>
 </label>;
 return <>
  <button className="pw-back" onClick={onBack}><ArrowLeft size={17}/> {returnLabel}</button>
  <div className="pw-page-heading"><h1>{buyer.display_name||buyer.username||'Buyer'}</h1>{buyer.username&&<p>@{buyer.username}</p>}</div>
  <section className="pw-card pw-order-section">
   <div className="pw-section-head"><h2>Orders</h2><label className="pw-search"><Hash size={18}/><input aria-label="Search buyer hashtags" placeholder="Find a hashtag or order" value={query} onChange={event=>setQuery(event.target.value)}/></label></div>
   {loading?<p className="pw-state" role="status">Loading orders…</p>:<>
    <details className="pw-done"><summary>Done <span>{done.length}</span></summary>
     {done.length?<div className="pw-order-grid">{done.map(orderChoice)}</div>:<p className="pw-state">No done orders match.</p>}
    </details>
    <div className="pw-ongoing"><h3>Ongoing <span>{ongoing.length}</span></h3>
     {ongoing.length?<div className="pw-order-grid">{ongoing.map(orderChoice)}</div>:<p className="pw-state">No ongoing orders match.</p>}
    </div>
    <div className="pw-load"><button className="pw-primary" disabled={!selected.length||!!busy} onClick={()=>run('Loading selected orders…',()=>loadItems(selected))}>Load {selected.length||''} {selected.length===1?'order':'orders'} <ArrowRight size={16}/></button></div>
   </>}
  </section>
  <details className="pw-card pw-reports" open={reports.some(report=>report.status==='open')}>
   <summary>Missing item reports <span>{reports.length}</span></summary>
   {reports.length?reports.map(report=><article key={report.id}><strong>{report.reference||'Missing item'}</strong> <small>{report.status}</small><p>{report.description}</p>{report.drive_url&&<a className="pw-link" href={report.drive_url} target="_blank" rel="noreferrer">Open Drive photo <ExternalLink size={13}/></a>}</article>):<p className="pw-state">No missing item reports.</p>}
  </details>
  {showRefunds&&<details className="pw-card pw-reports" open>
   <summary>Refunds <span>{refunds.length}</span></summary>
   {refunds.map(refund=><article key={refund.id}><strong>{refund.reference}</strong> <small>{refund.status}</small><p>{refund.description}</p></article>)}
  </details>}
  {loadedOrders.map(order=><section className="pw-card pw-loaded" key={order.id}>
   <div className="pw-section-head"><div><h2>{order.hashtags.join(' · ')||order.name}</h2>{order.hashtags.length>0&&<p>{order.name}</p>}</div>
    {sheetUrl(order.spreadsheet_url)&&<a className="pw-button" href={order.spreadsheet_url} target="_blank" rel="noreferrer">Open spreadsheet <ExternalLink size={15}/></a>}</div>
   {items.filter(item=>item.order_id===order.id).map(item=><div className="pw-item" key={item.id}>
    <div><strong>{item.name}</strong><small>{[item.variation,'× '+item.quantity].filter(Boolean).join(' · ')}</small>
     {item.drive_url&&<a className="pw-link" href={item.drive_url} target="_blank" rel="noreferrer">Drive photo <ExternalLink size={13}/></a>}</div>
    <select aria-label={'Packing status for '+item.name} value={status(item)} disabled={!!busy} onChange={event=>updateStatus(item,event.target.value as Status)}>
     {Object.entries(statuses).map(([value,label])=><option key={value} value={value}>{label}</option>)}
    </select>
   </div>)}
   {draft.additions.filter(item=>item.order_id===order.id).map(item=><div className="pw-item" key={item.id}>
    <div><strong>{item.name}</strong><small>× {item.quantity} · Draft item</small></div>
    <select aria-label={'Packing status for '+item.name} disabled={!!busy} value={item.status} onChange={event=>{
     const value=event.target.value as Status;
     setDraft(previous=>({...previous,additions:previous.additions.map(row=>row.id===item.id?{...row,status:value}:row)}));
    }}>{Object.entries(statuses).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select>
    <button className="pw-button" disabled={!!busy} onClick={()=>setDraft(previous=>({...previous,additions:previous.additions.filter(row=>row.id!==item.id)}))}>Remove</button>
   </div>)}
   {adding===order.id?<form className="pw-item-form" onSubmit={event=>{
    event.preventDefault();if(!itemName.trim()||!Number.isInteger(qty)||qty<1)return;
    setDraft(previous=>({...previous,additions:[...previous.additions,{id:crypto.randomUUID(),order_id:order.id,name:itemName.trim(),quantity:qty,status:'pending'}]}));setAdding('');setItemName('');setQty(1);
   }}><label>Item name<input value={itemName} maxLength={500} onChange={event=>setItemName(event.target.value)} required/></label>
    <label>Quantity<input type="number" min="1" max="10000" value={qty} onChange={event=>setQty(Number(event.target.value))} required/></label>
    <button className="pw-primary" disabled={!!busy}>Add to draft</button><button type="button" className="pw-button" onClick={()=>setAdding('')}>Cancel</button></form>
   :<button className="pw-button pw-add" disabled={!!busy} onClick={()=>{setAdding(order.id);setItemName('');setQty(1)}}><Plus size={17}/> Add items</button>}
  </section>)}
  {(loaded.length>0||draft.changes.length>0||draft.additions.length>0||!!draft.message)&&<section className="pw-card pw-save">
   <div className="pw-actions"><button className="pw-button" disabled={!!busy} onClick={saveLocally}>Save locally</button>
    <button className="pw-primary" disabled={!!busy||!draft.changes.length&&!draft.additions.length} onClick={saveToSheets}>Save to Google Sheets</button>
    <button className="pw-button" disabled={!!busy||!loaded.length} onClick={compose}>Form packing message</button></div>
  </section>}
  {composerOpen&&<section className="pw-card pw-composer"><h2>Packing message</h2><label>Message<textarea rows={7} maxLength={4096} value={draft.message} disabled={!!busy} onChange={event=>{setDraft(previous=>({...previous,message:event.target.value}));setSent(false)}}/></label>
   <div className="pw-actions"><button className="pw-button" disabled={!!busy} onClick={()=>run('Copying…',async()=>{await navigator.clipboard.writeText(draft.message);setNotice('Message copied.')})}><Clipboard size={16}/> Copy message</button>
    <button className="pw-primary" disabled={!telegram||!!busy||sent||!draft.message.trim()} onClick={()=>{
     if(window.confirm('Send this message to the configured Telegram channel for forwarding?'))void run('Sending to Telegram…',async()=>{
      await api('/packing-workspace/telegram','POST',{text:draft.message});setSent(true);setNotice('Sent to your Telegram channel.');
     });
    }}><Send size={16}/> {sent?'Sent':'Send to Telegram channel'}</button></div>
   {!telegram&&<p className="pw-helper">Configure the Telegram channel to send from Bobkatsu. You can copy the message now.</p>}
  </section>}
  {(busy||notice)&&<div className="pw-notice" role="status">{!busy&&<Check size={16}/>} {busy||notice}</div>}
  {error&&<p className="pw-error" role="alert">{error}</p>}
 </>;
}
