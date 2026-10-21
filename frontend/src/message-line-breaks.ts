/** Normalize escaped line breaks for display without changing the stored message. */
export function messageLineBreaks(text:string):string{
 return text.replace(/\\+(?:r\\+n|n|r)/gu,'\n');
}
