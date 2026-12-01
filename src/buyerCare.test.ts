import {describe,it,expect} from 'vitest';
import {followupSummary} from './buyerCare';
describe('collapsed buyer summary',()=>{
 it('shows quantities, names and each independent finding outcome',()=>{
  expect(followupSummary({id:'a',description:'photocard',missing_quantity:1,search_status:'found'},{})).toBe('1 photocard found');
  expect(followupSummary({id:'b',description:'bnest keychain',missing_quantity:2,search_status:'cannot_find'},{})).toBe('2 bnest keychain not found');
  expect(followupSummary({id:'c',submitted_report_name:'Len Epicks — 4 missing',missing_quantity:4},{})).toBe('4 Len Epicks to find');
 });
});
