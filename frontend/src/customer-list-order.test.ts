import {expect,it} from 'vitest';
import {latestCustomerFirst} from './customer-list-order';

it('places newly received messages first without mutating directory state',()=>{
 const rows=[{id:'older',last_message:{sent_at:'2026-10-10T01:00:00Z'}},{id:'newer',last_message:{sent_at:'2026-10-10T02:00:00Z'}}];
 expect(latestCustomerFirst(rows).map(row=>row.id)).toEqual(['newer','older']);
 expect(rows.map(row=>row.id)).toEqual(['older','newer']);
});

it('keeps missing or invalid timestamps last and preserves equal-time order',()=>{
 const rows=[{id:'missing'},{id:'equal-a',last_message:{sent_at:'2026-10-10T02:00:00Z'}},
  {id:'invalid',last_message:{sent_at:'invalid'}},{id:'equal-b',last_message:{sent_at:'2026-10-10T10:00:00+08:00'}}];
 expect(latestCustomerFirst(rows).map(row=>row.id)).toEqual(['equal-a','equal-b','missing','invalid']);
});
