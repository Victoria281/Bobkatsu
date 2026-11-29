export type Row = {id:string; revision?:number; [key:string]:any};
export type Tables = Record<string,Row[]>;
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
