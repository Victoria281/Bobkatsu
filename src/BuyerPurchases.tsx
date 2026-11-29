import React from 'react';
import {ChevronDown,ExternalLink,FileText,Plus,ReceiptText} from 'lucide-react';
import {currency,date,Item,quantity,Row} from './model';

export function BuyerPurchases({bills,items,buyerBills,sourceMessage,renderItems,onAdd,onExtract,onRename,onRecoverNames,onRemoveMessage,loading}:{
 bills:Row[];items:Item[];buyerBills:Row[];sourceMessage:(id:string)=>string;
 renderItems:(items:Item[])=>React.ReactNode;onAdd:()=>void;onExtract:(bill:Row)=>void;onRename:(bill:Row)=>void;onRecoverNames:()=>void;onRemoveMessage:(buyerBill:Row)=>void;loading:boolean;
}){
 return <details className="panel purchased-section" open>
  <summary className="purchased-summary"><h2>Purchased items</h2><span>{bills.length} bills · {quantity(items)} units</span><ChevronDown size={17}/></summary>
  <div className="purchase-actions"><button className="text-link" disabled={loading} onClick={onRecoverNames}>Use billing names</button><button className="secondary small" onClick={onAdd}><Plus size={14}/>Add item</button></div>
  {bills.map(b=>{const own=items.filter(i=>i.master_bill_id===b.id);return <details className="bill-detail" key={b.id}>
   <summary><span className="bill-symbol"><ReceiptText size={17}/></span><div><h3>{b.bill_name}</h3><p>{quantity(own)} units · {currency(own.reduce((n,i)=>n+(i.line_total||0),0))}</p></div><span className="bill-state">{!own.length?'No items extracted':own.every(i=>i.verified)?'Verified':'Unreviewed'}</span><ChevronDown size={15}/></summary>
   <div className="bill-source-actions"><button className="text-link" onClick={()=>onRename(b)}>Edit order name</button>{b.spreadsheet_url&&<a className="text-link" href={b.spreadsheet_url} target="_blank" rel="noreferrer">Original spreadsheet <ExternalLink size={12}/></a>}<button className="secondary small" disabled={loading} onClick={()=>onExtract(b)}>{b.spreadsheet_id||b.spreadsheet_url?'Extract spreadsheet items':'Import spreadsheet link'}</button></div>
   {own.length?renderItems(own):<p className="empty-bill">Billing message saved. Extract the spreadsheet to see the purchased items.</p>}
   <div className="source-messages">{buyerBills.filter(bb=>bb.master_bill_id===b.id).map(bb=><details key={bb.id}><summary><FileText size={13}/>Original billing message · {date(bb.billing_date)}</summary><pre>{sourceMessage(bb.source_message_id)}</pre><button className="text-link remove-detection" disabled={loading} onClick={()=>onRemoveMessage(bb)}>Delete detected billing message</button></details>)}</div>
  </details>})}
  {!bills.length&&<p className="empty-bill">No bills imported for this buyer yet.</p>}
 </details>
}
