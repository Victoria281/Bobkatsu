export type Row = {id:string; revision?:number; [key:string]:any};
export type Tables = Record<string,Row[]>;
export function usernameMatches(db:Tables,value:string){const key=value.trim().replace(/^@+/,'').toLowerCase();return key?(db.Buyers||[]).filter(b=>[b.username,...(b.aliases||[])].some(v=>String(v).replace(/^@+/,'').toLowerCase()===key)):[]}
export function buyerFlags(db:Tables,id:string){const cases=(db.Buyer_Followups||[]).filter(f=>f.buyer_id===id&&['pending','in_progress'].includes(f.status));return [...new Set([...(cases.some(f=>f.kind==='refund')||(db.Refunds||[]).some(r=>r.buyer_id===id&&['pending','partial'].includes(r.refund_status))?['Pending refund']:[]),...(cases.some(f=>f.kind==='mail_order')?['Mail order']:[])])]}
export function buyerCompleted(db:Tables,id:string){
 if((db.Discrepancies||[]).some(r=>r.buyer_id===id&&r.status==='open')||buyerFlags(db,id).length)return false;
 const items=(db.Items||[]).filter(i=>i.buyer_id===id),orders=(db.Buyer_Bills||[]).filter(b=>b.buyer_id===id);
 return !!(items.length||orders.length)&&items.every(i=>(i.allocations.received||0)+(i.allocations.refunded||0)+(i.allocations.cancelled||0)===i.ordered_quantity)&&orders.every(b=>items.some(i=>i.master_bill_id===b.master_bill_id)||b.collection_status==='collected');
}
export function followupHeld(db:Tables,item:Row){return (db.Buyer_Followups||[]).some(f=>f.buyer_id===item.buyer_id&&['pending','in_progress'].includes(f.status)&&(f.item_ids?.includes(item.id)||f.whole_order&&f.master_bill_id===item.master_bill_id))}
export function orderHeld(db:Tables,buyerId:string,billId:string){return (db.Buyer_Followups||[]).some(f=>f.buyer_id===buyerId&&['pending','in_progress'].includes(f.status)&&f.whole_order&&f.master_bill_id===billId)}
export function reportHeld(db:Tables,report:Row){const item=(db.Items||[]).find(i=>i.id===report.item_id);return !!(item&&followupHeld(db,item)||report.master_bill_id&&orderHeld(db,report.buyer_id,report.master_bill_id))}
export function reportDescription(db:Tables,report:Row){const item=(db.Items||[]).find(i=>i.id===report.item_id);return item&&report.description&&report.description!==item.item_name?`${item.item_name} — ${report.description}`:item?.item_name||report.description}
export type Item = Row & {item_name:string;buyer_id:string;master_bill_id:string;ordered_quantity:number;allocations:Record<string,number>;unit_price:number|null;line_total:number|null};
export const states = ['pending','packing_announced','packed','received','missing','pending_refund','refunded','waiting_for_mailing','mailed','cancelled'];
export const eligibleStates = ['pending','packing_announced','packed','waiting_for_mailing','mailed'];
export function eligible(item:Item){return eligibleStates.reduce((n,s)=>n+(item.allocations[s]||0),0)}
export function quantity(items:Item[],status?:string){return items.reduce((n,i)=>n+(status?i.allocations[status]||0:i.ordered_quantity),0)}
export function outstanding(items:Item[]){return items.reduce((n,i)=>n+i.ordered_quantity-(i.allocations.received||0)-(i.allocations.refunded||0)-(i.allocations.cancelled||0),0)}
export function buyerMatches(b:Row,search:string){return [b.display_name,b.username,...(b.aliases||[])].join(' ').toLowerCase().includes(search.trim().toLowerCase())}
export const label=(s:string)=>s.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase());
export const currency=(n:number|null|undefined)=>n==null?'—':new Intl.NumberFormat('en-SG',{style:'currency',currency:'SGD'}).format(n);
export function date(s:string){if(!s)return 'Not synced'; const d=new Date(s);return Number.isNaN(d.valueOf())?s:d.toLocaleDateString('en-SG',{day:'numeric',month:'short',year:'numeric',timeZone:'Asia/Singapore'})}
let csrf='';
export async function api(path:string,method='GET',body?:unknown):Promise<any>{
 const response=await fetch('/api'+path,{method,credentials:'include',headers:{'Content-Type':'application/json',...(method!=='GET'?{'X-CSRF-Token':csrf}:{})},...(body!==undefined?{body:JSON.stringify(body)}:{})});
 const result=await response.json().catch(()=>({}));
 if(!response.ok)throw new Error(typeof result.detail==='string'?result.detail:JSON.stringify(result.detail||'Request failed'));
 if(result.csrf)csrf=result.csrf;
 return result;
}
