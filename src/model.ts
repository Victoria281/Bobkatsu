export type Row = {id:string; revision?:number; [key:string]:any};
export type Tables = Record<string,Row[]>;
export const orderReferenceKey=(value:string)=>value.trim().replace(/^#+/,'').replace(/\s+/g,' ').toLowerCase();
export function orderIncoming(db:Tables,billId:string){const b=(db.Master_Bills||[]).find(b=>b.id===billId);if(!b)return false;const refs=[b.bill_name,...(b.hashtags||[]),...(b.aliases||[])].map(orderReferenceKey);return (db.Settings||[]).some(s=>s.setting_key==='order_arrival'&&s.setting_value?.status==='incoming'&&refs.includes(s.setting_value.reference_key))}
export function usernameMatches(db:Tables,value:string){const key=value.trim().replace(/^@+/,'').toLowerCase();return key?(db.Buyers||[]).filter(b=>[b.username,...(b.aliases||[])].some(v=>String(v).replace(/^@+/,'').toLowerCase()===key)):[]}
export function buyerFlags(db:Tables,id:string){const cases=(db.Buyer_Followups||[]).filter(f=>f.buyer_id===id&&['pending','in_progress'].includes(f.status));return [...new Set([...(cases.some(f=>f.kind==='refund')||(db.Refunds||[]).some(r=>r.buyer_id===id&&['pending','partial'].includes(r.refund_status))?['Pending refund']:[]),...(cases.some(f=>f.kind==='mail_order')?['Mail order']:[])])]}
export function followupHeld(db:Tables,item:Row){return orderIncoming(db,item.master_bill_id)||(db.Buyer_Followups||[]).some(f=>f.buyer_id===item.buyer_id&&['pending','in_progress'].includes(f.status)&&(f.item_ids?.includes(item.id)||f.whole_order&&f.master_bill_id===item.master_bill_id))}
export function orderHeld(db:Tables,buyerId:string,billId:string){return orderIncoming(db,billId)||(db.Buyer_Followups||[]).some(f=>f.buyer_id===buyerId&&['pending','in_progress'].includes(f.status)&&f.whole_order&&f.master_bill_id===billId)}
export function reportHeld(db:Tables,report:Row){const item=(db.Items||[]).find(i=>i.id===report.item_id);return !!(report.next_mmu_choice==='no'||report.search_status==='cannot_find'||item&&followupHeld(db,item)||report.master_bill_id&&orderHeld(db,report.buyer_id,report.master_bill_id))}
export function reportDescription(db:Tables,report:Row){const item=(db.Items||[]).find(i=>i.id===report.item_id);return item&&report.description&&report.description!==item.item_name?`${item.item_name} — ${report.description}`:item?.item_name||report.description}
export type Item = Row & {item_name:string;buyer_id:string;master_bill_id:string;ordered_quantity:number;allocations:Record<string,number>;unit_price:number|null;line_total:number|null};
export function heldQuantity(db:Tables,item:Item){if(orderIncoming(db,item.master_bill_id))return item.ordered_quantity;return Math.min(item.ordered_quantity,(db.Buyer_Followups||[]).filter(f=>f.buyer_id===item.buyer_id&&['pending','in_progress'].includes(f.status)).reduce((n,f)=>n+(f.item_quantities?.length?f.item_quantities.filter((q:Row)=>q.item_id===item.id).reduce((m:number,q:Row)=>m+q.quantity,0):f.item_ids?.includes(item.id)||f.whole_order&&f.master_bill_id===item.master_bill_id?item.ordered_quantity:0),0))}
export function availability(db:Tables,item:Item){const arrived=orderIncoming(db,item.master_bill_id)?0:item.arrived_quantity??null,secured=item.secured_quantity??null;return {arrived,secured,outstanding:item.ordered_quantity-['received','refunded','cancelled'].reduce((n,s)=>n+(item.allocations[s]||0),0),state:item.allocations.pending_refund?'Needs refund':arrived===null?'Unknown':arrived===0?"Hasn't arrived yet":arrived<item.ordered_quantity?'Partially arrived':secured===null?'Arrived · securing Unknown':secured<item.ordered_quantity?'Arrived · not fully secured for this buyer':'Arrived and secured'}}
export function packable(db:Tables,item:Item,entryId:string){
 const a=availability(db,item);if(a.arrived===null||a.secured===null)return 0;
 const consumed=['received','mailed','waiting_for_mailing','assumed_received'].reduce((n,s)=>n+(item.allocations[s]||0),0);
 const reserved=(db.MMU_Buyers||[]).filter(e=>e.id!==entryId).reduce((n,e)=>n+(e.packed_selections||(e.status==='packed'?e.selections:[])||[]).filter((s:Row)=>s.item_id===item.id).reduce((m:number,s:Row)=>m+s.quantity,0),0);
 return Math.max(0,Math.min(Math.max(0,['pending','packing_announced','packed'].reduce((n,s)=>n+(item.allocations[s]||0),0)-heldQuantity(db,item)),Math.max(0,Math.min(a.arrived,a.secured)-consumed))-Math.min(reserved,item.allocations.packed||0));
}

export function orderReports(db:Tables,buyerId:string,bill:Row){const refs=[bill.bill_name,...(bill.hashtags||[]),...(bill.aliases||[])].map(orderReferenceKey),ids=new Set((db.Items||[]).filter(i=>i.buyer_id===buyerId&&i.master_bill_id===bill.id).map(i=>i.id));return (db.Discrepancies||[]).filter(r=>r.buyer_id===buyerId&&r.status==='open'&&(r.master_bill_id===bill.id||ids.has(r.item_id)||refs.includes(orderReferenceKey(r.reference||''))))}
export function dimReason(db:Tables,buyerId:string,bill:Row){
 const tag=(bill.hashtags||[]).find((h:string)=>h.toLowerCase()!=='#cf');
 const ids=new Set((db.Master_Bills||[]).filter(b=>tag?(b.hashtags||[]).some((h:string)=>orderReferenceKey(h)===orderReferenceKey(tag)):b.id===bill.id).map(b=>b.id));
 const own=(db.Items||[]).filter(i=>i.buyer_id===buyerId&&ids.has(i.master_bill_id)) as Item[];
 const bills=(db.Master_Bills||[]).filter(b=>ids.has(b.id));
 if(bills.some(b=>orderReports(db,buyerId,b).length||orderIncoming(db,b.id))||own.some(i=>['missing','pending_refund','waiting_for_mailing'].some(s=>i.allocations[s]>0)||i.arrived_quantity!=null&&i.arrived_quantity<i.ordered_quantity||i.secured_quantity!=null&&i.secured_quantity<i.ordered_quantity))return '';
 const orders=(db.Buyer_Bills||[]).filter(b=>b.buyer_id===buyerId&&ids.has(b.master_bill_id)&&!b.dismissed);
 if(orders.some(o=>!own.some(i=>i.master_bill_id===o.master_bill_id)&&o.collection_status!=='collected'))return '';
 if(own.length&&own.every(i=>(i.allocations.received||0)===i.ordered_quantity))return 'All received';
 if(!own.length&&orders.length&&orders.every(o=>o.collection_status==='collected'))return 'All received · order record';
 if(own.some(i=>Object.values(i.allocations).filter(q=>q>0).length>1)||own.some(i=>i.allocations.received>0)||own.some(i=>i.allocations.refunded>0||i.allocations.cancelled>0)||own.some(i=>i.allocations.packed>0)&&!own.every(i=>(i.allocations.packed||0)===i.ordered_quantity))return '';
 const evidence=(db.Packing_Notifications||[]).find(p=>p.buyer_id===buyerId&&!p.dismissed&&p.packing_status==='reported_packed'&&!/\b(partial|except|only|missing)\b/i.test(p.original_message||'')&&[...ids].every(id=>(db.Packing_Links||[]).some(l=>l.packing_notification_id===p.id&&l.master_bill_id===id&&['matched','confirmed'].includes(l.match_status)&&l.matched_quantity==null&&!l.item_ids?.length&&[bill.bill_name,...(bill.hashtags||[]),...(bill.aliases||[])].map(orderReferenceKey).includes(orderReferenceKey(l.original_reference||''))))&&!orders.some(b=>b.billing_date>p.message_date));
 return evidence?'Covered by historical packing message':'';
}

export const states = ['pending','packing_announced','packed','received','assumed_received','missing','pending_refund','refunded','waiting_for_mailing','mailed','cancelled'];
export const eligibleStates = ['pending','packing_announced','packed','waiting_for_mailing','mailed'];
export function eligible(item:Item){return eligibleStates.reduce((n,s)=>n+(item.allocations[s]||0),0)}
export function quantity(items:Item[],status?:string){return items.reduce((n,i)=>n+(status?i.allocations[status]||0:i.ordered_quantity),0)}
export function outstanding(items:Item[]){return items.reduce((n,i)=>n+i.ordered_quantity-(i.allocations.received||0)-(i.allocations.refunded||0)-(i.allocations.cancelled||0),0)}
export function buyerMatches(b:Row,search:string){return [b.display_name,b.username,...(b.aliases||[])].join(' ').toLowerCase().includes(search.trim().toLowerCase())}
export const label=(s:string)=>s.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase());
export const currency=(n:number|null|undefined)=>n==null?'—':new Intl.NumberFormat('en-SG',{style:'currency',currency:'SGD'}).format(n);
export function date(s:string){if(!s)return 'Not synced'; const d=new Date(s);return Number.isNaN(d.valueOf())?s:d.toLocaleDateString('en-SG',{day:'numeric',month:'short',year:'numeric',timeZone:'Asia/Singapore'})}
let csrf='';
export class ApiError extends Error {
 constructor(message:string,readonly status:number){super(message)}
}

