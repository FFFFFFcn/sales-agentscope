import {useEffect,useState} from 'react';

export const MOBILE_CHAT_QUERY='(max-width: 900px)';

/** Follow the phone's visible viewport when its keyboard opens. */
export function useMobileChatViewport(){
 const [mobile,setMobile]=useState(()=>window.matchMedia(MOBILE_CHAT_QUERY).matches);
 const [height,setHeight]=useState(()=>Math.round(window.visualViewport?.height||window.innerHeight));
 useEffect(()=>{
  const media=window.matchMedia(MOBILE_CHAT_QUERY);
  const update=()=>{
   setMobile(media.matches);
   setHeight(Math.round(window.visualViewport?.height||window.innerHeight));
  };
  update();
  media.addEventListener('change',update);
  window.addEventListener('resize',update);
  window.visualViewport?.addEventListener('resize',update);
  return()=>{
   media.removeEventListener('change',update);
   window.removeEventListener('resize',update);
   window.visualViewport?.removeEventListener('resize',update);
  };
 },[]);
 return {mobile,height};
}
