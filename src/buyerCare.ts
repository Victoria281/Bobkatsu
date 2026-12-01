import {Row,Tables} from './model';

export function followupSummary(row:Row,db:Tables){
 if(row.type==='refund')return `${row.description||row.reference||'Refund'} · ${row.status==='completed'?'refunded':'refund pending'}`;
 const purchased=(db.Items||[]).find(i=>i.id===row.item_id);
 const title=row.submitted_report_name;
 const name=purchased?.item_name||(title&&title!=='Missing item'?title:row.description?.split('\n')[0]||row.reference||'item');
 const clean=String(name).replace(/^missing\s+/i,'').replace(/\s*[—–]\s*\d+\s*(missing|total|PCs|circled designs|designs)$/i,'');
 const status=row.status==='packed'?'packed':row.status==='resolved'?'resolved':row.search_status==='found'?'found':row.search_status==='cannot_find'?'not found':'to find';
 return `${row.missing_quantity||1} ${clean} ${status}`;
}
