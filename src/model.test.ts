import {describe,it,expect} from 'vitest';
import {buyerMatches,eligible,quantity,outstanding,Item} from './model';
const item={id:'i',item_name:'Photocard',buyer_id:'1',master_bill_id:'b',ordered_quantity:10,unit_price:3,line_total:30,allocations:{received:7,missing:1,waiting_for_mailing:2}} as Item;
describe('reconciliation selectors',()=>{
 it('quick receive excludes missing and received quantities',()=>{expect(eligible(item)).toBe(2)});
 it('retains full ordered quantity and separate outcomes',()=>{expect(quantity([item])).toBe(10);expect(quantity([item],'received')).toBe(7);expect(outstanding([item])).toBe(3)});
 it('searches historical aliases',()=>{expect(buyerMatches({id:'1',display_name:'Alyssa',username:'newname',aliases:['oldname']},'OLDNAME')).toBe(true)});
 it('never hides completed records in selectors',()=>{expect(quantity([{...item,allocations:{received:10}}])).toBe(10);expect(outstanding([{...item,allocations:{received:10}}])).toBe(0)});
});
