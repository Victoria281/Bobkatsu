import {api} from './model';
export async function uploadPhoto(file:File,onProgress:(message:string)=>void=()=>{}){
 if(!['image/jpeg','image/png','image/webp'].includes(file.type)||!file.size||file.size>10*1024*1024)throw new Error('Use JPG, PNG or WebP up to 10 MB.');
 if(!crypto.subtle)throw new Error('Uploading a photo requires HTTPS. Open the secure app address and try again.');
 onProgress('Preparing photo…');
 const digest=await crypto.subtle.digest('SHA-256',await file.arrayBuffer()),file_hash=Array.from(new Uint8Array(digest)).map(n=>n.toString(16).padStart(2,'0')).join('');
 const sign=await api('/media/sign','POST',{filename:file.name,content_type:file.type,size:file.size,file_hash});if(sign.existing)return sign.existing.id;
 const form=new FormData();form.append('file',file);form.append('api_key',sign.api_key);form.append('signature',sign.signature);Object.entries(sign.params).forEach(([k,v])=>form.append(k,String(v)));
 onProgress('Uploading photo to Cloudinary…');
 const response=await fetch(`https://api.cloudinary.com/v1_1/${sign.cloud_name}/image/upload`,{method:'POST',body:form});if(!response.ok)throw new Error('Photo upload failed. Retry or save without the photo.');
 const uploaded=await response.json();
 onProgress('Registering the private photo…');
 const record=await api('/media/register','POST',{public_id:uploaded.public_id,file_hash,image_description:file.name});return record.id;
}
