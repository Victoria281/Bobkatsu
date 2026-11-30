import {describe,it,expect} from 'vitest';
import {orderIncoming,packable,orderHeld} from './model';
describe('global incoming orders',()=>{
 it('holds exact matching hashtags across buyers and leaves CF23 alone',()=>{
  const db={Master_Bills:[{id:'a',bill_name:'First',hashtags:['#TestGO']},{id:'b',bill_name:'Second',aliases:['TestGO']},{id:'cf',bill_name:'#CF23'}],Settings:[{id:'s',setting_key:'order_arrival',setting_value:{reference_key:'testgo',status:'incoming'}}]};
  expect(orderIncoming(db,'a')).toBe(true);expect(orderIncoming(db,'b')).toBe(true);expect(orderIncoming(db,'cf')).toBe(false);
  expect(orderHeld(db,'buyer','b')).toBe(true);
  expect(packable(db,{id:'i',buyer_id:'buyer',master_bill_id:'a',item_name:'Stand',ordered_quantity:2,allocations:{pending:2},unit_price:null,line_total:null},'')).toBe(0);
 });
});