export async function api(path:string,method='GET',body?:unknown):Promise<any>{
 const raw=body instanceof Blob;
 const response=await fetch('/api'+path,{method,credentials:'include',headers:{'Content-Type':raw?body.type:'application/json',...(method!=='GET'?{'X-CSRF-Token':csrf}:{})},...(body!==undefined?{body:raw?body:JSON.stringify(body)}:{})});
 const result=await response.json().catch(()=>({}));
 if(!response.ok)throw new ApiError(typeof result.detail==='string'?result.detail:JSON.stringify(result.detail||'Request failed'),response.status);
 if(result.csrf)csrf=result.csrf;
 return result;
}

export function timestamp(value:string|undefined){return value?new Date(value).toLocaleString('en-SG',{timeZone:'Asia/Singapore'}):'Not recorded'}
export function sentDraftDiff(e:Row){const last=e.sent_messages?.at(-1);if(!last)return false;const manifest=(s:Row[])=>JSON.stringify((s||[]).map(s=>[s.item_id,s.quantity]).sort());return last.message!==e.message||last.selections&&manifest(last.selections)!==manifest(e.selections)||last.report_ids&&JSON.stringify(last.report_ids)!==JSON.stringify(e.report_ids||[])||last.unitemized_bill_ids&&JSON.stringify(last.unitemized_bill_ids)!==JSON.stringify(e.unitemized_bill_ids||[])}
