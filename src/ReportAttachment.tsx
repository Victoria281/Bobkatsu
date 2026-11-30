import React,{useRef} from 'react';
import {Row} from './model';

type Props={
 images:Row[];
 file:File|null;
 imageId:string;
 busy:boolean;
 onFile:(file:File|null)=>void;
 onImage:(id:string)=>void;
};

export function ReportAttachment({images,file,imageId,busy,onFile,onImage}:Props){
 const input=useRef<HTMLInputElement>(null);
 return <div className="report-attachment">
  <label>Upload a reference photo to Cloudinary
   <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" disabled={busy} onChange={event=>{
    const selected=event.target.files?.[0];
    if(selected){onFile(selected);onImage('')}
   }}/>
  </label>
  <small>Optional · JPG, PNG or WebP · up to 10 MB</small>
  {file&&<button type="button" className="text-link" disabled={busy} onClick={()=>{onFile(null);if(input.current)input.current.value=''}}>Remove photo</button>}
  {images.length>0&&<label>Or existing reference photo
   <select value={imageId} disabled={busy} onChange={event=>{onImage(event.target.value);onFile(null);if(input.current)input.current.value=''}}>
    <option value="">None</option>
    {images.map(image=><option key={image.id} value={image.id}>{image.image_description||'Reference image'}</option>)}
   </select>
  </label>}
 </div>;
}
