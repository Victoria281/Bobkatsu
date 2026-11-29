import React,{useState} from 'react';
import {api,currency,Row} from './model';

export function PasteItems({billId,buyerId,onImported}:{billId:string;buyerId:string;onImported:()=>Promise<void>}){
 const [text,setText]=useState(''),[preview,setPreview]=useState<Row|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[message,setMessage]=useState('');
 const extract=async(commit=false)=>{setBusy(true);setError('');setMessage('');try{
  const result=await api('/bills/'+billId+'/paste-items','POST',{buyer_id:buyerId,text,commit});
  setPreview(result);
  if(commit){await onImported();setMessage(`${result.created} item rows added${result.existing?`; ${result.existing} already imported`:''}.`)}
 }catch(e){setError((e as Error).message)}finally{setBusy(false)}};
 return <details className="paste-items"><summary>Paste spreadsheet rows</summary>
  <p>Copy cells from the spreadsheet and paste them below. Include column headings if available. Rows without usernames will be added to this buyer.</p>
  <label>Spreadsheet text<textarea aria-label="Pasted spreadsheet rows" rows={5} value={text} disabled={busy} placeholder={'Item\tQty\tPrice\tTotal\nAcrylic stand\t2\t3\t6'} onChange={e=>{setText(e.target.value);setPreview(null);setError('');setMessage('')}}/></label>
  <div className="paste-actions"><button className="secondary small" disabled={busy||!text.trim()} onClick={()=>extract()}>Preview items</button><small>Tab-separated cells, CSV, copied tables or “Item × 2 — $6”.</small></div>
  {error&&<p role="alert" className="error-inline">{error}</p>}
  {preview&&<>
   <div className="paste-preview table-scroll"><table><thead><tr><th>Item</th><th>Qty</th><th>Unit price</th><th>Total</th></tr></thead><tbody>{preview.items.map((item:Row,index:number)=><tr key={index}><td>{item.item_name}{item.variation&&<small>{item.variation}</small>}</td><td>{item.ordered_quantity}</td><td>{currency(item.unit_price)}</td><td>{currency(item.line_total)}</td></tr>)}</tbody></table></div>
   {preview.skipped_other_buyers>0&&<p className="paste-note">{preview.skipped_other_buyers} rows for other buyers excluded.</p>}
   {preview.issues.length>0&&<div className="paste-issues" role="alert">{preview.issues.map((issue:Row,index:number)=><p key={index}>Row {issue.row}: {issue.reason}</p>)}<p>Edit the text and preview again.</p></div>}
   {!preview.items.length&&!preview.issues.length&&<p className="paste-note">No matching items. Check the username, or paste item names and quantities without a username column.</p>}
   <div className="paste-actions"><strong>{preview.items.length} item rows · {preview.units} units</strong><button className="primary small" disabled={busy||!preview.items.length||preview.issues.length>0} onClick={()=>extract(true)}>{busy?'Saving…':'Import these items'}</button></div>
  </>}
  {message&&<p className="paste-note" role="status">{message}</p>}
 </details>
}
