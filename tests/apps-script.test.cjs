const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const legacy=['Submission ID','Received at','Telegram username','Report type','Report','Review status'];
function fixture(inboxRows,exportRows=[]){
 const properties={BUYER_TRACKER_SHEET_ID:'tracker',TRACKER_DRIVE_FOLDER_ID:'private-folder'},files=[];
 function sheet(rows){
  const result={rows,max:Math.max(6,...rows.map(r=>r.length)),getMaxColumns(){return this.max},getLastRow(){return this.rows.length},setFrozenRows(){},getProtections(){return []},protect(){return protection},insertColumnsAfter(_,n){this.max+=n},appendRow(row){this.rows.push(row)}};
  result.getRange=(r,c,h,w)=>({getDisplayValues:()=>Array.from({length:h},(_,i)=>Array.from({length:w},(_,j)=>String(rows[r-1+i]?.[c-1+j]??'').replace(/^'/,''))),setValues(values){values.forEach((row,i)=>row.forEach((v,j)=>{rows[r-1+i]??=[];rows[r-1+i][c-1+j]=v}))},createTextFinder(id){return {matchEntireCell(){return this},findNext(){return rows.slice(1).some(row=>row[0]===id)?{}:null}}}});
  return result;
 }
 const protection={setDescription(){return this},setWarningOnly(){return this},setUnprotectedRanges(){},addEditor(){},removeEditors(){},getEditors(){return []},canDomainEdit(){return false}};
 const inbox=sheet(inboxRows),tracker=sheet(exportRows),book={getId:()=> 'tracker',getSheetByName:name=>name==='Buyer submissions'?inbox:exportRows.length?tracker:null};
 const context=vm.createContext({Set,Date,console,SpreadsheetApp:{getActiveSpreadsheet:()=>book,openById:()=>book,ProtectionType:{SHEET:'sheet'},flush(){}},PropertiesService:{getScriptProperties:()=>({getProperty:key=>properties[key],setProperty:(k,v)=>properties[k]=v})},Session:{getEffectiveUser:()=>({getEmail:()=> 'owner@example.com'})},LockService:{getScriptLock:()=>({waitLock(){},releaseLock(){}})},DriveApp:{Access:{PRIVATE:'private'},getFolderById:()=>({getSharingAccess:()=> 'private',createFile:blob=>{files.push(blob);return {getId:()=> 'PRIVATE_DRIVE_ID'}}})},Utilities:{base64Decode:data=>[...Buffer.from(data,'base64')],newBlob:(data,mime,name)=>({data,mime,name})}});
 vm.runInContext(fs.readFileSync('deploy/buyer-tracker-apps-script/Code.gs','utf8'),context);
 return {context,inbox,files};
}
test('migration appends names/photos without rewriting legacy private rows',()=>{
 const rows=[legacy.slice(),['id','2026-12-01','alice','Missing item','PRIVATE DESCRIPTION','Needs review']];
 const f=fixture(rows);f.context.setupBuyerDashboard_();
 assert.deepEqual(rows[0].slice(6),['Report name','Drive photo ID']);assert.equal(rows[1][4],'PRIVATE DESCRIPTION');
 const result=JSON.parse(JSON.stringify(f.context.lookupReports('alice')));
 assert.equal(result[0].title,'Report received');assert(!JSON.stringify(result).includes('PRIVATE DESCRIPTION'));
});
test('lookup exposes only safe fields, replaces matching pending and retains unrelated reports',()=>{
 const id='01234567-0123-0123-0123-012345678901',other='01234567-0123-0123-0123-012345678902';
 const inbox=[[...legacy,'Report name','Drive photo ID'],[id,'2026-12-01','alice','Missing item','PRIVATE AMOUNT $400','Needs review','Safe name','SECRET_DRIVE_ID'],[other,'2026-12-01','alice','Missing item','PRIVATE 2','Needs review','Other safe name','SECRET_PHOTO']];
 const exports=[[],['','reviewed_photos_v1'],['Telegram username','Report type','Report','Status','Reported on','Submission ID','Handling note','Photo URL'],['alice','Missing item','Approved name','Under review','2026-12-01',id,'Checking with supplier','https://res.cloudinary.com/fixture/image/upload/photo.jpg']];
 const f=fixture(inbox,exports),rows=JSON.parse(JSON.stringify(f.context.lookupReports('@alice')));
 assert.equal(rows.length,2);assert.equal(rows[0].title,'Approved name');assert.equal(rows[1].title,'Other safe name');
 assert(!/PRIVATE|SECRET|drive.google/.test(JSON.stringify(rows)));
 assert.equal(f.context.lookupReports('another').length,0);
 exports[1][1]='';
 const rolledBack=JSON.parse(JSON.stringify(f.context.lookupReports('alice')));
 assert.equal(rolledBack[0].photo,'');assert.equal(rolledBack[0].note,'');
});
test('submission saves one private image and retries do not duplicate it or the row',()=>{
 const rows=[[...legacy,'Report name','Drive photo ID']],f=fixture(rows);
 const input={id:'01234567-0123-0123-0123-012345678901',username:'alice',type:'Missing item',description:'Private detail',reportName:'Safe name',photo:{mime:'image/png',data:Buffer.from([137,80,78,71,13,10,26,10,0]).toString('base64')}};
 f.context.submitBuyerReport(input);f.context.submitBuyerReport(input);
 assert.equal(rows.length,2);assert.equal(f.files.length,1);assert.equal(rows[1][7],'PRIVATE_DRIVE_ID');
 assert(!JSON.stringify(f.context.lookupReports('alice')).includes('Private detail'));
 assert(!JSON.stringify(f.context.lookupReports('alice')).includes('PRIVATE_DRIVE_ID'));
});
test('rejects unsupported, mismatched and oversized photo uploads',()=>{
 const f=fixture([[...legacy,'Report name','Drive photo ID']]);
 const input={id:'01234567-0123-0123-0123-012345678901',username:'alice',type:'Missing item',description:'Private detail',reportName:'Safe name'};
 assert.throws(()=>f.context.submitBuyerReport({...input,photo:{mime:'image/png',data:Buffer.from('<script>').toString('base64')}}));
 assert.throws(()=>f.context.submitBuyerReport({...input,photo:{mime:'image/svg+xml',data:'AAAA'}}));
 assert.throws(()=>f.context.submitBuyerReport({...input,photo:{mime:'image/png',data:'A'.repeat(2796208)}}));
 assert.equal(f.files.length,0);
});
