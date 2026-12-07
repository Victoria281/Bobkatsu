import React,{lazy,Suspense} from 'react';
import {createRoot} from 'react-dom/client';
import {PackingWorkspace} from './PackingWorkspace';

const AdminApp=lazy(()=>import('./AdminApp'));
const isAdmin=/^\/admin(?:\/|$)/.test(location.pathname);

createRoot(document.getElementById('root')!).render(
 <React.StrictMode>
  <Suspense fallback={<p role="status">Loading workspace…</p>}>
   {isAdmin?<AdminApp/>:<PackingWorkspace/>}
  </Suspense>
 </React.StrictMode>,
);
