import {useEffect,useRef,useState} from 'react';
import {ImageOff,Image as ImageIcon,X} from 'lucide-react';
import {api,Row,Tables} from './model';

function PhotoTile({imageId,source}:{imageId?:string;source?:string}){
 const [url,setUrl]=useState(source||''),[failed,setFailed]=useState(false),[loading,setLoading]=useState(false);
 const [preview,setPreview]=useState(false);
 const button=useRef<HTMLButtonElement>(null),dialog=useRef<HTMLDialogElement>(null);
 useEffect(()=>{
  if(!imageId)return;let alive=true;
  const observer=new IntersectionObserver(entries=>{if(entries.some(e=>e.isIntersecting)){observer.disconnect();setLoading(true);api('/media/'+imageId+'/url').then(r=>{if(alive)setUrl(r.url)}).catch(()=>{if(alive)setFailed(true)}).finally(()=>{if(alive)setLoading(false)})}},{rootMargin:'160px'});
  if(button.current)observer.observe(button.current);return()=>{alive=false;observer.disconnect()};
 },[imageId]);
 return <><button ref={button} type="button" className="care-photo" aria-label="Open report photo" onClick={()=>{setPreview(true);dialog.current?.showModal()}} disabled={!url||failed}>{url&&!failed?<img src={url} alt="Reported missing item" loading="lazy" onError={()=>setFailed(true)}/>:<span>{failed?<ImageOff size={26}/>:<ImageIcon size={26}/>}<small>{failed?'Photo unavailable':loading?'Loading photo…':'Reference photo'}</small></span>}</button><dialog ref={dialog} aria-label="Missing item reference photo" className="care-photo-dialog" onClose={()=>setPreview(false)} onClick={e=>{if(e.target===e.currentTarget)dialog.current?.close()}}><button type="button" aria-label="Close report photo" onClick={()=>dialog.current?.close()}><X size={22}/></button>{preview&&<img src={url} alt="Private missing-item reference"/>}</dialog></>
}

export function ReportEvidence({row,db,kind='missing'}:{row:Row;db:Tables;kind?:'missing'|'follow-up'}){
 const table=kind==='missing'?'Discrepancies':'Buyer_Followups';
 const links=(db.Image_Links||[]).filter(l=>l.entity_type===table&&l.entity_id===row.id);
 const drive=row.drive_photo_id&&!row.drive_photo_discarded_at;
 return <div className="care-evidence">{links.map(l=><PhotoTile key={l.id} imageId={l.image_id}/>)}{drive&&<PhotoTile source={'/api/tracker/'+kind+'/'+row.id+'/original-photo'}/>} {!links.length&&!drive&&<div className="care-photo care-photo-empty"><ImageOff size={26}/><span>No photo attached</span></div>}</div>
}
