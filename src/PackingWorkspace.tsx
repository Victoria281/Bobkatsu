import React,{useEffect,useMemo,useRef,useState} from 'react';
import {ArrowLeft,ArrowRight,Check,ChevronRight,Clipboard,ExternalLink,Flower2,Hash,LogOut,Minus,Plus,Search,Send,Users} from 'lucide-react';
import {api} from './model';
import './packing-workspace.css';
import {DrivePicture,MmuQueue,OtherRefundBuyers,RefundBuyerRow,WorkspaceModal,packingStages,type PackingStage,type RefundGroup} from './PackingExtras';
import {BuyerRefunds} from './BuyerRefunds';
import {BillingSync,HashtagRefunds} from './WorkspaceBatches';
import {readWorkspaceRoute,sectionRoute,workspacePath,type BuyerTab,type WorkspaceRoute,type WorkspaceTab} from './workspaceRoute';

const statuses={
 packed:'Packed',unable_to_find:'Unable to find',pending:'Pending',not_secured:'Not secured',find_vinny:'Find Vinny',to_pack:'To pack',
};
type Status=keyof typeof statuses;
type Buyer={id:string;display_name:string;username:string;count?:number;refund_total?:number|null;refund_amounts_pending?:number;refund_group?:RefundGroup;review_count?:number;follow_up?:boolean};
type Tab=WorkspaceTab;
const tabs:Record<Tab,string>={mmu:'MMU',buyers:'Buyers',hashtags:'Hashtags',missing:'Missing items',refunds:'Refunds',hashtag_refunds:'Hashtag refunds',billing_sync:'Billing sync'};
type Order={id:string;name:string;hashtags:string[];done:boolean;spreadsheet_url:string};
type Quantities=Partial<Record<Exclude<Status,"pending">,number>>;
const quantityStatuses=["packed","unable_to_find","find_vinny","not_secured","to_pack"] as const;
type Item={id:string;name:string;order_id:string;quantity:number;variation:string;pack_quantity:number;refund_pending_quantity:number;reopenable_quantity:number;unit_price:number|null;line_total:number|null;currency:string;quantities:Quantities;revision:number;status:Status;drive_url:string};
type Addition={id:string;name:string;order_id:string;quantity:number;status:Status;drive_url?:string;line_total?:number};
type Change={id:string;revision:number;status:Status;quantities?:Quantities};
type Draft={changes:Change[];additions:Addition[];message:string;receipt?:{message_id:number;order_ids:string[];text:string;mmu_date?:string}};
type ReportLine={id:string;name:string;quantity:number;status:'pending'|'to_pack'|'packed'|'passed'};
type ReportEdit={id:string;revision:number;reference:string;lines:ReportLine[]};
type Report=ReportEdit&{reference:string;description:string;status:string;drive_url:string};
const emptyDraft=():Draft=>({changes:[],additions:[],message:''});
const matches=(value:string,query:string)=>value.toLowerCase().replace(/^#/,'').includes(query.trim().toLowerCase().replace(/^#/,''));
const errorText=(error:unknown)=>error instanceof Error?error.message:String(error);
const formatPrice=(amount:number,currency:string)=>new Intl.NumberFormat('en-SG',{
 style:'currency',currency:/^[a-z]{3}$/i.test(currency)?currency:'SGD',maximumFractionDigits:4,
}).format(amount);
const sheetUrl=(url:string)=>/^https:\/\/(?:docs|drive)\.google\.com\//i.test(url)?url:'';

export function PackingWorkspace(){
 const [auth,setAuth]=useState<boolean|null>(null),[password,setPassword]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const [route,setRoute]=useState(readWorkspaceRoute);
 const {tab,buyerId,hashtag,orderScope,search,offset}=route;
 const [buyers,setBuyers]=useState<Buyer[]>([]),[total,setTotal]=useState(0),[loading,setLoading]=useState(false);
 const [refreshCount,setRefreshCount]=useState(0),[reviewNotice,setReviewNotice]=useState('');
 const [profile,setProfile]=useState<BuyerSummary|null>(null),[profileError,setProfileError]=useState('');
 const [hashtags,setHashtags]=useState<{id:string;name:string;kind:'hashtag'|'order'}[]>([]);
 const [billingOpened,setBillingOpened]=useState(tab==='billing_sync');
 const [scopeName,setScopeName]=useState('');
 const showingTags=tab==='hashtags'&&!hashtag&&!orderScope;
 const filterLabel=hashtag||(orderScope?scopeName:'');
 const navigate=(next:WorkspaceRoute,replace=false)=>{
  const path=workspacePath(next);
  if(location.pathname+location.search!==path){
   if(replace)history.replaceState(null,'',path);
   else history.pushState(null,'',path);
  }
  setRoute(next);
 };
 const pickTab=(next:Tab)=>{
  if(next!==tab){setBuyers([]);setReviewNotice('')}
  navigate(sectionRoute(next));
 };
 const openBuyer=(buyer:Buyer)=>navigate({...route,buyerId:buyer.id,profile:tab==='refunds'?'refunds':'packing',orders:[]});
 const closeBuyer=()=>navigate({...route,buyerId:undefined,profile:'packing',orders:[]});
 const refundGroup=(group:RefundGroup)=>buyers.filter(entry=>entry.refund_group===group).map(entry=>
  <RefundBuyerRow key={entry.id} buyer={entry} onOpen={()=>openBuyer(entry)} onChanged={()=>setRefreshCount(value=>value+1)}/>);
 useEffect(()=>{
  const onPop=()=>setRoute(readWorkspaceRoute());
  window.addEventListener('popstate',onPop);
  return()=>window.removeEventListener('popstate',onPop);
 },[]);
 useEffect(()=>{if(tab==='billing_sync')setBillingOpened(true)},[tab]);
 useEffect(()=>{
  if(!auth||!buyerId)return;
  let active=true;
  setProfile(null);setProfileError('');
  api('/packing-workspace/buyers/'+encodeURIComponent(buyerId))
   .then(value=>{if(active)setProfile(value)})
   .catch(reason=>{if(active)setProfileError(errorText(reason))});
  return()=>{active=false};
 },[auth,buyerId]);
 useEffect(()=>{
  let active=true;
  api('/auth/session').then(()=>{if(active)setAuth(true)}).catch(()=>{if(active)setAuth(false)});
  return()=>{active=false};
 },[]);
 useEffect(()=>{
  if(!auth||buyerId||tab==='hashtag_refunds'||tab==='billing_sync'||tab==='mmu')return;
  let active=true;
  setLoading(true);setError('');
  const timer=window.setTimeout(()=>{
   const query=new URLSearchParams({search,offset:String(offset)});
   if(!showingTags){query.set('view',tab==='hashtags'?'buyers':tab);if(hashtag)query.set('hashtag',hashtag)}
   if(tab==='refunds')query.set('group_refunds','true');
   if(showingTags)query.set('include_orders','true');
   if(orderScope)query.set('order_id',orderScope);
   api('/packing-workspace/'+(showingTags?'hashtags':'buyers')+'?'+query)
    .then(value=>{if(active){setTotal(value.total);if(showingTags)setHashtags(value.hashtags);else{setBuyers(value.buyers);if(orderScope)setScopeName(value.order_name||'Order')}}})
    .catch(reason=>{if(active)setError(errorText(reason))})
    .finally(()=>{if(active)setLoading(false)});
  },search?180:0);
  return()=>{active=false;window.clearTimeout(timer)};
 },[auth,buyerId,search,offset,tab,hashtag,orderScope,showingTags,refreshCount]);
 return <div className="pw-shell">
  <header className="pw-header"><div className="pw-header-inner">
   <button className="pw-brand" onClick={()=>pickTab('buyers')}><span><Flower2 size={19}/></span> Oshikatsu World</button>
   {auth&&<div className="pw-actions">
    <button className="pw-icon" aria-label="Sign out" onClick={async()=>{try{await api('/auth/logout','POST');setAuth(false);setProfile(null);setBuyers([]);setPassword('')}catch(reason){setError(errorText(reason))}}}><LogOut size={18}/></button>
   </div>}
  </div></header>
  <main className="pw-main">
   {auth&&<nav className="pw-tabs" aria-label="Workspace sections">{(Object.keys(tabs) as Tab[]).map(value=>
    <button type="button" key={value} className={tab===value?'active':''} aria-pressed={tab===value} onClick={()=>pickTab(value)}>{tabs[value]}</button>)}</nav>}
   {auth&&billingOpened&&<div hidden={tab!=='billing_sync'}><BillingSync/></div>}
   {auth===null?<p role="status" className="pw-state">Checking session…</p>:!auth?
    <section className="pw-card pw-login"><h1>Order workspace</h1><form onSubmit={async event=>{
     event.preventDefault();setBusy(true);setError('');
     try{await api('/auth/login','POST',{password});setAuth(true);setPassword('')}catch(reason){setError(errorText(reason))}finally{setBusy(false)}
    }}><label>Admin password<input type="password" autoComplete="current-password" value={password} onChange={event=>setPassword(event.target.value)} required/></label>
     <button className="pw-primary" disabled={busy}>{busy?'Signing in…':'Sign in'}</button></form></section>
    :tab==='billing_sync'?null:tab==='hashtag_refunds'?<HashtagRefunds/>
    :buyerId?(profile?.buyer.id===buyerId?<BuyerOrders key={buyerId} initial={profile} initialQuery={hashtag||profile.orders.find(order=>order.id===orderScope)?.name||''}
     profileTab={route.profile} onProfileTab={next=>navigate({...route,profile:next})} routeOrders={route.orders}
     onOrdersLoaded={ids=>navigate({...route,orders:ids})} returnLabel={filterLabel||tabs[tab]} onBack={closeBuyer}/>:
     <section className="pw-card pw-directory"><button className="pw-back" onClick={closeBuyer}><ArrowLeft size={17}/> {tabs[tab]}</button>
      <p className={profileError?'pw-error':'pw-state'} role={profileError?'alert':'status'}>{profileError||'Loading buyer…'}</p></section>)
    :tab==='mmu'?<MmuQueue onOpen={openBuyer}/>:<>
     {(hashtag||orderScope)&&<button className="pw-back" onClick={()=>pickTab('hashtags')}><ArrowLeft size={17}/> Hashtags</button>}
     <section className="pw-card pw-directory" aria-label={filterLabel?'Buyers under '+filterLabel:tabs[tab]}>
      {filterLabel&&<div className="pw-section-head"><h2>{filterLabel}</h2></div>}
      <label className="pw-search"><Search size={19}/><input aria-label={showingTags?'Search orders or hashtags':'Search buyers'} placeholder={showingTags?'Search orders or hashtags':'Search name or Telegram username'} value={search} maxLength={100} onChange={event=>navigate({...route,search:event.target.value,offset:0},true)}/></label>
      <div className="pw-list-head"><span>{showingTags?<Hash size={16}/>:<Users size={16}/>} {showingTags?'Order or hashtag':'Buyer'}</span><span>{loading?'Loading…':total+(showingTags?' matches':tab==='refunds'?' buyer groups':' buyers')}</span></div>
      {loading&&!(showingTags?hashtags:buyers).length&&<p className="pw-state" role="status">Loading…</p>}
      {!loading&&!(showingTags?hashtags:buyers).length&&!error&&<p className="pw-state">{showingTags?'No orders or hashtags found.':'No buyers found.'}</p>}
      <div aria-busy={loading}>{showingTags?hashtags.map(tag=><button key={tag.kind+tag.id} className="pw-buyer" disabled={loading} onClick={()=>{
       setBuyers([]);setLoading(true);
       if(tag.kind==='order'){setScopeName(tag.name);navigate({...sectionRoute('hashtags'),orderScope:tag.id})}
       else navigate({...sectionRoute('hashtags'),hashtag:tag.name});
      }}><span className="pw-avatar"><Hash size={18}/></span><strong>{tag.name}</strong><ChevronRight size={19}/></button>)
      :tab==='refunds'?<>
       {(['urgent','vinny_to_check'] as const).map(group=>{
        const rows=refundGroup(group);
        return rows.length>0&&<section key={group} className="pw-refund-group" aria-label={group==='urgent'?'Urgent':'Vinny to check'}>
         <h3>{group==='urgent'?'Urgent':'Vinny to check'}</h3>{rows}
        </section>;
       })}
       {reviewNotice&&<p className="pw-state" role="status">{reviewNotice}</p>}
       {buyers.some(entry=>entry.refund_group==='other')&&<OtherRefundBuyers key={search+':'+offset}
        buyers={buyers.filter(entry=>entry.refund_group==='other')} loading={loading} onOpen={openBuyer}
        onChanged={()=>setRefreshCount(value=>value+1)} onMoved={message=>{
         setReviewNotice(message);setRefreshCount(value=>value+1);
         if(offset)navigate({...route,offset:0},true);
        }}/>}
      </>
      :buyers.map(entry=><button key={entry.id} className="pw-buyer" disabled={loading} onClick={()=>openBuyer(entry)}>
       <span className="pw-avatar">{(entry.display_name||entry.username||'?').split(/\s+/).slice(0,2).map(part=>part[0]).join('').toUpperCase()}</span>
       <span><strong>{entry.display_name||entry.username||'Unnamed buyer'}</strong>{entry.username&&<small>@{entry.username}</small>}{!!entry.count&&<small>{entry.count} open reports</small>}{entry.follow_up&&<small>Follow up</small>}</span>
       <ChevronRight size={19}/>
      </button>)}</div>
      {total>60&&<div className="pw-pagination"><button className="pw-button" disabled={!offset||loading} onClick={()=>navigate({...route,offset:offset-60})}>Previous</button>
       <span>{offset+1}–{Math.min(offset+60,total)} of {total}</span>
       <button className="pw-button" disabled={offset+60>=total||loading} onClick={()=>navigate({...route,offset:offset+60})}>Next</button></div>}
     </section>
    </>}
   {error&&<p className="pw-error" role="alert">{error}</p>}
  </main>
 </div>;
}

type BuyerSummary={buyer:Buyer;orders:Order[];reports:Report[];stage:PackingStage;mmu_date:string;workspace_key:string};
function BuyerOrders({initial,initialQuery,profileTab,onProfileTab,routeOrders,onOrdersLoaded,returnLabel,onBack}:{
 initial:BuyerSummary;initialQuery:string;profileTab:BuyerTab;onProfileTab:(tab:BuyerTab)=>void;
 routeOrders:string[];onOrdersLoaded:(ids:string[])=>void;returnLabel:string;onBack:()=>void;
}){
 const {buyer,workspace_key:workspace}=initial;
 const key='packing-workspace:'+workspace+':'+buyer.id;
 const [draft,setDraft]=useState<Draft>(()=>{
  try{const data=JSON.parse(localStorage.getItem(key)||'null');return Array.isArray(data?.changes)&&Array.isArray(data?.additions)?data:emptyDraft()}catch{return emptyDraft()}
 });
 const [orders,setOrders]=useState(initial.orders),[reports,setReports]=useState(initial.reports),[items,setItems]=useState<Item[]>([]);
 const [query,setQuery]=useState(initialQuery),[selected,setSelected]=useState<string[]>([]),[loaded,setLoaded]=useState<string[]>([]);
 const [busy,setBusy]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const [adding,setAdding]=useState(''),[itemName,setItemName]=useState(''),[qty,setQty]=useState(1),[itemCost,setItemCost]=useState(''),[driveLink,setDriveLink]=useState('');
 const [telegram,setTelegram]=useState(false),[sent,setSent]=useState(false),[composerOpen,setComposerOpen]=useState(!!draft.message);
 const work=useRef(false);
 const [stage,setStage]=useState(initial.stage),[mmuDate,setMmuDate]=useState(initial.mmu_date),[followUp,setFollowUp]=useState(!!buyer.follow_up);
 const [modal,setModal]=useState<'hashtag'|null>(null),[editing,setEditing]=useState<Order|null>(null);
 const [priceItem,setPriceItem]=useState<Item|null>(null),[price,setPrice]=useState('');
 const [refundItem,setRefundItem]=useState<Item|Addition|null>(null),[refundQuantity,setRefundQuantity]=useState(1);
 const [tag,setTag]=useState(''),[sheet,setSheet]=useState(''),[modalError,setModalError]=useState('');
 const [hashtagScope,setHashtagScope]=useState<'hashtag'|'order'>('hashtag');
 const [openedRefunds,setOpenedRefunds]=useState(profileTab==='refunds'),[addRefund,setAddRefund]=useState(0);
 const [refundRefresh,setRefundRefresh]=useState(0);
 const polling=useRef<number|null>(null), mounted=useRef(false);
 const endpoint='/packing-workspace/buyers/'+encodeURIComponent(buyer.id);
 const summary=async()=>{const value=await api(endpoint);setOrders(value.orders);setReports(value.reports);setStage(value.stage);setMmuDate(value.mmu_date);setFollowUp(!!value.buyer.follow_up)};
 useEffect(()=>{
  mounted.current=true;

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
 const keepPackingDraft=(next:Draft)=>{
  setDraft(next);
  try{if(localStorage.getItem(key))localStorage.setItem(key,JSON.stringify(next))}
  catch{setError('Saved to Google Sheets. The local packing draft could not be updated.')}
 };
 const reopen=(order:Order,item?:Item)=>{
  const hashtag=item?undefined:order.hashtags[0];
  const target=item?.name||hashtag||order.name;
  if(!window.confirm('Mark '+target+' as not packed for '+(buyer.display_name||buyer.username)+'? Packed or collected units will return to Pending.'))return;
  void run('Reopening for packing…',async()=>{
   const result=await api(endpoint+'/reopen','POST',{order_id:order.id,item_id:item?.id,hashtag});
   const targetOrders=new Set(orders.filter(entry=>entry.id===order.id||hashtag&&entry.hashtags.some(tag=>tag.toLowerCase()===hashtag.toLowerCase())).map(entry=>entry.id));
   let clearedDraft=false;
   keepPackingDraft({...draft,changes:draft.changes.map(change=>{
    const updated=result.items[change.id];
    const loadedItem=items.find(row=>row.id===change.id);
    if(!updated&&(!loadedItem||(item?loadedItem.id!==item.id:!targetOrders.has(loadedItem.order_id))))return change;
    const {packed,...other}=loadedItem?quantities(loadedItem):change.quantities||{};
    if(packed)clearedDraft=true;
    return {...change,status:'pending',quantities:other,
     revision:updated?.from_revision===change.revision?updated.revision:change.revision};
   })});
   await summary();await loadItems(loaded);
   if(result.reopened_units)setNotice(result.reopened_units+' '+(result.reopened_units===1?'unit':'units')+' returned to Pending.');
   else if(result.reopened_orders)setNotice('Order-level collection cleared.');
   else if(clearedDraft||Object.keys(result.items).length)setNotice('Packed marks cleared.');
   else setNotice('No packed units to reopen. Refund, missing and mailed quantities stay in their current states.');
  });
 };
 const orderRouteKey=JSON.stringify(routeOrders);
 const markDone=(order:Order)=>run('Marking as done…',async()=>{
  const itemIds=new Set(items.filter(item=>item.order_id===order.id).map(item=>item.id));
  await api(endpoint+'/mark-done','POST',{
   order_id:order.id,
   changes:draft.changes.filter(change=>itemIds.has(change.id)),
   additions:draft.additions.filter(item=>item.order_id===order.id),
  });
  keepPackingDraft({...draft,changes:draft.changes.filter(change=>!itemIds.has(change.id)),
   additions:draft.additions.filter(item=>item.order_id!==order.id)});
  await summary();await loadItems(loaded);
  setNotice((order.hashtags[0]||order.name)+' moved to Done.');
 });
 useEffect(()=>{
  const ids=(JSON.parse(orderRouteKey) as string[]).filter(id=>orders.some(order=>order.id===id));
  setSelected(ids);
  let active=true;
  if(!ids.length){setLoaded([]);setItems([]);return}
  api(endpoint+'/items','POST',{order_ids:ids}).then(result=>{
   if(active){setItems(result.items);setLoaded(ids)}
  }).catch(reason=>{if(active)setError(errorText(reason))});
  return()=>{active=false};
 },[endpoint,orderRouteKey]);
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
   const hasIssues=items.some(item=>(['unable_to_find','find_vinny','not_secured'] as const).some(state=>quantities(item)[state]))||
    draft.additions.some(item=>item.status!=='pending'&&item.status!=='to_pack');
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
  setHashtagScope('hashtag');setEditing(order);setTag(order?.hashtags[0]||'');setSheet(order?.spreadsheet_url||'');setModalError('');setModal('hashtag');
 };
 const saveModal=async(event:React.FormEvent)=>{
  event.preventDefault();setModalError('');
  if(work.current)return;
  work.current=true;setBusy('Saving…');
  try{
   if(editing)await api('/packing-workspace/orders/'+encodeURIComponent(editing.id),'PATCH',{hashtag:tag,original_hashtag:editing.hashtags[0]||null,spreadsheet_url:sheet,scope:hashtagScope});
   else await api(endpoint+'/orders','POST',{hashtag:tag});
   await summary();
   setModal(null);setNotice('Hashtag saved.');
  }catch(reason){setModalError(errorText(reason))}finally{work.current=false;setBusy('')}
 };
 useEffect(()=>{if(profileTab==='refunds')setOpenedRefunds(true)},[profileTab]);
 const openRefunds=(add=false)=>{
  if(add)setAddRefund(value=>value+1);
  setOpenedRefunds(true);
  onProfileTab('refunds');
 };
 const uploadDrive=async(file?:File)=>{
  if(!file)return;
  if(file.size>2*1024*1024||!['image/jpeg','image/png'].includes(file.type)){setError('Choose a JPG or PNG up to 2 MB.');return}
  await run('Uploading to Drive…',async()=>{const result=await api('/packing-workspace/drive-photo','POST',file);setDriveLink(result.url);setNotice('Photo uploaded. Add the item to your draft.')});
 };
 const orderChoice=(order:Order)=>{
  const title=order.hashtags.join(' · ')||order.name;
  return <label key={order.id} className={'pw-order-choice'+(selected.includes(order.id)?' selected':'')}>
   <input type="checkbox" checked={selected.includes(order.id)} disabled={!!busy} onChange={()=>toggle(order.id)}/>
   <span><strong>{title}</strong>{order.name!==title&&<small>{order.name}</small>}</span>
  </label>;
 };
 return <>
  <button className="pw-back" onClick={onBack}><ArrowLeft size={17}/> {returnLabel}</button>
  <div className="pw-page-heading"><h1>{buyer.display_name||buyer.username||'Buyer'}</h1>{buyer.username&&<p>@{buyer.username}</p>}</div>
  <nav className="pw-tabs" aria-label="Buyer sections">
   <button type="button" className={profileTab==='packing'?'active':''} aria-pressed={profileTab==='packing'} onClick={()=>onProfileTab('packing')}>Packing</button>
   <button type="button" className={profileTab==='refunds'?'active':''} aria-pressed={profileTab==='refunds'} onClick={()=>openRefunds()}>Refunds</button>
  </nav>
  {openedRefunds&&<div hidden={profileTab!=='refunds'}><BuyerRefunds buyerId={buyer.id} orders={orders} addOnOpen={addRefund} refresh={refundRefresh}/></div>}
  <div className="pw-buyer-packing" hidden={profileTab!=='packing'}>
  <section className="pw-card pw-buyer-actions">
   <div className="pw-actions">
    {stage==='not_packing'?<button className="pw-primary" disabled={!!busy} onClick={()=>changeStage('not_started')}>Start packing</button>:<label>Packing status<select aria-label="Packing status" value={stage} disabled={!!busy} onChange={event=>changeStage(event.target.value as PackingStage)}>
     {Object.entries(packingStages).map(([value,label])=><option key={value} value={value}>{label}</option>)}
    </select></label>}
    {stage!=='not_packing'&&mmuDate&&<span className="pw-helper">{mmuDate} MMU</span>}
    <button className="pw-button" disabled={!!busy||polling.current!==null} onClick={syncBilling}>Sync new Telegram bills</button>
    <button className="pw-button" disabled={!!busy} onClick={()=>openRefunds(true)}>Start refund tracking</button>
    <button className="pw-button" aria-pressed={followUp} disabled={!!busy} onClick={()=>run('Updating follow-up…',async()=>{
     await api('/buyers/'+encodeURIComponent(buyer.id)+'/tags','PATCH',{tag:'Follow up',enabled:!followUp});setFollowUp(!followUp);
    })}>{followUp?'Remove follow-up tag':'Tag for follow-up'}</button>
   </div>
  </section>
  <section className="pw-card pw-order-section">
   <div className="pw-section-head"><h2>Orders</h2><label className="pw-search"><Hash size={18}/><input aria-label="Search buyer hashtags" placeholder="Find a hashtag or order" value={query} onChange={event=>setQuery(event.target.value)}/></label><button className="pw-button" disabled={!!busy} onClick={()=>openOrder(null)}><Plus size={15}/> Add hashtag</button></div>
   {<>
    <details className="pw-done"><summary>Done <span>{done.length}</span></summary>
     {done.length?<div className="pw-order-grid">{done.map(orderChoice)}</div>:<p className="pw-state">No done orders match.</p>}
    </details>
    <div className="pw-ongoing"><h3>Ongoing <span>{ongoing.length}</span></h3>
     {ongoing.length?<div className="pw-order-grid">{ongoing.map(orderChoice)}</div>:<p className="pw-state">No ongoing orders match.</p>}
    </div>
    <div className="pw-load"><button className="pw-primary" disabled={!selected.length||!!busy} onClick={()=>{if(JSON.stringify(selected)===orderRouteKey)void run('Loading selected orders…',()=>loadItems(selected));else onOrdersLoaded(selected)}}>Load {selected.length||''} {selected.length===1?'order':'orders'} <ArrowRight size={16}/></button></div>
   </>}
  </section>
  <details className="pw-card pw-reports" open={reports.some(report=>report.status==='open')}>
   <summary>Missing item reports <span>{reports.length}</span></summary>
   <button className="pw-button" disabled={!!busy} onClick={()=>setReportEdit({id:crypto.randomUUID(),revision:0,reference:'',lines:[{id:crypto.randomUUID(),name:'',quantity:1,status:'pending'}]})}>Add missing report</button>
   {reports.length?reports.map(report=><article key={report.id}><strong>{report.reference||'Missing item'}</strong> <small>{report.status}</small>
    <ul>{report.lines.map(line=><li key={line.id}>{line.name} × {line.quantity} · {line.status==='passed'?'Found and passed':line.status==='to_pack'?'To pack':line.status}</li>)}</ul>
    {report.drive_url&&<a className="pw-link" href={report.drive_url} target="_blank" rel="noreferrer">Open Drive photo <ExternalLink size={13}/></a>}
    <button className="pw-button" disabled={!!busy} onClick={()=>setReportEdit({id:report.id,revision:report.revision,reference:report.reference,lines:report.lines})}>Edit report items</button>
   </article>):<p className="pw-state">No missing item reports.</p>}

  </details>
  {loadedOrders.map(order=><section className="pw-card pw-loaded" key={order.id}>
   <div className="pw-section-head"><div><h2>{order.hashtags.join(' · ')||order.name}</h2>{order.hashtags.length>0&&<p>{order.name}</p>}</div>
    <div className="pw-actions">{sheetUrl(order.spreadsheet_url)&&<a className="pw-button" href={order.spreadsheet_url} target="_blank" rel="noreferrer">Open spreadsheet <ExternalLink size={15}/></a>}<button className="pw-button" disabled={!!busy} onClick={()=>openOrder(order)}>Edit hashtag &amp; link</button>
    {!order.done&&<button className="pw-primary" disabled={!!busy||!!draft.receipt}
     onClick={()=>void markDone(order)}>Mark as done</button>}
    {(order.done||items.some(item=>item.order_id===order.id&&(item.reopenable_quantity>0||!!quantities(item).packed)))&&
     <button className="pw-button" disabled={!!busy||!!draft.receipt} onClick={()=>reopen(order)}>Mark {order.hashtags[0]||'order'} not packed</button>}
   </div></div>
   {items.filter(item=>item.order_id===order.id).map(item=><div className="pw-item" key={item.id}>
    <div><strong>{item.name}</strong><small>{[item.variation,'× '+item.quantity].filter(Boolean).join(' · ')}</small>
     {item.line_total!=null||item.unit_price!=null?<small>
      {item.line_total!=null&&<>Total {formatPrice(item.line_total,item.currency)}</>}
      {item.unit_price!=null&&<>{item.line_total!=null?' · ':''}{formatPrice(item.unit_price,item.currency)} each</>}
     </small>:<button className="pw-button pw-item-price" disabled={!!busy} onClick={()=>{setError('');setPrice('');setPriceItem(item)}}>Add price</button>}
     {item.drive_url&&<DrivePicture url={item.drive_url}/>}</div>
    <div className="pw-packing-controls">
     {(item.reopenable_quantity>0||!!quantities(item).packed)&&
      <button className="pw-button pw-item-price" disabled={!!busy||!!draft.receipt}
       aria-label={'Mark '+item.name+' not packed'} onClick={()=>reopen(order,item)}>Mark item not packed</button>}
     {item.refund_pending_quantity>0&&<strong className="pw-refund-pending">Refund pending · {item.refund_pending_quantity}</strong>}
     {item.pack_quantity>0?<>
      <div className="pw-packing-progress"><strong>{item.pack_quantity-Object.values(quantities(item)).reduce((a,b)=>a+b,0)} pending</strong>
       <button className="pw-button" disabled={!!busy||Object.values(quantities(item)).reduce((a,b)=>a+b,0)>=item.pack_quantity}
        onClick={()=>updateQuantity(item,'packed',item.pack_quantity-quantityStatuses.slice(1).reduce((total,state)=>total+(quantities(item)[state]||0),0))}>Pack all pending</button>
      </div>
      {quantityStatuses.map(value=>{
       const count=quantities(item)[value]||0;
       const assigned=Object.values(quantities(item)).reduce((a,b)=>a+b,0);
       return <div className="pw-packing-step" key={value}><span>{statuses[value]}</span>
        <div className="pw-stepper">
         <button className="pw-icon" aria-label={'Remove '+statuses[value]+' unit from '+item.name} disabled={!!busy||count===0} onClick={()=>updateQuantity(item,value,count-1)}><Minus size={15}/></button>
         <output aria-label={statuses[value]+' quantity for '+item.name}>{count}</output>
         <button className="pw-icon" aria-label={'Add '+statuses[value]+' unit to '+item.name} disabled={!!busy||assigned>=item.pack_quantity} onClick={()=>updateQuantity(item,value,count+1)}><Plus size={15}/></button>
        </div>
       </div>;
      })}
      <button className="pw-button pw-send-refund" disabled={!!busy} aria-label={'Send '+item.name+' for refund'} onClick={()=>{
       setRefundItem(item);setRefundQuantity(1);setError('');
      }}>Send for refund</button>
     </>:<small>No quantity left to pack</small>}
    </div>
   </div>)}
   {draft.additions.filter(item=>item.order_id===order.id).map(item=><div className="pw-item" key={item.id}>
    <div><strong>{item.name}</strong><small>× {item.quantity} · Draft item{item.line_total!=null?' · '+formatPrice(item.line_total,'SGD'):''}</small>{item.drive_url&&<DrivePicture url={item.drive_url}/>}</div>
    <select aria-label={'Packing status for '+item.name} disabled={!!busy} value={item.status} onChange={event=>{
     const value=event.target.value as Status;
     setDraft(previous=>({...previous,additions:previous.additions.map(row=>row.id===item.id?{...row,status:value}:row)}));
    }}>{Object.entries(statuses).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select>
    <button className="pw-button" disabled={!!busy||!!draft.receipt} aria-label={'Send '+item.name+' for refund'} onClick={()=>{
     setRefundItem(item);setRefundQuantity(1);setError('');
    }}>Send for refund</button>
    <button className="pw-button" disabled={!!busy} onClick={()=>setDraft(previous=>({...previous,additions:previous.additions.filter(row=>row.id!==item.id)}))}>Remove</button>
   </div>)}
   {adding===order.id?<form className="pw-item-form" onSubmit={event=>{
    event.preventDefault();if(!itemName.trim()||!Number.isInteger(qty)||qty<1)return;
    if(driveLink.trim()&&!sheetUrl(driveLink.trim())){setError('Enter a Google Drive photo link.');return}
    setDraft(previous=>({...previous,additions:[...previous.additions,{id:crypto.randomUUID(),order_id:order.id,name:itemName.trim(),quantity:qty,status:'pending',drive_url:driveLink.trim(),line_total:itemCost===''?undefined:Number(itemCost)}]}));setAdding('');setItemName('');setQty(1);setItemCost('');setDriveLink('');
   }}><label>Item name<input value={itemName} maxLength={500} onChange={event=>setItemName(event.target.value)} required/></label>
    <label>Quantity<input type="number" min="1" max="10000" value={qty} onChange={event=>setQty(Number(event.target.value))} required/></label>
    <label>Total cost (SGD)<input type="number" min="0" max="100000000" step="0.0001" value={itemCost}
     onChange={event=>setItemCost(event.target.value)} placeholder="Optional"/></label>
    <label>Google Drive photo link<input type="url" value={driveLink} onChange={event=>setDriveLink(event.target.value)} placeholder="Optional"/></label>
    <label className="pw-photo-drop" onDragOver={event=>event.preventDefault()} onDrop={event=>{event.preventDefault();void uploadDrive(event.dataTransfer.files[0])}}>Choose or drop a photo<input type="file" accept="image/jpeg,image/png" disabled={!!busy} onChange={event=>void uploadDrive(event.target.files?.[0])}/></label>
    <button className="pw-primary" disabled={!!busy}>Add to draft</button><button type="button" className="pw-button" onClick={()=>setAdding('')}>Cancel</button></form>
   :<button className="pw-button pw-add" disabled={!!busy} onClick={()=>{setAdding(order.id);setItemName('');setQty(1);setItemCost('');setDriveLink('')}}><Plus size={17}/> Add items</button>}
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
       const checked=await api(endpoint+'/check-finish','POST',{...finish,message_id:0});
       const result=await api('/packing-workspace/telegram','POST',{text:draft.message});
       receipt={...finish,message_id:result.message_id,mmu_date:checked.mmu_date};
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
       <option value="pending">Pending</option><option value="to_pack">To pack</option><option value="packed">Packed</option><option value="passed">Found and passed previously</option>
      </select></label>
      <button className="pw-button" type="button" disabled={reportEdit.lines.length===1} onClick={()=>setReportEdit({...reportEdit,lines:reportEdit.lines.filter(row=>row.id!==line.id)})}>Remove line</button>
     </div>;
    })}
    <button className="pw-button" type="button" onClick={()=>setReportEdit({...reportEdit,lines:[...reportEdit.lines,{id:crypto.randomUUID(),name:'',quantity:1,status:'pending'}]})}>Add item line</button>
    <button className="pw-primary" disabled={!!busy}>Save missing report</button>
    {error&&<p role="alert">{error}</p>}
   </form>
  </WorkspaceModal>}
  {priceItem&&<WorkspaceModal title="Add item price" onClose={()=>{if(!busy)setPriceItem(null)}}>
   <form className="pw-stack" onSubmit={event=>{
    event.preventDefault();
    void run('Saving price…',async()=>{
     const result=await api(endpoint+'/items/'+encodeURIComponent(priceItem.id)+'/price','PUT',{revision:priceItem.revision,total:Number(price)});
     keepPackingDraft({...draft,changes:draft.changes.map(change=>change.id===priceItem.id&&change.revision===priceItem.revision?
      {...change,revision:result.revision}:change)});
     setPriceItem(null);setNotice('Item price saved.');
     await loadItems(loaded);
    });
   }}>
    <p>{priceItem.name} · {priceItem.quantity} ordered</p>
    <label>Total price ({priceItem.currency})<input required type="number" min={0} max={100000000} step="0.0001"
     value={price} disabled={!!busy} onChange={event=>setPrice(event.target.value)}/></label>
    <button className="pw-primary" disabled={!!busy}>Save price</button>
    {error&&<p className="pw-error" role="alert">{error}</p>}
   </form>
  </WorkspaceModal>}
  {refundItem&&<WorkspaceModal title="Send for refund" onClose={()=>{if(!busy)setRefundItem(null)}}>
   <form className="pw-stack" onSubmit={event=>{
    event.preventDefault();
    void run('Sending to Refunds…',async()=>{
     if(!('pack_quantity' in refundItem)){
      const result=await api(endpoint+'/draft-item-refund','POST',{item:refundItem,quantity:refundQuantity});
      keepPackingDraft({...draft,additions:draft.additions.filter(item=>item.id!==refundItem.id)});
      setRefundItem(null);
      setRefundRefresh(value=>value+1);
      setNotice(result.created?'Item saved and added to Refunds.':'Item is already in Refunds.');
      await loadItems(loaded);
      return;
     }
     const result=await api(endpoint+'/items/'+encodeURIComponent(refundItem.id)+'/refund','POST',{quantity:refundQuantity});
     setRefundItem(null);
     setRefundRefresh(value=>value+1);
     const refreshed=await api(endpoint+'/items','POST',{order_ids:loaded});
     setItems(refreshed.items);
     const updated:Item|undefined=refreshed.items.find((item:Item)=>item.id===refundItem.id);
     const change=changes.get(refundItem.id);
     if(updated&&change){
      let remaining=updated.pack_quantity;
      const kept:Quantities={};
      for(const state of quantityStatuses){
       kept[state]=Math.min(quantities(refundItem)[state]||0,remaining);
       remaining-=kept[state]||0;
      }
      const next={...draft,changes:draft.changes.map(line=>line.id===updated.id?{...line,revision:updated.revision,quantities:kept}:line)};
      setDraft(next);
      if(localStorage.getItem(key))localStorage.setItem(key,JSON.stringify(next));
     }
     setNotice(result.created?'Item added to Refunds.':'Item is already in Refunds.');
    });
   }}>
    <p>{refundItem.name}</p>
    {!('pack_quantity' in refundItem)&&<p className="pw-helper">This saves the item before adding it to Refunds.</p>}
    <label>Refund quantity<input type="number" min={1} max={'pack_quantity' in refundItem?refundItem.pack_quantity:refundItem.quantity} step={1} required disabled={!!busy}
     value={refundQuantity} onChange={event=>setRefundQuantity(Number(event.target.value))}/></label>
    <button className="pw-primary" disabled={!!busy}>{busy||'Send for refund'}</button>
    {error&&<p className="pw-error" role="alert">{error}</p>}
   </form>
  </WorkspaceModal>}
  {modal&&<WorkspaceModal title={editing?'Edit hashtag and spreadsheet':'Add hashtag'} onClose={()=>{if(!busy)setModal(null)}}>
   <form className="pw-stack" onSubmit={saveModal}>
    <label>Hashtag<input value={tag} onChange={event=>setTag(event.target.value)} placeholder="#CF23" required/></label>
    {editing&&<>
     <label>Apply changes to<select value={hashtagScope} onChange={event=>setHashtagScope(event.target.value as typeof hashtagScope)}>
      <option value="hashtag">All orders with this hashtag</option>
      <option value="order">This order only</option>
     </select></label>
     <label>Spreadsheet link<input type="url" value={sheet} onChange={event=>setSheet(event.target.value)} placeholder="https://docs.google.com/spreadsheets/…"/></label>
     {hashtagScope==='order'&&<p className="pw-helper">Moves this order to the new hashtag. Buyers sharing this same order will see the change.</p>}
    </>}
    <button className="pw-primary" disabled={!!busy}>{busy||'Save'}</button>
    {modalError&&<p className="pw-error" role="alert">{modalError}</p>}
   </form>
  </WorkspaceModal>}
  {(busy||notice)&&<div className="pw-notice" role="status">{!busy&&<Check size={16}/>} {busy||notice}</div>}
  {error&&<p className="pw-error" role="alert">{error}</p>}
  </div>
 </>;
}
