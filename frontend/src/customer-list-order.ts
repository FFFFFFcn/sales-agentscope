/** Order the visible directory without mutating the server-backed customer state. */
export function latestCustomerFirst<T extends {last_message?:{sent_at?:string|null}|null}>(rows:readonly T[]):T[]{
 const timestamp=(row:T)=>{
  const value=Date.parse(row.last_message?.sent_at||'');
  return Number.isFinite(value)?value:-Infinity;
 };
 return [...rows].sort((left,right)=>{
  const a=timestamp(left),b=timestamp(right);
  return a===b?0:a>b?-1:1;
 });
}
