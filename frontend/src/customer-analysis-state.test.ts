import {describe,it,expect} from 'vitest';
import {customerAnalysisState} from './customer-analysis-state';

describe('customer analysis input boundary',()=>{
 it('welcome and adviser messages do not create a customer turn',()=>{
  expect(customerAnalysisState([{role:'ai',seq:1},{role:'human',seq:2}],0,null))
   .toEqual({hasCustomerTurn:false,behind:false});
 });
 it('covered customer input stays complete through later reply sequences',()=>{
  expect(customerAnalysisState([{role:'customer',seq:1},{role:'ai',seq:2}],1,null))
   .toEqual({hasCustomerTurn:true,behind:false});
 });
 it('new or unsequenced customer messages require analysis',()=>{
  expect(customerAnalysisState([{role:'customer',seq:3}],2,null).behind).toBe(true);
  expect(customerAnalysisState([{role:'customer',seq:null}],2,null).behind).toBe(true);
 });
 it('trusted customer boundary survives paginated visible history',()=>{
  expect(customerAnalysisState([{role:'ai',seq:8}],5,{through_message_seq:7}))
   .toEqual({hasCustomerTurn:true,behind:true});
 });
});
