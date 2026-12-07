import React from 'react';
import {createRoot} from 'react-dom/client';
import {PackingWorkspace} from './PackingWorkspace';

if (/^\/admin(?:\/|$)/.test(location.pathname)) {
 window.history.replaceState(window.history.state, '', '/');
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><PackingWorkspace/></React.StrictMode>);
