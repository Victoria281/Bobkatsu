import {useEffect,useRef,useState} from 'react';
import {Plus} from 'lucide-react';
import {api} from './model';
import {refundReasons,refundWorkflow,type RefundReason,type RefundRow,type RefundWorkflow} from './PackingExtras';

type Order={id:string;name:string;hashtags:string[]};
type Item={id:string;name:string;variation:string};
type Cost={currency:string;amount:string;rate:string|null};
type Fields={name:string;hashtag:string;quantity:string;notes:string;reason?:RefundReason;cost:Cost;workflow:RefundWorkflow;urgent:boolean;item_id:string|null};
type Line=Partial<Fields>&{id:string;revision:number;delete?:boolean};
type Draft={request_id:string;lines:Line[]};

const errorText=(error:unknown)=>error instanceof Error?error.message:String(error);
const newDraft=(lines:Line[]=[]):Draft=>({request_id:crypto.randomUUID(),lines});
const emptyFields:Fields={name:'',hashtag:'',quantity:'1',notes:'',reason:'cannot_find',cost:{amount:'',currency:'SGD',rate:null},workflow:'none',urgent:false,item_id:null};

export function BuyerRefunds({buyerId,orders,addOnOpen,refresh}:{
 buyerId:string;orders:Order[];addOnOpen:number;refresh:number;
}){
 const endpoint='/packing-workspace/buyers/'+encodeURIComponent(buyerId);
 const [rows,setRows]=useState<RefundRow[]|null>(null),[storageKey,setStorageKey]=useState('');
 const [draft,setDraft]=useState(newDraft),[reload,setReload]=useState(0);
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
   addLine();
  }
 },[rows,addOnOpen]);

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
   const result=await api(endpoint+'/refunds','PUT',draft);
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

 return <section className="pw-card pw-buyer-refunds" aria-label="Buyer refunds">
  {rows===null?<p className={error?'pw-error':'pw-state'} role={error?'alert':'status'}>{error||'Loading refunds…'}
   {error&&<button className="pw-button" onClick={()=>setReload(value=>value+1)}>Retry loading</button>}</p>:
   <form className="pw-stack" onSubmit={save}>
    <div className="pw-section-head"><h2>Refunds</h2>
     <button type="button" className="pw-button" onClick={addLine} disabled={saving}><Plus size={15}/> Add item</button>
    </div>
    {!lines.length&&<p className="pw-state">No refund items</p>}
    {lines.filter(line=>!done.includes(line)).map(renderLine)}
    {!!done.length&&<details className="pw-refund-done"><summary>Completed ({done.length})</summary>
     <div className="pw-stack">{done.map(renderLine)}</div>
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

 return <fieldset className="pw-stack pw-refund-fields" disabled={disabled}>
  <legend>{row?.description||'Refund item'}</legend>
  <div className="pw-refund-grid">
   <label>Hashtag<input value={fields.hashtag} maxLength={100} onChange={event=>onChange({hashtag:event.target.value})}/></label>
   <label>Item name<input value={fields.name} maxLength={500} required={!row} onChange={event=>onChange({name:event.target.value})}/></label>
   <label>Quantity<input readOnly={row?.packing_origin} type="number" min={1} max={1000000} step={1} required value={fields.quantity} onChange={event=>onChange({quantity:event.target.value})}/></label>
  </div>
  {!row&&orders.length>0&&<details>
   <summary>{fields.item_id?'Linked purchased item':'Link purchased item'}</summary>
   <div className="pw-refund-grid">
    <label>Order<select value={orderId} onChange={event=>void chooseOrder(event.target.value)}>
     <option value="">Choose an order</option>
     {orders.map(order=><option key={order.id} value={order.id}>{order.hashtags.join(', ')||order.name}</option>)}
    </select></label>
    {!!items.length&&<label>Purchased item<select value={items.some(item=>item.id===fields.item_id)?fields.item_id||'':''} onChange={event=>{
     const item=items.find(item=>item.id===event.target.value);
     if(item)onChange({item_id:item.id,name:item.name,hashtag:orders.find(order=>order.id===orderId)?.hashtags[0]||fields.hashtag});
    }}><option value="">Choose an item</option>
     {items.map(item=><option key={item.id} value={item.id}>{[item.name,item.variation].filter(Boolean).join(' · ')}</option>)}
    </select></label>}
    {fields.item_id&&<button type="button" className="pw-button" onClick={()=>onChange({item_id:null})}>Remove item link</button>}
   </div>
   {loading&&<p role="status">Loading items…</p>}
   {error&&<p className="pw-error" role="alert">{error}</p>}
  </details>}
  {!!(row?.item_ids.length||row?.buyer_bill_id)&&<p className="pw-helper">Linked to a purchase</p>}
  {fields.reason&&<label>Reason<select value={fields.reason} onChange={event=>onChange({reason:event.target.value as RefundReason})}>
   {Object.entries(refundReasons).map(([value,label])=><option key={value} value={value}>{label}</option>)}
  </select></label>}
  <label>Note<textarea rows={2} value={fields.notes} maxLength={2000} onChange={event=>onChange({notes:event.target.value})}/></label>
  <div className="pw-refund-grid">
   <label>Currency<input value={cost.currency} required={!row} pattern="[A-Za-z]{3}" maxLength={3}
    readOnly={row?.legacy&&row.confirmed_amount!=null} onChange={event=>{
     const currency=event.target.value.toUpperCase();
     changeCost({currency,rate:currency==='SGD'?null:cost.rate});
    }}/></label>
   <label>Total refund cost<input type="number" min="0" step="0.0001" required={!row} value={cost.amount} onChange={event=>changeCost({amount:event.target.value})}/></label>
   {cost.currency!=='SGD'&&!row?.legacy&&<label>SGD per 1 {cost.currency||'unit'}<input type="number" min="0.00000001" step="0.00000001"
    required={!row} value={cost.rate??''} onChange={event=>changeCost({rate:event.target.value||null})}/></label>}
  </div>
  {row?.confirmed_amount!=null&&<p className="pw-helper">Confirmed payment {row.currency} {row.confirmed_amount}</p>}
  <div className="pw-actions">
   <label>Workflow status<select value={fields.workflow} onChange={event=>onChange({workflow:event.target.value as RefundWorkflow})}>
    {Object.entries(refundWorkflow).map(([value,label])=><option key={value} value={value}>{label}</option>)}
   </select></label>
   <label className="pw-refund-urgent"><input type="checkbox" checked={fields.urgent} onChange={event=>onChange({urgent:event.target.checked})}/> Urgent</label>
   {onRemove&&<button type="button" className="pw-button" onClick={onRemove}>{row?'Delete refund':'Remove draft item'}</button>}
  </div>

 </fieldset>;
}
