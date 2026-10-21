type Message={role:string;seq:number|null};
type CustomerBoundary={through_message_seq:number}|null|undefined;

/** Reply/welcome sequences are not new customer analysis inputs. */
export function customerAnalysisState(messages:Message[],analyzedThroughSeq:number,boundary:CustomerBoundary){
 const customers=messages.filter(message=>message.role==='customer'||message.role==='user');
 const sequences=customers.flatMap(message=>typeof message.seq==='number'?[message.seq]:[]);
 if(boundary&&typeof boundary.through_message_seq==='number')sequences.push(boundary.through_message_seq);
 const hasCustomerTurn=Boolean(boundary)||customers.length>0;
 return {hasCustomerTurn,behind:hasCustomerTurn&&(
  customers.some(message=>message.seq===null)||sequences.some(seq=>seq>analyzedThroughSeq))};
}
