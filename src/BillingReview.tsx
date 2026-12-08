import {useEffect,useRef,useState} from 'react';
import {Plus} from 'lucide-react';
import {api} from './model';

type Tag={id:string;revision:number;name:string;hashtag:string;spreadsheet_url:string};
type Item={id:string;revision:number;name:string;quantity:number;cost:number|null;currency:string};
type Bill={id:string;revision:number;buyer_id:string;order_id:string;items:Item[]};
type Review={orders:Tag[];bills:Bill[]};
type TagEdit={id?:string;revision:number;hashtag:string;spreadsheet_url:string};
type ItemEdit={id?:string;revision:number;bill_id:string;name:string;quantity:string;cost:string;delete?:boolean};
type Assignment={bill_id:string;revision:number;hashtag:string;create:boolean};
const errorText=(error:unknown)=>error instanceof Error?error.message:String(error);

export function BillingReview({jobId,handles}:{jobId:string;handles:Record<string,string>}){
 const endpoint='/sync/billing-review/'+encodeURIComponent(jobId);
 const [review,setReview]=useState<Review|null>(null);
 const [tagEdits,setTagEdits]=useState<Record<string,TagEdit>>({});
 const [itemEdits,setItemEdits]=useState<Record<string,ItemEdit>>({});
 const [assignments,setAssignments]=useState<Record<string,Assignment>>({});
 const [saving,setSaving]=useState(false),[notice,setNotice]=useState(''),[error,setError]=useState('');
 const [reload,setReload]=useState(0);
 const request=useRef<{id:string;payload:string}|null>(null);
 useEffect(()=>{
  let active=true;
  setError('');
  api(endpoint).then(value=>{if(active)setReview(value)}).catch(reason=>{if(active)setError(errorText(reason))});
  return()=>{active=false};
 },[endpoint,reload]);

 const orders=review?.orders??[];
 const bills=review?.bills??[];
 const tagKeys=[...orders.map(order=>order.id),...Object.keys(tagEdits).filter(key=>!tagEdits[key].id)];
 const orderById=new Map(orders.map(order=>[order.id,order]));
 const pending=Object.keys(tagEdits).length+Object.keys(itemEdits).length+Object.keys(assignments).length;
 const resetNotice=()=>{setNotice('');setError('')};
 const save=async(event:React.FormEvent)=>{
  event.preventDefault();
  if(saving||!pending)return;
  setSaving(true);resetNotice();
  const edits=[
   ...Object.values(tagEdits).map(edit=>({action:'hashtag',...edit})),
   ...Object.values(itemEdits).map(({delete:removed,name,quantity,cost,...edit})=>removed?
    {action:'delete',...edit}:{action:'item',...edit,name,quantity:Number(quantity),cost:cost||null}),
   ...Object.values(assignments).map(edit=>({action:'assign',...edit})),
  ];
  const payload=JSON.stringify(edits);
  if(request.current?.payload!==payload)request.current={id:crypto.randomUUID(),payload};
  try{
   setReview(await api(endpoint,'PUT',{request_id:request.current.id,edits}));
   setTagEdits({});setItemEdits({});setAssignments({});
   request.current=null;setNotice('Review saved.');
  }catch(reason){setError(errorText(reason))}
  finally{setSaving(false)}
 };

 return <section className="pw-card pw-batch" aria-label="Billing review">
  <h2>Review billing batch</h2>
  {review===null?<>{error?<button className="pw-button" onClick={()=>setReload(value=>value+1)}>Retry loading review</button>:
   <p role="status">Loading review…</p>}</>:
   <form className="pw-stack" onSubmit={save}>
    <div className="pw-section-head">
     <h3>New hashtags</h3>
     <button type="button" className="pw-button" disabled={saving} onClick={()=>{
      resetNotice();setTagEdits({...tagEdits,[crypto.randomUUID()]:{revision:0,hashtag:'',spreadsheet_url:''}});
     }}><Plus size={15}/> Add hashtag</button>
    </div>
    {!tagKeys.length&&<p className="pw-helper">No hashtags imported in this batch.</p>}
    {tagKeys.map(key=>{
     const order=orderById.get(key);
     const draft=tagEdits[key];
     const values=draft??order!;
     const update=(patch:Partial<TagEdit>)=>{
      resetNotice();
      setTagEdits({...tagEdits,[key]:{id:order?.id,revision:values.revision,hashtag:values.hashtag,spreadsheet_url:values.spreadsheet_url,...patch}});
     };
     return <div className="pw-review-row" key={key}>
      {draft?<div className="pw-refund-grid">
       <label>Hashtag<input required maxLength={100} value={values.hashtag} disabled={saving}
        onChange={event=>update({hashtag:event.target.value})}/></label>
       <label>Spreadsheet link<input type="url" value={values.spreadsheet_url} maxLength={2000} disabled={saving}
        onChange={event=>update({spreadsheet_url:event.target.value})}/></label>
       <button type="button" className="pw-button" disabled={saving} onClick={()=>{
        const next={...tagEdits};delete next[key];setTagEdits(next);
       }}>Cancel edit</button>
      </div>:<div className="pw-actions">
       <strong>{order?.hashtag||'Undetected hashtag'}</strong>
       {order?.spreadsheet_url&&<a className="pw-link" href={order.spreadsheet_url} target="_blank" rel="noreferrer">Spreadsheet</a>}
       <button type="button" className="pw-button" disabled={saving} onClick={()=>update({})}
        aria-label={'Edit '+(order?.hashtag||'undetected hashtag')}>Edit</button>
      </div>}
     </div>;
    })}
    {!bills.length&&<p className="pw-state">No new buyer orders to review.</p>}
    {bills.map(bill=>{
     const order=orderById.get(bill.order_id);
     const assignment=assignments[bill.id];
     const originalKeys=bill.items.map(item=>item.id);
     const ids=[...originalKeys,...Object.keys(itemEdits).filter(key=>itemEdits[key].bill_id===bill.id&&!itemEdits[key].id)];
     return <section className="pw-review-bill pw-stack" key={bill.id} aria-label={'Order for @'+(handles[bill.buyer_id]||bill.buyer_id)}>
      <h3>@{handles[bill.buyer_id]||bill.buyer_id}</h3>
      <div className="pw-actions"><strong>{tagEdits[bill.order_id]?.hashtag||order?.hashtag||'Undetected'}</strong>
       {!(tagEdits[bill.order_id]?.hashtag||order?.hashtag)&&!assignment&&<>{[false,true].map(create=><button key={String(create)} type="button" className="pw-button" disabled={saving} onClick={()=>{
        resetNotice();setAssignments({...assignments,[bill.id]:{bill_id:bill.id,revision:bill.revision,hashtag:'',create}});
       }}>{create?'Create new':'Assign'}</button>)}</>}
      </div>
      {assignment&&<div className="pw-actions">
       <label>{assignment.create?'New hashtag':'Existing hashtag'}<input required maxLength={100} disabled={saving}
        value={assignment.hashtag} onChange={event=>setAssignments({...assignments,[bill.id]:{...assignment,hashtag:event.target.value}})}/></label>
       <button type="button" className="pw-button" disabled={saving} onClick={()=>{
        const next={...assignments};delete next[bill.id];setAssignments(next);
       }}>Cancel assignment</button>
      </div>}
      {ids.map(key=>{
       const original=bill.items.find(item=>item.id===key);
       const edit=itemEdits[key];
       const values=edit??{id:original!.id,revision:original!.revision,bill_id:bill.id,name:original!.name,
        quantity:String(original!.quantity),cost:String(original!.cost??'')};
       const update=(patch:Partial<ItemEdit>)=>{
        resetNotice();setItemEdits({...itemEdits,[key]:{...values,...patch}});
       };
       const cancel=()=>{
        const next={...itemEdits};delete next[key];setItemEdits(next);
       };
       return <div className="pw-review-row" key={key}>
        {edit?.delete?<div className="pw-actions"><span>{values.name} will be deleted</span>
         <button type="button" className="pw-button" disabled={saving} onClick={cancel}>Undo delete</button></div>:
         edit?<div className="pw-refund-grid">
          <label>Item name<input required maxLength={500} disabled={saving} value={values.name}
           onChange={event=>update({name:event.target.value})}/></label>
          <label>Quantity<input type="number" min={1} max={10000} required disabled={saving} value={values.quantity}
           onChange={event=>update({quantity:event.target.value})}/></label>
          <label>Total cost<input type="number" min="0" step="0.0001" disabled={saving} value={values.cost}
           onChange={event=>update({cost:event.target.value})}/></label>
          <button type="button" className="pw-button" disabled={saving} onClick={cancel}>Cancel edit</button>
         </div>:<div className="pw-actions">
          <strong>{values.name}</strong><span>Qty {values.quantity} · {values.cost?(original?.currency||'SGD')+' '+Number(values.cost).toFixed(2):'Cost pending'}</span>
          <button type="button" className="pw-button" disabled={saving} onClick={()=>update({})}>Edit item</button>
          <button type="button" className="pw-button" disabled={saving} onClick={()=>update({delete:true})}>Delete item</button>
         </div>}
       </div>;
      })}
      <button type="button" className="pw-button pw-review-add" disabled={saving} onClick={()=>{
       resetNotice();setItemEdits({...itemEdits,[crypto.randomUUID()]:{bill_id:bill.id,revision:0,name:'',quantity:'1',cost:''}});
      }}><Plus size={15}/> Add item</button>
     </section>;
    })}
    <button className="pw-primary" disabled={saving||!pending}>{saving?'Saving review…':'Save review to Google Sheets'}</button>
   </form>}
  {notice&&<p role="status">{notice}</p>}
  {error&&<p role="alert" className="pw-error">{error}</p>}
 </section>;
}
