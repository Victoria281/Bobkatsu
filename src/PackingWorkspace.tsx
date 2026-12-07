import React,{useEffect,useMemo,useRef,useState} from 'react';
import {ArrowLeft,ArrowRight,Check,ChevronRight,Clipboard,ExternalLink,Flower2,Hash,LogOut,Plus,Search,Send,Users,X} from 'lucide-react';
import {api} from './model';
import './packing-workspace.css';
import {DrivePicture,MmuQueue,RefundBuyerRow,Refunds,WorkspaceModal,packingStages,type PackingStage,type RefundRow} from './PackingExtras';

const statuses={
 packed:'Packed',unable_to_find:'Unable to find',pending:'Pending',not_secured:'Not secured',find_vinny:'Find Vinny',
};
type Status=keyof typeof statuses;
type Buyer={id:string;display_name:string;username:string;count?:number;refund_total?:number;follow_up?:boolean};
type Tab='buyers'|'hashtags'|'missing'|'refunds';
const tabs:Record<Tab,string>={buyers:'Buyers',hashtags:'Hashtags',missing:'Missing items',refunds:'Refunds'};
type Order={id:string;name:string;hashtags:string[];done:boolean;spreadsheet_url:string};
type Quantities=Partial<Record<Exclude<Status,"pending">,number>>;
const quantityStatuses=["packed","unable_to_find","find_vinny","not_secured"] as const;
type Item={id:string;name:string;order_id:string;quantity:number;variation:string;pack_quantity:number;quantities:Quantities;revision:number;status:Status;drive_url:string};
type Addition={id:string;name:string;order_id:string;quantity:number;status:Status;drive_url?:string};
type Change={id:string;revision:number;status:Status;quantities?:Quantities};
type Draft={changes:Change[];additions:Addition[];message:string;receipt?:{message_id:number;order_ids:string[];text:string}};
type ReportLine={id:string;name:string;quantity:number;status:'pending'|'packed'|'passed'};
type ReportEdit={id:string;revision:number;reference:string;lines:ReportLine[]};
type Report=ReportEdit&{reference:string;description:string;status:string;drive_url:string};
const emptyDraft=():Draft=>({changes:[],additions:[],message:''});
const matches=(value:string,query:string)=>value.toLowerCase().replace(/^#/,'').includes(query.trim().toLowerCase().replace(/^#/,''));
const errorText=(error:unknown)=>error instanceof Error?error.message:String(error);
const sheetUrl=(url:string)=>/^https:\/\/(?:docs|drive)\.google\.com\//i.test(url)?url:'';

export function PackingWorkspace(){
 const [auth,setAuth]=useState<boolean|null>(null),[password,setPassword]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const [search,setSearch]=useState(''),[offset,setOffset]=useState(0),[buyers,setBuyers]=useState<Buyer[]>([]),[total,setTotal]=useState(0),[workspace,setWorkspace]=useState(''),[loading,setLoading]=useState(false);
 const [refreshCount,setRefreshCount]=useState(0);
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
 },[auth,buyer,search,offset,tab,hashtag,showingTags,refreshCount]);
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
     {tab==='buyers'&&!hashtag&&<MmuQueue onOpen={setBuyer}/>}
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
      :tab==='refunds'?buyers.map(entry=><RefundBuyerRow key={entry.id} buyer={entry} onOpen={()=>setBuyer(entry)} onChanged={()=>setRefreshCount(value=>value+1)}/>)
      :buyers.map(entry=><button key={entry.id} className="pw-buyer" disabled={loading} onClick={()=>setBuyer(entry)}>
       <span className="pw-avatar">{(entry.display_name||entry.username||'?').split(/\s+/).slice(0,2).map(part=>part[0]).join('').toUpperCase()}</span>
       <span><strong>{entry.display_name||entry.username||'Unnamed buyer'}</strong>{entry.username&&<small>@{entry.username}</small>}{!!entry.count&&<small>{entry.count} open reports</small>}{entry.follow_up&&<small>Follow up</small>}</span>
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
 const [orders,setOrders]=useState<Order[]>([]),[reports,setReports]=useState<Report[]>([]),[refunds,setRefunds]=useState<RefundRow[]>([]),[items,setItems]=useState<Item[]>([]);
 const [query,setQuery]=useState(initialQuery),[selected,setSelected]=useState<string[]>([]),[loaded,setLoaded]=useState<string[]>([]);
 const [loading,setLoading]=useState(true),[busy,setBusy]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const [adding,setAdding]=useState(''),[itemName,setItemName]=useState(''),[qty,setQty]=useState(1),[driveLink,setDriveLink]=useState('');
 const [telegram,setTelegram]=useState(false),[sent,setSent]=useState(false),[composerOpen,setComposerOpen]=useState(!!draft.message);
 const work=useRef(false);
 const [stage,setStage]=useState<PackingStage>('not_packing'),[mmuDate,setMmuDate]=useState(''),[followUp,setFollowUp]=useState(!!buyer.follow_up);
 const [modal,setModal]=useState<'hashtag'|'refund'|null>(null),[editing,setEditing]=useState<Order|null>(null);
 const [tag,setTag]=useState(''),[sheet,setSheet]=useState(''),[modalError,setModalError]=useState('');
 const [refundItem,setRefundItem]=useState(''),[refundName,setRefundName]=useState(''),[refundReason,setRefundReason]=useState('cannot_find');
 const [refundNotes,setRefundNotes]=useState(''),[refundCurrency,setRefundCurrency]=useState('SGD'),[refundAmount,setRefundAmount]=useState(''),[refundRate,setRefundRate]=useState('');
 const [refundOrder,setRefundOrder]=useState(''),[refundOptions,setRefundOptions]=useState<Item[]>([]);
 const polling=useRef<number|null>(null), mounted=useRef(false), refundRequest=useRef(0);
 const endpoint='/packing-workspace/buyers/'+encodeURIComponent(buyer.id);
 const loadRefunds=async()=>setRefunds((await api(endpoint+'/refunds')).refunds);

 const summary=async()=>{const value=await api('/packing-workspace/buyers/'+encodeURIComponent(buyer.id)+(showRefunds?'?refunds=true':''));setOrders(value.orders);setReports(value.reports);setRefunds(value.refunds||[]);setStage(value.stage);setMmuDate(value.mmu_date);setFollowUp(!!value.buyer.follow_up)};
 useEffect(()=>{
  mounted.current=true;
  summary().catch(reason=>setError(errorText(reason))).finally(()=>setLoading(false));
  return()=>{mounted.current=false;if(polling.current!==null)window.clearTimeout(polling.current)};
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
 const [reportEdit,setReportEdit]=useState<ReportEdit|null>(null);
 const [composedFrom,setComposedFrom]=useState('');
 const quantities=(item:Item):Quantities=>{
  const change=changes.get(item.id);
  return change?.quantities??(change?(change.status==='pending'?{}:{[change.status]:item.pack_quantity}):item.quantities);
 };
 const packingSnapshot=JSON.stringify({
  orders:loaded,
  items:items.map(item=>[item.id,...quantityStatuses.map(state=>quantities(item)[state]||0)]),
  additions:draft.additions,
  reports:reports.flatMap(report=>report.lines.filter(line=>line.status==='packed').map(line=>[report.id,line.id,line.name,line.quantity])),
 });
 const updateQuantity=(item:Item,state:typeof quantityStatuses[number],value:number)=>{
  if(!Number.isInteger(value)||value<0)return;
  const next={...quantities(item),[state]:value};
  if(Object.values(next).reduce((a,b)=>a+b,0)>item.pack_quantity){setError('The entered quantities exceed the remaining quantity.');return}
  setError('');
  setDraft(previous=>({...previous,changes:[
   ...previous.changes.filter(change=>change.id!==item.id),
   {id:item.id,revision:changes.get(item.id)?.revision??item.revision,status:'pending',quantities:next},
  ]}));
 };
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
   const packed=base.map(item=>({name:item.name+(item.variation?' ('+item.variation+')':''),quantity:quantities(item).packed||0}))
    .concat(added.filter(item=>item.status==='packed')).filter(item=>item.quantity>0);
   if(!packed.length)return [];
   const title=order.hashtags[0]||order.name;
   return ['- '+title,...packed.map(item=>'  • '+item.name+' × '+item.quantity)];
  });
  const replacements=reports.flatMap(report=>report.lines.filter(line=>line.status==='packed')
   .map(line=>'  • '+line.name+' × '+line.quantity+(report.reference?' ('+report.reference+')':'')));
  if(replacements.length)lines.push('- Missing items found',...replacements);
  if(!lines.length){
   const hasIssues=items.some(item=>quantityStatuses.slice(1).some(state=>quantities(item)[state]))||
    draft.additions.some(item=>item.status!=='pending');
   if(!hasIssues)throw new Error('Enter packed quantities or packing issues before forming the message.');
   lines.push('We don’t have any items ready for you in this packing round. We’ll follow up on the outstanding items.');
  }
  const message=[buyer.username?'@'+buyer.username.replace(/^@/,''):'', 'Hello! This is a notification from Oshikatsu World. We’ve packed the following items for you:', '', ...lines].filter((line,index)=>line||index===2).join('\n');
  setDraft(previous=>({...previous,message}));setComposedFrom(packingSnapshot);setSent(false);setComposerOpen(true);
 });
 const syncBilling=()=>run('Starting billing sync…',async()=>{
  const job=await api('/sync/buyers/'+encodeURIComponent(buyer.id),'POST');
  if(!mounted.current)return;
  setNotice('Billing sync started. Orders refresh when it finishes.');
  const check=async()=>{
   try{
    const result=await api('/imports/'+encodeURIComponent(job.id));
    if(!mounted.current)return;
    if(['running','pending'].includes(result.job_status)){polling.current=window.setTimeout(check,2500);return}
    polling.current=null;
    await summary();
    const failed=['failed','cancelled','interrupted','paused','completed_with_errors'].includes(result.job_status);
    setNotice(failed?'Billing sync ended with '+result.job_status.replaceAll('_',' ')+'.':'Billing sync finished. Orders refreshed.');
   }catch(reason){polling.current=null;setError(errorText(reason))}
  };
  polling.current=window.setTimeout(check,1500);
 });
 const changeStage=(value:PackingStage)=>run('Updating packing status…',async()=>{
  const result=await api(endpoint+'/stage','PUT',{status:value});setStage(result.status);setMmuDate(result.date);
 });
 const openOrder=(order:Order|null)=>{
  setEditing(order);setTag(order?.hashtags[0]||'');setSheet(order?.spreadsheet_url||'');setModalError('');setModal('hashtag');
 };
 const saveModal=async(event:React.FormEvent)=>{
  event.preventDefault();setModalError('');
  if(work.current)return;
  work.current=true;setBusy('Saving…');
  try{
   if(modal==='hashtag'){
    if(editing)await api('/packing-workspace/orders/'+encodeURIComponent(editing.id),'PATCH',{hashtag:tag,original_hashtag:editing.hashtags[0]||null,spreadsheet_url:sheet});
    else await api(endpoint+'/orders','POST',{hashtag:tag});
    await summary();
   }else{
    const order=orders.find(row=>row.id===refundOrder);
    await api(endpoint+'/refunds','POST',{item_id:refundItem||null,name:refundName,hashtag:order?.hashtags[0]||'',
     reason:refundReason,notes:refundNotes,amount:refundAmount,currency:refundCurrency,rate:refundCurrency.toUpperCase()==='SGD'?null:refundRate});
    await loadRefunds();
   }
   setModal(null);setNotice(modal==='refund'?'Refund tracking added.':'Hashtag saved.');
  }catch(reason){setModalError(errorText(reason))}finally{work.current=false;setBusy('')}
 };
 const openRefund=()=>{
  setRefundName('');setRefundOrder('');setRefundItem('');setRefundOptions([]);setRefundReason('cannot_find');
  setRefundNotes('');setRefundAmount('');setRefundCurrency('SGD');setRefundRate('');setModalError('');setModal('refund');
 };
 const chooseRefundOrder=async(id:string)=>{
  setRefundOrder(id);setRefundItem('');setRefundOptions([]);setModalError('');
  const request=++refundRequest.current;
  if(id)try{const result=await api(endpoint+'/items','POST',{order_ids:[id]});if(request===refundRequest.current)setRefundOptions(result.items)}catch(reason){if(request===refundRequest.current)setModalError(errorText(reason))}
 };
 const uploadDrive=async(file?:File)=>{
  if(!file)return;
  if(file.size>2*1024*1024||!['image/jpeg','image/png'].includes(file.type)){setError('Choose a JPG or PNG up to 2 MB.');return}
  await run('Uploading to Drive…',async()=>{const result=await api('/packing-workspace/drive-photo','POST',file);setDriveLink(result.url);setNotice('Photo uploaded. Add the item to your draft.')});
 };
 const orderChoice=(order:Order)=><div key={order.id} className="pw-order-control"><label className={'pw-order-choice'+(selected.includes(order.id)?' selected':'')}>
  <input type="checkbox" checked={selected.includes(order.id)} disabled={!!busy} onChange={()=>toggle(order.id)}/>
  <span><strong>{order.hashtags.join(' · ')||order.name}</strong>{order.hashtags.length>0&&<small>{order.name}</small>}</span>
 </label><button type="button" className="pw-icon pw-order-remove" aria-label={'Remove '+(order.hashtags[0]||order.name)} disabled={!!busy} onClick={()=>{
  if(!window.confirm('Remove this hashtag from this buyer’s packing view? The order history stays saved.'))return;
  void run('Removing hashtag…',async()=>{
   await api(endpoint+'/orders/'+encodeURIComponent(order.id),'DELETE');
   setSelected(previous=>previous.filter(id=>id!==order.id));setLoaded(previous=>previous.filter(id=>id!==order.id));
   await summary();
  });
 }}><X size={15}/></button></div>;
 return <>
  <button className="pw-back" onClick={onBack}><ArrowLeft size={17}/> {returnLabel}</button>
  <div className="pw-page-heading"><h1>{buyer.display_name||buyer.username||'Buyer'}</h1>{buyer.username&&<p>@{buyer.username}</p>}</div>
  <section className="pw-card pw-buyer-actions">
   <div className="pw-actions">
    {stage==='not_packing'?<button className="pw-primary" disabled={!!busy||loading} onClick={()=>changeStage('not_started')}>Start packing</button>:<label>Packing status<select aria-label="Packing status" value={stage} disabled={!!busy} onChange={event=>changeStage(event.target.value as PackingStage)}>
     {Object.entries(packingStages).map(([value,label])=><option key={value} value={value}>{label}</option>)}
    </select></label>}
    {stage!=='not_packing'&&mmuDate&&<span className="pw-helper">{mmuDate} MMU</span>}
    <button className="pw-button" disabled={!!busy||polling.current!==null} onClick={syncBilling}>Sync new Telegram bills</button>
    <button className="pw-button" disabled={!!busy} onClick={openRefund}>Start refund tracking</button>
    <button className="pw-button" aria-pressed={followUp} disabled={!!busy} onClick={()=>run('Updating follow-up…',async()=>{
     await api('/buyers/'+encodeURIComponent(buyer.id)+'/tags','PATCH',{tag:'Follow up',enabled:!followUp});setFollowUp(!followUp);
    })}>{followUp?'Remove follow-up tag':'Tag for follow-up'}</button>
   </div>
  </section>
  <section className="pw-card pw-order-section">
   <div className="pw-section-head"><h2>Orders</h2><label className="pw-search"><Hash size={18}/><input aria-label="Search buyer hashtags" placeholder="Find a hashtag or order" value={query} onChange={event=>setQuery(event.target.value)}/></label><button className="pw-button" disabled={!!busy} onClick={()=>openOrder(null)}><Plus size={15}/> Add hashtag</button></div>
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
   <button className="pw-button" disabled={!!busy} onClick={()=>setReportEdit({id:crypto.randomUUID(),revision:0,reference:'',lines:[{id:crypto.randomUUID(),name:'',quantity:1,status:'pending'}]})}>Add missing report</button>
   {reports.length?reports.map(report=><article key={report.id}><strong>{report.reference||'Missing item'}</strong> <small>{report.status}</small>
    <ul>{report.lines.map(line=><li key={line.id}>{line.name} × {line.quantity} · {line.status==='passed'?'Found and passed':line.status}</li>)}</ul>
    {report.drive_url&&<a className="pw-link" href={report.drive_url} target="_blank" rel="noreferrer">Open Drive photo <ExternalLink size={13}/></a>}
    <button className="pw-button" disabled={!!busy} onClick={()=>setReportEdit({id:report.id,revision:report.revision,reference:report.reference,lines:report.lines})}>Edit report items</button>
   </article>):<p className="pw-state">No missing item reports.</p>}

  </details>
  {(showRefunds||refunds.length>0)&&<details className="pw-card pw-reports" open>
   <summary>Refund follow-up</summary><Refunds buyerId={buyer.id} rows={refunds} onChanged={loadRefunds}/>
  </details>}
  {loadedOrders.map(order=><section className="pw-card pw-loaded" key={order.id}>
   <div className="pw-section-head"><div><h2>{order.hashtags.join(' · ')||order.name}</h2>{order.hashtags.length>0&&<p>{order.name}</p>}</div>
    <div className="pw-actions">{sheetUrl(order.spreadsheet_url)&&<a className="pw-button" href={order.spreadsheet_url} target="_blank" rel="noreferrer">Open spreadsheet <ExternalLink size={15}/></a>}<button className="pw-button" disabled={!!busy} onClick={()=>openOrder(order)}>Edit hashtag &amp; link</button></div></div>
   {items.filter(item=>item.order_id===order.id).map(item=><div className="pw-item" key={item.id}>
    <div><strong>{item.name}</strong><small>{[item.variation,'× '+item.quantity].filter(Boolean).join(' · ')}</small>
     {item.drive_url&&<DrivePicture url={item.drive_url}/>}</div>
    {item.pack_quantity>0?<div className="pw-quantities">{quantityStatuses.map(value=><label key={value}>{statuses[value]}
     <input type="number" min={0} max={item.pack_quantity} aria-label={statuses[value]+' quantity for '+item.name}
      value={quantities(item)[value]||0} disabled={!!busy} onChange={event=>updateQuantity(item,value,Number(event.target.value))}/>
    </label>)}<small>Pending: {item.pack_quantity-Object.values(quantities(item)).reduce((a,b)=>a+b,0)}</small></div>:<small>No quantity left to pack</small>}

   </div>)}
   {draft.additions.filter(item=>item.order_id===order.id).map(item=><div className="pw-item" key={item.id}>
    <div><strong>{item.name}</strong><small>× {item.quantity} · Draft item</small>{item.drive_url&&<DrivePicture url={item.drive_url}/>}</div>
    <select aria-label={'Packing status for '+item.name} disabled={!!busy} value={item.status} onChange={event=>{
     const value=event.target.value as Status;
     setDraft(previous=>({...previous,additions:previous.additions.map(row=>row.id===item.id?{...row,status:value}:row)}));
    }}>{Object.entries(statuses).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select>
    <button className="pw-button" disabled={!!busy} onClick={()=>setDraft(previous=>({...previous,additions:previous.additions.filter(row=>row.id!==item.id)}))}>Remove</button>
   </div>)}
   {adding===order.id?<form className="pw-item-form" onSubmit={event=>{
    event.preventDefault();if(!itemName.trim()||!Number.isInteger(qty)||qty<1)return;
    if(driveLink.trim()&&!sheetUrl(driveLink.trim())){setError('Enter a Google Drive photo link.');return}
    setDraft(previous=>({...previous,additions:[...previous.additions,{id:crypto.randomUUID(),order_id:order.id,name:itemName.trim(),quantity:qty,status:'pending',drive_url:driveLink.trim()}]}));setAdding('');setItemName('');setQty(1);setDriveLink('');
   }}><label>Item name<input value={itemName} maxLength={500} onChange={event=>setItemName(event.target.value)} required/></label>
    <label>Quantity<input type="number" min="1" max="10000" value={qty} onChange={event=>setQty(Number(event.target.value))} required/></label>
    <label>Google Drive photo link<input type="url" value={driveLink} onChange={event=>setDriveLink(event.target.value)} placeholder="Optional"/></label>
    <label className="pw-photo-drop" onDragOver={event=>event.preventDefault()} onDrop={event=>{event.preventDefault();void uploadDrive(event.dataTransfer.files[0])}}>Choose or drop a photo<input type="file" accept="image/jpeg,image/png" disabled={!!busy} onChange={event=>void uploadDrive(event.target.files?.[0])}/></label>
    <button className="pw-primary" disabled={!!busy}>Add to draft</button><button type="button" className="pw-button" onClick={()=>setAdding('')}>Cancel</button></form>
   :<button className="pw-button pw-add" disabled={!!busy} onClick={()=>{setAdding(order.id);setItemName('');setQty(1);setDriveLink('')}}><Plus size={17}/> Add items</button>}
  </section>)}
  {(reports.some(report=>report.lines.some(line=>line.status==='packed'))||loaded.length>0||draft.changes.length>0||draft.additions.length>0||!!draft.message)&&<section className="pw-card pw-save">
   <div className="pw-actions"><button className="pw-button" disabled={!!busy} onClick={saveLocally}>Save locally</button>
    <button className="pw-primary" disabled={!!busy||!draft.changes.length&&!draft.additions.length} onClick={saveToSheets}>Save to Google Sheets</button>
    <button className="pw-button" disabled={!!busy||!!draft.receipt} onClick={compose}>Form packing message</button></div>
  </section>}
  {composerOpen&&<section className="pw-card pw-composer"><h2>Packing message</h2><label>Message<textarea rows={7} maxLength={4096} value={draft.message} disabled={!!busy} onChange={event=>{setDraft(previous=>({...previous,message:event.target.value}));setSent(false)}}/></label>
   <div className="pw-actions"><button className="pw-button" disabled={!!busy} onClick={()=>run('Copying…',async()=>{await navigator.clipboard.writeText(draft.message);setNotice('Message copied.')})}><Clipboard size={16}/> Copy message</button>
    <button className="pw-primary" disabled={!!busy||(!draft.receipt&&(!telegram||sent||!draft.message.trim()))} onClick={()=>{
     if(draft.receipt||window.confirm('Send to your Telegram channel, record packed quantities as collected, and move packing issues to missing reports?'))void run('Finishing packing…',async()=>{
      let receipt=draft.receipt;
      if(!receipt){
       if(composedFrom!==packingSnapshot)throw new Error('Packing changed. Form the packing message again before sending.');
       if(draft.changes.some(change=>!items.some(item=>item.id===change.id))||draft.additions.some(item=>!loaded.includes(item.order_id)))throw new Error('Load all orders with draft changes before sending.');
       await api(endpoint,'PUT',{changes:draft.changes,additions:draft.additions});
       const finish={order_ids:loaded,text:draft.message};
       await api(endpoint+'/check-finish','POST',{...finish,message_id:0});
       const result=await api('/packing-workspace/telegram','POST',{text:draft.message});
       receipt={...finish,message_id:result.message_id};
       const pending={...emptyDraft(),message:draft.message,receipt};
       setDraft(pending);
       try{localStorage.setItem(key,JSON.stringify(pending))}catch{/* Receipt remains available in this page. */}
      }
      try{await api(endpoint+'/finish','POST',receipt)}catch(reason){throw new Error('Telegram confirmed delivery. Retry finishing packing to save the results. '+errorText(reason))}
      setSent(true);setDraft(emptyDraft());setComposerOpen(false);
      try{localStorage.removeItem(key)}catch{/* The saved receipt is safe to retry. */}
      setNotice('Sent to Telegram. Packing results saved.');
      await summary();await loadItems(loaded);
     });
    }}><Send size={16}/> {draft.receipt?'Retry saving packing results':'Send to Telegram channel'}</button></div>
   {!telegram&&<p className="pw-helper">Configure the Telegram channel to send from Bobkatsu. You can copy the message now.</p>}
  </section>}
  {reportEdit&&<WorkspaceModal title="Missing report items" onClose={()=>{if(!busy)setReportEdit(null)}}>
   <form className="pw-stack" onSubmit={event=>{event.preventDefault();void run('Saving missing report…',async()=>{
    await api(endpoint+'/missing-report','PUT',reportEdit);setReportEdit(null);await summary();
   })}}>
    <label>Hashtag or reference<input value={reportEdit.reference} onChange={event=>setReportEdit({...reportEdit,reference:event.target.value})}/></label>
    {reportEdit.lines.map(line=>{
     const update=(patch:Partial<ReportLine>)=>setReportEdit({...reportEdit,lines:reportEdit.lines.map(row=>row.id===line.id?{...row,...patch}:row)});
     return <div className="pw-actions" key={line.id}>
      <label>Item<input required value={line.name} onChange={event=>update({name:event.target.value})}/></label>
      <label>Quantity<input required type="number" min={1} max={10000} value={line.quantity} onChange={event=>update({quantity:Number(event.target.value)})}/></label>
      <label>Status<select value={line.status} onChange={event=>update({status:event.target.value as ReportLine['status']})}>
       <option value="pending">Pending</option><option value="packed">Packed</option><option value="passed">Found and passed previously</option>
      </select></label>
      <button className="pw-button" type="button" disabled={reportEdit.lines.length===1} onClick={()=>setReportEdit({...reportEdit,lines:reportEdit.lines.filter(row=>row.id!==line.id)})}>Remove line</button>
     </div>;
    })}
    <button className="pw-button" type="button" onClick={()=>setReportEdit({...reportEdit,lines:[...reportEdit.lines,{id:crypto.randomUUID(),name:'',quantity:1,status:'pending'}]})}>Add item line</button>
    <button className="pw-primary" disabled={!!busy}>Save missing report</button>
    {error&&<p role="alert">{error}</p>}
   </form>
  </WorkspaceModal>}
  {modal&&<WorkspaceModal title={modal==='refund'?'Start refund tracking':editing?'Edit hashtag and spreadsheet':'Add hashtag'} onClose={()=>{if(!busy)setModal(null)}}>
   <form className="pw-stack" onSubmit={saveModal}>
    {modal==='hashtag'?<>
     <label>Hashtag<input value={tag} onChange={event=>setTag(event.target.value)} placeholder="#CF23" required/></label>
     {editing&&<><label>Spreadsheet link<input type="url" value={sheet} onChange={event=>setSheet(event.target.value)} placeholder="https://docs.google.com/spreadsheets/…"/></label><p className="pw-helper">This updates the hashtag and link for every buyer with this hashtag.</p></>}
    </>:<>
     <label>Hashtag or order<select value={refundOrder} onChange={event=>void chooseRefundOrder(event.target.value)}><option value="">No linked order</option>{orders.map(order=><option key={order.id} value={order.id}>{order.hashtags.join(', ')||order.name}</option>)}</select></label>
     {!!refundOptions.length&&<label>Purchased item<select value={refundItem} onChange={event=>setRefundItem(event.target.value)}><option value="">Enter my own item</option>{refundOptions.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>}
     {!refundItem&&<label>Item name<input value={refundName} onChange={event=>setRefundName(event.target.value)} required/></label>}
     <label>Reason<select value={refundReason} onChange={event=>setRefundReason(event.target.value)}><option value="cannot_find">Cannot find</option><option value="unsecured">Unsecured</option><option value="other">Other</option></select></label>
     <label>Notes<textarea value={refundNotes} onChange={event=>setRefundNotes(event.target.value)} rows={2}/></label>
     <div className="pw-actions"><label>Currency<input value={refundCurrency} onChange={event=>setRefundCurrency(event.target.value.toUpperCase())} pattern="[A-Za-z]{3}" maxLength={3} required/></label>
     <label>Cost<input type="number" min="0" step="0.0001" value={refundAmount} onChange={event=>setRefundAmount(event.target.value)} required/></label></div>
     {refundCurrency.toUpperCase()!=='SGD'&&<label>SGD per 1 {refundCurrency||'unit'}<input type="number" min="0.00000001" step="0.00000001" value={refundRate} onChange={event=>setRefundRate(event.target.value)} required/></label>}
    </>}
    <button className="pw-primary" disabled={!!busy}>{busy||'Save'}</button>
    {modalError&&<p className="pw-error" role="alert">{modalError}</p>}
   </form>
  </WorkspaceModal>}
  {(busy||notice)&&<div className="pw-notice" role="status">{!busy&&<Check size={16}/>} {busy||notice}</div>}
  {error&&<p className="pw-error" role="alert">{error}</p>}
 </>;
}
