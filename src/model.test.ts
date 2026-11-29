import {describe,it,expect} from 'vitest';
import {buyerMatches,eligible,quantity,outstanding,Item,buyerCompleted,buyerFlags,followupHeld,Tables} from './model';
import {buyerReviewed} from './BuyerRecordEditor';
const item={id:'i',item_name:'Photocard',buyer_id:'1',master_bill_id:'b',ordered_quantity:10,unit_price:3,line_total:30,allocations:{received:7,missing:1,waiting_for_mailing:2}} as Item;
describe('reconciliation selectors',()=>{
 it('quick receive excludes missing and received quantities',()=>{expect(eligible(item)).toBe(2)});
 it('retains full ordered quantity and separate outcomes',()=>{expect(quantity([item])).toBe(10);expect(quantity([item],'received')).toBe(7);expect(outstanding([item])).toBe(3)});
 it('searches historical aliases',()=>{expect(buyerMatches({id:'1',display_name:'Alyssa',username:'newname',aliases:['oldname']},'OLDNAME')).toBe(true)});
 it('never hides completed records in selectors',()=>{expect(quantity([{...item,allocations:{received:10}}])).toBe(10);expect(outstanding([{...item,allocations:{received:10}}])).toBe(0)});
});

describe('buyer visibility and follow-up flags',()=>{
 const completed:Tables={Items:[{...item,allocations:{received:10}}],Buyer_Bills:[{id:'bb',buyer_id:'1',master_bill_id:'b'}]};
 it('moves completed buyers out of the active list without losing orders',()=>{expect(buyerCompleted(completed,'1')).toBe(true);expect(quantity(completed.Items as Item[])).toBe(10)});
 it('brings a completed buyer back when a missing claim is open',()=>{expect(buyerCompleted({...completed,Discrepancies:[{id:'d',buyer_id:'1',status:'open'}]},'1')).toBe(false)});
 it('keeps temporary buyers with unknown orders active',()=>{expect(buyerCompleted({Buyers:[{id:'temp',temporary:true}]},'temp')).toBe(false)});
 it('recognizes order-only collection records',()=>{expect(buyerCompleted({Buyer_Bills:[{id:'bb',buyer_id:'1',collection_status:'collected'}]},'1')).toBe(true)});
 it('shows pending refund and mail-order flags and releases completed follow-ups',()=>{const followups=[{id:'f',buyer_id:'1',kind:'mail_order',status:'pending',item_ids:['i']}];expect(buyerFlags({...completed,Buyer_Followups:followups},'1')).toEqual(['Mail order']);expect(buyerCompleted({...completed,Buyer_Followups:followups},'1')).toBe(false);expect(followupHeld({Buyer_Followups:followups},item)).toBe(true);expect(followupHeld({Buyer_Followups:[{...followups[0],status:'completed'}]},item)).toBe(false)});
});

describe('buyer read-through status',()=>{
 it('tracks review separately from identity verification and collection',()=>{expect(buyerReviewed({id:'1',review_status:'verified'})).toBe(false);expect(buyerReviewed({id:'1',read_through_at:'2026-11-30',reviewed_through_message_id:10,last_scanned_message_id:10})).toBe(true)});
 it('requires review after a new scan or relevant record',()=>{expect(buyerReviewed({id:'1',read_through_at:'2026-11-30',reviewed_through_message_id:10,last_scanned_message_id:11})).toBe(false);expect(buyerReviewed({id:'1',read_through_at:'2026-11-30',needs_review:true})).toBe(false)});
});
