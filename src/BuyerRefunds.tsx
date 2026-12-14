import {useEffect,useRef,useState} from 'react';
import {Plus} from 'lucide-react';
import {api} from './model';
import {refundReasons,refundWorkflow,type RefundReason,type RefundRow,type RefundWorkflow} from './PackingExtras';

type Order={id:string;name:string;hashtags:string[]};
type Item={id:string;name:string;variation:string;quantity:number;order_id:string;line_total:number|null;unit_price:number|null;currency:string};
type Cost={currency:string;amount:string;rate:string|null};
type Fields={name:string;hashtag:string;quantity:string;notes:string;reason?:RefundReason;cost:Cost;workflow:RefundWorkflow;urgent:boolean;item_id:string|null};
type Line=Partial<Fields>&{id:string;revision:number;delete?:boolean;groupLabel?:string};
type Draft={request_id:string;lines:Line[]};

const errorText=(error:unknown)=>error instanceof Error?error.message:String(error);
const newDraft=(lines:Line[]=[]):Draft=>({request_id:crypto.randomUUID(),lines});
const emptyFields:Fields={name:'',hashtag:'',quantity:'1',notes:'',reason:'cannot_find',cost:{amount:'',currency:'SGD',rate:null},workflow:'none',urgent:false,item_id:null};

