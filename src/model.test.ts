import {describe,it,expect} from 'vitest';
import {buyerMatches,eligible,quantity,outstanding,Item,buyerFlags,followupHeld,Tables} from './model';
import {buyerDirectory} from './buyerDirectory';
import {buyerReviewed} from './BuyerRecordEditor';
const item={id:'i',item_name:'Photocard',buyer_id:'1',master_bill_id:'b',ordered_quantity:10,arrived_quantity:10,secured_quantity:10,unit_price:3,line_total:30,allocations:{received:7,missing:1,waiting_for_mailing:2}} as Item;
describe('reconciliation selectors',()=>{
 it('quick receive excludes missing and received quantities',()=>{expect(eligible(item)).toBe(2)});
 it('retains full ordered quantity and separate outcomes',()=>{expect(quantity([item])).toBe(10);expect(quantity([item],'received')).toBe(7);expect(outstanding([item])).toBe(3)});
 it('searches historical aliases',()=>{expect(buyerMatches({id:'1',display_name:'Alyssa',username:'newname',aliases:['oldname']},'OLDNAME')).toBe(true)});
 it('never hides completed records in selectors',()=>{expect(quantity([{...item,allocations:{received:10}}])).toBe(10);expect(outstanding([{...item,allocations:{received:10}}])).toBe(0)});
});

describe('buyer directory',()=>{
 const tables:Tables={
  Buyers:[{id:'1',display_name:'Alyssa'},{id:'2',display_name:'Sarah',tags:['Follow up']}],
  Master_Bills:[{id:'b',bill_name:'Order',hashtags:['#Launch']}],
  Items:[{...item,allocations:{pending:10}}],
  Buyer_Bills:[{id:'bb',buyer_id:'2',master_bill_id:'b',collection_status:'collected'}],
  Status_History:[{id:'history',item_id:'i',changed_at:'2026-11-29T00:00:00Z'}],
 };
 it('includes collected buyers while filtering packing references by availability',()=>{
  const [alyssa,sarah]=buyerDirectory(tables).buyers;
  expect(alyssa.packingReferences.has('launch')).toBe(true);
  expect(sarah.packingReferences.has('launch')).toBe(false);
  expect(sarah.tags.has('Follow up')).toBe(true);
  expect(alyssa.lastChanged).toBe(Date.parse('2026-11-29T00:00:00Z'));
 });
 it('excludes held and already packed quantities, and tags open reports',()=>{
  const [alyssa,sarah]=buyerDirectory({...tables,
   Buyer_Followups:[{id:'f',buyer_id:'1',kind:'mail_order',status:'pending',item_ids:['i']}],
   Discrepancies:[{id:'d',buyer_id:'2',status:'open',priority:'informed',reference:'#replacement',arrived_quantity:1,secured_quantity:1}],
  }).buyers;
  expect(alyssa.tags.has('Follow up')).toBe(true);
  expect(alyssa.packingReferences.size).toBe(0);
  expect(sarah.tags.has('Missing items')).toBe(true);
  expect(sarah.packingReferences.has('replacement')).toBe(true);
  const packed=buyerDirectory({...tables,Items:[{...item,allocations:{packed:10}}],MMU_Buyers:[{id:'m',buyer_id:'1',status:'packed',selections:[{item_id:'i',quantity:10}]}]});
  expect(packed.buyers[0].packingReferences.size).toBe(0);
 });
 it('shows open mail-order flags and releases completed follow-ups',()=>{
  const followups=[{id:'f',buyer_id:'1',kind:'mail_order',status:'pending',item_ids:['i']}];
  expect(buyerFlags({...tables,Buyer_Followups:followups},'1')).toEqual(['Mail order']);
  expect(followupHeld({Buyer_Followups:followups},item)).toBe(true);
  expect(followupHeld({Buyer_Followups:[{...followups[0],status:'completed'}]},item)).toBe(false);
 });
});

describe('buyer read-through status',()=>{
 it('tracks review separately from identity verification and collection',()=>{expect(buyerReviewed({id:'1',review_status:'verified'})).toBe(false);expect(buyerReviewed({id:'1',read_through_at:'2026-11-30',reviewed_through_message_id:10,last_scanned_message_id:10})).toBe(true)});
 it('requires review after a new scan or relevant record',()=>{expect(buyerReviewed({id:'1',read_through_at:'2026-11-30',reviewed_through_message_id:10,last_scanned_message_id:11})).toBe(false);expect(buyerReviewed({id:'1',read_through_at:'2026-11-30',needs_review:true})).toBe(false)});
});
