import {buyerFlags,Item,orderHeld,packable,reportHeld,Row,Tables} from './model';

export const manualBuyerTags = ['Missing items','Follow up'] as const;
export type BuyerTag = typeof manualBuyerTags[number];

const referenceKey = (value:string) => value.trim().replace(/^#+/,'').toLowerCase();

export function buyerDirectory(db:Tables){
 const buyers = new Map((db.Buyers||[]).map(buyer => [buyer.id,{
  buyer, tags:new Set<string>([...(buyer.tags||[]),...buyerFlags(db,buyer.id)]),
  lastChanged:0, packingReferences:new Set<string>(),allReferences:new Set<string>(),matchingOrders:new Map<string,Row>(),
 }]));
 const activity = (id:string,row:Row,fields:string[]) => {
  const entry=buyers.get(id);
  if(!entry)return;
  for(const field of fields)entry.lastChanged=Math.max(entry.lastChanged,Date.parse(row[field]||'')||0);
 };
 for(const {buyer} of buyers.values()){
  activity(buyer.id,buyer,['created_at','profile_edited_at','read_through_at','last_new_message_imported_at','telegram_linked_at']);
 }
 const changes=['created_at','updated_at','completed_at','dismissed_at','packed_at','handled_at','resolved_at','collected_at','collected_on','ignored_at'];
 for(const table of ['Items','Buyer_Bills','Packing_Notifications','Source_Messages','Discrepancies','Buyer_Followups','Refunds','Mailing','MMU_Buyers','Import_Logs']){
  for(const row of db[table]||[])activity(row.target_buyer_id||row.buyer_id,row,changes);
 }
 const items=(db.Items||[]) as Item[];
 const itemOwners=new Map(items.map(item=>[item.id,item.buyer_id]));
 for(const row of db.Status_History||[])activity(itemOwners.get(row.item_id)||row.before_item?.buyer_id,row,['changed_at','created_at']);
 for(const row of db.Buyer_Followups||[]){
  if(['pending','in_progress'].includes(row.status))buyers.get(row.buyer_id)?.tags.add('Follow up');
 }
 const references=new Map<string,string>();
 const orderReferences=new Map((db.Master_Bills||[]).map(order=>[order.id,[order.bill_name,...(order.hashtags||[]),...(order.aliases||[])]]));
 const addReferences=(buyerId:string,values:string[])=>{
  const entry=buyers.get(buyerId);
  if(!entry)return;
  for(const value of values){
   const key=referenceKey(value);
   if(!key)continue;
   if(!references.has(key)||value.startsWith('#'))references.set(key,value);
   entry.packingReferences.add(key);
  }
 };
 const itemOrders = new Set(items.map(item=>JSON.stringify([item.buyer_id,item.master_bill_id])));
 const allReferences=new Map<string,string>();
 for(const order of db.Buyer_Bills||[]){
  if(order.dismissed)continue;const entry=buyers.get(order.buyer_id),bill=(db.Master_Bills||[]).find(b=>b.id===order.master_bill_id);if(!entry||!bill)continue;
  entry.matchingOrders.set(bill.id,{...bill,linked:true,eligible:items.filter(i=>i.buyer_id===order.buyer_id&&i.master_bill_id===bill.id).reduce((n,i)=>n+packable(db,i,''),0)});
  for(const ref of orderReferences.get(bill.id)||[]){const key=referenceKey(ref);if(key){entry.allReferences.add(key);allReferences.set(key,ref)}}
 }
 for(const item of items){
  const entry=buyers.get(item.buyer_id),bill=(db.Master_Bills||[]).find(b=>b.id===item.master_bill_id);
  if(entry&&bill){entry.matchingOrders.set(bill.id,{...bill,linked:true,eligible:items.filter(i=>i.buyer_id===item.buyer_id&&i.master_bill_id===bill.id).reduce((n,i)=>n+packable(db,i,''),0)});for(const ref of orderReferences.get(bill.id)||[]){const key=referenceKey(ref);if(key){entry.allReferences.add(key);allReferences.set(key,ref)}}}
  if(packable(db,item,'')>0)addReferences(item.buyer_id,orderReferences.get(item.master_bill_id)||[]);
 }
 for(const order of db.Buyer_Bills||[]){
  if(order.collection_status==='collected'||itemOrders.has(JSON.stringify([order.buyer_id,order.master_bill_id]))||orderHeld(db,order.buyer_id,order.master_bill_id))continue;
  if(order.arrival_confirmed!==true||order.secured_confirmed!==true)continue;
  const alreadyPacked=(db.MMU_Buyers||[]).some(entry=>entry.buyer_id===order.buyer_id&&(entry.packed_unitemized_bill_ids||(entry.status==='packed'?entry.unitemized_bill_ids:[])||[]).includes(order.master_bill_id));
  if(!alreadyPacked)addReferences(order.buyer_id,orderReferences.get(order.master_bill_id)||[]);
 }
 for(const report of db.Discrepancies||[]){
  const entry=buyers.get(report.buyer_id),key=referenceKey(report.reference||'');
  if(entry&&key){entry.allReferences.add(key);allReferences.set(key,report.reference);entry.matchingOrders.set('report-'+report.id,{...report,id:'report-'+report.id,bill_name:report.reference||'Buyer-only report',linked:!!report.master_bill_id,hashtags:[report.reference],report:true})}
  if(report.status!=='open')continue;
  const tags=buyers.get(report.buyer_id)?.tags;
  tags?.add('Missing items');
  if(report.priority==='informed')tags?.add('Follow up');
  if(!reportHeld(db,report)&&Math.min(report.arrived_quantity??0,report.secured_quantity??0)>=(report.missing_quantity||1)){
   const reference=report.reference||'';
   const explicitReference=reference.startsWith('#')||reference!==report.description?reference:'';
   addReferences(report.buyer_id,[explicitReference,...(orderReferences.get(report.master_bill_id)||[])]);
  }
 }
 return {buyers:[...buyers.values()],references,allReferences};
}
