/** Split presentation text without changing the saved body. */
export function displaySentences(text:string):string[]{
 const protectedRanges=Array.from(text.matchAll(/(?:https?:\/\/|#小程序:\/\/)[^\s<>"'。！？，、；：“”‘’（）【】]+/gu),match=>
  ({start:match.index,end:match.index+match[0].length}));
 const protectedAt=(index:number)=>protectedRanges.some(range=>index>=range.start&&index<range.end);
 const parts:string[]=[];let start=0;
 for(let index=0;index<text.length;index++){
  if(!/[。！？!?]/u.test(text[index])||protectedAt(index))continue;
  while(index+1<text.length&&/[。！？!?]/u.test(text[index+1])&&!protectedAt(index+1))index++;
  while(index+1<text.length&&/[”’」』）)】]/u.test(text[index+1]))index++;
  parts.push(text.slice(start,index+1));start=index+1;
 }
 const tail=text.slice(start);
 if(tail.trim()||!parts.length){if(tail)parts.push(tail);}
 else if(tail)parts[parts.length-1]+=tail;
 return parts;
}
