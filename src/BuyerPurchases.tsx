import React from 'react';
import {ChevronDown,ExternalLink,FileText,Plus,ReceiptText} from 'lucide-react';
import {currency,date,Item,quantity,Row} from './model';
import {PasteItems} from './PasteItems';

export function BuyerPurchases({bills,items,buyerBills,buyerId,onImported,sourceMessage,renderItems,onAdd,onExtract,onRename,onRecoverNames,onRemoveMessage,stagedBillingIds=[],onUndoMessage,loading}:{
 bills:Row[];items:Item[];buyerBills:Row[];sourceMessage:(id:string)=>string;
 buyerId:string;onImported:()=>Promise<void>;
 stagedBillingIds?:string[];onUndoMessage?:(id:string)=>void;
 renderItems:(items:Item[])=>React.ReactNode;onAdd:()=>void;onExtract:(bill:Row)=>void;onRename:(bill:Row)=>void;onRecoverNames:()=>void;onRemoveMessage:(buyerBill:Row)=>void;loading:boolean;
}){
 return <details className="panel purchased-section" open>
  <summary className="purchased-summary"><h2>Purchased items</h2><span>{bills.length} bills · {quantity(items)} units</span><ChevronDown size={17}/></summary>
  <div className="purchase-actions"><button className="text-link" disabled={loading} onClick={onRecoverNames}>Use billing names</button><button className="secondary small" onClick={onAdd}><Plus size={14}/>Add item</button></div>
  {bills.map(b=>{const own=items.filter(i=>i.master_bill_id===b.id),collected=buyerBills.find(bb=>bb.master_bill_id===b.id&&bb.collection_status==='collected');return <details className="bill-detail" key={b.id}>
   <summary><span className="bill-symbol"><ReceiptText size={17}/></span><div><h3>{b.bill_name}</h3><p>{own.length?`${quantity(own)} units · ${currency(own.reduce((n,i)=>n+(i.line_total||0),0))}`:'Items not recorded'}</p></div><span className="bill-state">{collected?'Collected (order record)':!own.length?'No items extracted':own.every(i=>i.verified)?'Verified':'Unreviewed'}</span><ChevronDown size={15}/></summary>
   <div className="bill-source-actions"><button className="text-link" onClick={()=>onRename(b)}>Edit order name</button>{b.spreadsheet_url&&<a className="text-link" href={b.spreadsheet_url} target="_blank" rel="noreferrer">Original spreadsheet <ExternalLink size={12}/></a>}<button className="secondary small" disabled={loading} onClick={()=>onExtract(b)}>{b.spreadsheet_id||b.spreadsheet_url?'Extract spreadsheet items':'Import spreadsheet link'}</button></div>
   <PasteItems billId={b.id} buyerId={buyerId} onImported={onImported}/>
   {collected&&<p className="empty-bill">Order marked collected on {date(collected.collected_on)} without item records.</p>}
   {own.length?renderItems(own):!collected&&<p className="empty-bill">Billing message saved. Extract the spreadsheet to see the purchased items.</p>}
   <div className="source-messages">{buyerBills.filter(bb=>bb.master_bill_id===b.id).map(bb=><details key={bb.id}><summary><FileText size={13}/>Original billing message · {date(bb.billing_date)}{stagedBillingIds.includes(bb.id)?' · Deletion queued':''}</summary><pre>{sourceMessage(bb.source_message_id)}</pre>{stagedBillingIds.includes(bb.id)?<button className="text-link" onClick={()=>onUndoMessage?.(bb.id)}>Undo queued deletion</button>:<button className="text-link remove-detection" disabled={loading} onClick={()=>onRemoveMessage(bb)}>Delete detected billing message</button>}</details>)}</div>
  </details>})}
  {!bills.length&&<p className="empty-bill">No bills imported for this buyer yet.</p>}
 </details>
}
