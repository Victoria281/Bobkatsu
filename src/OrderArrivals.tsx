import React,{useState} from 'react';
import {api,Tables} from './model';

type Preview={reference:string;token:string;bill_groups:number;buyers:number;item_rows:number;received_units:number;collected_order_records:number;status:string};
export function OrderArrivals({db,onChanged}:{db:Tables;onChanged:()=>Promise<void>}){
 const [reference,setReference]=useState(''),[preview,setPreview]=useState<Preview|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const refs=[...new Set((db.Master_Bills||[]).flatMap(b=>[b.bill_name,...(b.hashtags||[]),...(b.aliases||[])]).filter(Boolean))].sort((a,b)=>a.localeCompare(b));
 const overrides=(db.Settings||[]).filter(s=>s.setting_key==='order_arrival');
 async function inspect(value=reference){setBusy(true);setError('');setNotice('');setPreview(null);try{setPreview(await api('/order-arrivals/preview?reference='+encodeURIComponent(value)))}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 async function save(status:'incoming'|'arrived'){
  if(!preview)return;setBusy(true);setError('');setNotice('');
  try{const r=await api('/order-arrivals','POST',{reference:preview.reference,status,token:preview.token,request_id:crypto.randomUUID()});setPreview(null);setNotice(status==='incoming'?`Saved. ${r.reopened_units} received units reopened. These orders are excluded from MMU packing.`:r.still_incoming_groups?`Saved. ${r.still_incoming_groups} groups still have another Incoming override below.`:'Incoming hold released. Confirm item arrival and buyer-secured quantities before selecting them for MMU. Receipt status is unchanged.');await onChanged()}catch(e){setError((e as Error).message);setPreview(null)}finally{setBusy(false)}
 }
 return <section className="panel"><div className="panel-heading"><h2>Global hashtag / order arrivals</h2></div><div className="padded form-stack">
  <p>Historical arrival and securing quantities stay Unknown until corrected. Mark a hashtag or order name Incoming to reopen its received items for every buyer and exclude them from MMU packing. Missing, refund and cancelled quantities stay unchanged.</p>
  <form className="form-stack" onSubmit={e=>{e.preventDefault();void inspect()}}><label>Hashtag or exact order name<input list="arrival-references" value={reference} onChange={e=>{setReference(e.target.value);setPreview(null);setNotice('')}} placeholder="#vinstocksjul2 or 19 May Vinstocks Billing" disabled={busy} required/></label><datalist id="arrival-references">{refs.map(r=><option key={r} value={r}/>)}</datalist><div><button className="secondary small" disabled={busy||!reference.trim()}>{busy?'Please wait…':'Preview affected buyers'}</button></div></form>
  {preview&&<div className="form-stack"><p><strong>{preview.reference}</strong> · {preview.status==='incoming'?'Incoming hold':'No global Incoming hold · check item quantities'}<br/>{preview.buyers} buyers · {preview.bill_groups} order groups · {preview.item_rows} item rows<br/>{preview.received_units} received units and {preview.collected_order_records} collected order records will reopen if marked Incoming.</p><div className="button-row"><button className="primary small" disabled={busy} onClick={()=>void save('incoming')}>Mark Incoming for all buyers</button><button className="secondary small" disabled={busy} onClick={()=>void save('arrived')}>Release Incoming hold</button></div></div>}
  {notice&&<p role="status">{notice}</p>}{error&&<p className="error-inline" role="alert">{error}</p>}
  {overrides.length>0&&<details><summary>Saved arrival overrides ({overrides.length})</summary>{overrides.map(s=><div className="button-row" key={s.id}><span>{s.setting_value.reference} · {s.setting_value.status==='incoming'?'Incoming':'Arrived'}</span><button className="text-link" disabled={busy} onClick={()=>{setReference(s.setting_value.reference);void inspect(s.setting_value.reference)}}>Change</button></div>)}</details>}
 </div></section>
}
