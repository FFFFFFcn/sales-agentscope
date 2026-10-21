export type MessageTextPart={text:string;href?:string};

export function safeHttpUrl(value:string):string|null{
 try{
  const parsed=new URL(value);
  if(!['http:','https:'].includes(parsed.protocol)||!parsed.hostname||parsed.username||parsed.password)return null;
  return parsed.href;
 }catch{return null;}
}

/** Keep every character visible and render valid web addresses as links. */
export function messageTextParts(content:string,approvedUrls?:readonly string[]):MessageTextPart[]{
 const sourceUrls=approvedUrls?.filter(url=>safeHttpUrl(url)!==null).slice().sort((left,right)=>right.length-left.length);
 const parts:MessageTextPart[]=[];
 const pattern=/https?:\/\/[^\s<>"'\u3000\u3001\u3002\uff0c\uff01\uff1f\uff1b\uff1a\uff08\uff09\u3010\u3011]+/giu;
 let cursor=0;
 for(const match of content.matchAll(pattern)){
  const start=match.index!;
  let value=match[0];
  const exactSource=sourceUrls?.find(url=>value.startsWith(url)&&/^[.,!?;:)\]]*$/u.test(value.slice(url.length)));
  // Exclude prose punctuation and unmatched Markdown parentheses, preserving the suffix as text.
  if(exactSource)value=exactSource;
  else{
   value=value.replace(/[.,!?;:]+$/u,'');
   while(value.endsWith(')')&&(value.match(/\)/g)?.length||0)>(value.match(/\(/g)?.length||0))value=value.slice(0,-1);
  }
  if(start>cursor)parts.push({text:content.slice(cursor,start)});
  const href=safeHttpUrl(value);
  parts.push(href?{text:value,href:value}:{text:value});
  cursor=start+value.length;
 }
 if(cursor<content.length)parts.push({text:content.slice(cursor)});
 return parts.length?parts:[{text:content}];
}
