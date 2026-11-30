import React from 'react';
import {Check,LoaderCircle} from 'lucide-react';

export function SubmissionStatus({title,detail,done=false,children}:{
 title:string;detail?:React.ReactNode;done?:boolean;children?:React.ReactNode;
}){
 return <div className="submission-status">
  <div role="status">
   {done?<Check className="submission-check" aria-hidden="true"/>:<LoaderCircle className="submission-spinner" aria-hidden="true"/>}
   <h2>{title}</h2>
   {detail&&<p>{detail}</p>}
  </div>
  {children&&<div className="button-row">{children}</div>}
 </div>;
}