const tagKey=(value:string)=>value.trim().toLowerCase().replace(/^#/,'');
function linkedFields(item:Item,hashtag:string):Partial<Fields>{
 const total=item.line_total??(item.unit_price==null?null:item.unit_price*item.quantity);
 return {item_id:item.id,name:item.name,hashtag,quantity:String(item.quantity),
  cost:{currency:item.currency||'SGD',amount:total==null?'':String(Number(total.toFixed(4))),rate:null}};
}

export function BuyerRefunds({buyerId,orders,addOnOpen,refresh}:{
 buyerId:string;orders:Order[];addOnOpen:number;refresh:number;
}){
 const endpoint='/packing-workspace/buyers/'+encodeURIComponent(buyerId);
 const [rows,setRows]=useState<RefundRow[]|null>(null),[storageKey,setStorageKey]=useState('');
 const [draft,setDraft]=useState(newDraft),[reload,setReload]=useState(0);
 const [showPicker,setShowPicker]=useState(false);
 const [error,setError]=useState(''),[status,setStatus]=useState(''),[saving,setSaving]=useState(false);
 const savingRef=useRef(false),appliedShortcut=useRef(0);

 useEffect(()=>{
  let active=true;
  setError('');
  api(endpoint+'/refunds').then(result=>{
   if(!active)return;
   const key='packing-workspace:refunds:'+result.workspace_key+':'+buyerId;
   let saved:Draft|null=null;
   try{
    const value=JSON.parse(localStorage.getItem(key)||'null');
    if(Array.isArray(value?.lines)&&typeof value.request_id==='string')saved=value;
   }catch(reason){setError(errorText(reason))}
   setStorageKey(key);
   setDraft(saved??newDraft());
   setRows(result.refunds);
  }).catch(reason=>{if(active)setError(errorText(reason))});
  return()=>{active=false};
 },[buyerId,endpoint,reload]);

 useEffect(()=>{
  if(!refresh||!storageKey)return;
  let active=true;
  api(endpoint+'/refunds').then(result=>{if(active)setRows(result.refunds)})
   .catch(reason=>{if(active)setError(errorText(reason))});
  return()=>{active=false};
 },[endpoint,refresh,storageKey]);

 const addLine=()=>{
  setStatus('');setError('');
  setDraft(previous=>newDraft([...previous.lines,{id:crypto.randomUUID(),revision:0,...emptyFields}]));
 };
 useEffect(()=>{
  if(rows&&addOnOpen>appliedShortcut.current){
   appliedShortcut.current=addOnOpen;
   setShowPicker(true);
   addLine();
  }
 },[rows,addOnOpen]);

 const addLinked=(items:Item[],hashtag:string)=>{
  setStatus('');setError('');
  const additions=items.map(item=>({id:crypto.randomUUID(),revision:0,...emptyFields,...linkedFields(item,hashtag),
   groupLabel:hashtag||orders.find(order=>order.id===item.order_id)?.name}));
  setDraft(previous=>{
   const existing=new Set(previous.lines.filter(line=>!line.delete).map(line=>line.item_id));
   const lines=additions.filter(line=>!existing.has(line.item_id));
   const empty=previous.lines.find(line=>!line.revision&&!line.item_id&&!line.name&&!line.hashtag
    &&!line.notes&&!line.cost?.amount&&line.quantity==='1'&&line.workflow==='none'&&!line.urgent
    &&line.reason===emptyFields.reason&&line.cost?.currency==='SGD');
   return newDraft([...previous.lines.filter(line=>!lines.length||line!==empty),...lines]);
  });
  setShowPicker(false);
 };
 const setFields=(line:Line,fields:Partial<Fields>)=>{
  setStatus('');setError('');
  setDraft(previous=>{
   const index=previous.lines.findIndex(entry=>entry.id===line.id);
   if(index<0)return newDraft([...previous.lines,{...line,...fields}]);
   return newDraft(previous.lines.map((entry,i)=>i===index?{...entry,...fields}:entry));
  });
 };
 const persist=(value=draft)=>{
  if(value.lines.length)localStorage.setItem(storageKey,JSON.stringify(value));
  else localStorage.removeItem(storageKey);
 };
 const save=async(event:React.FormEvent)=>{
  event.preventDefault();
  if(savingRef.current)return;
  setError('');
  setStatus('');
  try{persist()}catch(reason){setError('Could not save draft on this device. '+errorText(reason));return}
  savingRef.current=true;
  setSaving(true);
  try{
   const result=await api(endpoint+'/refunds','PUT',{...draft,lines:draft.lines.map(({groupLabel,...line})=>line)});
   setRows(result.refunds);
   setDraft(newDraft());
   setStatus('Saved to Google Sheets');
   if(localStorage.getItem(storageKey)===JSON.stringify(draft))localStorage.removeItem(storageKey);
  }catch(reason){setError(errorText(reason))}
  finally{savingRef.current=false;setSaving(false)}
 };

 const savedLines=rows?.map(row=>({id:row.id,revision:row.revision}))??[];
 const lines=[...savedLines,...draft.lines.filter(line=>!savedLines.some(row=>row.id===line.id))]
  .filter(line=>!draft.lines.some(edit=>edit.id===line.id&&edit.delete));
 const done=lines.filter(line=>rows?.some(row=>row.id===line.id&&row.workflow==='done'));
 const activeLines=lines.filter(line=>!done.includes(line));
 const workflowLines=activeLines.length?activeLines:done;
 const workflows=new Set(workflowLines.map(line=>draft.lines.find(edit=>edit.id===line.id)?.workflow
  ??rows?.find(row=>row.id===line.id)?.workflow??'none'));
 const workflow=workflows.size===1?[...workflows][0]:'mixed';
 const setWorkflow=(next:RefundWorkflow)=>{
  setStatus('');setError('');
  setDraft(previous=>{
   const edits=new Map(previous.lines.map(line=>[line.id,line]));
   for(const line of workflowLines)edits.set(line.id,{...line,...edits.get(line.id),workflow:next});
   return newDraft([...edits.values()]);
  });
 };
 const renderLine=(line:Line)=>{
  const row=rows?.find(entry=>entry.id===line.id);
  const edit=draft.lines.find(entry=>entry.id===line.id);
  const fields:Fields=row?{
   name:row.description,hashtag:row.reference,quantity:String(row.quantity),notes:row.notes||'',reason:row.reason&&Object.hasOwn(refundReasons,row.reason)?row.reason as RefundReason:undefined,workflow:row.workflow,urgent:row.urgent,item_id:null,
   cost:{amount:String((row.legacy?row.amount:row.original_amount??row.amount)??''),currency:row.legacy?row.currency:row.original_currency||row.currency,rate:row.rate??null},...edit,
  }:{...emptyFields,...edit};
  return <RefundFields key={line.id} fields={fields} row={row} orders={orders} endpoint={endpoint} disabled={saving}
   onChange={fields=>setFields(edit??line,fields)}
   onRemove={!row||row.deletable?()=>{
    if(row&&!window.confirm('Delete this refund request? Save to Google Sheets to apply the deletion.'))return;
    const remaining=draft.lines.filter(entry=>entry.id!==line.id);
    const next=newDraft(row?[...remaining,{...line,delete:true}]:remaining);
    try{persist(next);setDraft(next);setStatus(row?'Deletion ready to save to Google Sheets.':'');setError('')}
    catch(reason){setError(errorText(reason))}
   }:undefined}/>;
 };

 const renderGroups=(groupLines:Line[])=>{
  const groups=new Map<string,Line[]>();
  for(const line of groupLines){
   const row=rows?.find(entry=>entry.id===line.id);
   const heading=row?.reference||row?.order_name||line.groupLabel||'Manual items';
   groups.set(heading,[...(groups.get(heading)||[]),line]);
  }
  return [...groups].map(([heading,entries])=><section key={heading} className="pw-refund-list" aria-label={heading}>
   <h3>{heading}</h3>
   <div className="pw-refund-columns" aria-hidden="true"><span>Item</span><span>Qty</span><span>Cost</span><span>Reason</span></div>
   {entries.map(renderLine)}
  </section>);
 };

 return <section className="pw-card pw-buyer-refunds" aria-label="Buyer refunds">
  {rows===null?<p className={error?'pw-error':'pw-state'} role={error?'alert':'status'}>{error||'Loading refunds…'}
   {error&&<button className="pw-button" onClick={()=>setReload(value=>value+1)}>Retry loading</button>}</p>:
   <form className="pw-stack" onSubmit={save}>
    <div className="pw-section-head"><h2>Refunds</h2>
     <div className="pw-actions">
     <button type="button" className="pw-button" disabled={saving||!orders.length} aria-expanded={showPicker}
      onClick={()=>setShowPicker(value=>!value)}>Select items from orders</button>
     <button type="button" className="pw-button" onClick={addLine} disabled={saving}><Plus size={15}/> Add item</button>
     </div>
    </div>
    {showPicker&&<RefundItemPicker orders={orders} endpoint={endpoint} disabled={saving}
     linked={new Set([...rows.filter(row=>row.workflow!=='done'&&!['cancelled','refunded','completed'].includes(row.status)).flatMap(row=>row.item_ids),...draft.lines.filter(line=>!line.delete).map(line=>line.item_id)])} onAdd={addLinked}/>}
    {!lines.length&&<p className="pw-state">No refund items</p>}
    {!!workflowLines.length&&<label className="pw-refund-workflow">Workflow status {activeLines.length?'for active refunds':'for completed refunds'}
     <select aria-label="Workflow status for all refund items" value={workflow} disabled={saving}
      onChange={event=>setWorkflow(event.target.value as RefundWorkflow)}>
      {workflow==='mixed'&&<option value="mixed" disabled>Mixed statuses</option>}
      {Object.entries(refundWorkflow).map(([value,label])=><option key={value} value={value}>{label}</option>)}
     </select></label>}
    {renderGroups(activeLines)}
    {!!done.length&&<details className="pw-refund-done"><summary>Completed ({done.length})</summary>
     <div className="pw-stack">{renderGroups(done)}</div>
    </details>}
    {(lines.length>0||draft.lines.length>0)&&<div className="pw-actions">
     <button type="button" className="pw-button" disabled={saving} onClick={()=>{
      setError('');setStatus('');
      try{persist();setStatus('Draft saved on this device')}catch(reason){setError(errorText(reason))}
     }}>Save locally</button>
     <button className="pw-primary" disabled={saving||!draft.lines.length}>Save to Google Sheets</button>
    </div>}
    {(saving||status)&&<p role="status">{saving?'Saving to Google Sheets…':status}</p>}
    {error&&<p className="pw-error" role="alert">{error}</p>}
   </form>}
 </section>;
}

function RefundItemPicker({orders,endpoint,disabled,linked,onAdd}:{
 orders:Order[];endpoint:string;disabled:boolean;linked:Set<string|null|undefined>;onAdd:(items:Item[],tag:string)=>void;
}){
 const [source,setSource]=useState(''),[items,setItems]=useState<Item[]>([]),[selected,setSelected]=useState<string[]>([]);
 const [loading,setLoading]=useState(false),[error,setError]=useState('');
 const request=useRef(0);
 const tags=new Map<string,string>();
 for(const order of orders)for(const hashtag of order.hashtags)tags.set(tagKey(hashtag),hashtag);
 const load=async(value:string)=>{
  const version=++request.current;
  setSource(value);setSelected([]);setItems([]);setError('');setLoading(!!value);
  if(!value)return;
  const ids=value.startsWith('order:')?[value.slice(6)]:
   orders.filter(order=>order.hashtags.some(hashtag=>tagKey(hashtag)===value.slice(4))).map(order=>order.id);
  try{
   const pages=await Promise.all(Array.from({length:Math.ceil(ids.length/100)},(_,page)=>
    api(endpoint+'/items','POST',{order_ids:ids.slice(page*100,(page+1)*100)})));
   if(request.current===version)setItems(pages.flatMap(page=>page.items));
  }catch(reason){if(request.current===version)setError(errorText(reason))}
  finally{if(request.current===version)setLoading(false)}
 };
 const hashtag=source.startsWith('tag:')?tags.get(source.slice(4))||'':
  orders.find(order=>'order:'+order.id===source)?.hashtags[0]||'';
 const chosen=items.filter(item=>selected.includes(item.id)&&!linked.has(item.id));
 return <fieldset className="pw-stack pw-refund-fields" disabled={disabled}>
  <legend>Choose items to refund</legend>
  <label>Order or hashtag<select value={source} onChange={event=>void load(event.target.value)}>
   <option value="">Choose an order or hashtag</option>
   <optgroup label="Orders by name">
    {orders.map(order=><option key={order.id} value={'order:'+order.id}>
     {order.name}{order.hashtags.length&&!order.hashtags.includes(order.name)?' · '+order.hashtags.join(', '):''}
    </option>)}
   </optgroup>
   {!!tags.size&&<optgroup label="Hashtags">
    {[...tags].map(([value,label])=><option value={'tag:'+value} key={value}>{label}</option>)}
   </optgroup>}
  </select></label>
  {loading&&<p role="status">Loading items…</p>}
  {error&&<p role="alert" className="pw-error">{error}</p>}
  {source&&!loading&&!error&&!items.length&&<p className="pw-helper">No purchased items found.</p>}
  {items.map(item=>{
   const {cost}=linkedFields(item,hashtag);
   return <label key={item.id} className="pw-refund-pick-row">
    <input type="checkbox" disabled={linked.has(item.id)} checked={selected.includes(item.id)} onChange={event=>
     setSelected(previous=>event.target.checked?[...previous,item.id]:previous.filter(id=>id!==item.id))}/>
    <span>{item.name}{item.variation?' · '+item.variation:''} · Qty {item.quantity}
     {cost?.amount?' · '+cost.currency+' '+cost.amount:''}{linked.has(item.id)?' · Already added':''}</span>
   </label>;
  })}
  <button type="button" className="pw-button pw-review-add" disabled={!chosen.length} onClick={()=>onAdd(chosen,hashtag)}>
   Add selected items{chosen.length?' ('+chosen.length+')':''}
  </button>
 </fieldset>;
}

function RefundFields({fields,row,orders,endpoint,disabled,onChange,onRemove}:{
 fields:Fields;row?:RefundRow;orders:Order[];endpoint:string;disabled:boolean;
 onChange:(fields:Partial<Fields>)=>void;onRemove?:()=>void;
}){
 const [orderId,setOrderId]=useState(''),[items,setItems]=useState<Item[]>([]);
 const [error,setError]=useState(''),[loading,setLoading]=useState(false);
 const request=useRef(0);
 const chooseOrder=async(id:string)=>{
  const version=++request.current;
  setOrderId(id);setItems([]);setError('');setLoading(!!id);
  if(!id)return;
  try{
   const result=await api(endpoint+'/items','POST',{order_ids:[id]});
   if(version===request.current)setItems(result.items);
  }catch(reason){if(version===request.current)setError(errorText(reason))}
  finally{if(version===request.current)setLoading(false)}
 };
 const {cost}=fields;
 const changeCost=(change:Partial<Cost>)=>onChange({cost:{...cost,...change}});

 return <fieldset className="pw-refund-line" disabled={disabled} aria-label={row?.description||'Refund item'}>
  <div className="pw-refund-columns">
   <input aria-label="Item name" value={fields.name} placeholder="Item name" maxLength={500} required={!row} onChange={event=>onChange({name:event.target.value})}/>
   <input aria-label="Quantity" readOnly={row?.packing_origin} type="number" min={1} max={1000000} step={1} required value={fields.quantity} onChange={event=>onChange({quantity:event.target.value})}/>
   <input aria-label="Total refund cost" title={cost.currency} type="number" min="0" step="0.0001" required={!row} value={cost.amount} onChange={event=>changeCost({amount:event.target.value})}/>
   <select aria-label="Reason" value={fields.reason||''} onChange={event=>onChange({reason:event.target.value as RefundReason})}>
    <option value="" disabled>{row?.reason&&!fields.reason?row.reason:'No reason'}</option>
    {Object.entries(refundReasons).map(([value,label])=><option key={value} value={value}>{label}</option>)}
   </select>
  </div>
  {row?.order_cost&&!cost.amount&&<button type="button" className="pw-button" onClick={()=>changeCost(row.order_cost!)}>
   Use order price ({row.order_cost.currency} {row.order_cost.amount})
  </button>}
  <details className="pw-refund-line-details" open={!row&&!fields.item_id||undefined} onInvalid={event=>{event.currentTarget.open=true}}>
   <summary>Details{fields.urgent?' · Urgent':''}{fields.workflow!=='none'?' · '+refundWorkflow[fields.workflow]:''}{cost.currency!=='SGD'?' · '+cost.currency:''}</summary>
   <div className="pw-stack">
   <label>Hashtag<input value={fields.hashtag} maxLength={100} onChange={event=>onChange({hashtag:event.target.value})}/></label>
  {!row&&orders.length>0&&<details>
   <summary>{fields.item_id?'Linked purchased item':'Link purchased item'}</summary>
   <div className="pw-refund-grid">
    <label>Order<select value={orderId} onChange={event=>void chooseOrder(event.target.value)}>
     <option value="">Choose an order</option>
     {orders.map(order=><option key={order.id} value={order.id}>{order.hashtags.join(', ')||order.name}</option>)}
    </select></label>
    {!!items.length&&<label>Purchased item<select value={items.some(item=>item.id===fields.item_id)?fields.item_id||'':''} onChange={event=>{
     const item=items.find(item=>item.id===event.target.value);
     if(item)onChange(linkedFields(item,orders.find(order=>order.id===orderId)?.hashtags[0]||fields.hashtag));
    }}><option value="">Choose an item</option>
     {items.map(item=><option key={item.id} value={item.id}>{[item.name,item.variation].filter(Boolean).join(' · ')}</option>)}
    </select></label>}
    {fields.item_id&&<button type="button" className="pw-button" onClick={()=>onChange({item_id:null})}>Remove item link</button>}
   </div>
   {loading&&<p role="status">Loading items…</p>}
   {error&&<p className="pw-error" role="alert">{error}</p>}
  </details>}
  {!!(row?.item_ids.length||row?.buyer_bill_id)&&<p className="pw-helper">Linked to a purchase</p>}
  <label>Note<textarea rows={2} value={fields.notes} maxLength={2000} onChange={event=>onChange({notes:event.target.value})}/></label>
  <div className="pw-refund-grid">
   <label>Currency<input value={cost.currency} required={!row} pattern="[A-Za-z]{3}" maxLength={3}
    readOnly={row?.legacy&&row.confirmed_amount!=null} onChange={event=>{
     const currency=event.target.value.toUpperCase();
     changeCost({currency,rate:currency==='SGD'?null:cost.rate});
    }}/></label>
   {cost.currency!=='SGD'&&!row?.legacy&&<label>SGD per 1 {cost.currency||'unit'}<input type="number" min="0.00000001" step="0.00000001"
    required={!row} value={cost.rate??''} onChange={event=>changeCost({rate:event.target.value||null})}/></label>}
  </div>
  {row?.confirmed_amount!=null&&<p className="pw-helper">Confirmed payment {row.currency} {row.confirmed_amount}</p>}
  <div className="pw-actions">
   <label className="pw-refund-urgent"><input type="checkbox" checked={fields.urgent} onChange={event=>onChange({urgent:event.target.checked})}/> Urgent</label>
   {onRemove&&<button type="button" className="pw-button" onClick={onRemove}>{row?'Delete refund':'Remove draft item'}</button>}
  </div>
   </div>
  </details>
 </fieldset>;
}
