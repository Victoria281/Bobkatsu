import {useEffect,useState} from 'react';
import {Check,CalendarDays,Search} from 'lucide-react';
import {api,Row} from './model';

export function ReportHandling({row,onChanged}:{row:Row;onChanged:()=>Promise<void>}){
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[saved,setSaved]=useState(false);
 const [draft,setDraft]=useState<Record<string,any>>(row);
 useEffect(()=>setDraft(row),[row.id,row.revision]);
 async function update(changes:Record<string,unknown>){setDraft(previous=>({...previous,...changes}));setBusy(true);setError('');setSaved(false);try{await api('/missing-reports/'+row.id+'/handling','POST',{revision:row.revision,...changes});await onChanged();setSaved(true)}catch(e){setDraft(row);setError((e as Error).message)}finally{setBusy(false)}}
 return <div className="care-handling"><label className={'care-check '+(draft.checked_for_buyer?'is-checked':'')}><input type="checkbox" aria-label="Checked · add to buyer notes" checked={!!draft.checked_for_buyer} disabled={busy} onChange={e=>void update({checked_for_buyer:e.target.checked})}/><Check size={16}/><span>{draft.checked_for_buyer?'Checked · in buyer notes':'Checked · add to buyer notes'}</span></label>
  <div className="care-choice" aria-label="Finding outcome"><button type="button" className={!draft.search_status||draft.search_status==='finding'?'selected':''} aria-pressed={!draft.search_status||draft.search_status==='finding'} disabled={busy} onClick={()=>void update({search_status:'finding'})}><Search size={15}/>Will be finding</button><button type="button" className={draft.search_status==='found'?'selected found':''} aria-pressed={draft.search_status==='found'} disabled={busy} onClick={()=>void update({search_status:'found'})}><Check size={15}/>Found</button><button type="button" className={draft.search_status==='cannot_find'?'selected cannot':''} aria-pressed={draft.search_status==='cannot_find'} disabled={busy} onClick={()=>void update({search_status:'cannot_find'})}>Cannot find</button></div>
  <div className="care-mmu-plan"><label><input type="checkbox" checked={!!draft.find_next_mmu} disabled={busy} onChange={e=>void update({find_next_mmu:e.target.checked})}/><CalendarDays size={15}/>Find for next MMU</label><label>Buyer at next MMU<select aria-label="Buyer at next MMU" value={draft.next_mmu_choice||'unknown'} disabled={busy} onChange={e=>void update({next_mmu_choice:e.target.value})}><option value="unknown">Not confirmed</option><option value="yes">Joining</option><option value="no">Not joining</option></select></label></div>
  {draft.find_next_mmu&&<p className="care-helper">Keep looking for this item, even if the buyer skips the next MMU. Packing is selected separately.</p>}
  <div className="care-save-status" role="status">{busy?'Saving…':saved?'Saved':''}</div>{error&&<p role="alert" className="error-inline">{error}</p>}
 </div>
}
